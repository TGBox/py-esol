"""
Merge EHE segments: identical service on the same day is merged via quantity
(rule 1.4.1). Trigger: ESOL0083 from an occupational therapy practice where each
time interval of a blank prescription appeared as a separate EHE with qty 1.
"""

from pathlib import Path

from py_esol.core.ehe_merger import merge_ehe_file, merge_ehe_segments, target_path
from py_esol.core.validator import EsolValidator

SOURCE_ESOL = (
    "UNB+UNOC:3+480806914+104593971+20260128:1106+00084+B+SL080691S01+2'\n"
    "UNH+00001+SLGA:21:0:0'\n"
    "FKT+01++480806914+102171012+102171012+480806914'\n"
    "REC+41:0+20260128+1'\n"
    "GES+00+212,64+232,30+19,66'\n"
    "GES+51+212,64+232,30+19,66'\n"
    "NAM+Praxis+++praxis@example.de'\n"
    "UNT+000007+00001'\n"
    "UNH+00002+SLLA:21:0:0'\n"
    "FKT+01++480806914+102171012+102171012'\n"
    "REC+41:0+20260128+1'\n"
    "INV+K788855693+50000+1+00001'\n"
    "NAD+D´Andrea+Heide+19620525'\n"
    "EHE+26:00502+54145+1,00+19,67+20250905+1,97'\n"
    "EHE+26:00502+54145+1,00+19,67+20250905+1,97'\n"
    "EHE+26:00502+54145+1,00+19,67+20250905+1,97'\n"
    "EHE+26:00502+54145+1,00+18,98+20251001+1,90'\n"
    "EHE+26:00502+54145+1,00+18,98+20251001+1,90'\n"
    "EHE+26:00502+54503+1,00+102,19+20250825+0,00'\n"
    "ZHE+613851500+675458553+20250825+3+PS4+05+++++1++1000++0+1+0'\n"
    "DIA+G30.0'\n"
    "BES+232,30+19,66+9,66+10,00'\n"
    "UNT+000015+00002'\n"
    "UNZ+000002+00084'\n"
)


def test_identical_ehe_segments_are_merged_via_quantity():
    merged, report = merge_ehe_segments(SOURCE_ESOL)

    assert merged.count("EHE+26:00502+54145+3,00+19,67+20250905+1,97'") == 1
    assert merged.count("EHE+26:00502+54145+2,00+18,98+20251001+1,90'") == 1
    assert merged.count("+20250905+") == 1
    assert "EHE+26:00502+54503+1,00+102,19+20250825+0,00'" in merged
    # 15 segments - 3 removed = 12
    assert "UNT+000012+00002'" in merged
    # First message and BES remain unchanged
    assert "UNT+000007+00001'" in merged
    assert "BES+232,30+19,66+9,66+10,00'" in merged
    assert report[0].startswith("3 EHE-Segment(e) entfernt, 2 zusammengefasst")


def test_order_and_line_breaks_are_preserved():
    merged, _ = merge_ehe_segments(SOURCE_ESOL)
    lines = merged.splitlines()
    assert lines[13] == "EHE+26:00502+54145+3,00+19,67+20250905+1,97'"
    assert lines[14] == "EHE+26:00502+54145+2,00+18,98+20251001+1,90'"
    assert merged.endswith("UNZ+000002+00084'\n")


def test_differing_price_is_not_merged():
    text = SOURCE_ESOL.replace(
        "EHE+26:00502+54145+1,00+18,98+20251001+1,90'\n",
        "EHE+26:00502+54145+1,00+18,98+20251001+1,90'\nEHE+26:00502+54145+1,00+17,00+20251001+1,90'\n",
        1,
    )
    merged, report = merge_ehe_segments(text)
    assert "EHE+26:00502+54145+1,00+17,00+20251001+1,90'" in merged
    assert any("54145 on 20251001" in line and "not merged" in line for line in report)


def test_nothing_to_merge_leaves_text_unchanged():
    text = SOURCE_ESOL.replace("EHE+26:00502+54145+1,00+19,67+20250905+1,97'\n", "", 2)
    text = text.replace("EHE+26:00502+54145+1,00+18,98+20251001+1,90'\n", "", 1)
    merged, report = merge_ehe_segments(text)
    assert merged == text
    assert report == []


def test_same_item_in_different_records_stays_separate():
    second_record = (
        "INV+K111111111+50000+1+00002'\n"
        "NAD+Muster+Max+19700101'\n"
        "EHE+26:00502+54145+1,00+19,67+20250905+1,97'\n"
    )
    text = SOURCE_ESOL.replace(
        "EHE+26:00502+54145+1,00+18,98+20251001+1,90'\nEHE+26:00502+54145+1,00+18,98+20251001+1,90'\n",
        "EHE+26:00502+54145+1,00+18,98+20251001+1,90'\n" + second_record,
        1,
    )
    merged, _ = merge_ehe_segments(text)
    # Record 1: three -> one with 3,00; Record 2 keeps its own item
    assert merged.count("+54145+3,00+19,67+20250905+") == 1
    assert merged.count("+54145+1,00+19,67+20250905+") == 1


def test_original_intact_and_copy_in_cleaned_dir_as_iso_8859_1(tmp_path: Path):
    source = tmp_path / "ESOL0083"
    source.write_text(SOURCE_ESOL, encoding="utf-8")  # as delivered by practice software
    original = source.read_bytes()

    target, _ = merge_ehe_file(source)

    assert source.read_bytes() == original
    assert target == tmp_path / "bereinigt" / "ESOL0083"
    raw = target.read_bytes()
    assert b"NAD+D\xb4Andrea" in raw  # ISO-8859-1, not UTF-8

    result = EsolValidator().validate_string(raw.decode("iso-8859-1"))
    assert not [e for e in result.get_errors() if e.code == "1.4.1"]


def test_output_dir_same_as_source_still_writes_copy(tmp_path: Path):
    source = tmp_path / "ESOL0083"
    assert target_path(source, tmp_path) == tmp_path / "bereinigt" / "ESOL0083"
    other = tmp_path / "out"
    assert target_path(source, other) == other / "ESOL0083"
