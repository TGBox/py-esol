#!/usr/bin/env python3
"""ESOL Order File Generator — Generates a GKV order record (.auf, version 01, 348 bytes)
from an ESOL payload file.

Usage:
  python -m py_esol generate-auf <input-file> [output-file]

Example:
  python -m py_esol generate-auf ESOL0179
  # Produces: ESOL0179.auf
"""

import re
from pathlib import Path
from typing import Optional, Tuple

from py_esol.parser.segment_tokenizer import SegmentTokenizer
from py_esol.rules.level3.content_helper import ContentHelper
from py_esol.i18n import tr


def create_order_record(
    file_path: Path,
    owner_ik: str,
    absender_ik: str,
    empfaenger_ik: str,
    logischer_name: str,
    timestamp: str,
    size: int,
    encoding_code: str = "I1",
) -> str:
    """Create the 348-byte string of a GKV order record (version 01).

    Args:
        file_path: Path to the ESOL payload file (name must match ``[A-Z]{4}[0-9]{4}``).
        owner_ik: Owner IK (kept in signature for compatibility).
        absender_ik: Sender IK.
        empfaenger_ik: Recipient IK.
        logischer_name: Logical file name (up to 11 characters).
        timestamp: Timestamp string (YYYYMMDDHHMM[SS]).
        size: Payload file size in bytes.
        encoding_code: Character set code (``I1`` for ISO-8859-1, ``I5`` for ISO-8859-15).

    Returns:
        348-character order record string.

    Raises:
        ValueError: If the file name, logical file name, or resulting length is invalid.
    """
    # Positions 20-27: procedure identifier (5 chars, e.g. "ESOL0") + transfer number (3 chars).
    # Together this is the file name and must be exactly 8 characters, otherwise
    # all subsequent fixed-width fields (including charset at 203-204) shift.
    short_name = file_path.name
    if not re.fullmatch(r"[A-Z]{4}[0-9]{4}", short_name):
        raise ValueError(
            tr(
                "File name '{kurzel}' does not fit the order record: exactly 8 characters of procedure code and transfer number are expected, e.g. ESOL0156. Please rename the file accordingly."
            ).format(kurzel=short_name)
        )
    clean_timestamp = str(timestamp).replace(":", "").strip()
    if len(clean_timestamp) == 12:
        clean_timestamp += "00"

    sender_padded = str(absender_ik).strip().ljust(15)
    recipient_padded = str(empfaenger_ik).strip().ljust(15)
    # Positions 105-115: logical file name, 11 characters
    logical_name_str = str(logischer_name).strip()
    if len(logical_name_str) > 11:
        raise ValueError(
            tr("Logical file name '{logischer_name_str}' is longer than 11 characters.").format(logischer_name_str=logical_name_str)
        )
    logical_name_str = logical_name_str.ljust(11)

    buf = []
    buf.append("500000")                             # Identifier (6)
    buf.append("01")                                 # Version (2)
    buf.append("00000348")                           # Order record length (8)
    buf.append("000")                                # Sequence number (3)
    buf.append(short_name)                           # Procedure identifier / file name (8)
    buf.append("     ")                              # Specification (5 spaces)
    buf.append(sender_padded)                        # Sender IK owner (15)
    buf.append(sender_padded)                        # Sender IK physical (15)
    buf.append(recipient_padded)                     # Recipient IK (15)
    buf.append(recipient_padded)                     # Recipient IK (15)
    buf.append("000000")                             # Error number (6)
    buf.append("000000")                             # Error action (6)
    buf.append(logical_name_str)                     # Logical file name (11)
    buf.append(clean_timestamp)                      # Created date/time CCYYMMDDhhmmss (14)
    buf.append(clean_timestamp)                      # Sent date/time CCYYMMDDhhmmss (14)
    buf.append("00000000000000")                     # Received date/time 1 (14)
    buf.append("00000000000000")                     # Received date/time 2 (14)
    buf.append("000000")                             # Version (6)
    buf.append("0")                                  # Correction flag (1)
    buf.append(f"{size:012d}")                       # Payload file size (12)
    buf.append(f"{size:012d}")                       # Compressed file size (12)
    buf.append(encoding_code.ljust(2)[:2])          # Charset (pos 203-204): I1=ISO-8859-1, I5=ISO-8859-15
    buf.append("00")                                 # Compression (2)
    buf.append("00")                                 # Encryption (2)
    buf.append("00")                                 # Electronic signature (2)
    buf.append("   ")                                # Record format (3)
    buf.append("00000")                              # Record length (5)
    buf.append("00000000")                           # Block length (8)
    buf.append("0")                                  # Flag (1)
    buf.append("00")                                 # Repeat counter (2)
    buf.append("5")                                  # Transfer route (1)
    buf.append("0000000000")                         # Deferred dispatch (10)
    buf.append("000000")                             # Status (6)
    buf.append(" " * 28)                             # Info field 1 (28)
    buf.append(" " * 44)                             # Info field 2 (44)
    buf.append(" " * 30)                             # Info field 3 (30)

    record = "".join(buf)
    if len(record) != 348:
        raise ValueError(tr("Order record has {n_satz} instead of 348 characters.").format(n_satz=len(record)))
    return record


