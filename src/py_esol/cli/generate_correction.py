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
        description=tr("ESOL correction & co-payment claim generator (VKZ 02 / 03 / 04)")
    )
    add_lang_argument(parser)
    parser.add_argument("input_file", help=tr("Path to the original ESOL file"))
    parser.add_argument(
        "output_file",
        nargs="?",
        default=None,
        help=tr("Optional target path for the generated file"),
    )
    parser.add_argument(
        "--out-dir",
        "-o",
        default=None,
        help=tr("Target directory for the generated correction file"),
    )
    parser.add_argument(
        "--type",
        "-t",
        default="03",
        choices=["02", "03", "04", "10"],
        help=tr("Processing code: 02 (supplementary claim), 03 (co-payment claim), 04 (corrective invoice), 10 (resumption of blank prescription)"),
    )
    parser.add_argument(
        "--new-rec-nr",
        default=None,
        help=tr("New invoice number (automatic by default)"),
    )
    parser.add_argument(
        "--new-rec-date",
        default=None,
        help=tr("New invoice date YYYYMMDD (today by default)"),
    )
    parser.add_argument(
        "--zuzahlungskennzeichen",
        "-z",
        default=None,
        choices=["0", "1", "2", "3", "4", "5"],
        help=tr("Co-payment indicator (0=no statutory co-payment, 1=exempt, 2=not paid despite request, 3=required, 4=required to exempt, 5=exempt to required)"),
    )
    parser.add_argument(
        "--belege",
        nargs="*",
        default=None,
        help=tr("Selected record numbers to include"),
    )
    parser.add_argument(
        "--mengendifferenz",
        type=float,
        default=None,
        metavar="MENGE",
        help=tr(
            "Only with --type=02: claim QUANTITY time intervals per appointment (e.g. 1). Other items and the €10 co-payment are dropped (Annex 1, 7.4.1). Item list: data/zeitintervall_positionen.json"
        ),
    )

    args = parser.parse_args()
    input_path = Path(args.input_file)

    if args.mengendifferenz is not None and args.type != "02":
        parser.error(tr("--mengendifferenz is only available with --type=02 (supplementary claim)"))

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
                print(tr("Quantity difference {mengendifferenz:g} per appointment for {n_belege} record(s).").format(mengendifferenz=args.mengendifferenz, n_belege=len(belege)))
                for b in ausgelassen:
                    print(tr("  Record {belegnr}: no time-interval item — not included in the file").format(belegnr=b['belegnr']))
                for b in bericht:
                    if b["freitext"] and not b["ausgelassen"]:
                        print(tr("  Record {belegnr}: contains TXT/MWS — please check manually").format(belegnr=b['belegnr']))
                print()
                if not belege:
                    raise ValueError(tr("No record with time-interval items — no file is created."))
            else:
                unveraendert = vk02_unveraenderte_belege(raw, selected_belegnr_list=args.belege)
                if unveraendert:
                    print(tr(
                        "WARNING: {n_unveraendert} record(s) are taken over unchanged and thus claim already billed items again (Annex 1, 7.4.1). Use --mengendifferenz for missing quantities."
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
                    "{n_ausgeschlossen} record(s) not claimable and therefore not in the file:"
                ).format(n_ausgeschlossen=len(ausgeschlossen)))
                for e in ausgeschlossen:
                    print(tr("  Record {belegnr}: {grund}").format(belegnr=e['belegnr'], grund=e['grund']))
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
        print(tr("Correction file (VKZ {type}) created successfully: {res_path}").format(type=args.type, res_path=res_path))
    except Exception as e:
        print(tr("Error while creating the correction file: {e}").format(e=e), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
