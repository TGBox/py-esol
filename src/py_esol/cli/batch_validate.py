#!/usr/bin/env python3
import argparse
import datetime
import sys
from pathlib import Path

from py_esol.cli.legacy import translate_legacy_args
from py_esol.core.validator import EsolValidator
from py_esol.i18n import add_lang_argument, tr


def collect_files(directory: Path) -> list[Path]:
    """Recursively collect all files without a file extension."""
    return sorted(p for p in directory.rglob("*") if p.is_file() and p.suffix == "")


def main() -> None:
    base_script_dir = Path.cwd()

    parser = argparse.ArgumentParser(
        description=tr("Batch validator — recursive validation of all files without extension"),
    )
    add_lang_argument(parser)
    parser.add_argument(
        "--dir",
        default="data_batch",
        help=tr("Directory to scan (default: data_batch)"),
    )
    parser.add_argument(
        "--level",
        type=int,
        default=4,
        help=tr("Pass --level=N to the validation (default: 4)"),
    )
    parser.add_argument(
        "--report",
        default=None,
        help=tr("Output file for the report (default: data_batch/validation_report.txt)"),
    )

    args = parser.parse_args(translate_legacy_args(sys.argv[1:]))

    dir_path = Path(args.dir)
    if not dir_path.is_absolute():
        dir_path = base_script_dir / dir_path

    if not dir_path.is_dir():
        print(
            tr("Error: Directory not found: {dir_path}").format(dir_path=dir_path), file=sys.stderr
        )
        sys.exit(2)

    report_path = Path(args.report) if args.report else dir_path / "validation_report.txt"

    files = collect_files(dir_path)

    if not files:
        print(tr("No files without extension found in {dir_path}.").format(dir_path=dir_path))
        sys.exit(0)

    total_files = len(files)
    print(
        tr("Found: {total_files} file(s) without extension in {dir_path}").format(
            total_files=total_files, dir_path=dir_path
        )
    )
    print("=" * 60 + "\n")

    report: list[str] = [
        tr("ESOL batch validation report"),
        tr("Created: {v2}").format(v2=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        tr("Directory: {dir_path}").format(dir_path=dir_path),
        tr("Check level: {level}").format(level=args.level),
        "=" * 70,
        "",
    ]

    validator = EsolValidator()
    validator.register_default_rules()
    validator.set_max_level(args.level)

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
            tr("[{index}/{total_files}] Validating: {relative_path} ... ").format(
                index=index, total_files=total_files, relative_path=relative_path
            ),
            end="",
            flush=True,
        )

        try:
            res = validator.validate(str(file_path))
        except Exception as exc:  # A corrupt file must not abort the batch run
            print(tr("CHECK ERROR"))
            report.extend(
                [
                    tr("File: {relative_path}").format(relative_path=relative_path),
                    tr("  Status: CHECK ERROR - validation aborted: {name}: {exc}").format(
                        name=type(exc).__name__, exc=exc
                    ),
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
            print(tr("INVALID ({file_errors} errors)").format(file_errors=file_errors))
            invalid_count += 1

        error_total += file_errors
        warning_total += file_warnings

        if not is_valid:
            report.append(tr("File: {relative_path}").format(relative_path=relative_path))
            report.append(
                tr("  Status: INVALID | Errors: {file_errors}").format(file_errors=file_errors)
            )

            for err in res.get_errors():
                code = err.code or "?"
                segment = err.segment or ""
                seg_idx = err.segment_index
                message = err.message or ""

                location = segment
                if seg_idx is not None:
                    location += tr(" (Position {seg_idx})").format(seg_idx=seg_idx)

                report.append(
                    tr("    ERROR [{code}] {location}: {message}").format(
                        code=code, location=location, message=message
                    )
                )

            report.append("")

    report.extend(
        [
            "=" * 70,
            "ZUSAMMENFASSUNG",
            "-" * 70,
            tr("Files checked:     {total_files}").format(total_files=total_files),
            tr("Valid:             {valid_count}").format(valid_count=valid_count),
            tr("Invalid:           {invalid_count}").format(invalid_count=invalid_count),
            tr("Total errors:      {error_total}").format(error_total=error_total),
            "=" * 70,
        ]
    )

    report_path.write_text("\n".join(report) + "\n", encoding="ISO-8859-1")

    print("\n" + "=" * 60)
    print(
        tr("Summary: {valid_count} valid, {invalid_count} invalid ({error_total} errors)").format(
            valid_count=valid_count, invalid_count=invalid_count, error_total=error_total
        )
    )
    print(tr("Report written: {report_path}").format(report_path=report_path))

    sys.exit(1 if invalid_count > 0 else 0)


if __name__ == "__main__":
    main()
