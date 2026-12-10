"""Sprachumschaltung (i18n.py) und Vollständigkeit von locale/en.json."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from py_esol import i18n
from py_esol.tools.check_translations import KATALOG, platzhalter, pruefe, texte_im_code

PROJEKT = Path(__file__).resolve().parent.parent


@pytest.fixture
def sprache(monkeypatch, tmp_path):
    """Eigene Konfigurationsdatei und frischer Sprachzustand je Test."""
    monkeypatch.setattr(i18n, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.delenv("PYESOL_LANG", raising=False)
    monkeypatch.setattr(sys, "argv", ["pytest"])
    alt = i18n._language
    i18n._language = None
    yield
    i18n._language = alt


def test_standard_ist_deutsch(sprache):
    assert i18n.get_language() == "de"
    assert i18n.tr("Abbrechen") == "Abbrechen"


def test_englisch_aus_dem_katalog(sprache):
    i18n.set_language("en", persist=False)
    assert i18n.tr("Abbrechen") == "Cancel"
    # Ränder bleiben erhalten, der Katalog kennt nur den Kern
    assert i18n.tr("\nAbbrechen ") == "\nCancel "
    # Unbekannter Text bleibt deutsch statt zu verschwinden
    assert i18n.tr("Gibt es nicht") == "Gibt es nicht"


def test_platzhalter_werden_nach_der_uebersetzung_gefuellt(sprache):
    i18n.set_language("en", persist=False)
    assert i18n.tr("Datei: {relative_path}").format(relative_path="x") == "File: x"


def test_set_language_speichert_und_behaelt_andere_einstellungen(sprache):
    i18n.CONFIG_FILE.write_text(json.dumps({"theme": "light"}), encoding="utf-8")
    i18n.set_language("en")
    daten = json.loads(i18n.CONFIG_FILE.read_text(encoding="utf-8"))
    assert daten == {"theme": "light", "language": "en"}
    i18n._language = None
    assert i18n.get_language() == "en"


def test_reihenfolge_argv_vor_umgebung_vor_konfiguration(sprache, monkeypatch):
    i18n.CONFIG_FILE.write_text(json.dumps({"language": "en"}), encoding="utf-8")
    monkeypatch.setenv("PYESOL_LANG", "de")
    assert i18n.get_language() == "de"
    i18n._language = None
    monkeypatch.setattr(sys, "argv", ["x", "--lang", "en"])
    assert i18n.get_language() == "en"


def test_unbekannte_sprache_faellt_auf_deutsch_zurueck(sprache, monkeypatch):
    monkeypatch.setenv("PYESOL_LANG", "fr")
    assert i18n.get_language() == "de"


def test_jeder_text_im_code_ist_uebersetzt():
    katalog = json.loads(KATALOG.read_text(encoding="utf-8"))
    fehlend, falsch, _ = pruefe(katalog, texte_im_code())
    assert not fehlend, f"Ohne englischen Eintrag in locale/en.json: {fehlend[:10]}"
    assert not falsch, f"Platzhalter passen nicht: {falsch[:10]}"


def test_platzhalter_vergleich():
    assert platzhalter("{a} und {b:.2f}") == platzhalter("{b:.2f} and {a}")
    assert platzhalter("{a}") != platzhalter("{b}")


def test_cli_ausgabe_auf_englisch():
    datei = PROJEKT / "testdata" / "in" / "ESOL0001"
    if not datei.is_file():
        pytest.skip("Testdatei fehlt")
    ergebnis = subprocess.run(
        [sys.executable, "-m", "py_esol", "validate", str(datei), "--lang", "en"],
        capture_output=True, text=True, encoding="utf-8", cwd=PROJEKT,
    )
    assert "Result: VALID" in ergebnis.stdout
    assert "Ergebnis" not in ergebnis.stdout
