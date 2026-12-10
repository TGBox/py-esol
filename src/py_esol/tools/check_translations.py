#!/usr/bin/env python3
"""Check the German translation catalog (``locale/de.json``) against ``tr()`` calls in code.

Collects all string literals passed to ``tr("...")`` under ``src/py_esol/`` and reports:
  * Texts missing from ``locale/de.json`` (would fall back to English in German mode),
  * Entries whose format placeholders (``{name}``, ``{amount:.2f}``, ...) do not match
    the English source string (would raise ``KeyError`` / ``ValueError`` on ``.format()``),
  * Orphaned entries in ``locale/de.json`` no longer referenced in code (``--unused``).

Exits with status 1 if any translation is missing or has mismatched placeholders.

Usage:
  python -m py_esol.tools.check_translations [--unused]
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

from py_esol.paths import PROJECT_ROOT

CATALOG_PATH = PROJECT_ROOT / "locale" / "de.json"
SOURCE_DIR = PROJECT_ROOT / "src" / "py_esol"

# Values translated dynamically at runtime (e.g. tr(finding.level) in order_record)
_DYNAMIC = {"ERROR", "WARNING", "NOTE"}

_PLACEHOLDER = re.compile(r"\{[^{}]*\}")
_WS = re.compile(r"^(\s*)(.*?)(\s*)$", re.S)


def extract_code_texts(root: Path = SOURCE_DIR) -> Dict[str, List[str]]:
    """Return ``{english_text: [file:line, ...]}`` for all ``tr("...")`` calls."""
    found: Dict[str, List[str]] = {}
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(PROJECT_ROOT)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "tr"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                match = _WS.match(node.args[0].value)
                core = match.group(2) if match else ""
                if core:
                    found.setdefault(core, []).append(f"{rel.as_posix()}:{node.lineno}")
    return found


def extract_placeholders(text: str) -> List[str]:
    """Return sorted format placeholders contained in *text*."""
    return sorted(_PLACEHOLDER.findall(text))


def check_catalog(
    catalog: Dict[str, str], code_texts: Dict[str, List[str]]
) -> Tuple[List[str], List[str], List[str]]:
    """Return ``(missing, mismatched_placeholders, unused)`` lists."""
    missing = sorted(t for t in code_texts if t not in catalog)
    mismatched = sorted(
        t
        for t, translation in catalog.items()
        if extract_placeholders(t) != extract_placeholders(translation)
    )
    unused: Set[str] = set(catalog) - set(code_texts) - _DYNAMIC
    return missing, mismatched, sorted(unused)


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="Check locale/de.json against tr() strings in src/py_esol/."
    )
    parser.add_argument(
        "--unused",
        action="store_true",
        help="Also list catalog entries not referenced in code.",
    )
    args = parser.parse_args()

    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8")) if CATALOG_PATH.is_file() else {}
    code_texts = extract_code_texts()
    missing, mismatched, unused = check_catalog(catalog, code_texts)

    print(
        f"{len(code_texts)} texts in code, {len(catalog)} entries in "
        f"{CATALOG_PATH.relative_to(PROJECT_ROOT)}"
    )
    if missing:
        print(f"\n{len(missing)} missing German translations:")
        for text in missing:
            print(f"  {json.dumps(text, ensure_ascii=False)}   ({code_texts[text][0]})")
    if mismatched:
        print(f"\n{len(mismatched)} entries with mismatched placeholders:")
        for text in mismatched:
            print(f"  {json.dumps(text, ensure_ascii=False)}")
            print(f"    -> {json.dumps(catalog[text], ensure_ascii=False)}")
    if args.unused and unused:
        print(f"\n{len(unused)} unused catalog entries:")
        for text in unused:
            print(f"  {json.dumps(text, ensure_ascii=False)}")
    if not missing and not mismatched:
        print("All translations complete.")
    sys.exit(1 if (missing or mismatched) else 0)


if __name__ == "__main__":
    main()
