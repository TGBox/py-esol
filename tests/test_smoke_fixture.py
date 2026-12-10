"""
Verify the reference file tests/fixtures/valid_esol_smoke.

This file is the smallest complete, valid ESOL transaction (SLGA + SLLA with
one record) and is used in two places:

  * here, as an end-to-end test of the validation engine with a known-valid
    input file — the remaining tests almost exclusively check that errors are
    detected;
  * in the CI build, as a smoke test of the compiled py-esol.exe. If validation
    succeeds there, the rules, schema, and parser are completely included in
    the PyInstaller bundle.

If this test fails, either a rule became stricter (update the fixture) or a
rule is broken.
"""

from pathlib import Path

import pytest

from py_esol.core.validator import EsolValidator
from py_esol.core.correction import parse_esol_records_summary, read_esol_file_text

FIXTURE = Path(__file__).parent / "fixtures" / "valid_esol_smoke"


def test_fixture_exists():
    assert FIXTURE.is_file(), (
        "tests/fixtures/valid_esol_smoke missing — this file is also needed "
        "by the CI smoke test of the EXE."
    )


def test_fixture_is_iso_8859_1_with_crlf():
    raw = FIXTURE.read_bytes()
    # Must decode strictly as ISO-8859-1 (real ESOL requirement)
    raw.decode("iso-8859-1")
    assert b"\r\n" in raw, "ESOL files use CRLF"


def test_fixture_is_valid_without_errors_or_warnings():
    validator = EsolValidator()
    validator.register_default_rules()
    validator.set_max_level(4)

    result = validator.validate(str(FIXTURE))

    assert result.error_count() == 0, [str(e) for e in result.get_errors()]
    # Warning-free as well: the IKs in the fixture have valid check digits.
    assert result.warning_count() == 0, [str(w) for w in result.get_warnings()]
    assert result.is_valid()


def test_fixture_contains_one_parseable_record():
    records = parse_esol_records_summary(read_esol_file_text(FIXTURE))

    assert len(records) == 1
    record = records[0]

    assert record["belegnr"] == "00001"
    assert record["nachname"] == "Muster"
    assert record["brutto"] == pytest.approx(100.0)
    assert record["total_zuzahlung"] == pytest.approx(20.0)

    # Prescription data must be fully parsed
    prescription = record["verordnung"]
    assert not prescription.get("fehlt")
    assert prescription["verordnungsdatum"] == "20250528"
    assert prescription["diagnosegruppe"] == "EN1"
    assert prescription["leitsymptomatik"] == "1110"
    assert [d["code"] for d in record["diagnosen"]] == ["F98.9"]
