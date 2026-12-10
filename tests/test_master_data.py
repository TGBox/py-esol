"""
Tests for the imported master data and its resolution in code_lists.py.

Tested against the actual data/*.json files in the project — the importers
themselves have separate tests with minimal synthetic sources. This catches
when an import writes a broken file or renames a field.
"""

import json
from pathlib import Path

import pytest

from py_esol.core import code_lists
from py_esol.core import prescription as vo

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(autouse=True)
def fresh_sources():
    """
    Ensure each test sees the files from data/, not a cache from a prior test
    that set environment variables.
    """
    code_lists.reload()
    yield
    code_lists.reload()


# --------------------------------------------------------------- Files present?


@pytest.mark.parametrize(
    "name",
    [
        "codelisten.json",
        "heilmittelpreise.json",
        "heilmittelkatalog.json",
        "kostentraeger.json",
        "diagnosegruppen.json",
        "verordnungsbedarf.json",
    ],
)
def test_data_file_is_valid_json(name):
    path = DATA / name
    assert path.is_file(), f"{name} missing — run the matching importer in py_esol.tools"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict) and data


def test_all_sources_are_found():
    assert code_lists.source_path() is not None
    assert code_lists.hmp_source_path() is not None
    assert code_lists.catalog_source_path() is not None
    assert code_lists.payers_source_path() is not None
    assert code_lists.diagnosis_groups_source_path() is not None
    assert code_lists.prescription_requirements_source_path() is not None
    assert code_lists.last_error() is None


def test_source_descriptions_mention_every_source():
    lines = code_lists.source_descriptions()
    assert len(lines) == 5
    text = " | ".join(lines)
    for keyword in (
        "item descriptions",
        "remedy catalogue",
        "institution codes",
        "diagnosis groups",
        "prescription requirement",
    ):
        assert keyword in text


# ---------------------------------------------------------- Diagnosis groups


def test_diagnosis_groups_come_from_kbv_master_file():
    info = code_lists.diagnosis_group_info("EN3")
    assert info["quelle"] == "kbv"
    assert info["bezeichnung"] == "Periphere Nervenläsionen / Muskelerkrankungen"
    assert info["bereich"] == "Maßnahmen der Ergotherapie"
    assert info["kapitel"] == "IV"


def test_all_44_diagnosis_groups_have_area_and_description():
    table = code_lists.load_diagnosis_groups()["diagnosegruppen"]
    assert len(table) == 44
    for code, entry in table.items():
        assert entry["bezeichnung"].strip(), code
        assert entry["bereich"].strip(), code


def test_kbv_file_encoding_is_repaired():
    """
    The KBV XML declares ISO-8859-15 but contains UTF-8. Without repair this
    would say "MaÃŸnahmen".
    """
    table = code_lists.load_diagnosis_groups()["diagnosegruppen"]
    areas = {e["bereich"] for e in table.values()}
    assert "Maßnahmen der Ergotherapie" in areas
    for area in areas:
        assert "Ã" not in area and "Â" not in area


def test_describe_diagnosis_group_appends_area():
    text = code_lists.describe_diagnosis_group("EN1")
    assert text.startswith("EN1 — ")
    assert text.endswith("[Occupational therapy]")
    # Chapter II is originally "Maßnahmen der Podologischen Therapie" —
    # naive slicing would leave the genitive inflection.
    assert code_lists.describe_diagnosis_group("UI1").endswith("[Podiatry]")


