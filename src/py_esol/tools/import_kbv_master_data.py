#!/usr/bin/env python3
"""Import the KBV remedy master files into data/.

Two input files, two target files:

  sdhm  (Heilmittelstammdatei)          -> data/diagnosegruppen.json
        The 44 diagnosis groups organized across the five chapters of the
        remedy catalog (Heilmittelkatalog). Authoritative source for the plain
        text of the 5th ZHE field.

  sdhma (Stammdatei Heilmittelanlagen)  -> data/verordnungsbedarf.json
        ICD-10 codes with long-term remedy need (Anlage 2) or special
        prescription need (Anlage 3), including permitted diagnosis groups,
        age limits, and KV applicability. Explains prescription particularities
        on the DIA segment.

    python -m py_esol.tools.import_kbv_master_data

Without arguments, the newest sdhm*/sdhma* files in sources/ are used.

Character encoding note: the files declare ISO-8859-15 in the XML prolog, but
actually contain UTF-8 bytes. Consequently, the parser reads "MaÃŸnahmen"
instead of "Maßnahmen". ``repair_encoding()`` reverses this — only when the
result decodes cleanly, leaving properly encoded files untouched.
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from py_esol.i18n import add_lang_argument, tr
from py_esol.paths import PROJECT_ROOT, get_sources_dir

DEFAULT_SOURCES = get_sources_dir()
TARGET_DIAGNOSIS_GROUPS = PROJECT_ROOT / "data" / "diagnosegruppen.json"
TARGET_PRESCRIPTION_NEEDS = PROJECT_ROOT / "data" / "verordnungsbedarf.json"

# Annexes of the Heilmittel-Richtlinie as keyed in the master file
_ANNEX_TEXT = {
    "LHM": "Langfristiger Heilmittelbedarf (Anlage 2)",
    "BVB": "Besonderer Verordnungsbedarf (Anlage 3)",
}


def repair_encoding(text: str) -> str:
    """Reverse double-encoded German umlauts ("MaÃŸnahmen" -> "Maßnahmen").

    The KBV files declare ISO-8859-15 while delivering UTF-8. Re-encoding the
    misdecoded string as ISO-8859-15/Latin-1 bytes and decoding as UTF-8
    recovers the original text. If that fails, the input was already encoded
    correctly and is returned unchanged.

    Args:
        text: Input string that may be double-encoded.

    Returns:
        Repaired string, or the original string if already valid.
    """
    if not text or not any(c in text for c in "ÂÃ"):
        return text
    for encoding_name in ("iso-8859-15", "latin-1"):
        try:
            return text.encode(encoding_name).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return text


def normalize_text(text: Any) -> str:
    """Repair encoding, normalize special whitespace/dashes, and trim edges.

    Args:
        text: Raw attribute or text value.

    Returns:
        Cleaned single-line string.
    """
    if text is None:
        return ""
    text = repair_encoding(str(text))
    for char, replacement in ((" ", " "), (" ", " "), (" ", " "), ("–", "-"), ("—", "-")):
        text = text.replace(char, replacement)
    return " ".join(text.split())


def _local_name(tag: str) -> str:
    """Strip XML namespace prefix ('{urn:ehd/001}kapitel' -> 'kapitel')."""
    return tag.split("}")[-1]


def _find_all(element: ET.Element, name: str) -> list[ET.Element]:
    """Find all matching elements in the subtree regardless of XML namespace."""
    return [e for e in element.iter() if _local_name(e.tag) == name]


def _extract_header(root: ET.Element) -> dict[str, str]:
    """Extract version, validity range, and creation date from the ehd header."""
    info: dict[str, str] = {}
    for xml_name, key in (
        ("version", "version"),
        ("service_tmr", "gueltig"),
        ("origination_dttm", "erstellt"),
        ("interface.nm", "schnittstelle"),
    ):
        matches = _find_all(root, xml_name)
        if matches:
            info[key] = normalize_text(matches[0].get("V", ""))
    return info


# ---------------------------------------------------------------------------
# sdhm — Diagnosis groups
# ---------------------------------------------------------------------------


def parse_sdhm(xml_path: Path) -> dict[str, Any]:
    """Read the KBV remedy master file (SDHM) and return data for data/diagnosegruppen.json.

    Args:
        xml_pfad: Path to the SDHM XML file.

    Returns:
        Dictionary structured for ``diagnosegruppen.json``.

    Raises:
        ValueError: If XML parsing fails or no ``<kapitel>`` elements are present.
    """
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError as e:
        raise ValueError(
            tr("{name} is not a valid XML file: {e}").format(name=xml_path.name, e=e)
        ) from e

    chapter_elements = _find_all(root, "kapitel")
    if not chapter_elements:
        raise ValueError(
            tr(
                "{name} contains no <kapitel> elements. Is this really the KBV "
                "remedy master file (SDHM)?"
            ).format(name=xml_path.name)
        )

    groups: dict[str, dict[str, str]] = {}
    chapter_list: list[dict[str, Any]] = []

    for number, chapter_el in enumerate(chapter_elements, start=1):
        chapter_name = normalize_text(chapter_el.get("V") or chapter_el.get("DN") or "")
        # Chapter names begin with a Roman numeral ("I. Maßnahmen der
        # Physiotherapie"); split it off so the area name can stand alone.
        roman, _, rest = chapter_name.partition(". ")
        area = normalize_text(rest) or chapter_name

        codes: list[str] = []
        for dg_el in _find_all(chapter_el, "diagnosegruppe"):
            code = normalize_text(dg_el.get("V"))
            description = normalize_text(dg_el.get("DN"))
            if not code or not description:
                continue
            if code not in groups:
                groups[code] = {
                    "bezeichnung": description,
                    "bereich": area,
                    "kapitel": roman if roman != chapter_name else "",
                    "kapitel_nummer": str(number),
                }
                codes.append(code)

        chapter_list.append(
            {
                "nummer": str(number),
                "kapitel": roman if roman != chapter_name else "",
                "bereich": area,
                "diagnosegruppen": codes,
            }
        )

    return {
        "_hinweis": [
            "Automatisch erzeugt aus der KBV-Heilmittelstammdatei (SDHM).",
            "NICHT von Hand bearbeiten — beim nächsten Import wird die Datei überschrieben.",
            "Eigene Bezeichnungen gehören nach data/codelisten.json unter",
            "'diagnosegruppe'; die haben Vorrang.",
            "",
            "Erzeugt mit: python -m py_esol.tools.import_kbv_master_data",
            "",
            "'kapitel_nummer' ist die laufende Nummer des Kapitels im",
            "Heilmittelkatalog (I..V -> 1..5). Sie ist NICHT ohne Weiteres der",
            "Schlüssel des 16. ZHE-Feldes: in echten Abrechnungsdateien steht dort",
            "bei einer Ergotherapie-Verordnung (Kapitel IV) eine 1. Der",
            "Zusammenhang ist ungeklärt und wird deshalb nirgends verwendet.",
        ],
        "_quelle": {
            "datei": xml_path.name,
            **_extract_header(root),
            "anzahl_diagnosegruppen": len(groups),
            "anzahl_kapitel": len(chapter_list),
        },
        "kapitel": chapter_list,
        "diagnosegruppen": dict(sorted(groups.items())),
    }


# ---------------------------------------------------------------------------
# sdhma — Prescription requirements per ICD code
# ---------------------------------------------------------------------------


def _format_age_limit(element: ET.Element) -> str:
    """Format '<untere_altersgrenze V="18" U="a"/>' as '18 Jahre'."""
    value = normalize_text(element.get("V"))
    if not value:
        return ""
    unit = normalize_text(element.get("U"))
    unit_text = {"a": "Jahre", "mo": "Monate", "d": "Tage", "wk": "Wochen"}.get(unit, unit)
    return f"{value} {unit_text}".strip()


def parse_sdhma(xml_path: Path) -> dict[str, Any]:
    """Read the KBV master file for remedy annexes (SDHMA) for data/verordnungsbedarf.json.

    An ICD code may appear multiple times (different annexes, different KV
    regions), so each mapped value is a list of entries.

    Args:
        xml_pfad: Path to the SDHMA XML file.

    Returns:
        Dictionary structured for ``verordnungsbedarf.json``.

    Raises:
        ValueError: If XML parsing fails or no ``<verordnungsbedarf>`` elements exist.
    """
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError as e:
        raise ValueError(
            tr("{name} is not a valid XML file: {e}").format(name=xml_path.name, e=e)
        ) from e

    requirements = _find_all(root, "verordnungsbedarf")
    if not requirements:
        raise ValueError(
            tr(
                "{name} contains no <verordnungsbedarf> elements. Is this really "
                "the KBV master file for remedy annexes (SDHMA)?"
            ).format(name=xml_path.name)
        )

    by_icd: dict[str, list[dict[str, Any]]] = defaultdict(list)
    annex_counts: Counter = Counter()
    area_counts: Counter = Counter()
    without_icd = 0

    for req_el in requirements:
        icds = [normalize_text(e.get("V")) for e in _find_all(req_el, "icd_code")]
        icds = [i for i in icds if i]
        if not icds:
            without_icd += 1
            continue

        kv_regions = sorted(
            {normalize_text(e.get("V")) for e in _find_all(req_el, "geltungsbereich_kv")} - {""}
        )

        for hm_el in _find_all(req_el, "heilmittel"):
            annex_el = _find_all(hm_el, "anlage_heilmittelvereinbarung")
            annex = normalize_text(annex_el[0].get("V")) if annex_el else ""
            note_el = _find_all(hm_el, "hinweistext")
            note = normalize_text(note_el[0].get("V")) if note_el else ""

            chapters: list[dict[str, Any]] = []
            for kap_el in _find_all(hm_el, "kapitel"):
                area = normalize_text(kap_el.get("DN"))
                groups = sorted(
                    {normalize_text(dg.get("V")) for dg in _find_all(kap_el, "diagnosegruppe")}
                    - {""}
                )
                if area or groups:
                    chapters.append(
                        {
                            "kapitel": normalize_text(kap_el.get("V")),
                            "bereich": area,
                            "diagnosegruppen": groups,
                        }
                    )
                    if area:
                        area_counts[area] += 1

            entry: dict[str, Any] = {"anlage": annex, "anlage_text": _ANNEX_TEXT.get(annex, "")}
            if note:
                entry["hinweis"] = note
            if chapters:
                entry["kapitel"] = chapters
            if kv_regions:
                entry["geltungsbereich_kv"] = kv_regions
            for xml_name, key in (
                ("untere_altersgrenze", "alter_ab"),
                ("obere_altersgrenze", "alter_bis"),
                ("zeitraum_akutereignis", "zeitraum_akutereignis"),
            ):
                matches = _find_all(hm_el, xml_name)
                if matches:
                    val = _format_age_limit(matches[0])
                    if val:
                        entry[key] = val
            secondary = sorted(
                {normalize_text(e.get("V")) for e in _find_all(hm_el, "sekundaercode")} - {""}
            )
            if secondary:
                entry["sekundaercode"] = secondary

            if annex:
                annex_counts[annex] += 1
            for icd in icds:
                # Avoid storing duplicate entries on the same ICD code
                if entry not in by_icd[icd]:
                    by_icd[icd].append(entry)

    return {
        "_hinweis": [
            "Automatisch erzeugt aus der KBV-Stammdatei Heilmittelanlagen (SDHMA).",
            "NICHT von Hand bearbeiten — beim nächsten Import wird die Datei überschrieben.",
            "",
            "Erzeugt mit: python -m py_esol.tools.import_kbv_master_data",
            "",
            "Aufbau: 'icd' bildet einen ICD-10-Code auf eine Liste von Einträgen ab.",
            "Mehrere Einträge entstehen, wenn ein Code in mehreren Anlagen oder nur in",
            "einzelnen KV-Bereichen gilt.",
            "",
            "'geltungsbereich_kv' nennt die KV-Bereiche, in denen der Eintrag gilt.",
            "Fehlt das Feld, gilt der Eintrag bundesweit. Die Klartexte zu den",
            "KV-Bereichsnummern sind noch nicht hinterlegt.",
            "",
            "Diese Liste sagt, was verordnungsfähig war — sie ersetzt keine Prüfung",
            "der Verordnung und ist an einen Gültigkeitsstand gebunden (siehe _quelle).",
        ],
        "_quelle": {
            "datei": xml_path.name,
            **_extract_header(root),
            "anzahl_icd": len(by_icd),
            "anzahl_verordnungsbedarfe": len(requirements),
            "ohne_icd_code": without_icd,
            "anlagen": {
                f"{k} — {_ANNEX_TEXT.get(k, k)}": v for k, v in sorted(annex_counts.items())
            },
            "heilmittelbereiche": dict(sorted(area_counts.items())),
        },
        "icd": {k: v for k, v in sorted(by_icd.items())},
    }


# ---------------------------------------------------------------------------


def _latest_file(sources_dir: Path, prefix: str, exclude_prefix: str = "") -> Path | None:
    """Return the newest XML file matching *prefix* while optionally excluding *exclude_prefix*.

    For example, ``sdhm`` would also match ``sdhma`` unless excluded.
    """
    matches = [
        p
        for p in sorted(sources_dir.glob(f"{prefix}*.xml"))
        if not (exclude_prefix and p.name.lower().startswith(exclude_prefix))
    ]
    return matches[-1] if matches else None


def main() -> None:
    """CLI entrypoint for importing KBV master XML files into JSON."""
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr(
            "Generates data/diagnosegruppen.json and data/verordnungsbedarf.json "
            "from the KBV remedy master files."
        ),
    )
    add_lang_argument(parser)
    parser.add_argument(
        "--sources",
        "-s",
        default=str(DEFAULT_SOURCES),
        help=tr("Directory with the XML files (default: {name}/)").format(
            name=DEFAULT_SOURCES.name
        ),
    )
    parser.add_argument("--sdhm", help=tr("Path to the remedy master file (overrides the search)"))
    parser.add_argument("--sdhma", help=tr("Path to the master file for remedy annexes"))
    args = parser.parse_args()

    sources_dir = Path(args.sources)
    sdhm_path = (
        Path(args.sdhm) if args.sdhm else _latest_file(sources_dir, "sdhm", exclude_prefix="sdhma")
    )
    sdhma_path = Path(args.sdhma) if args.sdhma else _latest_file(sources_dir, "sdhma")

    if not sdhm_path and not sdhma_path:
        print(
            tr("Error: no sdhm*/sdhma* XML found in {quellen}.").format(quellen=sources_dir),
            file=sys.stderr,
        )
        sys.exit(2)

    written_count = 0
    for source_path, parser_fn, target_path, label in (
        (sdhm_path, parse_sdhm, TARGET_DIAGNOSIS_GROUPS, "Diagnosegruppen"),
        (sdhma_path, parse_sdhma, TARGET_PRESCRIPTION_NEEDS, "Verordnungsbedarf"),
    ):
        if not source_path:
            print(tr("Skipped: no source file for {was}.").format(was=label))
            continue
        if not source_path.is_file():
            print(tr("Error: File not found: {pfad}").format(pfad=source_path), file=sys.stderr)
            sys.exit(2)
        try:
            data = parser_fn(source_path)
        except ValueError as e:
            print(tr("Error: {e}").format(e=e), file=sys.stderr)
            sys.exit(1)

        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        written_count += 1

        meta = data["_quelle"]
        print(tr("{was} read: {datei}").format(was=label, datei=meta["datei"]))
        print(
            tr("  Interface {schnittstelle} version {version}, valid {gueltig}").format(
                schnittstelle=meta.get("schnittstelle", "?"),
                version=meta.get("version", "?"),
                gueltig=meta.get("gueltig", "?"),
            )
        )
        if label == "Diagnosegruppen":
            print(
                tr(
                    "  {anzahl_diagnosegruppen} diagnosis groups in {anzahl_kapitel} chapters"
                ).format(
                    anzahl_diagnosegruppen=meta["anzahl_diagnosegruppen"],
                    anzahl_kapitel=meta["anzahl_kapitel"],
                )
            )
            for chap in data["kapitel"]:
                print(f"    {len(chap['diagnosegruppen']):4}  {chap['kapitel']}. {chap['bereich']}")
        else:
            print(
                tr(
                    "  {anzahl_icd} ICD codes from {anzahl_verordnungsbedarfe} "
                    "prescription requirements"
                ).format(
                    anzahl_icd=meta["anzahl_icd"],
                    anzahl_verordnungsbedarfe=meta["anzahl_verordnungsbedarfe"],
                )
            )
            for annex, count in meta["anlagen"].items():
                print(f"    {count:4}  {annex}")
            if meta["ohne_icd_code"]:
                print(
                    tr("    {ohne_icd_code:4}  entries without ICD code skipped").format(
                        ohne_icd_code=meta["ohne_icd_code"]
                    )
                )
        print(tr("  Written: {ziel}\n").format(ziel=target_path))

    if written_count:
        print(tr("Activate in the program via 'Reload code lists' in the prescription form."))


if __name__ == "__main__":
    main()