def parse_esol_file(file_path: Path) -> Tuple[str, str, str, str, str, int]:
    """Read an ESOL file and extract UNB and FKT header fields.

    Args:
        file_path: Path to the ESOL payload file.

    Returns:
        Tuple ``(my_ik, sender_ik, recver_ik, logical_name, timestamp, size)``.

    Raises:
        ValueError: If no UNB segment is found.
    """
    size = file_path.stat().st_size
    raw_content = file_path.read_text(encoding="iso-8859-1", errors="replace")

    tokenizer = SegmentTokenizer()
    raw_segments = tokenizer.tokenize_segments(raw_content)
    parsed_segments = [tokenizer.parse_segment(raw) for raw in raw_segments]

    unb_seg = next((s for s in parsed_segments if s.get("tag") == "UNB"), None)
    fkt_seg = next((s for s in parsed_segments if s.get("tag") == "FKT"), None)

    if not unb_seg:
        raise ValueError(tr("No UNB segment found in {file_path}.").format(file_path=file_path))

    sender_ik = ContentHelper.get_field(unb_seg, 1) or ""
    recver_ik = ContentHelper.get_field(unb_seg, 2) or ""

    date_part = ContentHelper.get_field(unb_seg, 3, 0) or ""
    time_part = ContentHelper.get_field(unb_seg, 3, 1) or ""
    timestamp = f"{date_part}{time_part}"

    logical_name = ContentHelper.get_field(unb_seg, 6) or ""

    my_ik = ""
    if fkt_seg:
        my_ik = ContentHelper.get_field(fkt_seg, 2) or ""

    return my_ik, sender_ik, recver_ik, logical_name, timestamp, size


def generate_auf(
    input_path: Path,
    output_path: Optional[Path] = None,
    out_dir: Optional[Path] = None,
) -> Path:
    """Generate the ``.auf`` order file for a given ESOL payload file.

    Args:
        input_path: Path to the ESOL payload file.
        output_path: Optional explicit output file path.
        out_dir: Optional output directory (writes ``<input_path.name>.auf`` there).

    Returns:
        Path to the written ``.auf`` file.
    """
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = out_dir / f"{input_path.name}.auf"
    elif not output_path:
        output_path = Path(f"{input_path}.auf")

    my_ik, sender_ik, recver_ik, logical_name, timestamp, size = parse_esol_file(input_path)

    auf_content = create_order_record(
        file_path=input_path,
        owner_ik=my_ik,
        absender_ik=sender_ik,
        empfaenger_ik=recver_ik,
        logischer_name=logical_name,
        timestamp=timestamp,
        size=size,
    )

    output_path.write_text(auf_content, encoding="iso-8859-1")
    return output_path
