#!/usr/bin/env python3
"""Import payer directories into data/kostentraeger.json.

ESOL files reference institution codes (IK) in four places: in UNB
(sender/recipient) and in FKT as the IK of the service provider, payer, and
health insurer. For support hotlines, a nine-digit number without a name is
useless — this script builds the lookup table for it.

    python -m py_esol.tools.import_payers

Without arguments, files in sources/ are used. Four sources in priority order
(the first source providing a name wins):

  1. sources/ktr_parsed.json        Payer file pursuant to § 302 SGB V. Most
                                    important source: also lists the data
                                    receiving office per insurer ("where must
                                    the file be sent?").
  2. sources/ktr_heilfuersorge.json Medical care for police/armed forces/PBeaKK.
  3. sources/gkvliste.txt           Broad GKV IK directory (tab-delimited).
  4. sources/bgliste.txt            Accident insurance carriers (BG, Unfallkassen,
                                    SVLFG, DVUA liaison offices).

Phone and fax numbers from bgliste.txt are INTENTIONALLY NOT imported: they
go stale quickly, and passing a wrong number along on a support call is worse
than having none.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from py_esol.i18n import add_lang_argument, tr
from py_esol.paths import PROJECT_ROOT, get_sources_dir

DEFAULT_SOURCES = get_sources_dir()
DEFAULT_TARGET = PROJECT_ROOT / "data" / "kostentraeger.json"

# Carrier type — controls display labeling
ART_GKV = "gkv"
ART_UV = "uv"
ART_HEILFUERSORGE = "heilfuersorge"

_CARRIER_TYPE_TEXT = {
    ART_GKV: "Krankenkasse / Kostenträger",
    ART_UV: "Unfallversicherungsträger",
    ART_HEILFUERSORGE: "Heilfürsorge",
}

# Link type (VKG) in the payer file pursuant to § 302 SGB V.
# Only values actually present in the source data with documented meaning;
# nothing else is guessed.
_VKG_TYPE_TEXT = {
    "01": "Kostenträger (Zahlung)",
    "02": "Datenannahmestelle mit Entschlüsselungsbefugnis",
    "03": "Datenannahmestelle ohne Entschlüsselungsbefugnis",
    "09": "Papierannahmestelle",
}


def normalize_text(text: Any) -> str:
    """Trim leading/trailing whitespace and collapse internal whitespace."""
    if text is None:
        return ""
    return " ".join(str(text).replace(" ", " ").split())


def _is_ik(value: str) -> bool:
    """Return True if *value* is a 9-digit numeric IK (filters out header rows)."""
    return len(value) == 9 and value.isdigit()


def _empty_record() -> dict[str, Any]:
    return {
        "name": "",
        "zusatz": "",
        "art": "",
        "plz": "",
        "ort": "",
        "strasse": "",
        "email": "",
        "gueltig_ab": "",
        "gueltig_bis": "",
        "nachfolge_ik": "",
        "annahmestelle": {},
        "quelle": "",
    }


# Sources authoritative for the carrier type even when an earlier source already
# knew the IK: gkvliste.txt and the payer file also list accident insurance
# carriers and Heilfürsorge offices without flagging them as such. Without this
# rule, a Berufsgenossenschaft would be labeled "Krankenkasse".
_AUTHORITATIVE_TYPE_SOURCES = ("bgliste", "heilfuersorge")


def _merge_record(target: dict[str, Any], new_entry: dict[str, Any]) -> None:
    """Fill missing fields without overwriting existing ones.

    Higher-priority sources read first win while later directories fill gaps.
    The sole exception is the carrier type; see ``_AUTHORITATIVE_TYPE_SOURCES``.
    """
    if new_entry.get("art") and new_entry.get("quelle") in _AUTHORITATIVE_TYPE_SOURCES:
        target["art"] = new_entry["art"]

    for key, value in new_entry.items():
        if key == "annahmestelle":
            if value and not target.get("annahmestelle"):
                target["annahmestelle"] = value
            continue
        if value and not target.get(key):
            target[key] = value


def load_payer_json(path: Path, art: str, source: str) -> dict[str, dict[str, Any]]:
    """Read ktr_parsed.json / ktr_heilfuersorge.json (object mapping IK -> entry).

    VKGDFU (electronic data transfer), VKGANS (paper), and VKGZIEL (payment)
    links are consolidated into a flat ``annahmestelle`` dictionary.

    Args:
        pfad: Path to the JSON file.
        art: Carrier type constant (e.g., ``ART_GKV``).
        quelle: Source identifier string.

    Returns:
        Dictionary mapping 9-digit IKs to normalized payer entries.

    Raises:
        ValueError: If the JSON root element is not an object.
    """
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(tr("{name}: root element is not a JSON object").format(name=path.name))

    result: dict[str, dict[str, Any]] = {}
    for ik, entry in data.items():
        ik = normalize_text(ik)
        if not _is_ik(ik) or not isinstance(entry, dict):
            continue

        raw_ans = entry.get("ANS")
        ans: dict[str, Any] = raw_ans if isinstance(raw_ans, dict) else {}
        record = _empty_record()
        record.update(
            {
                "name": normalize_text(entry.get("Name")),
                "art": art,
                "plz": normalize_text(ans.get("PLZ")),
                "ort": normalize_text(ans.get("Ort")),
                "strasse": normalize_text(ans.get("StrassePostfach")),
                "email": normalize_text(entry.get("eMail")),
                "quelle": source,
            }
        )
        if normalize_text(entry.get("Bundesland")):
            record["zusatz"] = f"Land {normalize_text(entry['Bundesland'])}"

        receiving: dict[str, Any] = {}
        for xml_field, target_name in (
            ("VKGDFU", "dfu"),
            ("VKGANS", "papier"),
            ("VKGZIEL", "zahlung"),
        ):
            vkg = entry.get(xml_field)
            if not isinstance(vkg, dict):
                continue
            target_ik = normalize_text(vkg.get("IK"))
            if not _is_ik(target_ik):
                continue
            vkg_type = normalize_text(vkg.get("Art"))
            receiving[target_name] = {
                "ik": target_ik,
                "art": vkg_type,
                "art_text": _VKG_TYPE_TEXT.get(vkg_type, ""),
                "tarifkennzeichen": normalize_text(vkg.get("Tarifkennzeichen")),
            }
        record["annahmestelle"] = receiving

        if record["name"]:
            result[ik] = record
    return result


def load_gkv_list(path: Path) -> dict[str, dict[str, Any]]:
    """Read gkvliste.txt (tab-delimited: Kassen-IK / Name / PLZ / Ort / Straße).

    Args:
        pfad: Path to ``gkvliste.txt``.

    Returns:
        Dictionary mapping 9-digit IKs to normalized payer entries.
    """
    result: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.reader(fh, delimiter="\t"):
            if len(row) < 2:
                continue
            ik = normalize_text(row[0])
            if not _is_ik(ik):
                continue  # Also skips the header row
            record = _empty_record()
            record.update(
                {
                    "name": normalize_text(row[1]),
                    "art": ART_GKV,
                    "plz": normalize_text(row[2]) if len(row) > 2 else "",
                    "ort": normalize_text(row[3]) if len(row) > 3 else "",
                    "strasse": normalize_text(row[4]) if len(row) > 4 else "",
                    "quelle": "gkvliste",
                }
            )
            if record["name"]:
                result[ik] = record
    return result


def load_bg_list(path: Path) -> dict[str, dict[str, Any]]:
    """Read bgliste.txt (semicolon-delimited UV carrier directory).

    Columns: IK / Nachfolge-IK / Gültig ab / Gültig bis / Name1 / Name2 /
    Strasse / Land / PLZ / Ort / Vorwahl / Tel / Fax / IK-UNIDAV / KIM UNI-DAV.

    ``Name2`` holds the regional administration ("BV Köln", "Hauptverwaltung")
    and is stored under ``zusatz`` so the carrier name stands alone in headers.

    Args:
        pfad: Path to ``bgliste.txt``.

    Returns:
        Dictionary mapping 9-digit IKs to normalized payer entries.
    """
    result: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.reader(fh, delimiter=";"):
            if len(row) < 5:
                continue
            ik = normalize_text(row[0])
            if not _is_ik(ik):
                continue
            record = _empty_record()
            successor = normalize_text(row[1])
            record.update(
                {
                    "name": normalize_text(row[4]),
                    "zusatz": normalize_text(row[5]) if len(row) > 5 else "",
                    "art": ART_UV,
                    "strasse": normalize_text(row[6]) if len(row) > 6 else "",
                    "plz": normalize_text(row[8]) if len(row) > 8 else "",
                    "ort": normalize_text(row[9]) if len(row) > 9 else "",
                    "gueltig_ab": normalize_text(row[2]),
                    "gueltig_bis": normalize_text(row[3]),
                    "nachfolge_ik": successor if _is_ik(successor) else "",
                    "quelle": "bgliste",
                }
            )
            if len(row) > 14 and "@" in normalize_text(row[14]):
                record["email"] = normalize_text(row[14])
            if record["name"]:
                result[ik] = record
    return result


def build_table(sources: Path) -> dict[str, Any]:
    """Merge all available payer directories in *quellen*.

    Missing files are skipped and noted in the output metadata so a partial set
    of sources does not block importing.

    Args:
        quellen: Directory containing the payer source files.

    Returns:
        Structured dictionary ready to be serialized as ``kostentraeger.json``.

    Raises:
        ValueError: If none of the expected payer sources were found.
    """
    order = [
        ("ktr_parsed.json", lambda p: load_payer_json(p, ART_GKV, "ktr")),
        (
            "ktr_heilfuersorge.json",
            lambda p: load_payer_json(p, ART_HEILFUERSORGE, "heilfuersorge"),
        ),
        # bgliste before gkvliste: UV carriers appear in both directories,
        # but only bgliste includes regional administration and validity dates.
        ("bgliste.txt", load_bg_list),
        ("gkvliste.txt", load_gkv_list),
    ]

    carriers: dict[str, dict[str, Any]] = {}
    read_counts: dict[str, int] = {}
    missing_files: list[str] = []

    for filename, reader in order:
        path = sources / filename
        if not path.is_file():
            missing_files.append(filename)
            continue
        part = reader(path)
        read_counts[filename] = len(part)
        for ik, record in part.items():
            if ik in carriers:
                _merge_record(carriers[ik], record)
            else:
                carriers[ik] = record

    if not carriers:
        raise ValueError(
            tr("None of the payer sources found. Expected in {sources}: {listing}").format(
                sources=sources, listing=", ".join(name for name, _ in order)
            )
        )

    type_counts = Counter(record.get("art", "") for record in carriers.values())
    with_receiving_office = sum(1 for r in carriers.values() if r.get("annahmestelle"))

    return {
        "_hinweis": [
            "Automatisch erzeugt aus den Kostenträger- und IK-Verzeichnissen.",
            "NICHT von Hand bearbeiten — beim nächsten Import wird die Datei überschrieben.",
            "Eigene Korrekturen gehören nach data/codelisten.json unter 'kostentraeger';",
            "die haben Vorrang.",
            "",
            "Erzeugt mit: python -m py_esol.tools.import_payers",
            "",
            "Telefon- und Faxnummern werden bewusst nicht übernommen: sie veralten",
            "schnell, und eine falsch weitergegebene Nummer ist schlimmer als keine.",
        ],
        "_quelle": {
            "gelesen": read_counts,
            "fehlende_dateien": missing_files,
            "anzahl_ik": len(carriers),
            "arten": {
                _CARRIER_TYPE_TEXT.get(a, a or "ohne Art"): n
                for a, n in sorted(type_counts.items())
            },
            "mit_annahmestelle": with_receiving_office,
        },
        "traeger": dict(sorted(carriers.items())),
    }


def main() -> None:
    """CLI entrypoint for importing payer directories into JSON."""
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("Generates data/kostentraeger.json from the IK directories in sources/."),
    )
    add_lang_argument(parser)
    parser.add_argument(
        "--sources",
        "-s",
        default=str(DEFAULT_SOURCES),
        help=tr("Directory with the source files (default: {name}/)").format(
            name=DEFAULT_SOURCES.name
        ),
    )
    parser.add_argument("--out", "-o", default=str(DEFAULT_TARGET), help=tr("Target file"))
    args = parser.parse_args()

    try:
        data = build_table(Path(args.sources))
    except ValueError as e:
        print(tr("Error: {e}").format(e=e), file=sys.stderr)
        sys.exit(1)

    target_path = Path(args.out)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    meta = data["_quelle"]
    print(tr("Payer directories read:"))
    for name, count in meta["gelesen"].items():
        print(f"  {count:6}  {name}")
    if meta["fehlende_dateien"]:
        print(tr("  not found: {listing}").format(listing=", ".join(meta["fehlende_dateien"])))
    print(tr("\n  {count_ik} institution codes in total").format(count_ik=meta["anzahl_ik"]))
    for carrier_type, count in meta["arten"].items():
        print(f"    {count:6}  {carrier_type}")
    print(
        tr("    {with_receiving_office:6}  of which with data receiving office").format(
            with_receiving_office=meta["mit_annahmestelle"]
        )
    )
    print(tr("\nWritten: {target}").format(target=target_path))


if __name__ == "__main__":
    main()
