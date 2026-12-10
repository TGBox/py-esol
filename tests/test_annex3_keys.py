"""
Compliance checks against the key directories of Annex 3 to the guidelines under
§ 302 SGB V, TP 5 Version 21, dated 19.09.2025, effective 01.10.2025.

These tests pin down which key values are permitted. Based on
tests/fixtures/valid_esol_smoke; each test modifies exactly one location
(see tests/annex_base.py).

The values in the expected lists are transcribed from the annex. If a check
fails, either the rule changed or a new version of the annex needs to be
incorporated — in both cases it should be caught.
"""

import pytest

from py_esol.core import code_lists
from py_esol.rules.level3.content_helper import ContentHelper
from tests.annex_base import (
    basis_zeilen,
    codes,
    echte_dateien,
    ersetzt,
    mit_segment,
    warnungen,
    zusammensetzen,
)
from py_esol.core.correction import generate_correction_esol, read_esol_file_text


def test_base_file_is_error_free():
    assert codes(zusammensetzen(basis_zeilen())) == set()


# --- 8.1.3 Co-payment -------------------------------------------------------


def test_copayment_indicator_only_0_to_5():
    """
    The key defines values 0 through 5. Previously the rule allowed 0 through 9;
    values 6 through 9 do not exist, yet passed validation.
    """
    for value in ("0", "1", "2", "3", "4", "5"):
        assert "1.3.9.4" not in codes(
            ersetzt("+20250528+0+EN1", f"+20250528+{value}+EN1")
        ), value
    for value in ("6", "7", "8", "9"):
        assert "1.3.9.4" in codes(
            ersetzt("+20250528+0+EN1", f"+20250528+{value}+EN1")
        ), value


# --- 8.1.12 Prescription type indicator for remedies ------------------------


def test_prescription_type_only_valid_key_values():
    """
    Annex 3 defines 01 through 05, 10, and 11; 99 is allowed by Annex 1 for
    cases outside the remedy guidelines. 06 through 09 and 12 through 20 do not
    exist — they were previously accepted by the rule.
    """
    for value in ("03", "04", "05", "10", "11", "99"):
        assert "1.3.9.6" not in codes(ersetzt("+EN1+04+", f"+EN1+{value}+")), value
    for value in ("06", "07", "12", "20", "77"):
        assert "1.3.9.6" in codes(ersetzt("+EN1+04+", f"+EN1+{value}+")), value


# --- 8.1.11 Special prescription indicator ----------------------------------


def test_special_prescription_only_valid_key_values():
    """Defined values are 1, 2, 3, 4, 7, 8, and 9 — there is no 0, 5, or 6."""
    for value in ("1", "2", "3", "4", "7", "8", "9"):
        assert "1.3.9.12" not in codes(
            ersetzt("+EN1+04+++++1", f"+EN1+04+{value}++++1")
        ), value
    for value in ("0", "5", "6"):
        assert "1.3.9.12" in codes(
            ersetzt("+EN1+04+++++1", f"+EN1+04+{value}++++1")
        ), value


# --- 8.1.2 and 8.1.2.1 ------------------------------------------------------


def test_accident_indicator_only_1_to_3():
    for value in ("1", "2", "3"):
        assert "1.3.9.13" not in codes(
            ersetzt("+EN1+04+++++1", f"+EN1+04++{value}+++1")
        ), value
    for value in ("0", "4", "9"):
        assert "1.3.9.13" in codes(
            ersetzt("+EN1+04+++++1", f"+EN1+04++{value}+++1")
        ), value


def test_bvg_ser_only_six():
    assert "1.3.9.14" not in codes(ersetzt("+EN1+04+++++1", "+EN1+04+++6++1"))
    for value in ("1", "5", "7"):
        assert "1.3.9.14" in codes(
            ersetzt("+EN1+04+++++1", f"+EN1+04+++{value}++1")
        ), value


def test_treatment_start_only_raises_warning():
    """
    Annex 1 for ZHE: "This field is no longer populated. The field is transmitted
    as an empty field." A populated field does not make the file invalid, but
    should be flagged — hence a warning rather than an error.
    """
    text = ersetzt("+EN1+04+++++1", "+EN1+04++++20250101+1")
    assert "1.3.9.15" in warnungen(text)
    assert codes(text) == set()


# --- 8.1.5.1 and 8.1.14: Billing code and service area ----------------------


def test_billing_code_must_match_service_area():
    """
    Annex 3, section 8.1.14 maps billing codes to collective group keys.
    The fixture declares "B" (remedies) in UNB; 21-29 and 71-74 are valid there.
    """
    for value in ("21", "22", "26", "29", "71", "74"):
        assert "1.3.8.7" not in codes(
            ersetzt("EHE+26:00501+", f"EHE+{value}:00501+")
        ), value
    # 15 is medical aids (A), 50 midwives (F), B1 pilot projects (S)
    for value in ("15", "50", "B1"):
        assert "1.3.8.7" in codes(
            ersetzt("EHE+26:00501+", f"EHE+{value}:00501+")
        ), value


