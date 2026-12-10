"""Tests for language switching (i18n.py), the German default, and locale/de.json completeness."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from py_esol import i18n
from py_esol.tools.check_translations import (
    CATALOG_PATH,
    check_catalog,
    extract_code_texts,
    extract_placeholders,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def language_env(monkeypatch, tmp_path):
    """Isolated config file and fresh language state per test."""
    monkeypatch.setattr(i18n, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.delenv("PYESOL_LANG", raising=False)
    monkeypatch.setattr(sys, "argv", ["pytest"])
    old = i18n._language
    i18n._language = None
    yield
    i18n._language = old


def test_default_is_german_when_nothing_configured(language_env):
    assert i18n.get_language() == "de"
    assert i18n.tr("Cancel") == "Abbrechen"


def test_source_language_returns_text_unchanged(language_env):
    i18n.set_language("en", persist=False)
    assert i18n.tr("Cancel") == "Cancel"


def test_german_lookup_from_catalog(language_env):
    i18n.set_language("de", persist=False)
    assert i18n.tr("Cancel") == "Abbrechen"
    # Whitespace padding is preserved; catalog only stores the trimmed core
    assert i18n.tr("\nCancel ") == "\nAbbrechen "
    # Unknown strings fall back to the English source text
    assert i18n.tr("Does not exist") == "Does not exist"


def test_placeholders_formatted_after_translation(language_env):
    i18n.set_language("de", persist=False)
    assert i18n.tr("File: {relative_path}").format(relative_path="x") == "Datei: x"


def test_set_language_persists_and_preserves_other_settings(language_env):
    i18n.CONFIG_FILE.write_text(json.dumps({"theme": "light"}), encoding="utf-8")
    i18n.set_language("de")
    data = json.loads(i18n.CONFIG_FILE.read_text(encoding="utf-8"))
    assert data == {"theme": "light", "language": "de"}
    i18n._language = None
    assert i18n.get_language() == "de"


def test_precedence_argv_over_env_over_config(language_env, monkeypatch):
    i18n.CONFIG_FILE.write_text(json.dumps({"language": "de"}), encoding="utf-8")
    monkeypatch.setenv("PYESOL_LANG", "en")
    assert i18n.get_language() == "en"
    i18n._language = None
    monkeypatch.setattr(sys, "argv", ["x", "--lang", "de"])
    assert i18n.get_language() == "de"


def test_config_file_language_is_used(language_env):
    i18n.CONFIG_FILE.write_text(json.dumps({"language": "en"}), encoding="utf-8")
    assert i18n.get_language() == "en"


def test_unknown_language_falls_back_to_german(language_env, monkeypatch):
    monkeypatch.setenv("PYESOL_LANG", "fr")
    assert i18n.get_language() == "de"


def test_all_code_strings_translated_and_no_orphans():
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    missing, mismatched, unused = check_catalog(catalog, extract_code_texts())
    assert not missing, f"Missing German translations in locale/de.json: {missing[:10]}"
    assert not mismatched, f"Mismatched placeholders: {mismatched[:10]}"
    assert not unused, f"Orphaned entries in locale/de.json: {unused[:10]}"


def test_placeholder_comparison():
    assert extract_placeholders("{a} and {b:.2f}") == extract_placeholders("{b:.2f} und {a}")
    assert extract_placeholders("{a}") != extract_placeholders("{b}")


@pytest.mark.parametrize(
    ("lang", "expected", "unexpected"),
    [
        ("en", "Result: VALID", "Ergebnis"),
        ("de", "Ergebnis: GÜLTIG", "Result:"),
    ],
)
def test_cli_output_language(lang, expected, unexpected):
    fixture = PROJECT_ROOT / "tests" / "fixtures" / "valid_esol_smoke"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(
        [sys.executable, "-m", "py_esol", "validate", str(fixture), "--lang", lang],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=PROJECT_ROOT,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert expected in result.stdout
    assert unexpected not in result.stdout
