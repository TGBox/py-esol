"""
Shared helpers for compliance tests against the technical annexes.

Based on tests/fixtures/valid_esol_smoke — the smallest complete, valid
ESOL transaction. Each test modifies exactly one location and checks what
the validation reports. That way each test only expresses the difference,
rather than rebuilding an entire file.

The tests originally ran against testdata/in/ESOL0001. That worked locally,
but not in CI: testdata/ contains real billing files and is therefore not in
the repository. The fixture is the designated reference file — it is also used
by the smoke test of the built EXE.
"""

from pathlib import Path
from typing import List

from py_esol.core.validator import EsolValidator
from py_esol.core.correction import read_esol_file_text

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "valid_esol_smoke"

# Directory with real billing files. Not in the repository; where present,
# the tests additionally verify that no rule triggers on real data.
ECHTE_DATEIEN = Path(__file__).resolve().parent.parent / "testdata" / "in"


def basis() -> str:
    return read_esol_file_text(FIXTURE)


def basis_zeilen() -> List[str]:
    return [line for line in basis().replace("\r\n", "\n").split("\n") if line]


def zusammensetzen(lines) -> str:
    """
    Reassemble lines into an ESOL file and update the segment/message counts:
    UNT segment count and UNZ message count. Without this, any edit would
    additionally trigger a counter error and mask what the test intends to check.
    """
    out, buf, unh_count = [], [], 0
    for line in lines:
        if not line:
            continue
        if line.startswith("UNH"):
            unh_count += 1
            buf = [line]
        elif line.startswith("UNT"):
            buf.append(line)
            ref = buf[0].split("+")[1]
            buf[-1] = f"UNT+{len(buf):06d}+{ref}'"
            out.extend(buf)
            buf = []
        elif buf:
            buf.append(line)
        elif line.startswith("UNZ"):
            ref = line.split("+")[2].rstrip("'")
            out.append(f"UNZ+{unh_count:06d}+{ref}'")
        else:
            out.append(line)
    return "\r\n".join(out) + "\r\n"


def _result(text: str):
    validator = EsolValidator()
    validator.register_default_rules()
    return validator.validate_string(text)


def codes(text: str) -> set:
    """Return the error codes for an ESOL text."""
    return {e.code for e in _result(text).get_errors()}


def warnungen(text: str) -> set:
    return {w.code for w in _result(text).get_warnings()}


def ersetzt(old: str, new: str) -> str:
    """Return the fixture with exactly one occurrence replaced."""
    text = basis()
    assert old in text, f"Pattern {old!r} not found in fixture"
    return zusammensetzen(text.replace(old, new, 1).replace("\r\n", "\n").split("\n"))


def ohne(tag: str) -> str:
    """Return the fixture without any segments starting with the given tag."""
    return zusammensetzen([line for line in basis_zeilen() if not line.startswith(tag)])


def mit_segment(after_tag: str, segment: str) -> str:
    """Return the fixture with an additional segment inserted after each <after_tag>."""
    lines = []
    for line in basis_zeilen():
        lines.append(line)
        if line.startswith(after_tag):
            lines.append(segment)
    return zusammensetzen(lines)


def echte_dateien() -> List[Path]:
    """Return the available real billing files, or an empty list."""
    if not ECHTE_DATEIEN.is_dir():
        return []
    # Only ESOL payload files (without extension) — .auf order files and reports
    # are not EDIFACT and would otherwise report 1.1.x structure errors.
    return sorted(
        p for p in ECHTE_DATEIEN.iterdir() if p.is_file() and p.suffix == ""
    )
