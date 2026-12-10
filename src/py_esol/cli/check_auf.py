#!/usr/bin/env python3
"""Check an order record (.auf) and display the delivery route.

Usage:
  python -m py_esol check-auf <file> [<file> ...]
  py-esol.exe check-auf <file>

<file> may be either the payload file (e.g. ESOL0145) or the order record
(ESOL0145.auf); the corresponding partner file is searched alongside it.
Exits with status 1 if at least one ERROR is found.
"""

import argparse
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from py_esol.core import order_record
try:
    from py_esol.i18n import add_lang_argument, tr
except ImportError:  # Script invoked directly from tools/
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    from py_esol.i18n import add_lang_argument, tr


def main() -> None:
    """CLI entrypoint for checking .auf order records."""
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("Check order record (.auf) and show delivery route")
    )
    add_lang_argument(parser)
    parser.add_argument("files", nargs="+",
                        help=tr("Payload file or .auf file"))
    args = parser.parse_args()

    has_error = False
    for name in args.files:
        file_path = Path(name)
        if not file_path.is_file():
            print(tr("ERROR   File not found: {pfad}").format(pfad=file_path), file=sys.stderr)
            has_error = True
            continue
        try:
            report = order_record.check_order_record(file_path)
        except Exception as exc:  # A corrupt file must not abort the check
            print(tr("ERROR   {name}: order record cannot be checked: {exc}").format(name=file_path.name, exc=exc))
            has_error = True
            continue
        print(order_record.format_report(report))
        has_error = has_error or report.has_errors

    sys.exit(1 if has_error else 0)


if __name__ == "__main__":
    main()
