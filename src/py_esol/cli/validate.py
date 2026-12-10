#!/usr/bin/env python3
import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

from py_esol.core.validator import EsolValidator
from py_esol.core.error import ValidationError
from py_esol.core.result import ValidationResult
from py_esol.i18n import add_lang_argument, tr


def output_text(
    file_path: str, result: ValidationResult, max_stufe: int
) -> None:
    print(tr("Validierung: {file_path}").format(file_path=file_path))
    print("-" * 60)

    for stufe in range(1, max_stufe + 1):
        stufe_findings = result.get_by_stufe(stufe)
        stufe_errors = [e for e in stufe_findings if e.is_error()]
        stufe_warnings = [e for e in stufe_findings if e.is_warning()]

        if not stufe_findings:
            print(tr("Prüfstufe {stufe}: OK").format(stufe=stufe))
        else:
            parts = []
            if stufe_errors:
                parts.append(tr("{n_stufe_errors} Fehler").format(n_stufe_errors=len(stufe_errors)))
            if stufe_warnings:
                parts.append(tr("{n_stufe_warnings} Warnungen").format(n_stufe_warnings=len(stufe_warnings)))
            print(tr("Prüfstufe {stufe}: {liste}").format(stufe=stufe, liste=', '.join(parts)))

        # Stop reporting if Stufe failed and is <= 2
        if result.has_stufe_errors(stufe) and stufe <= 2:
            break

    print()

    all_findings = result.get_all()
    for finding in all_findings:
        prefix = tr("  FEHLER") if finding.is_error() else tr("  WARNUNG")
        location = ""
        if finding.segment:
            pos = (
                tr(" (Position {segment_index})").format(segment_index=finding.segment_index)
                if finding.segment_index is not None
                else ""
            )
            location = f" {finding.segment}{pos}"

        print(f"{prefix} [{finding.code}]{location}: {finding.message}")

    if all_findings:
        print()

    error_count = result.error_count()
    warning_count = result.warning_count()
    status = tr("GÜLTIG") if result.is_valid() else tr("UNGÜLTIG")
    print(tr("Ergebnis: {status} ({error_count} Fehler, {warning_count} Warnungen)").format(status=status, error_count=error_count, warning_count=warning_count))


def output_json(
    file_path: str, result: ValidationResult, max_stufe: int
) -> None:
    errors = [
        {
            "stufe": finding.stufe,
            "code": finding.code,
            "severity": finding.severity,
            "segment": finding.segment,
            "segmentIndex": finding.segment_index,
            "message": finding.message,
        }
        for finding in result.get_all()
    ]

    summary = {
        f"stufe{stufe}": "fail" if result.has_stufe_errors(stufe) else "pass"
        for stufe in range(1, max_stufe + 1)
    }

    output_data = {
        "file": file_path,
        "valid": result.is_valid(),
        "errorCount": result.error_count(),
        "warningCount": result.warning_count(),
        "errors": errors,
        "summary": summary,
    }

    print(json.dumps(output_data, indent=2, ensure_ascii=False))


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("ESOL Validator — Prüfung von ESOL-Dateien gemäß Technische Anlage 1 TP5 V21"),
    )
    add_lang_argument(parser)
    parser.add_argument("file", nargs="?", help=tr("Pfad zur ESOL-Datei"))
    parser.add_argument(
        "--stufe",
        type=int,
        default=4,
        help=tr("Nur bis Prüfstufe N prüfen (1–4). Standard: 4."),
    )
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help=tr("Ausgabeformat: text (Standard), json."),
    )
    parser.add_argument(
        "-w",
        "--warnings",
        action="store_true",
        help=tr("Warnungen anzeigen (standardmäßig deaktiviert)."),
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help=tr("Warnungen als Fehler behandeln (aktiviert --warnings)."),
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help=tr("Nur Fehleranzahl und Exit-Code ausgeben."),
    )

    args = parser.parse_args()

    if not args.file:
        parser.print_help()
        sys.exit(2)

    file_path = Path(args.file)
    if not file_path.is_file():
        if not args.quiet:
            print(tr("Fehler: Datei nicht gefunden: {file_path}").format(file_path=file_path), file=sys.stderr)
        sys.exit(2)

    validator = EsolValidator()
    validator.register_default_rules()
    validator.set_max_stufe(args.stufe)

    result = validator.validate(str(file_path))

    show_warnings = args.warnings or args.strict

    if not show_warnings:
        result = result.without_warnings()

    is_valid = (
        (result.error_count() == 0 and result.warning_count() == 0)
        if args.strict
        else result.is_valid()
    )

    if args.format == "json":
        output_json(str(file_path), result, args.stufe)
    else:
        if not args.quiet:
            output_text(str(file_path), result, args.stufe)

    sys.exit(0 if is_valid else 1)


if __name__ == "__main__":
    main()