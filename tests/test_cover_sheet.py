import os
from pathlib import Path
from unittest.mock import patch

from py_esol import theme as theme_manager
from py_esol.core.cover_sheet import generate_cover_sheet_pdf
from py_esol.gui.cover_sheet_dialog import (
    build_window_line,
    extract_cover_sheet_defaults,
    load_remembered_values,
    save_remembered_values,
    values_for_ik,
)


def test_generate_cover_sheet_pdf(tmp_path):
    out_pdf = str(tmp_path / "test_cover_sheet.pdf")
    data = {
        "absender_name": "Praxis Dr. Test",
        "absender_strasse": "Musterstraße 42",
        "absender_plz_ort": "12345 Musterstadt",
        "absender_telefon": "01234 56789",
        "absender_email": "praxis@test.de",
        "absender_fensterzeile": "Praxis Dr. Test, Musterstraße 42, 12345 Musterstadt",
        "empfaenger_zeile1": "Abrechnungszentrum Nord",
        "empfaenger_zeile2": "Hauptstraße 100",
        "empfaenger_zeile3": "54321 Testort",
        "ik_kostentraeger": "109876543",
        "name_krankenkasse": "AOK Bayern",
        "ik_rechnungssteller": "987654321",
        "name_rechnungssteller": "Praxis Dr. Test",
        "rechnungsnummer": "2026-0001",
        "rechnungsdatum": "27.08.2026",
        "erste_belegnummer": "1001",
        "letzte_belegnummer": "1010",
        "anzahl_urbelege": "10",
    }

    res_path = generate_cover_sheet_pdf(data, out_pdf)
    assert os.path.exists(res_path)
    assert os.path.getsize(res_path) > 1000


def test_extract_cover_sheet_defaults_nonexistent():
    defaults = extract_cover_sheet_defaults(Path("nonexistent_file.txt"))
    assert defaults["ik_kostentraeger"] == ""
    assert defaults["rechnungsnummer"] == ""
    assert defaults["anzahl_urbelege"] == "0"


def test_extract_cover_sheet_defaults_sample(tmp_path):
    sample_esol = (
        "UNB+UNOA:2+987654321:00+108310400:00+260827:1200+1'\n"
        "UNH+1+SLD:0:1:0'\n"
        "FKT+01+20260042+20260827'\n"
        "INV+123456789+00++101'\n"
        "INV+123456790+00++102'\n"
        "UNT+5+1'\n"
        "UNZ+1+1'\n"
    )
    esol_file = tmp_path / "test.esol"
    esol_file.write_text(sample_esol, encoding="utf-8")

    defaults = extract_cover_sheet_defaults(esol_file)
    assert defaults["ik_rechnungssteller"] == "987654321"
    assert defaults["ik_kostentraeger"] == "108310400"
    assert defaults["rechnungsnummer"] == "20260042"
    assert defaults["erste_belegnummer"] == "101"
    assert defaults["letzte_belegnummer"] == "102"
    assert defaults["anzahl_urbelege"] == "2"


def test_build_window_line_joins_with_comma():
    assert build_window_line("Praxis Dr. Test", "Musterstraße 42", "12345 Musterstadt") == (
        "Praxis Dr. Test, Musterstraße 42, 12345 Musterstadt"
    )
    # Empty parts are omitted, no double comma
    assert (
        build_window_line("Praxis Dr. Test", "  ", "12345 Musterstadt")
        == "Praxis Dr. Test, 12345 Musterstadt"
    )
    assert build_window_line("", "", "") == ""


def test_save_and_load_remembered_values(tmp_path):
    fake_config = tmp_path / "test_config.json"
    with patch.object(theme_manager, "CONFIG_FILE", fake_config):
        assert load_remembered_values() == {}
        theme_manager.set_current_theme("light")

        save_remembered_values(
            {
                "absender_name": "Praxis Dr. Test",
                "empfaenger_zeile1": "Abrechnungszentrum Nord",
                "name_rechnungssteller": "Praxis Dr. Test",
                "ik_kostentraeger": "109876543",
                "name_krankenkasse": "AOK Bayern",
                "rechnungsnummer": "2026-0001",
            }
        )
        save_remembered_values(
            {
                "absender_name": "Praxis Neu",
                "ik_kostentraeger": "101777502",
                "name_krankenkasse": "TK",
                "empfaenger_zeile1": "DAV",
                "empfaenger_zeile3": "12345 Ort",
            }
        )

        values = load_remembered_values()
        assert values["absender_name"] == "Praxis Neu"
        assert values_for_ik(values, "109876543") == {
            "name_krankenkasse": "AOK Bayern",
            "empfaenger_zeile1": "Abrechnungszentrum Nord",
            "empfaenger_zeile2": "",
            "empfaenger_zeile3": "",
        }
        assert values_for_ik(values, "101777502")["empfaenger_zeile1"] == "DAV"
        assert values_for_ik(values, "999999999") == {}
        # Invoice-specific fields are not remembered
        assert "rechnungsnummer" not in values
        # Other settings are preserved
        assert theme_manager.get_current_theme() == "light"
