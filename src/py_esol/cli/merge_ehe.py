#!/usr/bin/env python3
"""CLI entrypoint for merging identical same-day EHE segments."""

import argparse
import sys
from pathlib import Path

from py_esol.core.ehe_merger import bereinige_datei
from py_esol.i18n import add_lang_argument, tr


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("Fasst gleiche EHE-Positionen am gleichen Tag über die Anzahl zusammen.")
    )
    add_lang_argument(parser)
    parser.add_argument("dateien", nargs="+", help=tr("ESOL-Dateien"))
    parser.add_argument("--out-dir", "-o", default=None, help=tr("Ausgabeordner (Standard: <Quellordner>/bereinigt)"))
    args = parser.parse_args()

    out_dir = Path(args.out_dir) if args.out_dir else None
    fehler = False
    for name in args.dateien:
        quelle = Path(name)
        if not quelle.is_file():
            print(tr("FEHLER: Datei nicht gefunden: {quelle}").format(quelle=quelle))
            fehler = True
            continue
        try:
            ziel, bericht = bereinige_datei(quelle, out_dir)
        except Exception as e:
            print(tr("FEHLER: {name}: {e}").format(name=quelle.name, e=e))
            fehler = True
            continue
        for zeile in bericht:
            print(zeile)
        if ziel is None:
            print(tr("{name}: keine gleichen EHE-Positionen gefunden - nichts geändert.").format(name=quelle.name))
        else:
            print(tr("Bereinigte Datei geschrieben: {ziel}").format(ziel=ziel))
            print(tr("Das Original ist unverändert."))
    sys.exit(1 if fehler else 0)


if __name__ == "__main__":
    main()
