"""Tests for "Duplicate item" on the positions tab of the correction editor."""

from pathlib import Path

import pytest
from tests.test_diff_edit import _create_editor_dialog


@pytest.fixture
def editor(tmp_path: Path):
    """VK 04 because the fixture has ZKZ 0 and VK 03 generates nothing for it."""
    try:
        root, dlg = _create_editor_dialog(tmp_path, target_vk="04")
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


def _positions(editor):
    return editor.records_map[editor.active_record_nr]["positions"]


def _answer_dialog(editor, monkeypatch, result):
    """Replace the modal edit dialog with one that immediately returns `result`."""
    import py_esol.gui.vkz_correction_editor as module

    calls = []

    class FakeDialog:
        def __init__(self, parent, **kwargs):
            calls.append(kwargs)
            self.result = result(kwargs["position_data"]) if result else None

    monkeypatch.setattr(module, "PositionEditDialog", FakeDialog)
    monkeypatch.setattr(editor, "wait_window", lambda window=None: None)
    return calls


def _edited(position_data):
    # Deliberately without abr_code: the copy must keep it from the original
    return {
        "tag": position_data["tag"],
        "code": position_data["code"],
        "code_klartext": "",
        "tarif_kz": position_data["tarif_kz"],
        "datum": "20260122",
        "anzahl": 2.0,
        "einzelbetrag": 100.0,
        "gesamtbetrag": 200.0,
        "zuzahlung": 10.0,
        "zuzahlung_gesamt": 20.0,
    }


def test_single_duplicate_opens_dialog_and_inserts_edited_copy(editor, monkeypatch):
    calls = _answer_dialog(editor, monkeypatch, _edited)
    original = dict(_positions(editor)[0])

    editor.pos_tree.selection_set("0")
    editor._duplicate_position()
    editor.update()

    assert len(calls) == 1
    assert calls[0]["position_data"]["datum"] == original["datum"]

    positions = _positions(editor)
    assert len(positions) == 2
    assert positions[0] == original
    duplicate = positions[1]
    assert duplicate["datum"] == "20260122"
    assert duplicate["anzahl"] == 2.0
    assert duplicate["abr_code"] == original["abr_code"]
    assert "raw_fields" not in duplicate
    assert duplicate["id"] != original["id"]

    assert editor.pos_tree.selection() == ("1",)
    assert editor.manual_content is None
    preview = editor.txt_mod.get("1.0", "end-1c")
    assert preview.count("EHE+") == 2
    assert "EHE+26:00501+59702+2,00+100,00+20260122+10,00" in preview
    assert len(editor.modifications[editor.active_record_nr]["positions"]) == 2


def test_cancelled_dialog_discards_the_copy(editor, monkeypatch):
    _answer_dialog(editor, monkeypatch, None)

    editor.pos_tree.selection_set("0")
    editor._duplicate_position()

    assert len(_positions(editor)) == 1
    assert editor.active_record_nr not in editor.modifications


def test_multiple_items_are_copied_below_their_originals(editor, monkeypatch):
    calls = _answer_dialog(editor, monkeypatch, _edited)
    positions = _positions(editor)
    positions.append(dict(positions[0], id=1, datum="20260116"))
    editor._refresh_positions_table()

    editor.pos_tree.selection_set(("0", "1"))
    editor._duplicate_position()
    editor.update()

    assert calls == []
    positions = _positions(editor)
    assert [p["datum"] for p in positions] == ["20260115", "20260115", "20260116", "20260116"]
    assert len({p["id"] for p in positions}) == 4
    assert positions[1] is not positions[0]
    assert editor.pos_tree.selection() == ("1", "3")
    assert editor.txt_mod.get("1.0", "end-1c").count("EHE+") == 4


def test_duplicate_without_selection_warns(editor, dialog_log):
    editor.pos_tree.selection_set(())
    editor._duplicate_position()

    assert len(_positions(editor)) == 1
    assert dialog_log.was_called("showwarning")
