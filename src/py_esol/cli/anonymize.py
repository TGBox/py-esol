#!/usr/bin/env python3
"""CLI entrypoint for creating anonymized copies of ESOL billing files."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from py_esol.core import anonymizer as anonymisierung
from py_esol.core.anonymizer import anonymisiere_datei
from py_esol.core.correction import read_esol_file_text
from py_esol.core.validator import EsolValidator
from py_esol.i18n import add_lang_argument, tr


def _pruefe(text: str):
    validator = EsolValidator()
    validator.register_default_rules()
    return validator.validate_string(text)


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("Creates an anonymised copy of an ESOL file for error analysis."),
    )
    add_lang_argument(parser)
    parser.add_argument("input_file", help=tr("The ESOL file"))
    parser.add_argument("--out-dir", help=tr("Target directory (default: next to the source file)"))
    parser.add_argument(
        "--gruppen", nargs="+", choices=sorted(anonymisierung.FELDGRUPPEN),
        help=tr("Which field groups are replaced (default: {liste})").format(liste=", ".join(sorted(anonymisierung.standard_gruppen()))),
    )
    parser.add_argument("--alle", action="store_true",
                        help=tr("Replace all field groups"))
    parser.add_argument("--ohne-begleitdatei", action="store_true",
                        help=tr("Do not write an .anonym.txt next to the copy"))
    args = parser.parse_args()

    quelle = Path(args.input_file)
    if not quelle.is_file():
        print(tr("Error: File not found: {quelle}").format(quelle=quelle), file=sys.stderr)
        sys.exit(2)

    if args.alle:
        gruppen = set(anonymisierung.FELDGRUPPEN)
    elif args.gruppen:
        gruppen = set(args.gruppen)
    else:
        gruppen = None

    ziel_dir = Path(args.out_dir) if args.out_dir else quelle.parent
    ziel = ziel_dir / f"{quelle.name}_anonym"

    vorher = _pruefe(read_esol_file_text(quelle))
    ziel, anon = anonymisiere_datei(
        quelle, ziel, gruppen, begleitdatei=not args.ohne_begleitdatei
    )
    nachher = _pruefe(ziel.read_text(encoding="iso-8859-1"))

    print(tr("Anonymised copy: {ziel}").format(ziel=ziel))
    for zeile in anon.bericht():
        print(f"  {zeile}")

    print(tr("\nCheck: original {v2} errors, copy {v3} errors").format(v2=vorher.error_count(), v3=nachher.error_count()))
    neue = {str(e) for e in nachher.get_errors()} - {str(e) for e in vorher.get_errors()}
    if neue:
        print(tr("\nNote: the copy shows errors that the original did not show:"),
              file=sys.stderr)
        for e in sorted(neue):
            print(f"  {e}", file=sys.stderr)
        stufe12 = [e for e in vorher.get_errors() if str(e).startswith(("ERROR [1.1", "ERROR [1.2"))]
        if stufe12:
            print(tr("\nThe original had errors at level 1/2 — the check stopped there."),
                  file=sys.stderr)
            print(tr("The messages above were therefore probably present before,"),
                  file=sys.stderr)
            print(tr("only hidden by the aborted check."), file=sys.stderr)
        else:
            print(tr("\nThe original was error-free at level 1/2 — more likely a"),
                  file=sys.stderr)
            print(tr("replacement value is to blame. Check the copy before passing it on."), file=sys.stderr)
        sys.exit(1)

    if not args.ohne_begleitdatei:
        print(tr("Companion file:      {v2}").format(v2=ziel.with_suffix(ziel.suffix + '.anonym.txt')))
    print(tr("\nThis copy is intended for error analysis and must NOT be billed."))


if __name__ == "__main__":
    main()
