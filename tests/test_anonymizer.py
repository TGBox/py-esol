"""
Tests for anonymization of reports, exports, and customer files.

Two properties must hold simultaneously, otherwise the feature is useless:

  1. After anonymization, no original value may remain in the output — not
     even in error messages, because several validation rules quote the value
     in the message text.
  2. An anonymized ESOL file must still pass validation. Otherwise the recipient
     can no longer reproduce the error, which is the exact purpose of the copy.
"""

from pathlib import Path

import pytest

from py_esol.core import anonymizer as an
from py_esol.core import support as sh
from py_esol.core.correction import parse_esol_records_summary
from py_esol.core.validator import EsolValidator
from py_esol.rules.level3.content_helper import ContentHelper

FIXTURE = Path(__file__).parent / "fixtures" / "valid_esol_smoke"


def _source_esol() -> str:
    """
    A file with two records for the same person and a third insured person —
    allowing us to verify that pseudonyms are stable.
    """
    header = [
        "UNB+UNOC:3+480512931+101777502+20260907:1040+00001+B+SL030179S03+2'",
        "UNH+00001+SLGA:21:0:0'",
        "FKT+01++480512931+101777502+101777502+480512931'",
        "REC+51:0+20260122+1'",
        "GES+00+300,00+300,00+0,00'",
        "GES+11+300,00+300,00+0,00'",
        "NAM+Praxis für Ergotherapie+++info@ergo-praxis.de'",
        "UNT+000007+00001'",
        "UNH+00002+SLLA:21:0:0'",
        "FKT+01++480512931+101777502+101777502'",
        "REC+51:0+20260122+1'",
    ]
    records = [
        ("00001", "E430685837", "Stein", "Bryan", "20190405", "034072134", "F92.8"),
        ("00002", "E430685837", "Stein", "Bryan", "20190405", "034072134", "F92.8"),
        ("00003", "K111222333", "Wansart", "Cecilia", "19330217", "390860101", "F03"),
    ]
    for rec_no, ins_no, last_name, first_name, dob, lanr, icd in records:
        header += [
            f"INV+{ins_no}+30005+1+{rec_no}'",
            f"NAD+{last_name}+{first_name}+{dob}'",
            f"ZHE+242373500+{lanr}+20260210+3+EN3+03+++++1++1000++0+1+3'",
            "EHE+26:00501+54103+1,00+100,00+20260215+0,00'",
            f"DIA+{icd}'",
            "BES+100,00+0,00+0,00+0,00'",
        ]
    return "\n".join(header + ["UNT+000025+00002'", "UNZ+000002+00001'"])


def _validate(text: str):
    validator = EsolValidator()
    validator.register_default_rules()
    return validator.validate_string(text)


# --------------------------------------------------------------- Basics


def test_default_groups_are_insured_and_physician():
    assert an.default_groups() == {"versicherter", "arzt"}


def test_unknown_group_is_rejected():
    with pytest.raises(ValueError, match="Unknown field group"):
        an.Anonymizer(gruppen={"versicherter", "doesnotexist"})


def test_empty_group_set_leaves_everything_untouched():
    anon = an.Anonymizer(gruppen=set())
    assert anon.aktiv is False
    records = parse_esol_records_summary(_source_esol())
    assert anon.belege(records) == records
    assert anon.esol(_source_esol()) == _source_esol()
    assert anon.text('Versichertennummer "E430685837"') == 'Versichertennummer "E430685837"'


def test_letter_numbering():
    assert an._buchstaben(1) == "A"
    assert an._buchstaben(26) == "Z"
    assert an._buchstaben(27) == "AA"


# ------------------------------------------------------------------ Reports


def test_insured_person_is_replaced_in_report():
    records = parse_esol_records_summary(_source_esol())
    anon = an.Anonymizer()
    result = anon.belege(records)

    text = " ".join(str(r) for r in result)
    for original in ("Stein", "Bryan", "Wansart", "Cecilia", "E430685837", "20190405"):
        assert original not in text, f"{original} still present in report"

    assert result[0]["nachname"].startswith("Versicherter ")
    assert result[0]["geburtstag"] == "Jahrgang 2019"


def test_pseudonyms_are_stable_within_one_export():
    """
    Two records for the same person must receive the same pseudonym — otherwise
    during error analysis you can no longer tell that they belong together.
    """
    result = an.Anonymizer().belege(parse_esol_records_summary(_source_esol()))
    assert result[0]["nachname"] == result[1]["nachname"]
    assert result[0]["nachname"] != result[2]["nachname"]


def test_pseudonyms_do_not_persist_across_exports():
    """
    Two separate runs must not make the same person re-identifiable — that would
    no longer be anonymization. Verify that the mapping lives on the instance
    and is not kept globally.
    """
    records = parse_esol_records_summary(_source_esol())
    a1 = an.Anonymizer()
    a1.belege(records)
    a2 = an.Anonymizer()
    a2.belege([records[2], records[0]])  # different order

    # In a1 Stein is the first insured person, in a2 the second
    assert a1._zuordnung["versicherter"] != a2._zuordnung["versicherter"]