# --- 8.2.1 Billing item number for remedies ---------------------------------


def test_item_number_must_be_five_digits():
    """
    Annex 3, section 8.2.1 specifies a key length of 5 characters, and Annex 1
    makes it mandatory: "The contractually agreed 5-digit nationwide item
    number must be transmitted." Previously only the upper bound was checked.
    """
    for value in ("597", "5970"):
        assert "1.3.8.2" in codes(
            ersetzt("EHE+26:00501+59702+", f"EHE+26:00501+{value}+")
        ), value

    # Too long is already caught at level 2 (field length, rule 1.2.2.6).
    # Validation stops there and level 3 does not run — hence 1.3.8.2 is absent.
    assert "1.2.2.6" in codes(
        ersetzt("EHE+26:00501+59702+", "EHE+26:00501+597020+")
    )


# --- 8.1.5.2 Tariff area ----------------------------------------------------


def test_tariff_area_must_be_assigned():
    """
    Assigned ranges are 00-25, 50-75, 90, and 91-99. Ranges 26-49 and 76-89 are
    listed as "still to be assigned" in the annex.
    """
    for value in ("00", "08", "25", "50", "75", "90", "99"):
        assert "1.3.8.8" not in codes(
            ersetzt("EHE+26:00501+", f"EHE+26:{value}501+")
        ), value
    for value in ("26", "30", "49", "76", "89"):
        assert "1.3.8.8" in codes(
            ersetzt("EHE+26:00501+", f"EHE+26:{value}501+")
        ), value


# --- 8.1.17 Approval type (SKZ) ---------------------------------------------


def test_approval_type():
    """
    For remedies, only B2 is assigned. B1 is listed as unassigned in the annex,
    and the first character must match the file's service area.
    """
    assert codes(mit_segment("DIA", "SKZ+GEN-4711+20260101+B2'")) == set()
    assert "1.3.14.3" in codes(mit_segment("DIA", "SKZ+GEN-4711+20260101+B1'"))
    assert "1.3.14.3" in codes(mit_segment("DIA", "SKZ+GEN-4711+20260101+XX'"))
    assert "1.3.14.4" in codes(mit_segment("DIA", "SKZ+GEN-4711+20260101+A2'"))
    assert "1.3.14.2" in codes(mit_segment("DIA", "SKZ+GEN-4711+20261332+B2'"))


# --- 8.1.18 Voucher transmission info ---------------------------------------


def test_voucher_info_only_0_to_2():
    """
    The key defines 0 (no voucher transmission), 1 (by mail), and 2 (electronic).
    Previously the rule allowed 0 through 9.
    """
    for value in ("0", "1", "2"):
        assert "1.3.5.3" not in codes(
            ersetzt("+30000+1+00001", f"+30000+{value}+00001")
        ), value
    for value in ("3", "5", "9"):
        assert "1.3.5.3" in codes(
            ersetzt("+30000+1+00001", f"+30000+{value}+00001")
        ), value


# --- 8.1.6 Total status -----------------------------------------------------


def test_total_status_follows_first_digit():
    """
    "The second through fifth digits in the insured status field are ignored
    when determining the total status."
    """
    assert ContentHelper.summenstatus("10000") == "11"
    assert ContentHelper.summenstatus("10005") == "11"
    assert ContentHelper.summenstatus("30000") == "31"
    assert ContentHelper.summenstatus("50032") == "51"
    assert ContentHelper.summenstatus("70000") == "99"
    assert ContentHelper.summenstatus("") == "99"
    assert ContentHelper.summenstatus(None) == "99"


def test_total_status_must_be_valid_key_value():
    for value in ("11", "31", "51", "99"):
        assert "1.3.13.8" not in codes(ersetzt("GES+31+", f"GES+{value}+")), value
    for value in ("42", "12", "01"):
        assert "1.3.13.8" in codes(ersetzt("GES+31+", f"GES+{value}+")), value


