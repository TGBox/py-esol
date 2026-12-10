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
        description=tr("Merges identical EHE items on the same day via the quantity.")
    )
    add_lang_argument(parser)
    parser.add_argument("dateien", nargs="+", help=tr("ESOL files"))
    parser.add_argument("--out-dir", "-o", default=None, help=tr("Output folder (default: <source folder>/bereinigt)"))
    args = parser.parse_args()

    out_dir = Path(args.out_dir) if args.out_dir else None
    fehler = False
    for name in args.dateien:
        quelle = Path(name)
        if not quelle.is_file():
            print(tr("ERROR: File not found: {quelle}").format(quelle=quelle))
            fehler = True
            continue
        try:
            ziel, bericht = bereinige_datei(quelle, out_dir)
        except Exception as e:
            print(tr("ERROR: {name}: {e}").format(name=quelle.name, e=e))
            fehler = True
            continue
        for zeile in bericht:
            print(zeile)
        if ziel is None:
            print(tr("{name}: no identical EHE items found - nothing changed.").format(name=quelle.name))
        else:
            print(tr("Cleaned file written: {ziel}").format(ziel=ziel))
            print(tr("The original is unchanged."))
    sys.exit(1 if fehler else 0)


if __name__ == "__main__":
    main()
