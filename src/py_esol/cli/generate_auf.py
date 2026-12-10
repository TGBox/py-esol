#!/usr/bin/env python3
"""CLI entrypoint for generating .auf order files from ESOL payload files."""

import argparse
import sys
from pathlib import Path

from py_esol.core.auf_generator import generate_auf
from py_esol.i18n import add_lang_argument, tr


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("ESOL Auftragsdatei Generator — Generiert .auf Auftragsdateien")
    )
    add_lang_argument(parser)
    parser.add_argument(
        "input_file",
        help=tr("Pfad zur ESOL Nutzdatendatei"),
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        default=None,
        help=tr("Optionaler Pfad für die Ausgabedatei (Standard: <input_file>.auf)"),
    )
    parser.add_argument(
        "--out-dir",
        "-o",
        default=None,
        help=tr("Zielverzeichnis für generierte .auf-Datei"),
    )

    args = parser.parse_args()
    input_path = Path(args.input_file)

    if not input_path.is_file():
        print(tr("Fehler: Datei nicht gefunden: {input_path}").format(input_path=input_path), file=sys.stderr)
        sys.exit(1)

    output_path = Path(args.output_file) if args.output_file else None
    out_dir = Path(args.out_dir) if args.out_dir else None

    try:
        res_path = generate_auf(input_path, output_path, out_dir=out_dir)
        print(tr("Auftragsdatei erfolgreich erstellt: {res_path}").format(res_path=res_path))
    except Exception as e:
        print(tr("Fehler beim Erstellen der Auftragsdatei: {e}").format(e=e), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