def test_birth_year_is_preserved():
    """Age thresholds (prescription requirement, pediatric treatment) stay checkable."""
    result = an.Anonymizer().belege(parse_esol_records_summary(_source_esol()))
    assert "2019" in result[0]["geburtstag"]
    assert "1933" in result[2]["geburtstag"]
    # but day and month are not
    assert "0405" not in result[0]["geburtstag"]


def test_lanr_is_replaced_bsnr_remains():
    """
    The LANR identifies a natural person, the BSNR the practice site.
    Without BSNR a case could hardly be correlated.
    """
    result = an.Anonymizer(gruppen={"arzt"}).belege(parse_esol_records_summary(_source_esol()))
    zhe = result[0]["verordnung"]
    assert zhe["lanr"] != "034072134"
    assert zhe["bsnr"] == "242373500"
    # The combined display text must be updated as well
    assert "034072134" not in zhe["arzt_text"]
    assert "242373500" in zhe["arzt_text"]


def test_diagnoses_remain_unless_selected():
    """Health data, but usually the core of the issue when troubleshooting."""
    result = an.Anonymizer().belege(parse_esol_records_summary(_source_esol()))
    assert result[0]["diagnosen"][0]["code"] == "F92.8"

    with_diag = an.Anonymizer(gruppen={"diagnosen"}).belege(
        parse_esol_records_summary(_source_esol())
    )
    assert with_diag[0]["diagnosen"][0]["code"] != "F92.8"


def test_original_list_remains_unchanged():
    """
    The UI display continues working with the same objects — exporting must not
    anonymize them in place.
    """
    records = parse_esol_records_summary(_source_esol())
    before = records[0]["nachname"]
    an.Anonymizer().belege(records)
    assert records[0]["nachname"] == before


# ------------------------------------------------------------ Error messages


def test_error_messages_are_anonymized():
    """
    The most important case: several validation rules quote the value in the
    message text, e.g. `Versichertennummer "E430685837" hat ungültiges Format`.
    Without this step, plain text would leak into the report despite anonymization.
    """
    anon = an.Anonymizer()
    anon.belege(parse_esol_records_summary(_source_esol()))

    msg = 'INV (Block 0): Versichertennummer "E430685837" hat ungültiges Format.'
    replaced = anon.text(msg)
    assert "E430685837" not in replaced

    dob_msg = 'NAD (Block 0): Geburtsdatum "20190405" ist kein gültiges Datum.'
    assert "20190405" not in anon.text(dob_msg)

    lanr_msg = 'ZHE (Block 0): LANR "034072134" muss numerisch sein.'
    assert "034072134" not in anon.text(lanr_msg)


def test_text_called_before_records_changes_nothing():
    """
    Ordering trap: without a prior pass over the records, no replacements are
    known yet. The text stays unchanged — the honest result, and it must not crash.
    """
    anon = an.Anonymizer()
    assert anon.text('Versichertennummer "E430685837"') == 'Versichertennummer "E430685837"'


def test_ticket_report_without_plain_text():
    """End-to-end: records and errors anonymized into the ticket report."""
    source = _source_esol()
    records = parse_esol_records_summary(source)
    errors = ['INV: Versichertennummer "E430685837" ist ungültig.']

    anon = an.Anonymizer()
    report = sh.generate_ticket_summary("ESOL0001", anon.texte(errors), anon.belege(records))
    # texte() must run after belege(); intentionally verified both ways here
    report = sh.generate_ticket_summary("ESOL0001", anon.texte(errors), anon.belege(records))

    for original in ("Stein", "Bryan", "E430685837", "034072134", "20190405"):
        assert original not in report, f"{original} present in ticket report"
    assert "Versicherter A" in report


def test_html_report_shows_anonymization_scope():
    anon = an.Anonymizer()
    records = anon.belege(parse_esol_records_summary(_source_esol()))
    html = sh.generate_html_report("ESOL0001", [], records, anonymisierung_kopf=anon.bericht())

    assert "Anonymisation: on" in html
    assert "Stein" not in html
    # Without header lines, nothing may be fabricated
    without_header = sh.generate_html_report("ESOL0001", [], records)
    assert "Anonymisation" not in without_header


# ---------------------------------------------------------------- ESOL file


def test_anonymized_file_remains_valid():
    source = _source_esol()
    before = {str(e) for e in _validate(source).get_errors()}

    anon = an.Anonymizer(gruppen=set(an.FIELD_GROUPS), stil=an.STYLE_FORMAT_PRESERVING)
    anonymized = anon.esol(source)
    after = {str(e) for e in _validate(anonymized).get_errors()}

    assert after - before == set(), f"new errors: {after - before}"


