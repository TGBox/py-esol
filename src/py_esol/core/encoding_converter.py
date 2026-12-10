#!/usr/bin/env python3
"""ESOL File Encoding Converter — Converts ESOL files from UTF-8 to ISO-8859-1.

File names always remain unchanged — ESOL files intentionally have no file
extension and the name is part of the submission. Without ``--out-dir`` (or
when the target directory equals the source directory), the file is replaced in
place using an atomic write so an interrupted write cannot corrupt the original.

Usage:
  python -m py_esol convert [paths ...] [options]

Examples:
  python -m py_esol convert folder/                         # replaces files in folder
  python -m py_esol convert testdata/in/ESOL0253            # replaces this single file
  python -m py_esol convert file1 file2 --out-dir out/      # copies with same name
"""

import contextlib
import os
from pathlib import Path

from py_esol.i18n import tr

# Marker in temporary file names written by convert_file before atomic rename
_TMP_MARKER = ".convert-tmp-"


def convert_file(
    src_path: Path,
    dst_path: Path,
    source_encoding: str = "utf-8",
    target_encoding: str = "iso-8859-1",
    errors_strategy: str = "replace",
) -> tuple[bool, str]:
    """Convert a single file from source encoding (UTF-8) to target encoding (ISO-8859-1).

    Uses fallback decoding so files already in the target encoding or encoded as
    UTF-8 are handled without character loss or formatting changes.

    Args:
        src_path: Source file path.
        dst_path: Target file or directory path.
        source_encoding: Primary encoding to try first.
        target_encoding: Output encoding.
        errors_strategy: Error handler passed to ``open()``.

    Returns:
        Tuple ``(success, message)``.
    """
    try:
        if not src_path.is_file():
            return False, f"Datei nicht gefunden: {src_path}"

        if dst_path.is_dir():
            dst_path = dst_path / src_path.name

        raw_bytes = src_path.read_bytes()

        # Decode cleanly, falling back through candidate encodings
        content = None
        for enc in dict.fromkeys((source_encoding, target_encoding, "iso-8859-1")):
            try:
                content = raw_bytes.decode(enc)
                break
            except (UnicodeDecodeError, LookupError):
                pass

        if content is None:
            content = raw_bytes.decode(source_encoding, errors="replace")

        # Create target directory if needed
        dst_path.parent.mkdir(parents=True, exist_ok=True)

        replaces_original = dst_path.resolve() == src_path.resolve()

        # Write to a temporary file in the target directory first, then replace
        # atomically. This prevents leaving a half-overwritten original behind if
        # writing is interrupted (disk full, AV lock, network disconnect).
        tmp_path = dst_path.with_name(f"{dst_path.name}{_TMP_MARKER}{os.getpid()}")
        try:
            # newline="" preserves original line endings (\r\n or \n)
            with open(
                tmp_path, "w", encoding=target_encoding, errors=errors_strategy, newline=""
            ) as f:
                f.write(content)
            os.replace(tmp_path, dst_path)
        except Exception:
            with contextlib.suppress(OSError):
                tmp_path.unlink()
            raise

        if replaces_original:
            return True, tr("Converted successfully (original replaced): {dst_path}").format(
                dst_path=dst_path
            )
        return True, tr("Converted successfully -> {dst_path}").format(dst_path=dst_path)
    except Exception as e:
        return False, tr("Error converting {src_path}: {e}").format(src_path=src_path, e=e)


def collect_files(path: Path, recurse: bool = True) -> list[Path]:
    """Collect all files from a file or directory path.

    Leftover temporary write files from aborted runs are skipped.

    Args:
        path: Input file or directory path.
        recurse: Whether to traverse subdirectories recursively.

    Returns:
        Sorted list of usable file paths.
    """

    def is_usable(p: Path) -> bool:
        return p.is_file() and _TMP_MARKER not in p.name

    if path.is_file():
        return [path] if is_usable(path) else []
    elif path.is_dir():
        pattern = path.rglob("*") if recurse else path.glob("*")
        return sorted([p for p in pattern if is_usable(p)])
    return []
