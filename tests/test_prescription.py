"""
Tests for prescription evaluation (prescription.py) and editable
plain-text tables (code_lists.py).
"""

import json
from pathlib import Path

import pytest

from py_esol.core import code_lists
from py_esol.core import prescription as vo
from py_esol.core.correction import parse_esol_records_summary

# A complete SLLA record with ZHE, two diagnoses, and repeat appointments
RAW_RECORD = "\n".join(
    [
        "UNB+UNOC:3+123456789+661430035+20260408:1200+00151+B+SL051293S04+2'",
        "UNH+00001+SLGA:21:0:0'",
        "FKT+01++123456789+101777502+101777502+123456789'",
        "REC+76:0+20260408+1'",
        "GES+00+237,49+237,49+33,77'",
        "NAM+Testpraxis'",
        "UNT+000006+00001'",
        "UNH+00002+SLLA:21:0:0'",
        "FKT+01++123456789+101777502+101777502'",
        "REC+76:0+20260408+1'",
        "INV+Z198653476+50000+1+00062'",
        "NAD+Bail+Ludwig+19460530'",
        "EHE+26:00502+54145+5,00+18,98+20260123+1,90'",
        "EHE+26:00502+54145+5,00+18,98+20260130+1,90'",
        "EHE+26:00502+54003+1,00+47,69+20260123+4,77'",
        "ZHE+273806900+388623551+20260113+3+PS4+05+++++1++1100++0+1+3'",
        "DIA+G30.1'",
        "DIA+F00.1'",
        "BES+237,49+33,77+23,77+10,00'",
        "UNT+000010+00002'",
        "UNZ+000002+00151'",
    ]
)


@pytest.fixture
def record():
    records = parse_esol_records_summary(RAW_RECORD)
    assert len(records) == 1
    return records[0]


# ------------------------------------------------------------------ Formatting


def test_format_date():
    assert vo.format_date("20260113") == "13.01.2026"
    assert vo.format_date("") == ""
    assert vo.format_date("Unsinn") == "Unsinn"


def test_format_amount_german():
    assert vo.format_amount(1234.5) == "1.234,50 €"
    assert vo.format_amount("18,98") == "18,98 €"
    assert vo.format_amount(0) == "0,00 €"


# --------------------------------------------------------------- Leading symptoms


def test_leading_symptoms_single_positions():
    decoded = vo.decode_leading_symptoms("1000")
    assert decoded["valide"] and decoded["stellen"] == ["a"]
    assert not decoded["individuell"]

    decoded = vo.decode_leading_symptoms("1100")
    assert decoded["stellen"] == ["a", "b"]


def test_leading_symptoms_patient_specific():
    decoded = vo.decode_leading_symptoms("0001")
    assert decoded["individuell"] is True

    decoded = vo.decode_leading_symptoms("9999")
    assert decoded["individuell"] is True
    assert "patient-specific" in decoded["text"]


def test_leading_symptoms_invalid():
    assert vo.decode_leading_symptoms("12")["valide"] is False
    assert vo.decode_leading_symptoms("12ab")["valide"] is False
    assert vo.decode_leading_symptoms("")["valide"] is False


# -------------------------------------------------------------------- ZHE decode


def test_zhe_fields_complete(record):
    zhe = record["verordnung"]
    assert not zhe.get("fehlt")
    assert zhe["bsnr"] == "273806900"
    assert zhe["lanr"] == "388623551"
    assert zhe["verordnungsdatum"] == "20260113"
    assert zhe["verordnungsdatum_text"] == "13.01.2026"
    assert zhe["zuzahlungskennzeichen"] == "3"
    assert zhe["diagnosegruppe"] == "PS4"
    assert zhe["verordnungsart"] == "05"
    assert zhe["therapiebericht"] == "1"
    assert zhe["leitsymptomatik"] == "1100"
    assert zhe["heilmittelbereich"] == "1"
    assert zhe["therapiefrequenz"] == "3"
    assert "BSNR 273806900" in zhe["arzt_text"]
    assert "LANR 388623551" in zhe["arzt_text"]


