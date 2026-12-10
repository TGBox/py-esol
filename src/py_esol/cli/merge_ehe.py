#!/usr/bin/env python3
"""CLI entrypoint for merging identical same-day EHE segments."""

import argparse
import sys
from pathlib import Path

from py_esol.cli.legacy import translate_legacy_args
from py_esol.core.ehe_merger import merge_ehe_file
from py_esol.i18n import add_lang_argument, tr


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("Merges identical EHE items on the same day via the quantity.")
    )
    add_lang_argument(parser)
    parser.add_argument("files", nargs="+", help=tr("ESOL files"))
    parser.add_argument(
        "--out-dir",
        "-o",
        default=None,
        help=tr("Output folder (default: <source folder>/bereinigt)"),
    )
    args = parser.parse_args(translate_legacy_args(sys.argv[1:]))

    out_dir = Path(args.out_dir) if args.out_dir else None
    has_error = False
    for name in args.files:
        source_path = Path(name)
        if not source_path.is_file():
            print(tr("ERROR: File not found: {source}").format(source=source_path))
            has_error = True
            continue
        try:
            target_path, report = merge_ehe_file(source_path, out_dir)
        except Exception as e:
            print(tr("ERROR: {name}: {e}").format(name=source_path.name, e=e))
            has_error = True
            continue
        for line in report:
            print(line)
        if target_path is None:
            print(
                tr("{name}: no identical EHE items found - nothing changed.").format(
                    name=source_path.name
                )
            )
        else:
            print(tr("Cleaned file written: {target}").format(target=target_path))
            print(tr("The original is unchanged."))
    sys.exit(1 if has_error else 0)


if __name__ == "__main__":
    main()
