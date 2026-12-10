#!/usr/bin/env python3
"""CLI entrypoint for converting ESOL file encoding (UTF-8 to ISO-8859-1)."""

import argparse
import sys
from pathlib import Path

from py_esol.cli.legacy import translate_legacy_args
from py_esol.core.encoding_converter import collect_files, convert_file
from py_esol.i18n import add_lang_argument, tr


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("ESOL encoding converter — converts ESOL files from UTF-8 to ISO-8859-1")
    )
    add_lang_argument(parser)
    parser.add_argument(
        "paths",
        nargs="*",
        help=tr("Files or folders to convert"),
    )
    parser.add_argument(
        "--dir",
        "-d",
        default=None,
        help=tr("Input directory for conversion"),
    )
    parser.add_argument(
        "--out-dir",
        "-o",
        default=None,
        help=tr("Target directory for converted files"),
    )

    parser.add_argument(
        "--encoding",
        "-e",
        default="iso-8859-1",
        choices=["iso-8859-1", "cp1252"],
        help=tr("Target encoding (default: iso-8859-1)"),
    )
    parser.add_argument(
        "--source-encoding",
        default="utf-8",
        help=tr("Source encoding (default: utf-8)"),
    )

    args = parser.parse_args(translate_legacy_args(sys.argv[1:]))

    input_paths: list[Path] = []

    if args.dir:
        input_paths.append(Path(args.dir))

    for p in args.paths:
        input_paths.append(Path(p))

    if not input_paths:
        print(tr("Note: No paths specified."))
        parser.print_help()
        sys.exit(0)

    all_files: list[Path] = []
    for ip in input_paths:
        all_files.extend(collect_files(ip))

    if not all_files:
        print(tr("No files found for conversion."))
        sys.exit(0)

    print(
        tr("Starting conversion of {n_all_files} file(s) to {v2}...").format(
            n_all_files=len(all_files), v2=args.encoding.upper()
        )
    )
    print("=" * 65)

    converted_count = 0
    error_count = 0

    out_dir_path = Path(args.out_dir) if args.out_dir else None

    for index, src_file in enumerate(all_files, start=1):
        if out_dir_path:
            if input_paths and input_paths[0].is_file():
                rel = Path(src_file.name)
            else:
                try:
                    rel = src_file.relative_to(input_paths[0])
                except (ValueError, IndexError):
                    rel = Path(src_file.name)
            dst_file = out_dir_path / rel
            if dst_file.is_dir() or str(rel) == ".":
                dst_file = out_dir_path / src_file.name
        else:
            dst_file = src_file

        success, msg = convert_file(
            src_path=src_file,
            dst_path=dst_file,
            source_encoding=args.source_encoding,
            target_encoding=args.encoding,
        )

        if success:
            converted_count += 1
            print(
                tr("[{index}/{n_all_files}] OK: {src_file} -> {dst_file}").format(
                    index=index, n_all_files=len(all_files), src_file=src_file, dst_file=dst_file
                )
            )
        else:
            error_count += 1
            print(
                tr("[{index}/{n_all_files}] ERROR: {msg}").format(
                    index=index, n_all_files=len(all_files), msg=msg
                ),
                file=sys.stderr,
            )

    print("=" * 65)
    print(
        tr("Finished: {converted_count} converted successfully, {error_count} errors.").format(
            converted_count=converted_count, error_count=error_count
        )
    )


if __name__ == "__main__":
    main()