def test_missing_zhe_is_detected():
    raw = "\n".join(
        [
            "UNH+00002+SLLA:21:0:0'",
            "INV+A1+31000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+54103+1,00+10,00+20260115+0,00'",
            "BES+10,00+0,00+0,00+0,00'",
        ]
    )
    rec = parse_esol_records_summary(raw)[0]
    assert rec["verordnung"]["fehlt"] is True
    levels = [h["stufe"] for h in rec["verordnung_hinweise"]]
    assert "fehler" in levels


# ------------------------------------------------------------ Diagnoses / SKZ / Context


def test_diagnoses_are_collected(record):
    codes = [d["code"] for d in record["diagnosen"]]
    assert codes == ["G30.1", "F00.1"]


def test_diagnosis_text_is_preserved():
    raw = "\n".join(
        [
            "UNH+00002+SLLA:21:0:0'",
            "INV+A1+31000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+54103+1,00+10,00+20260115+0,00'",
            "ZHE+111111111+222222222+20260101+0+EN1+03+++++1++1000++0+1+1'",
            "DIA+F91.9+Störung des Sozialverhaltens'",
            "BES+10,00+0,00+0,00+0,00'",
        ]
    )
    rec = parse_esol_records_summary(raw)[0]
    assert rec["diagnosen"][0]["text"] == "Störung des Sozialverhaltens"


def test_message_context_is_preserved(record):
    assert record["kostentraeger_ik"] == "101777502"
    assert record["leistungserbringer_ik"] == "123456789"
    assert record["verarbeitungskennzeichen"] == "01"
    assert record["rechnungsnummer"] == "76"
    assert record["rechnungsdatum"] == "20260408"


# ------------------------------------------------------------ Position grouping


def test_positions_are_grouped(record):
    groups = record["positionsgruppen"]
    # 54145 twice (same unit price) -> one group; 54003 -> own group
    assert len(groups) == 2

    g145 = next(g for g in groups if g["code"] == "54145")
    assert g145["anzahl_termine"] == 2
    assert g145["menge_gesamt"] == 10.0
    assert g145["betrag_gesamt"] == pytest.approx(189.80)
    assert g145["zuzahlung_gesamt"] == pytest.approx(19.00)
    assert g145["datum_von"] == "20260123"
    assert g145["datum_bis"] == "20260130"
    assert g145["zeitraum_text"] == "23.01.2026 – 30.01.2026"
    assert len(g145["termine"]) == 2


def test_group_totals_match_bes(record):
    total = round(sum(g["betrag_gesamt"] for g in record["positionsgruppen"]), 2)
    assert total == pytest.approx(record["brutto"])


def test_different_unit_prices_stay_separate():
    positions = [
        {
            "tag": "EHE",
            "code": "54103",
            "abr_code": "26",
            "tarif_kz": "00501",
            "datum": "20260101",
            "anzahl": 1.0,
            "einzelbetrag": 10.0,
            "gesamtbetrag": 10.0,
            "zuzahlung": 0.0,
            "zuzahlung_gesamt": 0.0,
        },
        {
            "tag": "EHE",
            "code": "54103",
            "abr_code": "26",
            "tarif_kz": "00501",
            "datum": "20260102",
            "anzahl": 1.0,
            "einzelbetrag": 12.0,
            "gesamtbetrag": 12.0,
            "zuzahlung": 0.0,
            "zuzahlung_gesamt": 0.0,
        },
    ]
    groups = vo.group_positions(positions)
    assert len(groups) == 2


def test_treatment_summary(record):
    summary = record["behandlung"]
    assert summary["anzahl_positionen"] == 3
    assert summary["anzahl_behandlungstage"] == 2  # 23.01. and 30.01.
    assert summary["zeitraum_text"] == "23.01.2026 – 30.01.2026"


# --------------------------------------------------------------- Plausibility


