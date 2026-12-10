#!/usr/bin/env python3
"""CLI entrypoint for generating ESOL correction and co-payment claim files (VKZ 02, 03, 04, 10)."""

import argparse
import sys
from pathlib import Path

from py_esol.core.correction import (
    generate_correction_file,
    mengendifferenz_modifikationen,
    read_esol_file_text,
    vk02_unveraenderte_belege,
    vk03_ausgeschlossene_belege,
)
from py_esol.i18n import add_lang_argument, tr


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("ESOL Korrektur & Zuzahlungsnachforderung Generator (VKZ 02 / 03 / 04)")
    )
    add_lang_argument(parser)
    parser.add_argument("input_file", help=tr("Pfad zur ursprünglichen ESOL-Datei"))
    parser.add_argument(
        "output_file",
        nargs="?",
        default=None,
        help=tr("Optionaler Zielpfad für die generierte Datei"),
    )
    parser.add_argument(
        "--out-dir",
        "-o",
        default=None,
        help=tr("Zielverzeichnis für generierte Korrekturdatei"),
    )
    parser.add_argument(
        "--type",
        "-t",
        default="03",
        choices=["02", "03", "04", "10"],
        help=tr("Verarbeitungskennzeichen: 02 (Nachforderung), 03 (Zuzahlungsforderung), 04 (Korrekturrechnung), 10 (Wiederaufnahme Blankoverordnung)"),
    )
    parser.add_argument(
        "--new-rec-nr",
        default=None,
        help=tr("Neue Rechnungsnummer (standardmäßig automatisch)"),
    )
    parser.add_argument(
        "--new-rec-date",
        default=None,
        help=tr("Neues Rechnungsdatum JJJJMMTT (standardmäßig heute)"),
    )
    parser.add_argument(
        "--zuzahlungskennzeichen",
        "-z",
        default=None,
        choices=["0", "1", "2", "3", "4", "5"],
        help=tr("Zuzahlungskennzeichen (0=keine gesetzl. Zuzahlung, 1=befreit, 2=trotz Aufforderung nicht gezahlt, 3=pflichtig, 4=pflichtig zu befreit, 5=befreit zu pflichtig)"),
    )
    parser.add_argument(
        "--belege",
        nargs="*",
        default=None,
        help=tr("Ausgewählte Belegnummern, die übernommen werden sollen"),
    )
    parser.add_argument(
        "--mengendifferenz",
        type=float,
        default=None,
        metavar="MENGE",
        help=tr(
            "Nur mit --type=02: je Termin MENGE Zeitintervalle nachfordern (z. B. "
            "1). Andere Positionen und die 10-€-Zuzahlung entfallen (Anlage 1, "
            "7.4.1). Positionsliste: data/zeitintervall_positionen.json"
        ),
    )

    args = parser.parse_args()
    input_path = Path(args.input_file)

    if args.mengendifferenz is not None and args.type != "02":
        parser.error(tr("--mengendifferenz gibt es nur bei --type=02 (Nachforderung)"))

    beleg_modifications = None
    belege = args.belege

    try:
        if args.type == "02" and input_path.is_file():
            raw = read_esol_file_text(input_path)
            if args.mengendifferenz is not None:
                beleg_modifications, bericht = mengendifferenz_modifikationen(
                    raw, selected_belegnr_list=args.belege, differenz=args.mengendifferenz,
                )
                ausgelassen = [b for b in bericht if b["ausgelassen"]]
                belege = [b["belegnr"] for b in bericht if not b["ausgelassen"]]
                print(tr("Mengendifferenz {mengendifferenz:g} je Termin für {n_belege} Beleg(e).").format(mengendifferenz=args.mengendifferenz, n_belege=len(belege)))
                for b in ausgelassen:
                    print(tr("  Beleg {belegnr}: keine Zeitintervall-Position — nicht in der Datei").format(belegnr=b['belegnr']))
                for b in bericht:
                    if b["freitext"] and not b["ausgelassen"]:
                        print(tr("  Beleg {belegnr}: enthält TXT/MWS — bitte von Hand prüfen").format(belegnr=b['belegnr']))
                print()
                if not belege:
                    raise ValueError(tr("Kein Beleg mit Zeitintervall-Positionen — es wird keine Datei erzeugt."))
            else:
                unveraendert = vk02_unveraenderte_belege(raw, selected_belegnr_list=args.belege)
                if unveraendert:
                    print(tr(
                        "WARNUNG: {n_unveraendert} Beleg(e) werden unverändert übernommen und "
                        "fordern damit bereits Abgerechnetes erneut an (Anlage 1, 7.4.1). Für "
                        "fehlende Mengen --mengendifferenz verwenden."
                    ).format(n_unveraendert=len(unveraendert)))
                    print()

        if args.type == "03" and input_path.is_file():
            ausgeschlossen = vk03_ausgeschlossene_belege(
                read_esol_file_text(input_path),
                selected_belegnr_list=args.belege,
                zuzahlungskennzeichen=args.zuzahlungskennzeichen,
            )
            if ausgeschlossen:
                print(tr(
                    "{n_ausgeschlossen} Beleg(e) nicht forderungsfähig und daher nicht in "
                    "der Datei:"
                ).format(n_ausgeschlossen=len(ausgeschlossen)))
                for e in ausgeschlossen:
                    print(tr("  Beleg {belegnr}: {grund}").format(belegnr=e['belegnr'], grund=e['grund']))
                print()

        res_path = generate_correction_file(
            input_path=input_path,
            output_path=Path(args.output_file) if args.output_file else None,
            target_vk=args.type,
            selected_belegnr_list=belege,
            new_rec_nr=args.new_rec_nr,
            new_rec_date=args.new_rec_date,
            zuzahlungskennzeichen=args.zuzahlungskennzeichen,
            out_dir=Path(args.out_dir) if args.out_dir else None,
            beleg_modifications=beleg_modifications,
        )
        print(tr("Korrekturdatei (VKZ {type}) erfolgreich erstellt: {res_path}").format(type=args.type, res_path=res_path))
    except Exception as e:
        print(tr("Fehler bei Erstellung der Korrekturdatei: {e}").format(e=e), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
