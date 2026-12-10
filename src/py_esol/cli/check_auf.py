#!/usr/bin/env python3
"""
Auftragssatz (.auf) prüfen und Versandweg anzeigen.

Nutzung:
  python tools/pruefe_auftragssatz.py <datei> [<datei> ...]
  py-esol.exe pruefe_auftragssatz <datei>

<datei> darf die Nutzdatendatei (ESOL0145) oder der Auftragssatz
(ESOL0145.auf) sein; die jeweils andere Datei wird daneben gesucht.
Exit-Code 1, wenn mindestens ein FEHLER gefunden wurde.
"""

import argparse
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from py_esol.core import order_record as auftragssatz
try:
    from py_esol.i18n import add_lang_argument, tr
except ImportError:  # Skript direkt aus tools/ gestartet
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    from py_esol.i18n import add_lang_argument, tr


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("Auftragssatz (.auf) prüfen und Versandweg anzeigen")
    )
    add_lang_argument(parser)
    parser.add_argument("dateien", nargs="+",
                        help=tr("Nutzdatendatei oder .auf-Datei"))
    args = parser.parse_args()

    fehler = False
    for name in args.dateien:
        pfad = Path(name)
        if not pfad.is_file():
            print(tr("FEHLER  Datei nicht gefunden: {pfad}").format(pfad=pfad), file=sys.stderr)
            fehler = True
            continue
        try:
            bericht = auftragssatz.pruefe(pfad)
        except Exception as exc:  # eine defekte Datei darf den Lauf nicht abbrechen
            print(tr("FEHLER  {name}: Auftragssatz nicht prüfbar: {exc}").format(name=pfad.name, exc=exc))
            fehler = True
            continue
        print(auftragssatz.bericht_text(bericht))
        fehler = fehler or bericht.hat_fehler

    sys.exit(1 if fehler else 0)


if __name__ == "__main__":
    main()