def _record_with_zhe(zhe_segment: str, extra: str = "") -> dict:
    raw = "\n".join(
        [
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++123456789+101777502+101777502'",
            "INV+A1+31000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+54103+1,00+100,00+20260115+1,00'",
            zhe_segment,
            "DIA+F91.9'",
            extra or "BES+100,00+11,00+1,00+10,00'",
        ]
    )
    return parse_esol_records_summary(raw)[0]


def test_hint_treatment_before_prescription():
    rec = _record_with_zhe("ZHE+111111111+222222222+20260201+3+EN1+03+++++1++1000++0+1+1'")
    texts = " ".join(h["text"] for h in rec["verordnung_hinweise"])
    assert "BEFORE the" in texts


def test_hint_copayment_exempt_with_copayment():
    rec = _record_with_zhe("ZHE+111111111+222222222+20260101+1+EN1+03+++++1++1000++0+1+1'")
    hints = [h for h in rec["verordnung_hinweise"] if h["stufe"] == "fehler"]
    assert any("exempt" in h["text"] for h in hints)


def test_hint_missing_diagnosis():
    raw = "\n".join(
        [
            "UNH+00002+SLLA:21:0:0'",
            "INV+A1+31000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+54103+1,00+10,00+20260115+0,00'",
            "ZHE+111111111+222222222+20260101+0+EN1+03+++++1++1000++0+1+1'",
            "BES+10,00+0,00+0,00+0,00'",
        ]
    )
    rec = parse_esol_records_summary(raw)[0]
    assert any("DIA" in h["text"] for h in rec["verordnung_hinweise"])


def test_hint_missing_mandatory_fields():
    rec = _record_with_zhe("ZHE+++20260101+0+EN1+03+++++1++1000++0+1+1'")
    texts = " ".join(h["text"] for h in rec["verordnung_hinweise"])
    assert "BSNR" in texts and "LANR" in texts


def test_no_hints_for_plausible_prescription():
    rec = _record_with_zhe("ZHE+111111111+222222222+20260101+3+EN1+03+++++1++1000++0+1+1'")
    errors = [h for h in rec["verordnung_hinweise"] if h["stufe"] == "fehler"]
    assert errors == []


# ----------------------------------------------------------------- Code lists


def test_code_lists_file_is_readable():
    path = code_lists.source_path()
    assert path is not None, "data/codelisten.json was not found"
    assert code_lists.last_error() is None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    assert "verordnungsart" in data
    assert "positionsnummern" in data


def test_code_lists_describe_without_plain_text():
    """
    A code not present in the key directory must not receive a made-up text.
    Previously prescription type "03" stood here — since the Annex 3 section
    8.1.12 audit it is assigned; the guarantee still holds and just needs a
    code that truly does not exist.
    """
    text = code_lists.describe("verordnungsart", "77")
    assert text.startswith("77")
    assert code_lists.NO_PLAIN_TEXT in text


def test_code_lists_describe_with_plain_text():
    text = code_lists.describe("zuzahlungskennzeichen", "1")
    assert "Zuzahlungsbefreit" in text


def test_code_lists_describe_empty():
    assert code_lists.describe("verordnungsart", "") == "—"
    assert code_lists.describe("verordnungsart", None, empty_text="n/a") == "n/a"


def test_code_lists_unknown_code_is_not_guessed():
    text = code_lists.describe("diagnosegruppe", "ZZ9")
    assert text == f"ZZ9 ({code_lists.NO_PLAIN_TEXT})"


