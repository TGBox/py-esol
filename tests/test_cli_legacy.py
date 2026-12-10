"""Tests for the deprecated German CLI option aliases and the legacy JSON keys."""

import json
import subprocess
import sys
from pathlib import Path

from py_esol.cli.legacy import translate_legacy_args

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "valid_esol_smoke"


def test_legacy_options_are_translated(capsys):
    argv = ["file.esol", "--stufe=3", "--belege", "1", "2", "--alle", "--lang", "de"]
    assert translate_legacy_args(argv) == [
        "file.esol",
        "--level=3",
        "--records",
        "1",
        "2",
        "--all",
        "--lang",
        "de",
    ]
    assert "--stufe" in capsys.readouterr().err


def test_current_options_and_values_are_untouched(capsys):
    argv = ["--level", "4", "--quantity-diff", "2", "--", "--stufe"]
    assert translate_legacy_args(argv) == argv
    assert capsys.readouterr().err == ""


def test_validate_accepts_stufe_and_json_keeps_legacy_keys():
    result = subprocess.run(
        [sys.executable, "-m", "py_esol", "validate", str(FIXTURE), "--stufe=2", "--format=json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["summary"] == {
        "level1": "pass",
        "stufe1": "pass",
        "level2": "pass",
        "stufe2": "pass",
    }
