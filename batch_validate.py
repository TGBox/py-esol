#!/usr/bin/env python3
import argparse
import datetime
import sys
from pathlib import Path
from typing import List

from esol_validator import EsolValidator
from i18n import add_lang_argument, tr


def collect_files(directory: Path) -> List[Path]:
    """Rekursives Sammeln aller Dateien ohne Dateiendung."""
    return sorted(p for p in directory.rglob("*") if p.is_file() and p.suffix == "")


def main() -> None:
    base_script_dir = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(
        description=tr("Batch Validator — Rekursive Validierung aller Dateien ohne Erweiterung"),
    )
    add_lang_argument(parser)
    parser.add_argument(
        "--dir",
        default="data_batch",
        help=tr("Verzeichnis zum Scannen (Standard: data_batch)"),
    )
    parser.add_argument(
        "--stufe",
        type=int,
        default=4,
        help=tr("--stufe=N an Validierung übergeben (Standard: 4)"),
    )
    parser.add_argument(
        "--report",
        default=None,
        help=tr("Ausgabedatei für Report (Standard: data_batch/validation_report.txt)"),
    )

    args = parser.parse_args()

    dir_path = Path(args.dir)
    if not dir_path.is_absolute():
        dir_path = base_script_dir / dir_path

    if not dir_path.is_dir():
        print(tr("Fehler: Verzeichnis nicht gefunden: {dir_path}").format(dir_path=dir_path), file=sys.stderr)
        sys.exit(2)

    report_path = (
        Path(args.report)
        if args.report
        else dir_path / "validation_report.txt"
    )

    files = collect_files(dir_path)

    if not files:
        print(tr("Keine Dateien ohne Erweiterung in {dir_path} gefunden.").format(dir_path=dir_path))
        sys.exit(0)

    total_files = len(files)
    print(tr("Gefunden: {total_files} Datei(en) ohne Erweiterung in {dir_path}").format(total_files=total_files, dir_path=dir_path))
    print("=" * 60 + "\n")

    report: List[str] = [
        tr("ESOL Batch-Validierungsreport"),
        tr("Erstellt: {v2}").format(v2=datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
        tr("Verzeichnis: {dir_path}").format(dir_path=dir_path),
        tr("Prüfstufe: {stufe}").format(stufe=args.stufe),
        "=" * 70,
        "",
    ]

    validator = EsolValidator()
    validator.register_default_rules()
    validator.set_max_stufe(args.stufe)

    valid_count = 0
    invalid_count = 0
    error_total = 0
    warning_total = 0

    for index, file_path in enumerate(files, start=1):
        try:
            relative_path = file_path.relative_to(dir_path)
        except ValueError:
            relative_path = file_path

        print(
            tr("[{index}/{total_files}] Validiere: {relative_path} ... ").format(index=index, total_files=total_files, relative_path=relative_path),
            end="",
            flush=True,
        )

        try:
            res = validator.validate(str(file_path))
        except Exception as exc:  # eine defekte Datei darf den Lauf nicht abbrechen
            print(tr("PRÜF-FEHLER"))
            report.extend(
                [
                    tr("Datei: {relative_path}").format(relative_path=relative_path),
                    tr("  Status: PRÜF-FEHLER - Validierung abgebrochen: {name}: {exc}").format(name=type(exc).__name__, exc=exc),
                    "",
                ]
            )
            invalid_count += 1
            continue

        file_errors = res.error_count()
        file_warnings = res.warning_count()
        is_valid = res.is_valid()

        if is_valid:
            print(tr("OK"))
            valid_count += 1
        else:
            print(tr("UNGÜLTIG ({file_errors} Fehler)").format(file_errors=file_errors))
            invalid_count += 1

        error_total += file_errors
        warning_total += file_warnings

        if not is_valid:
            report.append(tr("Datei: {relative_path}").format(relative_path=relative_path))
            report.append(tr("  Status: UNGÜLTIG | Fehler: {file_errors}").format(file_errors=file_errors))

            for err in res.get_errors():
                code = err.code or "?"
                segment = err.segment or ""
                seg_idx = err.segment_index
                message = err.message or ""

                location = segment
                if seg_idx is not None:
                    location += tr(" (Position {seg_idx})").format(seg_idx=seg_idx)

                report.append(tr("    FEHLER [{code}] {location}: {message}").format(code=code, location=location, message=message))

            report.append("")

    report.extend(
        [
            "=" * 70,
            "ZUSAMMENFASSUNG",
            "-" * 70,
            tr("Dateien geprüft:   {total_files}").format(total_files=total_files),
            tr("Gültig:            {valid_count}").format(valid_count=valid_count),
            tr("Ungültig:          {invalid_count}").format(invalid_count=invalid_count),
            tr("Fehler gesamt:     {error_total}").format(error_total=error_total),
            "=" * 70,
        ]
    )

    report_path.write_text("\n".join(report) + "\n", encoding="ISO-8859-1")

    print("\n" + "=" * 60)
    print(
        tr("Zusammenfassung: {valid_count} gültig, {invalid_count} ungültig ({error_total} Fehler)").format(valid_count=valid_count, invalid_count=invalid_count, error_total=error_total)
    )
    print(tr("Report geschrieben: {report_path}").format(report_path=report_path))

    sys.exit(1 if invalid_count > 0 else 0)


if __name__ == "__main__":
    main()