def test_code_lists_position_by_billing_code(tmp_path, monkeypatch):
    custom = tmp_path / "codelisten.json"
    custom.write_text(
        json.dumps(
            {
                "positionsnummern": {
                    "*": {"59702": "Allgemeine Position"},
                    "26": {"54103": "Ergo-Einzelbehandlung"},
                }
            }
        ),
        encoding="utf-8",
    )

    # Clear the HMP source too — otherwise fallback to the GKV master file
    # kicks in and resolves 54103 via X4103.
    empty_hmp = tmp_path / "heilmittelpreise.json"
    empty_hmp.write_text(json.dumps({"positionen": {}}), encoding="utf-8")

    monkeypatch.setenv("PY_ESOL_CODELISTEN", str(custom))
    monkeypatch.setenv("PY_ESOL_HEILMITTELPREISE", str(empty_hmp))
    code_lists.reload()
    try:
        assert code_lists.lookup_position("54103", "26") == "Ergo-Einzelbehandlung"
        assert code_lists.lookup_position("59702", "26") == "Allgemeine Position"
        # With billing code 99 the custom override no longer matches; the
        # remedy catalog remains as the third tier and knows 54103 via X4103.
        # Verify that the occupational-therapy custom label is NOT returned.
        assert code_lists.lookup_position("54103", "99") != "Ergo-Einzelbehandlung"
        assert code_lists.describe_position("99999", "26").endswith(f"({code_lists.NO_PLAIN_TEXT})")
    finally:
        monkeypatch.delenv("PY_ESOL_CODELISTEN", raising=False)
        monkeypatch.delenv("PY_ESOL_HEILMITTELPREISE", raising=False)
        code_lists.reload()


def test_code_lists_corrupt_file_does_not_crash(tmp_path, monkeypatch):
    broken = tmp_path / "codelisten.json"
    broken.write_text("{ not valid JSON", encoding="utf-8")

    monkeypatch.setenv("PY_ESOL_CODELISTEN", str(broken))
    code_lists.reload()
    try:
        # Falls back to the project file or returns empty tables — in either
        # case nothing may raise.
        assert isinstance(code_lists.load(), dict)
        assert code_lists.describe("verordnungsart", "03").startswith("03")
    finally:
        monkeypatch.delenv("PY_ESOL_CODELISTEN", raising=False)
        code_lists.reload()


# ------------------------------------------------------- Schema field naming


def test_segment_field_rows_uses_schema():
    rows = vo.segment_field_rows("ZHE", ["243203100", "933473451", "20260116", "3", "PS3"])
    names = [r["name"] for r in rows]
    assert names[0] == "Betriebsstättennummer"
    assert names[2] == "Verordnungsdatum"
    assert names[4] == "Diagnosegruppe"


def test_segment_field_rows_context_segment_fkt():
    # FKT is only registered context-specifically -> names must still resolve
    rows = vo.segment_field_rows("FKT", ["01", "", "123456789", "101777502"], message_type="SLLA")
    names = {r["index"]: r["name"] for r in rows}
    assert names["1"] == "Verarbeitungskennzeichen"
    assert "Kostenträger" in names["4"]


def test_segment_field_rows_composite_is_expanded():
    rows = vo.segment_field_rows("EHE", [["26", "00501"], "54103", "1,00"])
    assert "Abrechnungscode: 26" in rows[0]["value"]
    assert "Tarifkennzeichen: 00501" in rows[0]["value"]


# ---------------------------------------------------------------- Text output


def test_prescription_text_lines(record):
    text = "\n".join(vo.prescription_text_lines(record))
    assert "13.01.2026" in text
    assert "BSNR 273806900" in text
    assert "G30.1" in text
    assert "Treatment period" in text


# ------------------------------------------------- Keys from Annex 3 TP 5


def test_copayment_indicator_matches_annex_3():
    """
    Plain-text labels must match section 8.1.3 of Annex 3 to TP 5 verbatim.
    Previously an incorrect interpretation ("co-payment paid" / "not paid")
    was stored here — that must never happen in support, so the mapping is
    pinned down here.
    """
    assert code_lists.lookup("zuzahlungskennzeichen", "0") == "Keine gesetzliche Zuzahlung"
    assert code_lists.lookup("zuzahlungskennzeichen", "1") == "Zuzahlungsbefreit"
    assert code_lists.lookup("zuzahlungskennzeichen", "2") == (
        "Keine Zuzahlung trotz schriftlicher Zahlungsaufforderung"
    )
    assert code_lists.lookup("zuzahlungskennzeichen", "3") == "Zuzahlungspflichtig"
    assert code_lists.lookup("zuzahlungskennzeichen", "4").startswith(
        "Übergang zuzahlungspflichtig zu zuzahlungsfrei"
    )
    assert code_lists.lookup("zuzahlungskennzeichen", "5").startswith(
        "Übergang zuzahlungsfrei zu zuzahlungspflichtig"
    )