def test_custom_entries_override_kbv_master_file(tmp_path, monkeypatch):
    custom = tmp_path / "codelisten.json"
    custom.write_text(
        json.dumps({"diagnosegruppe": {"EN3": "Unsere eigene Formulierung"}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("PY_ESOL_CODELISTEN", str(custom))
    code_lists.reload()
    info = code_lists.diagnosis_group_info("EN3")
    assert info["quelle"] == "codelisten"
    assert info["bezeichnung"] == "Unsere eigene Formulierung"


def test_deviations_are_documented_but_inactive():
    """
    The earlier, differing version of diagnosis groups is kept as documentation
    in codelisten.json — it must not be used for lookups.
    """
    data = code_lists.load()
    assert data["diagnosegruppe"] == {}
    deviations = data["_abweichungen_diagnosegruppe"]
    assert "SO1" in deviations
    assert "Haut" in deviations["SO1"]
    # Lookup uses the KBV version
    assert code_lists.lookup("diagnosegruppe", "SO1") == "Störung der Dickdarmfunktion"


def test_zhe_plain_text_uses_new_source():
    zhe = vo.decode_zhe(["243203100", "819473253", "20260116", "1", "EN1", "04"])
    assert "ZNS-Erkrankungen" in zhe["diagnosegruppe_text"]
    assert zhe["diagnosegruppe_bereich"] == "Maßnahmen der Ergotherapie"


# ------------------------------------------------------ Institution codes (IK)


def test_ik_resolves_to_insurer_name():
    entry = code_lists.payer_info("101777502")
    assert entry["name"] == "TECHNIKER KRANKENKASSE"
    assert entry["art"] == "gkv"
    assert entry["art_text"] == "Health insurer / payer"
    assert entry["ort"] == "Hamburg"


def test_accident_insurance_carriers_are_recognized_as_such():
    """
    Accident insurance carriers are also listed in gkvliste, but without a type
    marker. Without the special rule, a Berufsgenossenschaft would be labeled
    as a statutory health insurer.
    """
    entry = code_lists.payer_info("121192344")
    assert entry["art"] == "uv"
    assert entry["art_text"] == "Accident insurance carrier"
    assert entry["name"] == "BG der Bauwirtschaft"
    assert entry["zusatz"] == "Hauptverwaltung"


def test_curative_care_is_recognized_as_such():
    assert code_lists.payer_info("999999905")["art"] == "heilfuersorge"


def test_unknown_ik_is_not_guessed():
    """
    Service provider IKs are not in any payer directory. That is the normal
    case and must be reported explicitly as such.
    """
    assert code_lists.payer_info("480512931") == {}
    assert code_lists.ik_name("480512931") == ""
    assert code_lists.describe_ik("480512931") == f"480512931 ({code_lists.NO_IK_ENTRY})"


def test_describe_ik_with_empty_value():
    assert code_lists.describe_ik("") == "—"
    assert code_lists.describe_ik(None) == "—"
    assert code_lists.describe_ik("", empty_text="") == ""


def test_describe_ik_appends_regional_office():
    assert code_lists.describe_ik("120390887") == "120390887 — BG der Bauwirtschaft, Region Nord"


def test_describe_ik_omits_origin_column():
    """
    'Land HH' is a column from the source file, not an organizational unit —
    it does not belong behind the name.
    """
    assert code_lists.describe_ik("999999905") == "999999905 — Polizei Hamburg Heilfürsorge"


def test_receiving_office_is_included():
    office = code_lists.receiving_office("108036123", "dfu")
    assert office["ik"] == "107436557"
    assert office["art"] == "03"
    assert "Entschlüsselungsbefugnis" in office["art_text"]
    assert code_lists.receiving_office("480512931") == {}


def test_ik_lines_include_address_and_receiving_office():
    lines = code_lists.ik_lines("108036123")
    text = "\n".join(lines)
    assert lines[0].startswith("108036123 — ")
    assert "Stuttgart" in text
    assert "Data receiving office (DFÜ): 107436557" in text
    assert code_lists.ik_lines("480512931") == []


def test_custom_payer_name_overrides_directory(tmp_path, monkeypatch):
    custom = tmp_path / "codelisten.json"
    custom.write_text(
        json.dumps({"kostentraeger": {"101777502": "TK (Hausname)"}}), encoding="utf-8"
    )
    monkeypatch.setenv("PY_ESOL_CODELISTEN", str(custom))
    code_lists.reload()
    entry = code_lists.payer_info("101777502")
    assert entry["name"] == "TK (Hausname)"
    assert entry["quelle"] == "codelisten"
    # Address and receiving office from the directory remain intact
    assert entry["ort"] == "Hamburg"


# ------------------------------------------------------------- ICD codes


@pytest.mark.parametrize(
    "raw_input,code,certainty",
    [
        ("G35.30", "G35.30", ""),
        ("F90.0 G", "F90.0", "G"),
        ("F89G", "F89", "G"),
        ("  M54.5  ", "M54.5", ""),
        ("G35.1-", "G35.1-", ""),
        ("f03v", "F03", "V"),
        ("", "", ""),
        ("Unsinn", "Unsinn", ""),
    ],
)
def test_normalize_icd(raw_input, code, certainty):
    assert code_lists.normalize_icd(raw_input) == (code, certainty)


def test_prescription_requirement_exact_match():
    result = code_lists.prescription_requirement("G35.30")
    assert result["genau"] is True
    assert result["quelle_code"] == "G35.30"
    assert result["anlagen"] == ["BVB"]
    assert "Besonderer Verordnungsbedarf" in result["text"]


def test_prescription_requirement_respects_diagnostic_certainty():
    result = code_lists.prescription_requirement("F90.0 G")
    assert result["sicherheit"] == "G"
    assert result["treffer"], "the certainty suffix must not prevent matching"


def test_prescription_requirement_reports_subcodes():
    """
    DIA segments sometimes carry only the 3-char group (G35), whereas the master
    file only lists terminal codes. The display must state that the entry
    belongs to the subcodes — rather than claiming G35 itself is listed.
    """
    result = code_lists.prescription_requirement("G35")
    assert result["treffer"] == []
    assert result["genau"] is False
    assert len(result["unterformen"]) >= 5
    assert "not for G35 itself" in result["text"]
    assert "subcodes" in result["text"]


def test_prescription_requirement_without_entry_is_empty():
    for icd in ("G30.1", "M54.5", "F92.8", "", "XYZ"):
        result = code_lists.prescription_requirement(icd)
        assert result["text"] == "", icd
        assert result["anlagen"] == [], icd


def test_prescription_requirement_lines_include_groups_and_version():
    lines = code_lists.prescription_requirement_lines("G81.1")
    text = "\n".join(lines)
    assert "Besonderer Verordnungsbedarf" in text
    assert "Maßnahmen der Ergotherapie: EN1" in text
    assert "Master file version" in text
    assert code_lists.prescription_requirement_lines("M54.5") == []


def test_icd_candidate_order():
    assert code_lists._icd_candidates("G35.30")[:4] == ["G35.30", "G35.30-", "G35.3", "G35.3-"]
    assert code_lists._icd_candidates("G35") == ["G35", "G35.-"]


# ------------------------------------------------------- Item numbers


def test_item_number_third_tier_remedy_catalog():
    """
    Spa and balneotherapy services are not in the GKV master file, but are
    listed in the remedy catalog.
    """
    info = code_lists.position_info("X6001")
    assert info["quelle"] == "katalog"
    assert info["bezeichnung"] == "Kurmassage/Ganzmassage"


def test_item_number_bg_and_naturopaths():
    assert code_lists.position_info("9401")["quelle"] == "katalog"
    assert "Massage" in code_lists.lookup_position("9401")
    assert code_lists.lookup_position("34.1") == "Chiropraktische Behandlung"


def test_gkv_master_file_wins_over_catalog():
    """
    54103 resolves via the X-mask in both sources. The GKV master file is
    authoritative for billing and must take precedence.
    """
    info = code_lists.position_info("54103", "26")
    assert info["quelle"] == "hmp"
    assert info["hmp_code"] == "X4103"
    assert info["bezeichnung"] == "Sensomotorisch-perzeptive Behandlung: Einzelbehandlung"


def test_unknown_item_number_is_not_guessed():
    assert code_lists.lookup_position("99999", "26") == ""
    assert code_lists.describe_position("99999", "26") == f"99999 ({code_lists.NO_PLAIN_TEXT})"


def test_service_group_is_prepended():
    """
    codes.csv only lists "bei motorischen Störungen" for X4102. Without the
    service group in front, that is not a useful plain-text description. This
    test only applies when the GKV master file does not already know the code.
    """
    entry = code_lists.catalog_position("X4201")
    assert entry, "X4201 should exist in the remedy catalog"
    if entry["bezeichnung"].lower().startswith("je "):
        assert entry.get("gruppe_text")
        assert entry["bezeichnung"].startswith(entry["gruppe_text"])


# --------------------------------------------------- Source resilience


def test_missing_extra_sources_break_nothing(tmp_path, monkeypatch):
    """
    Anyone distributing the EXE without import files should still get a working
    program — just without plain-text descriptions.
    """
    missing = tmp_path / "does-not-exist.json"
    for var in (
        "PY_ESOL_KOSTENTRAEGER",
        "PY_ESOL_DIAGNOSEGRUPPEN",
        "PY_ESOL_VERORDNUNGSBEDARF",
        "PY_ESOL_HEILMITTELKATALOG",
    ):
        monkeypatch.setenv(var, str(missing))
    code_lists.reload()
    # Falls back to project files; what matters is that nothing raises.
    assert isinstance(code_lists.payer_info("101777502"), dict)
    assert isinstance(code_lists.prescription_requirement("G35.30"), dict)
    assert isinstance(code_lists.diagnosis_group_info("EN1"), dict)


def test_corrupt_extra_source_breaks_nothing(tmp_path, monkeypatch):
    broken = tmp_path / "kostentraeger.json"
    broken.write_text("{ not JSON", encoding="utf-8")
    monkeypatch.setenv("PY_ESOL_KOSTENTRAEGER", str(broken))
    code_lists.reload()
    assert isinstance(code_lists.payer_info("101777502"), dict)


def test_empty_extra_source_yields_no_plain_text(tmp_path, monkeypatch):
    empty = tmp_path / "empty.json"
    empty.write_text("{}", encoding="utf-8")
    for var in (
        "PY_ESOL_KOSTENTRAEGER",
        "PY_ESOL_DIAGNOSEGRUPPEN",
        "PY_ESOL_VERORDNUNGSBEDARF",
        "PY_ESOL_HEILMITTELKATALOG",
        "PY_ESOL_HEILMITTELPREISE",
        "PY_ESOL_CODELISTEN",
    ):
        monkeypatch.setenv(var, str(empty))
    code_lists.reload()
    assert code_lists.describe_ik("101777502") == f"101777502 ({code_lists.NO_IK_ENTRY})"
    assert code_lists.prescription_requirement("G35.30")["text"] == ""
    assert code_lists.describe_diagnosis_group("EN1") == f"EN1 ({code_lists.NO_PLAIN_TEXT})"
    assert code_lists.describe_position("54103", "26") == f"54103 ({code_lists.NO_PLAIN_TEXT})"
    assert code_lists.source_descriptions() == []


def test_short_area():
    assert code_lists.short_area("Maßnahmen der Podologischen Therapie") == "Podiatry"
    assert code_lists.short_area("Etwas Unbekanntes") == "Etwas Unbekanntes"
    assert code_lists.short_area("") == ""
    assert code_lists.short_area(None) == ""