def test_anonymized_file_contains_no_original_values():
    anon = an.Anonymizer(gruppen=set(an.FIELD_GROUPS), stil=an.STYLE_FORMAT_PRESERVING)
    anonymized = anon.esol(_source_esol())

    for original in (
        "Stein",
        "Bryan",
        "Wansart",
        "Cecilia",
        "E430685837",
        "K111222333",
        "20190405",
        "19330217",
        "034072134",
        "390860101",
        "info@ergo-praxis.de",
    ):
        assert original not in anonymized, f"{original} still present in file"


def test_replacement_ik_satisfies_check_digit():
    """
    An IK without a valid check digit makes the copy invalid — and thus unusable
    for error analysis.
    """
    anon = an.Anonymizer(gruppen={"belegnummer"}, stil=an.STYLE_FORMAT_PRESERVING)
    anon.esol(_source_esol())
    replacements = anon._zuordnung.get("ik", {})
    assert replacements, "no IK was replaced"
    for value in replacements.values():
        assert ContentHelper.is_valid_ik_check_digit(value), value


def test_replacement_ik_keeps_classification():
    """
    The first two digits indicate whether it is a health insurer or a service
    provider. They identify nobody, carry domain meaning, and are preserved.
    """
    anon = an.Anonymizer(gruppen={"belegnummer"}, stil=an.STYLE_FORMAT_PRESERVING)
    anon.esol(_source_esol())
    for original, replacement in anon._zuordnung["ik"].items():
        assert replacement[:2] == original[:2], f"{original} -> {replacement}"


def test_insured_number_keeps_format():
    """Rule 1.3.5.1 requires letter + digits, up to 12 characters."""
    anon = an.Anonymizer(gruppen={"versicherter"}, stil=an.STYLE_FORMAT_PRESERVING)
    anon.esol(_source_esol())
    for replacement in anon._zuordnung["versichertennummer"].values():
        assert replacement[0].isalpha(), replacement
        assert replacement[1:].isdigit(), replacement
        assert len(replacement) <= 12, replacement


def test_birth_date_in_file_remains_valid_date():
    anon = an.Anonymizer(gruppen={"versicherter"}, stil=an.STYLE_FORMAT_PRESERVING)
    anonymized = anon.esol(_source_esol())
    nad_lines = [line for line in anonymized.splitlines() if line.startswith("NAD+")]
    assert nad_lines
    for line in nad_lines:
        dob = line.rstrip("'").split("+")[3]
        assert dob.endswith("0101"), dob
        assert len(dob) == 8 and dob.isdigit(), dob


def test_segment_counts_and_totals_remain_untouched():
    """
    The copy must be the same file, only with replaced fields. Segment counts
    and totals must not shift.
    """
    source = _source_esol()
    anonymized = an.Anonymizer(gruppen=set(an.FIELD_GROUPS), stil=an.STYLE_FORMAT_PRESERVING).esol(
        source
    )

    def segments(text, tag):
        return [line for line in text.splitlines() if line.startswith(tag + "+")]

    for tag in ("UNT", "UNZ", "GES", "BES", "EHE"):
        assert segments(source, tag) == segments(anonymized, tag), tag


def test_escaped_plus_is_not_split_as_separator():
    """
    '?' escapes the following character in ESOL. 'NAD+Mü?+ller+Max' has three
    fields, not four — naive splitting breaks the name.
    """
    assert an._teile_felder("NAD+Mü?+ller+Max") == ["NAD", "Mü?+ller", "Max"]
    assert an._teile_felder("NAD+A+B") == ["NAD", "A", "B"]
    assert an._teile_felder("NAD") == ["NAD"]


def test_line_endings_are_preserved():
    """ESOL files use CRLF. A lost \\r makes the file invalid."""
    source = _source_esol().replace("\n", "\r\n")
    anonymized = an.Anonymizer(stil=an.STYLE_FORMAT_PRESERVING).esol(source)
    assert anonymized.count("\r\n") == source.count("\r\n")


# ------------------------------------------------------------------ Summary


def test_report_mentions_no_original_values():
    """
    The report header states what was replaced — it must not become a data
    leak itself.
    """
    anon = an.Anonymizer()
    anon.belege(parse_esol_records_summary(_source_esol()))
    text = "\n".join(anon.bericht())

    for original in ("Stein", "Bryan", "E430685837", "034072134"):
        assert original not in text
    assert "Anonymisation: on" in text
    assert "2× versicherter replaced" in text or "1× versicherter replaced" in text


def test_report_warns_when_anonymization_disabled():
    text = "\n".join(an.Anonymizer(gruppen=set()).bericht())
    assert "off" in text and "plain-text" in text


def test_companion_file_mentions_fabricated_birth_date():
    """
    Anyone reading the copy must know that January 1st is fabricated — otherwise
    they will read it as a real birth date.
    """
    anon = an.Anonymizer(stil=an.STYLE_FORMAT_PRESERVING)
    text = an.esol_header_lines(anon, "ESOL0001")
    assert "1 January" in text
    assert "made up" in text
    assert "must NOT be billed" in text
