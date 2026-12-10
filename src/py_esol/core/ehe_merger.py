#!/usr/bin/env python3
"""Merge identical same-day EHE services via their quantity field.

Some practice software emits a separate EHE segment with quantity 1 for each
time interval on blank prescriptions. This violates rule 1.4.1 (duplicate item
on the same day in the same record) and triggers warning 1.3.8.7.

Only EHE segments within the same record (INV block) that match in every field
except quantity are merged — i.e. same tariff, item, unit price, date, and
per-unit co-payment. The first segment remains in place with the summed
quantity while the duplicates are removed. BES totals remain unchanged; the
segment counter in UNT is adjusted accordingly.

Same-day items with the same item number but differing price or co-payment are
NOT modified and are reported instead.

The original file is never overwritten. Without ``--out-dir`` (or when the
output directory matches the source directory), the cleaned file is written to
``<source_dir>/bereinigt/`` with the same filename in ISO-8859-1.
"""

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from py_esol.core.correction import check_iso_8859_1, read_esol_file_text
from py_esol.i18n import tr

SUBDIR = "bereinigt"

# A segment ends at the first unescaped apostrophe; "?" escapes the next
# character. Trailing whitespace (line breaks) is preserved.
_SEGMENT_RE = re.compile(r"((?:\?.|[^'?])*)'([ \t\r\n]*)", re.S)
_SEPARATOR_RE = re.compile(r"(?<!\?)\+")


def _split_segments(text: str) -> tuple[list[tuple[str, str]], str]:
    """Split text into ``(segment, trailing_whitespace)`` pairs and trailing remainder."""
    parts: list[tuple[str, str]] = []
    pos = 0
    for match in _SEGMENT_RE.finditer(text):
        if match.start() != pos:
            break
        parts.append((match.group(1), match.group(2)))
        pos = match.end()
    return parts, text[pos:]


def _split_elements(segment: str) -> list[str]:
    # Split on unescaped "+"; "?" before "+" keeps it part of the value.
    # "??+" (escaped question mark before separator) does not occur in EHE segments.
    return _SEPARATOR_RE.split(segment)


def _parse_decimal(value: str) -> Decimal | None:
    try:
        return Decimal(value.replace(",", "."))
    except InvalidOperation:
        return None


def _format_decimal(number: Decimal, template: str) -> str:
    """Format *number* with the same decimal places as *template* (``'1,00'`` -> 2)."""
    places = len(template.split(",", 1)[1]) if "," in template else 0
    text = f"{number:.{places}f}"
    return text.replace(".", ",")


def merge_ehe_segments(text: str) -> tuple[str, list[str]]:
    """Merge identical same-day EHE segments in raw ESOL *text*.

    Args:
        text: Raw ESOL file contents.

    Returns:
        Tuple ``(new_text, report_lines)``. ``report_lines`` is empty if nothing
        needed merging or reporting.
    """
    parts, remainder = _split_segments(text)
    report: list[str] = []

    to_remove: set = set()
    new_quantities: dict[int, tuple[Decimal, str]] = {}
    unt_adjustments: dict[int, int] = {}  # UNT segment index -> count of removed segments

    record_nr = ""
    groups: dict[tuple[str, ...], int] = {}  # key -> index of first EHE
    first_per_day: dict[tuple[str, str], int] = {}  # (item, date) -> first EHE index
    removed_in_msg = 0

    for i, (segment, _) in enumerate(parts):
        el = _split_elements(segment.strip())
        tag = el[0]

        if tag == "UNH":
            removed_in_msg = 0
            groups, first_per_day = {}, {}
        elif tag == "INV":
            record_nr = el[4] if len(el) > 4 else ""
            groups, first_per_day = {}, {}
        elif tag == "UNT":
            if removed_in_msg:
                unt_adjustments[i] = removed_in_msg
        elif tag == "EHE" and len(el) >= 6:
            qty = _parse_decimal(el[3])
            key = tuple(el[:3] + el[4:])
            item_code, service_date = el[2], el[5]

            if qty is not None and key in groups:
                first_idx = groups[key]
                if first_idx not in new_quantities:
                    template = _split_elements(parts[first_idx][0].strip())[3]
                    first_qty = _parse_decimal(template)
                    if first_qty is None:
                        groups[key] = i
                        continue
                    new_quantities[first_idx] = (first_qty, template)
                total_qty, template = new_quantities[first_idx]
                new_quantities[first_idx] = (total_qty + qty, template)
                to_remove.add(i)
                removed_in_msg += 1
                continue

            if (item_code, service_date) in first_per_day:
                report.append(
                    tr(
                        "Record {v2}: item {position} on {date_value} occurs more than once "
                        "but differs in price, co-payment etc. - not merged."
                    ).format(v2=record_nr or "?", position=item_code, date_value=service_date)
                )
            else:
                first_per_day[(item_code, service_date)] = i
            groups[key] = i

    if not to_remove:
        return text, report

    merged_lines: list[str] = []
    chunks: list[str] = []
    for i, (segment, whitespace) in enumerate(parts):
        if i in to_remove:
            continue
        if i in new_quantities:
            el = _split_elements(segment)
            total_qty, template = new_quantities[i]
            old_val = el[3]
            el[3] = _format_decimal(total_qty, template)
            segment = "+".join(el)
            merged_lines.append(
                tr("Item {v2} on {v3}: quantity {alt} -> {v4}").format(
                    v2=el[2], v3=el[5], alt=old_val, v4=el[3]
                )
            )
        elif i in unt_adjustments:
            el = _split_elements(segment)
            old_val = el[1]
            el[1] = str(int(old_val) - unt_adjustments[i]).zfill(len(old_val))
            segment = "+".join(el)
        chunks.append(segment + "'" + whitespace)

    report = (
        [f"{len(to_remove)} EHE-Segment(e) entfernt, {len(new_quantities)} zusammengefasst:"]
        + [f"  {line}" for line in merged_lines]
        + report
    )
    return "".join(chunks) + remainder, report


def target_path(source: Path, out_dir: Path | None) -> Path:
    """Compute target output path without ever overwriting the original file.

    Without a distinct *out_dir*, writes into the ``bereinigt`` subdirectory.
    """
    if out_dir is None or out_dir.resolve() == source.parent.resolve():
        out_dir = source.parent / SUBDIR
    return out_dir / source.name


def merge_ehe_file(source: Path, out_dir: Path | None = None) -> tuple[Path | None, list[str]]:
    """Write a cleaned copy of *quelle* with identical same-day EHE segments merged.

    Args:
        quelle: Path to the source ESOL file.
        out_dir: Optional output directory.

    Returns:
        Tuple ``(target_path_or_none, report_lines)``. The path is ``None`` if
        no changes were necessary.

    Raises:
        ValueError: If the merged content contains characters not encodable in ISO-8859-1.
    """
    text = read_esol_file_text(source)
    new_text, report = merge_ehe_segments(text)
    if new_text == text:
        return None, report

    unencodable = check_iso_8859_1(new_text)
    if unencodable:
        line_no, col_no, char = unencodable[0]
        raise ValueError(
            tr(
                "Line {line}, column {column}: '{chars}' (U+{v2:04X}) "
                "cannot be saved in ISO-8859-1."
            ).format(line=line_no, column=col_no, chars=char, v2=ord(char))
        )

    dst_path = target_path(source, out_dir)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_bytes(new_text.encode("iso-8859-1"))
    return dst_path, report