# Two records with different insured statuses: a dependent (30000) and a
# pensioner (50000), both for 100.00 EUR gross and 10.00 EUR co-payment.
# SLGA intentionally lists only GES+00 and GES+31 — no GES+51.
TWO_STATUSES = "\n".join([
    "UNB+UNOC:3+480512931+661430035+20260323:1040+00118+B+SL030179S03+2'",
    "UNH+00001+SLGA:21:0:0'",
    "FKT+01++480512931+101777502+101777502+480512931'",
    "REC+51:0+20260122+1'",
    "GES+00+180,00+200,00+20,00'",
    "GES+31+180,00+200,00+20,00'",
    "NAM+Physio Praxis+++info@physio.de'",
    "UNT+000007+00001'",
    "UNH+00002+SLLA:21:0:0'",
    "FKT+01++480512931+101777502+101777502'",
    "REC+51:0+20260122+1'",
    "INV+A480512931+30000+1+00001'",
    "NAD+Muster+Max+19900101'",
    "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
    "ZHE+110178400+906716934+20250528+3+EN1+04+++++1++1110++0+1+2'",
    "DIA+F98.9'",
    "BES+100,00+10,00+10,00+0,00'",
    "INV+B480512931+50000+1+00002'",
    "NAD+Rentner+Rita+19400101'",
    "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
    "ZHE+110178400+906716934+20250528+3+EN1+04+++++1++1110++0+1+2'",
    "DIA+F98.9'",
    "BES+100,00+10,00+10,00+0,00'",
    "UNT+000016+00002'",
    "UNZ+000002+00118'",
])


def test_ges_status_line_against_records():
    """
    Rule 1.3.13.7. Annex 1 for the GES segment: "The total amount per insured
    status (SLGA) corresponds to the sums of the billing cases (SLLA) that
    contain that status." In TWO_STATUSES, the full gross amount of both records
    is in the dependents line and the pensioner line is missing completely — the
    grand total still matches. Previously this went unnoticed.
    """
    assert "1.3.13.7" in codes(TWO_STATUSES)


def test_correction_books_pensioner_into_own_status_line():
    """
    The bug during generation: total status was guessed from the GES lines of
    the original file instead of the record's insured status. A file without
    GES+51 booked the pensioner under "31" (dependents).
    """
    updated = generate_correction_esol(TWO_STATUSES, target_vk="02", new_rec_nr="900")
    ges = [line for line in updated.replace("\r\n", "\n").split("\n") if line.startswith("GES")]

    assert "GES+31+90,00+100,00+10,00'" in ges, ges
    assert "GES+51+90,00+100,00+10,00'" in ges, ges
    assert codes(updated) == set()


# --- Code lists -------------------------------------------------------------


def test_code_lists_match_validation_rules():
    """
    Plain-text list and validation rule must recognize the exact same key
    values. Otherwise the UI shows "no plain text stored" for a value the
    validation accepts, or vice versa.
    """
    from py_esol.rules.level3.zhe_content_rule import ZheContentRule

    data = code_lists.load()
    pairs = [
        ("zuzahlungskennzeichen", ZheContentRule.VALID_ZUZAHLUNGSKZ),
        ("verordnungsart", ZheContentRule.VALID_VERORDNUNGSART),
        ("verordnungsbesonderheiten", ZheContentRule.VALID_VERORDNUNGSBESONDERHEIT),
        ("unfallkennzeichen", ZheContentRule.VALID_UNFALLKENNZEICHEN),
        ("bvg_sonstiges_ser", ZheContentRule.VALID_BVG_SER),
    ]
    for list_key, allowed in pairs:
        assert set(data[list_key]) == set(allowed), (
            f"{list_key}: code list {sorted(data[list_key])} != rule {sorted(allowed)}"
        )


def test_special_tariff_ranges_from_annex():
    """
    Annex 3, section 8.1.5.2 defines characters 3-5 in ranges. The "501" code
    used throughout the real files falls under "all remaining combinations" and
    previously had no text.
    """
    assert code_lists.lookup("sondertarif", "000") == "no particularities"
    assert code_lists.lookup("sondertarif", "A90") == "no particularities"
    assert "cost estimate" in code_lists.lookup("sondertarif", "099")
    assert "unassigned" in code_lists.lookup("sondertarif", "091")
    assert "unassigned" in code_lists.lookup("sondertarif", "U00")
    assert "Special tariff agreement" in code_lists.lookup("sondertarif", "501")
    # Anything shorter or longer than three characters is not a special tariff
    assert code_lists.lookup("sondertarif", "12") == ""


# --- Cross-check on real files ----------------------------------------------


@pytest.mark.skipif(not echte_dateien(), reason="testdata/in is not available")
def test_key_checks_do_not_trigger_on_real_files():
    """
    None of the new key checks may trigger on real billing files. Known and
    unchanged are only the escape-character errors (1.2.3.1).

    testdata/ is not in the repository — in CI this test is skipped.
    """
    unexpected = {}
    for path in echte_dateien():
        found = codes(read_esol_file_text(path)) - {"1.2.3.1"}
        if found:
            unexpected[path.name] = sorted(found)
    assert unexpected == {}, unexpected