def test_copayment_indicator_only_knows_0_to_5():
    """The annex defines exactly 0-5. Invented keys must not appear."""
    table = code_lists.load().get("zuzahlungskennzeichen", {})
    assert sorted(table) == ["0", "1", "2", "3", "4", "5"]


def test_accident_and_bvg_only_assigned_keys():
    # 8.1.2 defines 1-3 (no 0), 8.1.2.1 only 6.
    assert sorted(code_lists.load().get("unfallkennzeichen", {})) == ["1", "2", "3"]
    assert sorted(code_lists.load().get("bvg_sonstiges_ser", {})) == ["6"]
    assert code_lists.lookup("unfallkennzeichen", "1").startswith("Arbeitsunfall")
    assert code_lists.lookup("bvg_sonstiges_ser", "6") == "BVG/SER"


def test_processing_indicator_plain_text():
    assert code_lists.lookup("verarbeitungskennzeichen", "01") == "Abrechnung ohne Besonderheiten"
    assert code_lists.lookup("verarbeitungskennzeichen", "02") == "Nachforderung"
    assert code_lists.lookup("verarbeitungskennzeichen", "03") == "Zuzahlungsforderung"
    assert code_lists.lookup("verarbeitungskennzeichen", "04") == "Korrekturrechnung"
    assert code_lists.lookup("verarbeitungskennzeichen", "10") == "Wiederaufnahme"


def test_total_status_and_invoice_kind():
    assert code_lists.lookup("summenstatus", "00") == "Gesamtsumme aller Status"
    assert code_lists.lookup("summenstatus", "51") == "Rentner"
    assert code_lists.lookup("rechnungsart", "1").startswith("Abrechnung von Leistungserbringer")


def test_billing_code_remedy_area():
    """
    Descriptions now match Annex 3, section 8.1.5.1 verbatim — i.e.
    "Krankengymnast/Physiotherapeut" without spaces around the slash.
    """
    assert code_lists.lookup("abrechnungscode", "22") == "Krankengymnast/Physiotherapeut"
    assert code_lists.lookup("abrechnungscode", "26") == "Ergotherapeut"
    assert code_lists.lookup("abrechnungscode", "71") == "Podologen"
    # Key list is complete, including codes from other areas
    assert code_lists.lookup("abrechnungscode", "11").startswith("Apotheke")
    assert code_lists.lookup("abrechnungscode", "B1").startswith(
        "Leistungserbringer von Modellvorhaben"
    )
    # 64 is explicitly marked unassigned by the annex — from the source, not guessed.
    assert code_lists.lookup("abrechnungscode", "64") == "nicht besetzt"
    # Unknown keys remain without text
    assert code_lists.lookup("abrechnungscode", "99") == ""


def test_diagnosis_groups_of_all_five_areas():
    """
    Since importing the KBV remedy master file, the authoritative descriptions
    live in data/diagnosegruppen.json rather than codelisten.json. The area
    is stored in its own field instead of being prefixed to the plain text.
    """
    table = code_lists.load_diagnosis_groups().get("diagnosegruppen", {})
    for code in (
        "WS",
        "EX",
        "SO5",
        "SB3",
        "EN1",
        "PS4",
        "ST1",
        "SP6",
        "RE2",
        "DF",
        "QF",
        "UI1",
        "SAS",
        "CF",
    ):
        assert table.get(code), f"Diagnosis group {code} missing"

    assert code_lists.diagnosis_group_info("EN1")["bereich"] == "Maßnahmen der Ergotherapie"
    assert (
        code_lists.diagnosis_group_info("SP4")["bereich"]
        == "Maßnahmen der Stimm-, Sprech-, Sprach- und Schlucktherapie"
    )
    assert (
        code_lists.diagnosis_group_info("DF")["bereich"] == "Maßnahmen der Podologischen Therapie"
    )

    # EE1/EE2 only existed in the earlier differing version — KBV keys
    # nutritional therapy as SAS and CF.
    assert not table.get("EE1")
    assert "EE1" in code_lists.load()["_abweichungen_diagnosegruppe"]


