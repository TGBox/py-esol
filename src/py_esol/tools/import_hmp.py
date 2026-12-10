#!/usr/bin/env python3
"""Import the GKV remedy price master file (HMP) into data/heilmittelpreise.json.

The GKV-Spitzenverband publishes remedy prices pursuant to § 125 and
§ 125a SGB V as XML (HMPRoot/HMP). This script extracts the descriptions of
billing item numbers so that plain text is displayed instead of raw numbers in
the prescription view and recipe tree.

    python -m py_esol.tools.import_hmp "HMP Stand 01.07.2026.xml"
    python -m py_esol.tools.import_hmp neu.xml --out data/heilmittelpreise.json

Multiple files can be merged — the GKV-Spitzenverband provides blank
prescription items under § 125a separately per remedy area:

    python -m py_esol.tools.import_hmp sources/HMP_Stand_01.07.2026.xml \
                                      sources/blanko_leistungen_ergo_20250801.xml

The first file listed wins on duplicate codes. Therefore, specify the large
master file first, followed by supplementary files.

Maximum prices are INTENTIONALLY NOT imported. The master file's disclaimer
explicitly states it is "not intended for billing purposes"; the fee agreements
under § 125/§ 125a are authoritative. In a support tool inspecting billing
files, a maximum price alongside a billed amount would inevitably be misread as
a target-vs-actual comparison — which the source explicitly rules out.

Regarding the masked first digit: items under § 125 (standard care) are listed
in the master file with 'X' as the first character (e.g., X4103). In billing
files, the remedy area digit appears there (54103 for occupational therapy).
Resolution happens during lookup in code_lists.py, not here, keeping this file
an unaltered representation of the source.
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

from py_esol.i18n import add_lang_argument, tr
from py_esol.paths import PROJECT_ROOT

DEFAULT_TARGET = PROJECT_ROOT / "data" / "heilmittelpreise.json"

# Fields expected per HMP entry
_REQUIRED_FIELDS = ("HMP4", "Heilmittelbereich", "Bezeichnung")

# Characters present in the source file that interfere with display/search:
#   U+00A0  non-breaking space — appears in 25 descriptions between '§' and
#           the number. Invisible, yet breaks full-text search for "§ 125a".
#   U+2013  en-dash — cannot be saved in ISO-8859-15 and would break report
#           exports.
_CHAR_REPLACEMENTS = {
    "\u00a0": " ",
    "\u2009": " ",
    "\u202f": " ",
    "\u2013": "-",
    "\u2014": "-",
}


def normalize_text(text: str) -> str:
    """Clean up source text fields by replacing special characters and collapsing whitespace.

    Domain content remains unchanged; only characters that disrupt display or
    full-text search are normalized.

    Args:
        text: Input string to normalize.

    Returns:
        Normalized and trimmed string.
    """
    if not text:
        return ""
    for char, replacement in _CHAR_REPLACEMENTS.items():
        text = text.replace(char, replacement)
    return " ".join(text.split())


def parse_hmp(xml_path: Path) -> dict[str, Any]:
    """Read an HMP XML file and return the structure for heilmittelpreise.json.

    Raises ValueError if the file does not resemble an HMP master file — a clean
    abort is preferable to silently producing a half-empty target file.

    Args:
        xml_pfad: Path to the HMP XML file.

    Returns:
        Structured dictionary ready to be serialized as JSON.

    Raises:
        ValueError: If XML parsing fails, the root tag is unexpected, or no
            ``<HMP>`` entries exist.
    """
    try:
        tree = ET.parse(xml_path)
    except ET.ParseError as e:
        raise ValueError(
            tr("{name} is not a valid XML file: {e}").format(name=xml_path.name, e=e)
        ) from e

    root = tree.getroot()
    if root.tag != "HMPRoot":
        raise ValueError(
            tr(
                "Unexpected root element <{tag}> — expected <HMPRoot>. Is this "
                "really the remedy price master file of the GKV-Spitzenverband?"
            ).format(tag=root.tag)
        )

    entries = root.findall("HMP")
    if not entries:
        raise ValueError(tr("The file contains no <HMP> entries."))

    positions: dict[str, dict[str, str]] = {}
    areas: Counter = Counter()
    effective_dates: Counter = Counter()
    skipped = 0
    duplicates: list[str] = []

    for entry in entries:
        values = {field: normalize_text(entry.findtext(field) or "") for field in _REQUIRED_FIELDS}
        code = values["HMP4"]
        if not code or not values["Bezeichnung"]:
            skipped += 1
            continue

        valid_from = (entry.findtext("Gueltig_ab") or "").strip()
        notes = normalize_text(entry.findtext("Bemerkungen") or "")

        # Derive legal basis from notes — distinguishes standard care from
        # blank prescriptions and explains why one service can have two item numbers.
        if "125a" in notes:
            legal_basis = "125a"
        elif "125" in notes:
            legal_basis = "125"
        else:
            legal_basis = ""

        if code in positions:
            duplicates.append(code)

        positions[code] = {
            "bezeichnung": values["Bezeichnung"],
            "bereich": values["Heilmittelbereich"],
            "grundlage": legal_basis,
            "gueltig_ab": valid_from,
        }
        areas[values["Heilmittelbereich"]] += 1
        if valid_from:
            effective_dates[valid_from] += 1

    return _wrap_output(
        [
            {
                "datei": xml_path.name,
                "hmp_version": root.attrib.get("HMP_Version", ""),
                "schema_version": root.attrib.get("Schema_Version", ""),
                "hmp_gueltig_ab": root.attrib.get("HMP_Gueltig_ab", ""),
                "anzahl_positionen": len(positions),
                "heilmittelbereiche": dict(sorted(areas.items())),
                "gueltigkeitsstaende": dict(sorted(effective_dates.items())),
            }
        ],
        positions,
        skipped,
        sorted(set(duplicates)),
    )


def parse_multiple(xml_paths: list[Path]) -> dict[str, Any]:
    """Read and merge multiple HMP XML files.

    When the same code appears in multiple files, the first file listed takes
    precedence so the main master file overrides supplementary lists rather than
    vice versa.

    Args:
        xml_pfade: Ordered list of HMP XML file paths.

    Returns:
        Merged HMP dictionary structure.
    """
    positions: dict[str, dict[str, str]] = {}
    sources: list[dict[str, Any]] = []
    skipped = 0
    duplicates: list[str] = []

    for path in xml_paths:
        part = parse_hmp(path)
        sources.extend(part["_quelle"]["dateien"])
        skipped += part["_uebersprungen"]
        duplicates.extend(part["_doppelte_codes"])
        for code, entry in part["positionen"].items():
            if code in positions:
                if positions[code].get("bezeichnung") != entry.get("bezeichnung"):
                    duplicates.append(code)
                continue
            positions[code] = entry

    return _wrap_output(sources, positions, skipped, sorted(set(duplicates)))


def _wrap_output(
    sources: list[dict[str, Any]],
    positions: dict[str, dict[str, str]],
    skipped: int,
    duplicates: list[str],
) -> dict[str, Any]:
    """Build the target JSON envelope around parsed item positions."""
    areas: Counter = Counter()
    effective_dates: Counter = Counter()
    for entry in positions.values():
        if entry.get("bereich"):
            areas[entry["bereich"]] += 1
        if entry.get("gueltig_ab"):
            effective_dates[entry["gueltig_ab"]] += 1

    return {
        "_hinweis": [
            "Automatisch erzeugt aus der Heilmittelpreisstammdatei des GKV-Spitzenverbands.",
            "NICHT von Hand bearbeiten — beim nächsten Import wird die Datei überschrieben.",
            "Eigene Bezeichnungen gehören nach data/codelisten.json; die haben Vorrang.",
            "",
            "Erzeugt mit: python -m py_esol.tools.import_hmp <HMP-XML>",
            "",
            "Höchstpreise sind bewusst NICHT enthalten: die Quelle ist laut ihrem",
            "Haftungsausschluss nicht zu Abrechnungszwecken bestimmt.",
            "",
            "Codes mit 'X' an erster Stelle sind Positionen nach § 125 (Regelversorgung);",
            "in der Abrechnung steht dort die Stelle des Heilmittelbereichs (X4103 -> 54103).",
            "Die Auflösung passiert beim Nachschlagen in codelisten.py.",
        ],
        "_quelle": {
            # 'dateien' lists all imported sources. 'datei', 'hmp_version', and
            # 'schema_version' mirror the first entry so hmp_description() in
            # code_lists.py stays compatible even when multiple files were merged.
            "dateien": sources,
            "datei": " + ".join(s["datei"] for s in sources),
            "hmp_version": sources[0].get("hmp_version", "") if sources else "",
            "schema_version": sources[0].get("schema_version", "") if sources else "",
            "hmp_gueltig_ab": sources[0].get("hmp_gueltig_ab", "") if sources else "",
            "anzahl_positionen": len(positions),
            "heilmittelbereiche": dict(sorted(areas.items())),
            "gueltigkeitsstaende": dict(sorted(effective_dates.items())),
        },
        "positionen": dict(sorted(positions.items())),
        "_uebersprungen": skipped,
        "_doppelte_codes": sorted(set(duplicates)),
    }


def main() -> None:
    """CLI entrypoint for importing HMP XML files into JSON."""
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr(
            "Generates data/heilmittelpreise.json from the GKV remedy price master file (XML)."
        ),
    )
    add_lang_argument(parser)
    parser.add_argument(
        "xml",
        nargs="+",
        help=tr(
            "Path(s) to the HMP XML of the GKV-Spitzenverband; for identical "
            "codes the file named first wins"
        ),
    )
    parser.add_argument(
        "--out",
        "-o",
        default=str(DEFAULT_TARGET),
        help=tr("Target file (default: {v2})").format(v2=DEFAULT_TARGET.relative_to(PROJECT_ROOT)),
    )
    args = parser.parse_args()

    xml_paths = [Path(p) for p in args.xml]
    for path in xml_paths:
        if not path.is_file():
            print(tr("Error: File not found: {path}").format(path=path), file=sys.stderr)
            sys.exit(2)

    try:
        data = parse_multiple(xml_paths)
    except ValueError as e:
        print(tr("Error: {e}").format(e=e), file=sys.stderr)
        sys.exit(1)

    target_path = Path(args.out)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    source_meta = data["_quelle"]
    print(tr("Remedy price master file read:"))
    for src in source_meta["dateien"]:
        print(
            tr(
                "  {count_positions:5}  {file}  (HMP {hmp_version} / schema {schema_version})"
            ).format(
                count_positions=src["anzahl_positionen"],
                file=src["datei"],
                hmp_version=src["hmp_version"],
                schema_version=src["schema_version"],
            )
        )
    print(
        tr("\n  {count_positions} item numbers after merging").format(
            count_positions=source_meta["anzahl_positionen"]
        )
    )
    for area, count in source_meta["heilmittelbereiche"].items():
        print(f"    {count:4}  {area}")
    print(
        tr("  Validity dates: {listing}").format(
            listing=", ".join(source_meta["gueltigkeitsstaende"])
        )
    )
    if data["_uebersprungen"]:
        print(
            tr("  {_skipped} entries without code or description skipped").format(
                _skipped=data["_uebersprungen"]
            )
        )
    if data["_doppelte_codes"]:
        print(
            tr("  Attention: duplicate codes: {listing}").format(
                listing=", ".join(data["_doppelte_codes"])
            )
        )
    print(tr("\nWritten: {target}").format(target=target_path))
    print(tr("Activate in the program via 'Reload code lists' in the prescription form."))


if __name__ == "__main__":
    main()
