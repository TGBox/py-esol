#!/usr/bin/env python3
"""CLI entrypoint for validating a single ESOL file."""

import argparse
import json
import sys
from pathlib import Path

from py_esol.cli.legacy import translate_legacy_args
from py_esol.core.result import ValidationResult
from py_esol.core.validator import EsolValidator
from py_esol.i18n import add_lang_argument, tr


def output_text(file_path: str, result: ValidationResult, max_level: int) -> None:
    """Print human-readable validation results to stdout."""
    print(tr("Validation: {file_path}").format(file_path=file_path))
    print("-" * 60)

    for level in range(1, max_level + 1):
        level_findings = result.get_by_level(level)
        level_errors = [e for e in level_findings if e.is_error()]
        level_warnings = [e for e in level_findings if e.is_warning()]

        if not level_findings:
            print(tr("Check level {level}: OK").format(level=level))
        else:
            parts = []
            if level_errors:
                parts.append(tr("{n_level_errors} errors").format(n_level_errors=len(level_errors)))
            if level_warnings:
                parts.append(
                    tr("{n_level_warnings} warnings").format(n_level_warnings=len(level_warnings))
                )
            print(
                tr("Check level {level}: {listing}").format(level=level, listing=", ".join(parts))
            )

        # Stop reporting if Level 1 or 2 failed
        if result.has_level_errors(level) and level <= 2:
            break

    print()

    all_findings = result.get_all()
    for finding in all_findings:
        prefix = tr("  ERROR") if finding.is_error() else tr("  WARNING")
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
    status = tr("VALID") if result.is_valid() else tr("INVALID")
    print(
        tr("Result: {status} ({error_count} errors, {warning_count} warnings)").format(
            status=status, error_count=error_count, warning_count=warning_count
        )
    )


def output_json(file_path: str, result: ValidationResult, max_level: int) -> None:
    """Print JSON-formatted validation results to stdout."""
    errors = [
        {
            "level": finding.level,
            # Deprecated alias of "level" kept for consumers of the v1.1.0 JSON format.
            "stufe": finding.level,
            "code": finding.code,
            "severity": finding.severity,
            "segment": finding.segment,
            "segmentIndex": finding.segment_index,
            "message": finding.message,
        }
        for finding in result.get_all()
    ]

    summary: dict[str, str] = {}
    for level in range(1, max_level + 1):
        status = "fail" if result.has_level_errors(level) else "pass"
        summary[f"level{level}"] = status
        # Deprecated alias of "levelN" kept for consumers of the v1.1.0 JSON format.
        summary[f"stufe{level}"] = status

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
    """CLI entrypoint for single-file ESOL validation."""
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("ESOL Validator — checks ESOL files according to Technical Annex 1 TP5 V21"),
    )
    add_lang_argument(parser)
    parser.add_argument("file", nargs="?", help=tr("Path to the ESOL file"))
    parser.add_argument(
        "--level",
        type=int,
        default=4,
        help=tr("Only check up to level N (1–4). Default: 4."),
    )
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help=tr("Output format: text (default), json."),
    )
    parser.add_argument(
        "-w",
        "--warnings",
        action="store_true",
        help=tr("Show warnings (disabled by default)."),
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help=tr("Treat warnings as errors (enables --warnings)."),
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help=tr("Only output the error count and exit code."),
    )

    args = parser.parse_args(translate_legacy_args(sys.argv[1:]))

    if not args.file:
        parser.print_help()
        sys.exit(2)

    file_path = Path(args.file)
    if not file_path.is_file():
        if not args.quiet:
            print(
                tr("Error: File not found: {file_path}").format(file_path=file_path),
                file=sys.stderr,
            )
        sys.exit(2)

    validator = EsolValidator()
    validator.register_default_rules()
    validator.set_max_level(args.level)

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
        output_json(str(file_path), result, args.level)
    else:
        if not args.quiet:
            output_text(str(file_path), result, args.level)

    sys.exit(0 if is_valid else 1)


if __name__ == "__main__":
    main()