def test_open_lists_remain_empty():
    """
    Prescription type, special prescription indicators, remedy area, and
    approval type have been populated from Annex 3. Only therapy frequency
    remains open: Annex 3 has no key for it, and Annex 1 only specifies how
    to derive the value ("highest value in a frequency range", "0" for
    podiatry and nutritional therapy), not what 1-9 mean in plain text.
    Nothing is guessed there.
    """
    data = code_lists.load()
    values = [v for v in data.get("therapiefrequenz", {}).values() if str(v).strip()]
    assert values == [], "therapiefrequenz now contains plain texts — update test"


def test_unknown_code_shows_no_plain_text():
    # Core principle: never guess.
    assert code_lists.describe("verordnungsart", "77") == f"77 ({code_lists.NO_PLAIN_TEXT})"
    assert code_lists.describe("diagnosegruppe", "XX9") == f"XX9 ({code_lists.NO_PLAIN_TEXT})"
    assert code_lists.describe("therapiefrequenz", "3") == f"3 ({code_lists.NO_PLAIN_TEXT})"


def test_populated_lists_from_annex_3():
    """Lists populated during the cross-check against Annex 3."""
    assert code_lists.lookup("verordnungsart", "05").startswith("Verordnung nach § 13a HeilM-RL")
    assert code_lists.lookup("verordnungsart", "01") == "nicht belegt"
    assert (
        code_lists.lookup("verordnungsbesonderheiten", "4")
        == "Verordnung im Rahmen des Entlassmanagements"
    )
    # There is no key value 0 — it was previously in there as a placeholder
    assert code_lists.lookup("verordnungsbesonderheiten", "0") == ""
    assert code_lists.lookup("genehmigungsart", "B2").startswith("Heilmittel:")
    assert code_lists.lookup("genehmigungsart", "B1") == "Heilmittel: nicht belegt"
    assert code_lists.lookup("heilmittelbereich", "1") == "Physiotherapie"
    assert code_lists.lookup("tarifbereich", "08") == "Nordrhein-Westfalen"
    assert code_lists.lookup("mengeneinheiten", "12") == "ST — Stück"


# ------------------------------------------------- Provider group


def test_provider_group_splits_7_digits():
    group = vo.provider_group("26", "00501")
    assert group["abr_code"] == "26"
    assert group["abr_text"] == "Ergotherapeut"
    assert group["tarifbereich"] == "00"
    assert group["tarifbereich_text"].startswith("Bundeseinheitlicher Tarif")
    assert group["sondertarif"] == "501"
    # 501 falls under "all remaining digit/letter combinations" in Annex 3,
    # section 8.1.5.2: special tariff agreement. That is the annex's wording,
    # not guessed — previously nothing stood here.
    assert (
        group["sondertarif_text"] == "Special tariff agreement between service providers and payers"
    )
    assert "Ergotherapeut" in group["text"]
    assert "special tariff 501" in group["text"] or "Sondertarif 501" in group["text"]


def test_provider_group_cost_estimate():
    group = vo.provider_group("22", "00099")
    assert group["sondertarif"] == "099"
    assert "cost estimate" in group["sondertarif_text"]


def test_provider_group_unknown_billing_code():
    # "99" does not exist in the billing code key
    group = vo.provider_group("99", "00000")
    assert group["abr_text"] == ""
    assert code_lists.NO_PLAIN_TEXT in group["text"]


def test_provider_group_empty():
    group = vo.provider_group("", "")
    assert group["text"] == ""
    assert group["tarifbereich"] == "" and group["sondertarif"] == ""


def test_provider_group_partial():
    # Billing code only, no tariff indicator
    group = vo.provider_group("26", "")
    assert group["text"] == "26 — Ergotherapeut"
