from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from py_esol import theme as theme_manager
from py_esol.core.cover_sheet import generate_cover_sheet_pdf
from py_esol.gui import cover_sheet_dialog
from py_esol.gui.cover_sheet_dialog import (
    build_window_line,
    extract_cover_sheet_defaults,
    load_remembered_values,
    payer_defaults,
    practice_defaults,
    save_remembered_values,
    values_for_ik,
    values_for_practice,
)


def test_generate_cover_sheet_pdf(tmp_path: Path) -> None:
    out_pdf = str(tmp_path / "test_cover_sheet.pdf")
    data: dict[str, Any] = {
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
    pdf_file = Path(res_path)
    assert pdf_file.exists()
    assert pdf_file.stat().st_size > 1000


def test_extract_cover_sheet_defaults_nonexistent() -> None:
    defaults = extract_cover_sheet_defaults(Path("nonexistent_file.txt"))
    assert defaults["ik_kostentraeger"] == ""
    assert defaults["rechnungsnummer"] == ""
    assert defaults["anzahl_urbelege"] == "0"


def test_extract_cover_sheet_defaults_sample(tmp_path: Path) -> None:
    sample_esol = (
        "UNB+UNOC:3+987654321+660510336+20260827:1200+00005+B+SL051293S04+2'\n"
        "UNH+00001+SLGA:21:0:0'\n"
        "FKT+01++987654321+108310400+108310411+987654321'\n"
        "REC+42:0+20260827+1'\n"
        "NAM+Praxis Dr. Test ?+ Kollegen+++praxis@test.de'\n"
        "UNT+5+00001'\n"
        "UNH+00002+SLLA:21:0:0'\n"
        "FKT+01++987654321+108310400+108310411'\n"
        "REC+42:0+20260827+1'\n"
        "INV+A123456789+30000+1+00101'\n"
        "INV+B123456789+30000+1+00102'\n"
        "UNT+6+00002'\n"
        "UNZ+000002+00005'\n"
    )
    esol_file = tmp_path / "test.esol"
    esol_file.write_text(sample_esol, encoding="iso-8859-1")

    defaults = extract_cover_sheet_defaults(esol_file)
    assert defaults["ik_rechnungssteller"] == "987654321"
    # Payer from FKT, not the data receiving office addressed in UNB
    assert defaults["ik_kostentraeger"] == "108310400"
    assert defaults["ik_krankenkasse"] == "108310411"
    assert defaults["rechnungsnummer"] == "42"
    assert defaults["rechnungsdatum"] == "27.08.2026"
    assert defaults["name_rechnungssteller"] == "Praxis Dr. Test + Kollegen"
    assert defaults["absender_email"] == "praxis@test.de"
    assert defaults["erste_belegnummer"] == "00101"
    assert defaults["letzte_belegnummer"] == "00102"
    assert defaults["anzahl_urbelege"] == "2"


def test_build_window_line_joins_with_comma() -> None:
    assert build_window_line("Praxis Dr. Test", "Musterstraße 42", "12345 Musterstadt") == (
        "Praxis Dr. Test, Musterstraße 42, 12345 Musterstadt"
    )
    # Empty parts are omitted, no double comma
    assert (
        build_window_line("Praxis Dr. Test", "  ", "12345 Musterstadt")
        == "Praxis Dr. Test, 12345 Musterstadt"
    )
    assert build_window_line("", "", "") == ""


def test_save_and_load_remembered_values(tmp_path: Path) -> None:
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


def test_practice_details_are_stored_per_invoicing_ik(tmp_path: Path) -> None:
    practice_a = {
        "ik_rechnungssteller": "480000001",
        "absender_name": "Praxis A für Ergotherapie und Neurofeedback",
        "absender_strasse": "A-Straße 1",
        "absender_plz_ort": "11111 A-Stadt",
        "absender_telefon": "0111 1",
        "absender_email": "a@test.de",
        "absender_fensterzeile": "Praxis A, A-Straße 1, 11111 A-Stadt",
        "name_rechnungssteller": "Praxis A für Ergotherapie und Neurofeedback",
    }
    practice_b = {
        "ik_rechnungssteller": "480000002",
        "absender_name": "Praxis B",
        "absender_strasse": "B-Weg 2",
        "name_rechnungssteller": "Praxis B",
    }
    with patch.object(theme_manager, "CONFIG_FILE", tmp_path / "test_config.json"):
        save_remembered_values(practice_a)
        save_remembered_values(practice_b)
        values = load_remembered_values()

    stored_a = values_for_practice(values, "480000001")
    assert stored_a == {k: v for k, v in practice_a.items() if k != "ik_rechnungssteller"}
    assert practice_defaults(values, "480000001") == stored_a
    assert practice_defaults(values, "480000002")["absender_strasse"] == "B-Weg 2"
    assert values_for_practice(values, "480000003") == {}

    # Unknown practice: only the ESOL values, never the address of the practice used last
    esol = {"name_rechnungssteller": "Praxis C", "absender_email": "c@test.de"}
    assert practice_defaults(values, "480000003", esol) == {
        "absender_name": "Praxis C",
        "name_rechnungssteller": "Praxis C",
        "absender_email": "c@test.de",
    }
    # Without an IK (no ESOL file loaded) the last-used values are offered
    assert practice_defaults(values, "")["absender_name"] == "Praxis B"


def test_practice_defaults_keep_values_saved_before_per_ik_storage() -> None:
    legacy: dict[str, Any] = {
        "absender_name": "Praxis für Ergotherapie und Neurofeedback",
        "absender_strasse": "Musterstraße 2",
        "name_rechnungssteller": "Praxis für Ergotherapie und Neurofeedback",
    }
    # NAM holds the practice name cut to 30 characters
    esol = {"name_rechnungssteller": "Praxis für Ergotherapie und N"}
    assert practice_defaults(legacy, "480000001", esol)["absender_strasse"] == "Musterstraße 2"
    other = {"name_rechnungssteller": "Logopädie Beispiel"}
    assert "absender_strasse" not in practice_defaults(legacy, "480000009", other)


def test_payer_defaults_suggest_paper_receiving_office(monkeypatch: pytest.MonkeyPatch) -> None:
    directory: dict[str, dict[str, str]] = {
        "104212505": {"name": "AOK Rheinland/Hamburg"},
        "104212538": {
            "name": "AOK Rheinland/Hamburg",
            "strasse": "Wanheimer Str. 72",
            "plz": "40468",
            "ort": "Düsseldorf",
        },
        "104080005": {"name": "BARMER", "strasse": "Lichtscheider Str. 89", "ort": "Wuppertal"},
    }
    offices: dict[str, dict[str, str]] = {"104212505": {"ik": "104212538"}}

    def _fake_payer_info(ik: str) -> dict[str, str]:
        return directory.get(ik, {})

    def _fake_receiving_office(ik: str, art: str) -> dict[str, str]:
        return offices.get(ik, {}) if art == "papier" else {}

    monkeypatch.setattr(cover_sheet_dialog, "payer_info", _fake_payer_info)
    monkeypatch.setattr(cover_sheet_dialog, "receiving_office", _fake_receiving_office)

    assert payer_defaults({}, "104212505") == {
        "name_krankenkasse": "AOK Rheinland/Hamburg",
        "empfaenger_zeile1": "AOK Rheinland/Hamburg",
        "empfaenger_zeile2": "Wanheimer Str. 72",
        "empfaenger_zeile3": "40468 Düsseldorf",
    }
    # No paper receiving office listed: name only, the address is not guessed
    assert payer_defaults({}, "104080005") == {"name_krankenkasse": "BARMER"}

    # An address the user saved for the payer wins over the directory
    remembered: dict[str, Any] = {
        "kostentraeger": {
            "104212505": {"name_krankenkasse": "AOK RH", "empfaenger_zeile1": "Scanzentrum"}
        }
    }
    assert payer_defaults(remembered, "104212505") == {
        "name_krankenkasse": "AOK RH",
        "empfaenger_zeile1": "Scanzentrum",
        "empfaenger_zeile2": "",
        "empfaenger_zeile3": "",
    }
