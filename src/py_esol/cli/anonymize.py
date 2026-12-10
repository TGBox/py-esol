#!/usr/bin/env python3
"""CLI entrypoint for creating anonymized copies of ESOL billing files."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from py_esol.cli.legacy import translate_legacy_args
from py_esol.core import anonymizer
from py_esol.core.anonymizer import anonymize_file
from py_esol.core.correction import read_esol_file_text
from py_esol.core.result import ValidationResult
from py_esol.core.validator import EsolValidator
from py_esol.i18n import add_lang_argument, tr


def _validate(text: str) -> ValidationResult:
    """Run default ESOL validation rules against raw ESOL text."""
    validator = EsolValidator()
    validator.register_default_rules()
    return validator.validate_string(text)


def main() -> None:
    """CLI entrypoint for anonymizing an ESOL file."""
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("Creates an anonymised copy of an ESOL file for error analysis."),
    )
    add_lang_argument(parser)
    parser.add_argument("input_file", help=tr("The ESOL file"))
    parser.add_argument("--out-dir", help=tr("Target directory (default: next to the source file)"))
    parser.add_argument(
        "--groups",
        nargs="+",
        choices=sorted(anonymizer.FIELD_GROUPS),
        help=tr("Which field groups are replaced (default: {listing})").format(
            listing=", ".join(sorted(anonymizer.default_groups()))
        ),
    )
    parser.add_argument("--all", action="store_true", help=tr("Replace all field groups"))
    parser.add_argument(
        "--no-companion",
        action="store_true",
        help=tr("Do not write an .anonym.txt next to the copy"),
    )
    args = parser.parse_args(translate_legacy_args(sys.argv[1:]))

    source_path = Path(args.input_file)
    if not source_path.is_file():
        print(tr("Error: File not found: {source}").format(source=source_path), file=sys.stderr)
        sys.exit(2)

    if args.all:
        groups = set(anonymizer.FIELD_GROUPS)
    elif args.groups:
        groups = set(args.groups)
    else:
        groups = None

    target_dir = Path(args.out_dir) if args.out_dir else source_path.parent
    target_path = target_dir / f"{source_path.name}_anonym"

    before = _validate(read_esol_file_text(source_path))
    target_path, anon = anonymize_file(
        source_path, target_path, groups, companion_file=not args.no_companion
    )
    after = _validate(target_path.read_text(encoding="iso-8859-1"))

    print(tr("Anonymised copy: {target}").format(target=target_path))
    for line in anon.report():
        print(f"  {line}")

    print(
        tr("\nCheck: original {v2} errors, copy {v3} errors").format(
            v2=before.error_count(), v3=after.error_count()
        )
    )
    new_errors = {str(e) for e in after.get_errors()} - {str(e) for e in before.get_errors()}
    if new_errors:
        print(tr("\nNote: the copy shows errors that the original did not show:"), file=sys.stderr)
        for e in sorted(new_errors):
            print(f"  {e}", file=sys.stderr)
        level12_errors = [
            e for e in before.get_errors() if str(e).startswith(("ERROR [1.1", "ERROR [1.2"))
        ]
        if level12_errors:
            print(
                tr("\nThe original had errors at level 1/2 — the check stopped there."),
                file=sys.stderr,
            )
            print(tr("The messages above were therefore probably present before,"), file=sys.stderr)
            print(tr("only hidden by the aborted check."), file=sys.stderr)
        else:
            print(tr("\nThe original was error-free at level 1/2 — more likely a"), file=sys.stderr)
            print(
                tr("replacement value is to blame. Check the copy before passing it on."),
                file=sys.stderr,
            )
        sys.exit(1)

    if not args.no_companion:
        print(
            tr("Companion file:      {v2}").format(
                v2=target_path.with_suffix(target_path.suffix + ".anonym.txt")
            )
        )
    print(tr("\nThis copy is intended for error analysis and must NOT be billed."))


if __name__ == "__main__":
    main()
