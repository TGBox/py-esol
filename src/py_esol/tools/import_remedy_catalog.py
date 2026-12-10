#!/usr/bin/env python3
"""Import item directories into data/heilmittelkatalog.json.

This file serves as the third and final fallback level for plain-text
descriptions of billing item numbers. Lookup order:

  1. data/codelisten.json        manually maintained overrides (highest priority)
  2. data/heilmittelpreise.json  GKV remedy price master file (§ 125 / § 125a)
  3. data/heilmittelkatalog.json this file — covers what is missing from the
                                 GKV master file: spa/bath services, BG/UV
                                 items, and alternative practitioner fee schedules

    python -m py_esol.tools.import_remedy_catalog

Without arguments, files in sources/ are used:

  codes.csv            X-codes of the remedy catalog with service text (~680)
  heilmittelpreise.csv X-codes with description and chapters 1..5
  codesgroups.csv      two-digit service groups ("12 = Manuelle Therapie")
  bgleistungen.csv     UV carrier items (Physio/Ergo)
  bgleistungen_alt.csv older snapshot of the same list, fills gaps
  heilmittelleistungen_heilpraktiker.csv  fee schedule for alternative practitioners

PRICES ARE INTENTIONALLY NOT IMPORTED. As with the GKV remedy price master
file, in a billing inspection tool a list price next to a billed amount would
inevitably be misread as a target-vs-actual comparison. Only fee agreements are
authoritative, not these lists; price columns are therefore discarded.

heilmittelleistungen_physio.csv is NOT read: its 'code' column matches the
description ("KG;KG;24.08;Physiotherapie"), so there is no item number to look
up.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from py_esol.i18n import add_lang_argument, tr
from py_esol.paths import PROJECT_ROOT, get_sources_dir

DEFAULT_SOURCES = get_sources_dir()
DEFAULT_TARGET = PROJECT_ROOT / "data" / "heilmittelkatalog.json"

# Chapters 1..5 from heilmittelpreise.csv. Same structure as in the KBV
# remedy catalog (Roman I..V there).
_CHAPTER_AREA = {
    "1": "Maßnahmen der Physiotherapie",
    "2": "Maßnahmen der Podologischen Therapie",
    "3": "Maßnahmen der Stimm-, Sprech-, Sprach- und Schlucktherapie",
    "4": "Maßnahmen der Ergotherapie",
    "5": "Maßnahmen der Ernährungstherapie",
}


def normalize_text(text: Any) -> str:
    """Normalize special spaces, replace dashes, and trim whitespace."""
    if text is None:
        return ""
    text = str(text)
    for char, replacement in ((" ", " "), (" ", " "), (" ", " "), ("–", "-"), ("—", "-")):
        text = text.replace(char, replacement)
    return " ".join(text.split())


def _read_csv(path: Path) -> Iterable[dict[str, str]]:
    """Read a semicolon-delimited CSV with header row across common encodings."""
    for encoding_name in ("utf-8-sig", "utf-8", "iso-8859-15"):
        try:
            with path.open("r", encoding=encoding_name, newline="") as fh:
                rows = list(csv.DictReader(fh, delimiter=";"))
            return rows
        except UnicodeDecodeError:
            continue
    raise ValueError(tr("{name}: character encoding not recognised").format(name=path.name))


def _store_entry(
    target: dict[str, dict[str, str]], code: str, entry: dict[str, str], duplicates: list[str]
) -> None:
    """Store an entry without overwriting an existing description (first source wins)."""
    code = normalize_text(code)
    if not code or not entry.get("bezeichnung"):
        return
    existing = target.get(code)
    if existing is None:
        target[code] = {k: v for k, v in entry.items() if v}
        return
    if existing.get("bezeichnung") != entry["bezeichnung"]:
        duplicates.append(code)
    for key, value in entry.items():
        if value and not existing.get(key):
            existing[key] = value


def load_remedy_prices_csv(
    path: Path, target: dict[str, dict[str, str]], duplicate: list[str]
) -> int:
    """Load ``heilmittelpreise.csv`` (columns: ``kapitel;hmcode;preis;bezeichnung``).

    Read before ``codes.csv`` because descriptions are fully spelled out
    ("Krankengymnastik: Einzelbehandlung") whereas ``codes.csv`` often only
    lists the suffix ("bei motorischen Störungen"). Prices are discarded.
    """
    count = 0
    for row in _read_csv(path):
        code = normalize_text(row.get("hmcode"))
        description = normalize_text(row.get("bezeichnung"))
        if not code or not description:
            continue
        chapter = normalize_text(row.get("kapitel"))
        _store_entry(
            target,
            code,
            {
                "bezeichnung": description,
                "bereich": _CHAPTER_AREA.get(chapter, ""),
                "kapitel": chapter,
                "quelle": "heilmittelpreise",
            },
            duplicate,
        )
        count += 1
    return count


def load_codes_csv(path: Path, target: dict[str, dict[str, str]], duplicate: list[str]) -> int:
    """Load ``codes.csv`` (columns: ``code;hmcode;leistung``).

    The service text is often only the suffix to the service group. The group
    code is in digits 2-3 of the X-code (X4102 -> group 41) and is prepended
    from ``leistungsgruppen`` during lookup.
    """
    count = 0
    for row in _read_csv(path):
        code = normalize_text(row.get("hmcode") or row.get("code"))
        description = normalize_text(row.get("leistung"))
        if not code or not description or description.upper() == "UNBESETZT":
            continue
        _store_entry(
            target,
            code,
            {
                "bezeichnung": description,
                "gruppe": code[1:3] if len(code) >= 3 else "",
                "quelle": "heilmittelkatalog",
            },
            duplicate,
        )
        count += 1
    return count


def load_bg_services(path: Path, target: dict[str, dict[str, str]], duplicate: list[str]) -> int:
    """Load UV carrier item CSV (columns: ``bezeichnung;code;einzelpreis;gruppe;hmcode``).

    Uses the UV carriers' own numbering scheme (8401, 9401, 11.1.). ``gruppe``
    is already plain text ("BG-Leistung Physio"); ``hmcode`` belongs to a
    different numbering scheme and is unused. Prices are discarded.
    """
    count = 0
    for row in _read_csv(path):
        code = normalize_text(row.get("code"))
        description = normalize_text(row.get("bezeichnung"))
        if not code or not description:
            continue
        _store_entry(
            target,
            code,
            {
                "bezeichnung": description,
                "bereich": normalize_text(row.get("gruppe")),
                "quelle": "bg",
            },
            duplicate,
        )
        count += 1
    return count


def load_naturopath(path: Path, target: dict[str, dict[str, str]], duplicate: list[str]) -> int:
    """Load alternative practitioner CSV (columns: ``code;bezeichnung;einzelpreis;gruppe``).

    Prices are discarded.
    """
    count = 0
    for row in _read_csv(path):
        code = normalize_text(row.get("code"))
        description = normalize_text(row.get("bezeichnung"))
        if not code or not description:
            continue
        _store_entry(
            target,
            code,
            {
                "bezeichnung": description,
                "bereich": normalize_text(row.get("gruppe")),
                "quelle": "heilpraktiker",
            },
            duplicate,
        )
        count += 1
    return count


def load_service_groups(path: Path) -> dict[str, str]:
    """Load two-digit service groups from ``codesgroups.csv`` (``id;group``).

    The source file contains mid-word line breaks ("Nagelspangenbehand lung")
    which are left as-is since space placement cannot be reliably inferred.
    The last line ("99;44") is a data error (99 is already assigned to
    "Hausbesuch/Wegegeld"), so purely numeric descriptions are discarded.
    """
    groups: dict[str, str] = {}
    for row in _read_csv(path):
        code = normalize_text(row.get("id"))
        description = normalize_text(row.get("group"))
        if not code or not description or description.isdigit():
            continue
        groups.setdefault(code, description)
    return groups


def build_catalog(sources: Path) -> dict[str, Any]:
    """Build the fallback remedy catalog structure from CSV files in *quellen*.

    Args:
        quellen: Directory containing the source CSV files.

    Returns:
        Structured dictionary ready to be serialized as JSON.

    Raises:
        ValueError: If no item positions could be loaded.
    """
    positions: dict[str, dict[str, str]] = {}
    duplicates: list[str] = []
    read_counts: dict[str, int] = {}
    missing_files: list[str] = []
    service_groups: dict[str, str] = {}

    order = [
        ("heilmittelpreise.csv", load_remedy_prices_csv),
        ("codes.csv", load_codes_csv),
        ("bgleistungen.csv", load_bg_services),
        ("bgleistungen_alt.csv", load_bg_services),
        ("heilmittelleistungen_heilpraktiker.csv", load_naturopath),
    ]

    for filename, reader in order:
        path = sources / filename
        if not path.is_file():
            missing_files.append(filename)
            continue
        read_counts[filename] = reader(path, positions, duplicates)

    groups_path = sources / "codesgroups.csv"
    if groups_path.is_file():
        service_groups = load_service_groups(groups_path)
        read_counts["codesgroups.csv"] = len(service_groups)
    else:
        missing_files.append("codesgroups.csv")

    if not positions:
        raise ValueError(
            tr("No item directories found in {sources}. Expected: {listing}").format(
                sources=sources, listing=", ".join(name for name, _ in order)
            )
        )

    source_counts = Counter(p.get("quelle", "") for p in positions.values())

    return {
        "_hinweis": [
            "Automatisch erzeugt aus den Positionsverzeichnissen in sources/.",
            "NICHT von Hand bearbeiten — beim nächsten Import wird die Datei überschrieben.",
            "Eigene Bezeichnungen gehören nach data/codelisten.json unter",
            "'positionsnummern'; die haben Vorrang.",
            "",
            "Erzeugt mit: python -m py_esol.tools.import_remedy_catalog",
            "",
            "PREISE SIND BEWUSST NICHT ENTHALTEN. Maßgeblich für die Abrechnung sind",
            "die Vergütungsvereinbarungen, nicht diese Listen; ein Listenpreis neben",
            "einem abgerechneten Betrag würde als Soll-Ist-Vergleich gelesen.",
            "",
            "Dies ist die dritte Fallback-Ebene hinter codelisten.json und der",
            "GKV-Heilmittelpreisstammdatei. Sie deckt vor allem ab, was dort fehlt:",
            "Kurort- und Bäderleistungen (X6xxx/X7xxx), BG/UV-Positionen und das",
            "Gebührenverzeichnis für Heilpraktiker.",
            "",
            "'leistungsgruppen' schlüsselt die 2. und 3. Stelle eines X-Codes auf",
            "(X4102 -> Gruppe 41). Die Bezeichnungen stammen unverändert aus der",
            "Quelldatei, in der einige Wörter durch Zeilenumbrüche getrennt sind.",
        ],
        "_quelle": {
            "gelesen": read_counts,
            "fehlende_dateien": missing_files,
            "anzahl_positionen": len(positions),
            "nach_quelle": dict(sorted(source_counts.items())),
            "anzahl_leistungsgruppen": len(service_groups),
        },
        "positionen": dict(sorted(positions.items())),
        "leistungsgruppen": dict(sorted(service_groups.items())),
        "_abweichende_bezeichnungen": sorted(set(duplicates)),
    }


def main() -> None:
    """CLI entrypoint for importing fallback remedy catalog CSVs into JSON."""
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("Generates data/heilmittelkatalog.json from the item directories."),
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
        data = build_catalog(Path(args.sources))
    except ValueError as e:
        print(tr("Error: {e}").format(e=e), file=sys.stderr)
        sys.exit(1)

    target_path = Path(args.out)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    meta = data["_quelle"]
    print(tr("Item directories read:"))
    for name, count in meta["gelesen"].items():
        print(f"  {count:6}  {name}")
    if meta["fehlende_dateien"]:
        print(tr("  not found: {listing}").format(listing=", ".join(meta["fehlende_dateien"])))
    print(
        tr("\n  {count_positions} item numbers in total").format(
            count_positions=meta["anzahl_positionen"]
        )
    )
    for source, count in meta["nach_quelle"].items():
        print(f"    {count:6}  {source}")
    print(
        tr("  {count_service_groups} service groups").format(
            count_service_groups=meta["anzahl_leistungsgruppen"]
        )
    )
    if data["_abweichende_bezeichnungen"]:
        codes = data["_abweichende_bezeichnungen"]
        print(
            tr("\n  {n_codes} codes with differing descriptions between the sources").format(
                n_codes=len(codes)
            )
        )
        print(
            tr("    (first one read wins): {listing}{v2}").format(
                listing=", ".join(codes[:12]), v2=" ..." if len(codes) > 12 else ""
            )
        )
    print(tr("\nWritten: {target}").format(target=target_path))


if __name__ == "__main__":
    main()
