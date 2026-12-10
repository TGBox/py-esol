"""
Compliance checks against Technical Annex 1 to the guidelines under § 302 SGB V,
TP 5 Version 21, dated 17.02.2025, effective 01.10.2025.

The tests record places where validation was tightened when cross-checking
against the annex. Based on the reference file tests/fixtures/valid_esol_smoke;
each test modifies exactly one location so only the diff appears in the test
(see tests/annex_base.py).
"""

import pytest
from tests.annex_base import (
    basis_zeilen,
    codes,
    echte_dateien,
    ersetzt,
    mit_segment,
    ohne,
    zusammensetzen,
)

from py_esol.core.correction import read_esol_file_text
from py_esol.core.validator import EsolValidator
from py_esol.schema.schema import SchemaFactory


def test_base_file_is_error_free():
    """Without this guarantee, no other test in this file is meaningful."""
    assert codes(zusammensetzen(basis_zeilen())) == set()


# --- Level 1 and level 2 findings must not disappear ------------------------


def test_level_2_findings_reach_the_result():
    """
    The most severe finding of the audit: create_validation_error took severity
    as its fourth argument, and all level 1 and level 2 rules passed the segment
    tag there. Consequently "REC" or "UNB" ended up in severity, get_errors()
    filtered the finding out, and has_level_errors() saw an error-free level —
    validation continued into level 3 even though Chapter 6.2 of the annex
    requires rejecting the file.

    This test verifies the effect, not the implementation: a file without FKT
    must fail at level 2.
    """
    validator = EsolValidator()
    validator.register_default_rules()
    result = validator.validate_string(ohne("FKT"))

    assert result.error_count() > 0
    assert result.has_level_errors(2)
    for error in result.get_errors():
        assert error.severity == "error", error


def test_level_2_aborts_and_level_3_does_not_run():
    """
    Chapter 6.2: "the entire file must be rejected". Thus no level 3 finding may
    appear when level 2 has errors — otherwise the error list contains a mix
    that sends the user in the wrong direction.
    """
    validator = EsolValidator()
    validator.register_default_rules()
    result = validator.validate_string(ohne("FKT"))

    levels = {e.level for e in result.get_errors()}
    assert levels == {2}, levels


# --- Rule 1.2.1.6: Segment occurrence ---------------------------------------


def test_missing_nad_is_detected():
    """NAD is mandatory, 1 per INV (Annex 1, 5.5.3.1)."""
    assert "1.2.1.6" in codes(ohne("NAD"))


def test_missing_zhe_is_detected():
    """ZHE is mandatory, 1 per billing case (Annex 1, 5.5.3.3)."""
    assert "1.2.1.6" in codes(ohne("ZHE"))


def test_missing_nam_is_detected():
    """NAM is mandatory, 1 per SLGA (Annex 1, 5.5.2)."""
    assert "1.2.1.6" in codes(ohne("NAM"))


def test_zhe_cannot_appear_twice_in_block():
    lines = []
    for line in basis_zeilen():
        lines.append(line)
        if line.startswith("ZHE"):
            lines.append(line)
    assert "1.2.1.6" in codes(zusammensetzen(lines))


def test_slga_requires_at_least_two_ges():
    """
    GES is specified as 2-9: one GES for total status 00 and at least one
    per insured status (Annex 1, 5.5.2).
    """
    lines, seen = [], False
    for line in basis_zeilen():
        if line.startswith("GES"):
            if not seen:
                seen = True
                lines.append(line)
        else:
            lines.append(line)
    assert "1.2.1.6" in codes(zusammensetzen(lines))


def test_bes_and_gzf_are_mutually_exclusive():
    assert "1.2.1.6" in codes(mit_segment("BES", "GZF+10,00+10,00+0,00'"))


# --- Rule 1.2.2.8: Excess fields --------------------------------------------


def test_excess_field_in_segment():
    """
    Chapter 6.2 requires checking field occurrence. A segment with more fields
    than specified happens due to an extra '+' or a leftover field from another
    service area.
    """
    assert "1.2.2.8" in codes(ersetzt("++0+1+2'", "++0+1+2+00501'"))


# --- Field specifications against the annex ---------------------------------

