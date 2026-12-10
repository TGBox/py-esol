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
        description=tr("Erzeugt eine anonymisierte Kopie einer ESOL-Datei zur Fehleranalyse."),
    )
    add_lang_argument(parser)
    parser.add_argument("input_file", help=tr("Die ESOL-Datei"))
    parser.add_argument("--out-dir", help=tr("Zielverzeichnis (Standard: neben der Quelldatei)"))
    parser.add_argument(
        "--gruppen", nargs="+", choices=sorted(anonymisierung.FELDGRUPPEN),
        help=tr("Welche Feldgruppen ersetzt werden (Standard: {liste})").format(liste=", ".join(sorted(anonymisierung.standard_gruppen()))),
    )
    parser.add_argument("--alle", action="store_true",
                        help=tr("Alle Feldgruppen ersetzen"))
    parser.add_argument("--ohne-begleitdatei", action="store_true",
                        help=tr("Keine .anonym.txt neben der Kopie schreiben"))
    args = parser.parse_args()

    quelle = Path(args.input_file)
    if not quelle.is_file():
        print(tr("Fehler: Datei nicht gefunden: {quelle}").format(quelle=quelle), file=sys.stderr)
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

    print(tr("Anonymisierte Kopie: {ziel}").format(ziel=ziel))
    for zeile in anon.bericht():
        print(f"  {zeile}")

    print(tr("\nPrüfung: Original {v2} Fehler, Kopie {v3} Fehler").format(v2=vorher.error_count(), v3=nachher.error_count()))
    neue = {str(e) for e in nachher.get_errors()} - {str(e) for e in vorher.get_errors()}
    if neue:
        print(tr("\nHinweis: die Kopie zeigt Fehler, die das Original nicht zeigte:"),
              file=sys.stderr)
        for e in sorted(neue):
            print(f"  {e}", file=sys.stderr)
        stufe12 = [e for e in vorher.get_errors() if str(e).startswith(("ERROR [1.1", "ERROR [1.2"))]
        if stufe12:
            print(tr("\nDas Original hatte Fehler auf Stufe 1/2 — die Prüfung brach dort ab."),
                  file=sys.stderr)
            print(tr("Die Meldungen oben waren daher vermutlich schon vorher vorhanden,"),
                  file=sys.stderr)
            print(tr("nur von der abgebrochenen Prüfung verdeckt."), file=sys.stderr)
        else:
            print(tr("\nDas Original war auf Stufe 1/2 fehlerfrei — hier ist eher ein"),
                  file=sys.stderr)
            print(tr("Ersatzwert schuld. Die Kopie vor der Weitergabe prüfen."), file=sys.stderr)
        sys.exit(1)

    if not args.ohne_begleitdatei:
        print(tr("Begleitdatei:        {v2}").format(v2=ziel.with_suffix(ziel.suffix + '.anonym.txt')))
    print(tr("\nDiese Kopie ist zur Fehleranalyse gedacht und darf NICHT abgerechnet werden."))


if __name__ == "__main__":
    main()
