"""
VKZ 02 — Subsequent claim for a quantity difference (Annex 1, TP 5, V21, 7.4.1).

Background: practices entered one unit too few per appointment on blank
prescriptions. Under 7.4.1 only the difference may be claimed — not the entire
record again.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from py_esol.core.correction import (
    generate_correction_esol,
    parse_esol_records_summary,
    quantity_diff_modifications,
    vk02_unchanged_records,
)
from py_esol.core.validator import EsolValidator

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Two records:
#   00001 Blank OT — needs assessment, flat rate, two appointments with 3 time intervals each
#   00002 Standard care — no time-interval item
SOURCE_ESOL = (
    "\n".join(
        [
            "UNB+UNOC:3+123456789+661430035+20260323:1040+00118+B+SL030179S03+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++123456789+101777502+101777502+123456789'",
            "REC+51:0+20260122+1'",
            "GES+00+322,88+369,64+46,76'",
            "GES+31+322,88+369,64+46,76'",
            "NAM+Ergo Praxis+++info@ergo.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++123456789+101777502+101777502'",
            "REC+51:0+20260122+1'",
            "INV+A123456789+30000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00502+54003+1,00+49,43+20260105+4,94'",
            "EHE+26:00502+54503+1,00+102,19+20260105+0,00'",
            "EHE+26:00502+54142+3,00+19,67+20260105+1,97'",
            "EHE+26:00502+54142+3,00+19,67+20260112+1,97'",
            "ZHE+110178400+906716934+20251228+3+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+269,64+26,76+16,76+10,00'",
            "INV+A987654321+30000+1+00002'",
            "NAD+Beispiel+Erika+19800202'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "ZHE+110178400+906716934+20251228+3+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+100,00+20,00+10,00+10,00'",
            "UNT+000019+00002'",
            "UNZ+000002+00118'",
        ]
    )
    + "\n"
)


def _segments(text: str, tag: str):
    return [line for line in text.splitlines() if line.startswith(tag + "+")]


def _validate(text: str):
    v = EsolValidator()
    v.register_default_rules()
    return v.validate_string(text)


def test_source_is_valid():
    res = _validate(SOURCE_ESOL)
    assert res.is_valid(), res.get_errors()


def test_only_time_interval_items_with_diff_quantity():
    mods, report = quantity_diff_modifications(SOURCE_ESOL, difference=1)

    assert set(mods) == {"00001"}
    pos = mods["00001"]["positions"]
    assert [p["code"] for p in pos] == ["54142", "54142"]
    assert [p["datum"] for p in pos] == ["20260105", "20260112"]
    assert all(p["anzahl"] == 1.0 for p in pos)
    # Unit price, unit co-payment, and tariff match the original
    assert all(p["einzelbetrag"] == 19.67 and p["zuzahlung"] == 1.97 for p in pos)
    assert all(p["tarif_kz"] == "00502" and p["abr_code"] == "26" for p in pos)
    # No repeated flat-rate co-payment per prescription
    assert mods["00001"]["zuzahlung_pausch"] == 0.0

    r1 = next(r for r in report if r["belegnr"] == "00001")
    assert r1["entfernt"] == ["54003", "54503"]
    assert not r1["ausgelassen"]
    r2 = next(r for r in report if r["belegnr"] == "00002")
    assert r2["ausgelassen"]


def test_generated_file_contains_only_difference():
    mods, report = quantity_diff_modifications(SOURCE_ESOL, difference=1)
    records = [r["belegnr"] for r in report if not r["ausgelassen"]]
    text = generate_correction_esol(
        SOURCE_ESOL,
        target_vk="02",
        selected_record_nr_list=records,
        new_rec_nr="0201",
        new_rec_date="20261001",
        record_modifications=mods,
    )

    assert _segments(text, "FKT")[0].startswith("FKT+02+")
    assert _segments(text, "EHE") == [
        "EHE+26:00502+54142+1,00+19,67+20260105+1,97'",
        "EHE+26:00502+54142+1,00+19,67+20260112+1,97'",
    ]
    # Gross 2 x 19.67; co-payment percentage only 2 x 1.97; flat rate 0
    assert _segments(text, "BES") == ["BES+39,34+3,94+3,94+0,00'"]
    assert "GES+00+35,40+39,34+3,94'" in text
    # Record 00002 is not included
    assert "00002'" not in "".join(_segments(text, "INV"))
    assert len(_segments(text, "URI")) == 1

    res = _validate(text)
    assert res.is_valid(), res.get_errors()


def test_quantity_diff_two():
    mods, _ = quantity_diff_modifications(
        SOURCE_ESOL, selected_record_nr_list=["00001"], difference=2
    )
    text = generate_correction_esol(
        SOURCE_ESOL, target_vk="02", selected_record_nr_list=["00001"], record_modifications=mods
    )
    assert _segments(text, "BES") == ["BES+78,68+7,88+7,88+0,00'"]
    assert _validate(text).is_valid()


def test_quantity_diff_must_be_positive():
    with pytest.raises(ValueError):
        quantity_diff_modifications(SOURCE_ESOL, difference=0)


def test_without_item_list_nothing_is_guessed():
    with pytest.raises(ValueError, match="time-interval"):
        quantity_diff_modifications(SOURCE_ESOL, time_interval_codes=[])


def test_item_list_exists_in_project():
    from py_esol.core import code_lists

    codes = code_lists.time_interval_positions()
    assert "54142" in codes
    # One-off items must not appear in the list
    for one_off in ("54003", "54503", "59741", "59973", "59974"):
        assert one_off not in codes


def test_unchanged_records_are_detected():
    hits = vk02_unchanged_records(SOURCE_ESOL)
    assert {h["belegnr"] for h in hits} == {"00001", "00002"}

    mods, _ = quantity_diff_modifications(SOURCE_ESOL, selected_record_nr_list=["00001"])
    hits = vk02_unchanged_records(
        SOURCE_ESOL, selected_record_nr_list=["00001"], record_modifications=mods
    )
    assert hits == []


def test_edited_but_identical_counts_as_unchanged():
    record = next(r for r in parse_esol_records_summary(SOURCE_ESOL) if r["belegnr"] == "00002")
    mods = {"00002": {"positions": record["positions"]}}
    hits = vk02_unchanged_records(SOURCE_ESOL, ["00002"], mods)
    assert len(hits) == 1 and "identical" in hits[0]["grund"]


def test_cli_quantity_diff(tmp_path: Path):
    src = tmp_path / "ESOL0200"
    src.write_text(SOURCE_ESOL, encoding="iso-8859-1")
    out = tmp_path / "out"
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "py_esol",
            "generate-correction",
            str(src),
            "-t",
            "02",
            "--quantity-diff",
            "1",
            "--new-rec-nr",
            "0201",
            "-o",
            str(out),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0, r.stderr
    assert "Record 00002: no time-interval item" in r.stdout
    text = (out / "ESOL0201").read_text(encoding="iso-8859-1")
    assert _segments(text, "BES") == ["BES+39,34+3,94+3,94+0,00'"]


def test_cli_warns_without_quantity_diff(tmp_path: Path):
    src = tmp_path / "ESOL0200"
    src.write_text(SOURCE_ESOL, encoding="iso-8859-1")
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "py_esol",
            "generate-correction",
            str(src),
            "-t",
            "02",
            "-o",
            str(tmp_path / "out"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0, r.stderr
    assert "WARNING" in r.stdout and "7.4.1" in r.stdout


def test_quantity_diff_only_for_vkz_02(tmp_path: Path):
    src = tmp_path / "ESOL0200"
    src.write_text(SOURCE_ESOL, encoding="iso-8859-1")
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "py_esol",
            "generate-correction",
            str(src),
            "-t",
            "04",
            "--quantity-diff",
            "1",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode != 0


# ---------------------------------------------------------------------------
# Editor — requires Tk
# ---------------------------------------------------------------------------


@pytest.fixture
def editor(tmp_path: Path):
    try:
        import tkinter as tk

        from py_esol.gui.vkz_correction_editor import VKZCorrectionEditorDialog

        src = tmp_path / "ESOL0200"
        src.write_text(SOURCE_ESOL, encoding="iso-8859-1")
        root = tk.Tk()
        root.withdraw()
        dlg = VKZCorrectionEditorDialog(
            parent=root,
            file_path=str(src),
            selected_record_nr_list=["00001", "00002"],
            target_vk="02",
            output_dir=str(tmp_path / "out"),
        )
    except Exception as e:
        pytest.skip(f"Tkinter environment not available: {e}")
    try:
        yield dlg
    finally:
        try:
            dlg.destroy()
            root.destroy()
        except Exception:
            pass


def test_editor_applies_quantity_diff_for_all_records(editor):
    editor._apply_quantity_diff(difference=1, ask=False)

    assert editor.selected_record_nr_list == ["00001"]
    assert not editor.record_tree.exists("00002")
    assert set(editor.modifications) == {"00001"}
    assert editor.var_flat.get() is False

    preview = editor._generate_preview(only_active_record=False)
    assert _segments(preview, "BES") == ["BES+39,34+3,94+3,94+0,00'"]
    assert (
        vk02_unchanged_records(
            editor.raw_content, editor.selected_record_nr_list, editor.modifications
        )
        == []
    )


def test_editor_warns_about_unchanged_records(editor, monkeypatch):
    from tkinter import messagebox

    prompted = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: prompted.append(a) or False)
    assert editor._confirm_unchanged_records(is_manual_edit=False) is False
    assert prompted and "7.4.1" in prompted[0][1]

    prompted.clear()
    editor._apply_quantity_diff(difference=1, ask=False)
    assert editor._confirm_unchanged_records(is_manual_edit=False) is True
    assert not prompted


def test_integration_counseling_counts_as_time_interval():
    """
    Case ESOL0065: 54149 (psychisch-funktionelle Behandlung bei Beratung zur
    Integration) is billed per time interval even though the GKV note does not
    say so — the appointment on 18.07. must be included in the subsequent claim.
    Home visit 59973 and flat rate 54503 are excluded.
    """
    source = SOURCE_ESOL.replace(
        "EHE+26:00502+54142+3,00+19,67+20260105+1,97'\n",
        "EHE+26:00502+59973+1,00+28,56+20260105+2,86'\n"
        "EHE+26:00502+54149+4,00+19,67+20260105+1,97'\n",
    )
    mods, report = quantity_diff_modifications(source, difference=1)

    pos = mods["00001"]["positions"]
    assert [(p["code"], p["datum"]) for p in pos] == [
        ("54149", "20260105"),
        ("54142", "20260112"),
    ]
    r1 = next(r for r in report if r["belegnr"] == "00001")
    assert "59973" in r1["entfernt"]


@pytest.mark.parametrize("code", ["54147", "54149", "54152", "54167", "54169", "54172"])
def test_all_counseling_items_are_time_intervals(code):
    import json

    data = json.loads(
        (PROJECT_ROOT / "data" / "zeitintervall_positionen.json").read_text(encoding="utf-8")
    )
    assert code in data["positionen"]