# Transcribed from the annex field tables: (name in annex, length, decimals,
# field type, field requirement). The annex counts the segment tag as field 1,
# while the schema starts at the first data field — schema indexing is used here.
ANNEX_ZHE = [
    ("Practice site number (BSNR)", 9, None, "AN", "M"),
    ("Lifetime physician number (LANR)", 9, None, "AN", "M"),
    ("Prescription date", 8, None, "N", "M"),
    ("Co-payment indicator", 1, None, "N", "M"),
    ("Diagnosis group / indication group", 4, None, "AN", "M"),
    ("Prescription type indicator for remedies", 2, None, "N", "M"),
    ("Special prescription indicator", 1, None, "N", "K"),
    ("Accident indicator", 1, None, "N", "K"),
    ("BVG/Other/SER indicator", 1, None, "N", "K"),
    ("Treatment start date", None, None, None, "K"),  # "Field is no longer populated"
    ("Therapy report requested", 1, None, "N", "K"),
    ("Home visit", 1, None, "N", "K"),
    ("Leading symptoms", 4, None, "AN", "M"),
    ("Patient-specific leading symptoms", 70, None, "AN", "K"),
    ("Urgent treatment need", 1, None, "N", "M"),
    ("Remedy area", 1, None, "N", "K"),
    ("Therapy frequency", 1, None, "N", "M"),
]

ANNEX_BES_B = [
    ("Total gross amount", 10, 2, "N", "M"),
    ("Total statutory co-payment amount", 10, 2, "N", "K"),
    ("Total percentage co-payment amount", 10, 2, "N", "K"),
    ("Flat-rate co-payment amount", 10, 2, "N", "K"),
    ("Flat-rate correction deduction", 10, 2, "N", "K"),
]

ANNEX_GZF = [
    ("Total claimed statutory co-payment amount", 10, 2, "N", "M"),
    ("Total claimed percentage co-payment amount", 10, 2, "N", "K"),
    ("Claimed flat-rate co-payment amount", 10, 2, "N", "K"),
]


def _compare(tag, context, expected):
    definition = SchemaFactory.create().get(tag, context)
    assert definition is not None, f"{tag} missing from schema"
    assert definition.field_count() == len(expected), (
        f"{tag}: schema has {definition.field_count()} fields, annex has {len(expected)}"
    )
    for i, (name, length, decimals, field_type, req_kind) in enumerate(expected):
        field = definition.get_field(i)
        if length is not None:
            assert field.get("maxLen") == length, f"{tag} field {i + 1} ({name}): length"
            assert (field.get("decimals") or None) == decimals, (
                f"{tag} field {i + 1} ({name}): decimals"
            )
            assert field.get("type") == field_type, f"{tag} field {i + 1} ({name}): field type"
        assert field.get("art") == req_kind, f"{tag} field {i + 1} ({name}): requirement kind"


def test_zhe_matches_annex():
    _compare("ZHE", "SLLA", ANNEX_ZHE)


def test_bes_matches_annex():
    _compare("BES", "SLLA", ANNEX_BES_B)


def test_gzf_matches_annex():
    _compare("GZF", "SLLA", ANNEX_GZF)


# --- Chapter 5.1 paragraph 9: Length of numeric fields ----------------------


def test_minus_sign_and_comma_do_not_count_toward_length():
    """
    "The minus sign and decimal separator are not counted when determining the
    maximum length of a data element value."

    BES total gross amount is specified as ..10,2: eight integer digits and two
    decimal places. "99999999,99" has eleven characters but ten digits and is
    therefore valid; one more digit is not.
    """
    assert "1.2.2.6" not in codes(ersetzt("BES+100,00+", "BES+99999999,99+"))
    assert "1.2.2.6" in codes(ersetzt("BES+100,00+", "BES+999999999,99+"))


def test_letter_in_numeric_field_is_detected():
    """Chapter 6.2 explicitly lists this case as a reason for rejection."""
    assert "1.2.2.5" in codes(ersetzt("+20250528+0+EN1", "+2025X528+0+EN1"))


# --- EVO: Minimum length of eVO-ID ------------------------------------------


def test_evo_id_minimum_length():
    """
    The annex specifies "22..256" for EVO.eVO-ID, i.e. a minimum length:
    "At least the 22-character eID from the ePrescription must be provided."
    This is the only minimum length specification in the entire annex; the
    schema previously did not support min length and accepted any length up to 256.
    """
    assert "1.2.2.6" not in codes(mit_segment("NAD", f"EVO+{'A' * 22}'"))
    assert "1.2.2.6" in codes(mit_segment("NAD", f"EVO+{'A' * 21}'"))
    assert "1.2.2.6" not in codes(mit_segment("NAD", f"EVO+{'A' * 256}'"))
    assert "1.2.2.6" in codes(mit_segment("NAD", f"EVO+{'A' * 257}'"))


# --- Cross-check on real files ----------------------------------------------


@pytest.mark.skipif(not echte_dateien(), reason="testdata/in is not available")
def test_real_files_remain_without_new_findings():
    """
    Cross-check for everything above: none of the tightened rules may trigger
    on real billing files. Known and unchanged are only the escape-character
    errors (1.2.3.1) in three files.

    testdata/ is not in the repository — in CI this test is skipped.
    """
    unexpected = {}
    for path in echte_dateien():
        found = codes(read_esol_file_text(path)) - {"1.2.3.1"}
        if found:
            unexpected[path.name] = sorted(found)
    assert unexpected == {}, unexpected
