"""Escaped separators must not shift field positions in the correction tooling."""

from pathlib import Path

import pytest

from py_esol.core.correction import (
    build_segment_string,
    generate_correction_esol,
    parse_esol_records_summary,
    parse_segment_fields,
)
from py_esol.parser.segment_tokenizer import SegmentTokenizer

SMOKE_FILE = Path(__file__).parent / "fixtures" / "valid_esol_smoke"
PLAIN_NAD = "NAD+Muster+Max+19900101'"
ESCAPED_NAD = "NAD+Muster?+Meier+Max?:Moritz+19900101'"


def _smoke_content_with_escaped_name() -> str:
    content = SMOKE_FILE.read_text(encoding="iso-8859-1")
    assert PLAIN_NAD in content
    return content.replace(PLAIN_NAD, ESCAPED_NAD)


def test_escaped_separators_do_not_split_fields():
    tag, fields = parse_segment_fields(ESCAPED_NAD)

    assert tag == "NAD"
    assert fields == ["Muster?+Meier", "Max?:Moritz", "19900101"]


def test_composite_fields_are_still_split():
    tag, fields = parse_segment_fields("UNH+00001+SLGA:21:0:0'")

    assert tag == "UNH"
    assert fields == ["00001", ["SLGA", "21", "0", "0"]]


@pytest.mark.parametrize(
    "segment",
    [
        ESCAPED_NAD,
        "NAM+Praxis ??+Dr. O?'Brien+++info@praxis.de'",
        "TXT+Endet mit Fragezeichen??'",
        "UNH+00001+SLGA:21:0:0'",
        "FKT+01++123456789+101777502+101777502'",
    ],
)
def test_parse_and_build_round_trip_is_identical(segment: str):
    tag, fields = parse_segment_fields(segment)

    assert build_segment_string(tag, fields) == segment


def test_escaped_quote_at_the_end_is_not_a_terminator():
    # Segments from tokenize_segments() carry no terminator; a trailing ?' is data.
    tag, fields = SegmentTokenizer().split_segment("TXT+Rock ?'n?'")

    assert tag == "TXT"
    assert fields == ["Rock ?'n?'"]


def test_record_summary_reads_fields_behind_an_escaped_name():
    records = parse_esol_records_summary(_smoke_content_with_escaped_name())

    assert records
    assert records[0]["nachname"] == "Muster?+Meier"
    assert records[0]["vorname"] == "Max?:Moritz"
    assert records[0]["geburtstag"] == "19900101"


def test_correction_keeps_an_escaped_name_unchanged():
    content = _smoke_content_with_escaped_name()

    corrected = generate_correction_esol(content, target_vk="04")

    assert ESCAPED_NAD in corrected
