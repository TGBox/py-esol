"""
Tests for the editable preview in the correction editor
("Preview & EDIFACT Diff" tab).

Core rule enforced here: whatever is on the right side is saved —
but only if it passes validation. A manually edited correction file
must never go out silently invalid.
"""

import shutil
from pathlib import Path

import pytest

from py_esol.core.correction import (
    generate_correction_file,
    check_iso_8859_1,
    read_esol_file_text,
)

FIXTURE = Path(__file__).parent / "fixtures" / "valid_esol_smoke"


# ---------------------------------------------------------------------------
# Pure logic — runs without Tk as well
# ---------------------------------------------------------------------------

def test_iso_check_detects_typographic_characters():
    text = 'NAD+Praxis „Neu"+Max+19900101\''
    hits = check_iso_8859_1(text)
    chars = {h[2] for h in hits}
    assert "„" in chars or "“" in chars
    # Line and column must be 1-based and plausible
    for line, col, _ in hits:
        assert line == 1
        assert col > 0


def test_iso_check_allows_permitted_characters():
    # Umlauts, sharp s (ß), and acute accent (D´Andrea, 0xB4) are in ISO-8859-1
    assert check_iso_8859_1("NAD+Müster+Märta+Groß'\nNAD+D´Andrea+Heide'") == []


def test_iso_check_detects_euro_sign():
    # The euro sign only exists in ISO-8859-15, not in ISO-8859-1
    hits = check_iso_8859_1("TXT+100,00 €'")
    assert [h[2] for h in hits] == ["€"]


def test_iso_check_counts_lines_correctly():
    text = "UNB+UNOC:3'\nNAD+ok'\nNAD+—'"
    hits = check_iso_8859_1(text)
    assert len(hits) == 1
    assert hits[0][0] == 3


def test_content_override_is_written_unchanged(tmp_path: Path):
    src = tmp_path / "ESOL0118"
    shutil.copy(FIXTURE, src)

    custom_text = "UNB+UNOC:3+480512931'\nHANDARBEIT+Müster'\nUNZ+000001+00118'\n"
    target = generate_correction_file(
        input_path=src,
        target_vk="03",
        selected_belegnr_list=["00001"],
        new_rec_nr="9999",
        out_dir=tmp_path / "out",
        content_override=custom_text,
    )

    assert target.read_text(encoding="iso-8859-1") == custom_text


def test_without_content_override_is_generated(tmp_path: Path):
    src = tmp_path / "ESOL0118"
    shutil.copy(FIXTURE, src)

    target = generate_correction_file(
        input_path=src,
        target_vk="03",
        selected_belegnr_list=["00001"],
        new_rec_nr="9999",
        out_dir=tmp_path / "out",
    )

    content = target.read_text(encoding="iso-8859-1")
    assert "FKT+03+" in content
    assert "HANDARBEIT" not in content


# ---------------------------------------------------------------------------
# Dialog behavior — requires Tk
# ---------------------------------------------------------------------------

def _create_editor_dialog(tmp_path: Path, target_vk: str = "03"):
    """Build the correction editor on a copy of the fixture."""
    import tkinter as tk

    from py_esol.gui.vkz_correction_editor import VKZCorrectionEditorDialog

    src = tmp_path / "ESOL0118"
    shutil.copy(FIXTURE, src)

    root = tk.Tk()
    root.withdraw()
    dlg = VKZCorrectionEditorDialog(
        parent=root,
        file_path=str(src),
        selected_belegnr_list=["00001"],
        target_vk=target_vk,
        output_dir=str(tmp_path / "out"),
    )
    dlg._update_diff_preview()
    return root, dlg


@pytest.fixture
def editor(tmp_path: Path):
    try:
        root, dlg = _create_editor_dialog(tmp_path)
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


def _type_text(dlg, text: str):
    """Simulate a manual edit on the right-hand pane."""
    dlg.txt_mod.config(state="normal")
    dlg.txt_mod.delete("1.0", "end")
    dlg.txt_mod.insert("1.0", text)
    dlg._on_mod_text_modified()


def test_default_view_is_whole_file_and_editable(editor):
    assert editor.diff_scope.get() == "datei"
    assert editor.txt_mod.cget("state") == "normal"
    assert editor.manual_content is None

    right_text = editor.txt_mod.get("1.0", "end-1c")
    # Complete correction file: envelope and updated processing indicator (VKZ)
    assert "UNB+UNOC:3" in right_text
    assert "FKT+03+" in right_text
    assert right_text.rstrip().endswith("'")


def test_programmatically_filled_preview_is_not_treated_as_manual_edit(editor):
    """
    Tk delivers <<Modified>> from the event loop — i.e. AFTER the preview is
    filled and the _filling_preview guard has already been cleared. When that
    was misclassified as a manual edit, the preview froze: deleted or modified
    items no longer made it into the generated file.
    """
    editor.update()
    assert editor.manual_content is None

    editor._update_diff_preview()
    editor.update()
    assert editor.manual_content is None


def test_deleted_position_updates_preview(tmp_path: Path):
    """VK 04 because the fixture has ZKZ 0 and VK 03 generates nothing for it."""
    try:
        root, editor = _create_editor_dialog(tmp_path, target_vk="04")
    except Exception as e:
        pytest.skip(f"Tkinter environment not available: {e}")
    try:
        _verify_delete(editor)
    finally:
        editor.destroy()
        root.destroy()


def test_changed_invoice_number_updates_rec_and_filename(tmp_path: Path):
    """
    The value in "New invoice number / filename" determines both the filename
    and the REC segment. Previously the initial suggestion remained in REC
    because the preview was falsely treated as manually edited.
    """
    try:
        root, editor = _create_editor_dialog(tmp_path, target_vk="04")
    except Exception as e:
        pytest.skip(f"Tkinter environment not available: {e}")
    try:
        editor.update()
        editor.entry_rec_nr.delete(0, "end")
        editor.entry_rec_nr.insert(0, "400")
        editor.entry_rec_nr.event_generate("<FocusOut>")
        editor.update()
        assert editor.manual_content is None

        editor._generate_correction()

        out_file = tmp_path / "out" / "ESOL0400"
        assert out_file.is_file()
        content = out_file.read_text(encoding="iso-8859-1")
        assert "REC+400:0+" in content
        assert "+00400+" in content.split("'")[0]  # Interchange reference in UNB
    finally:
        try:
            editor.destroy()
        except Exception:
            pass
        root.destroy()


def _verify_delete(editor):
    record = editor.belege_map[editor.active_belegnr]
    record["positions"].append(dict(record["positions"][0], datum="20260116"))
    editor._refresh_positions_table()
    editor._update_sums_display()
    editor._mark_active_beleg_modified()
    editor._update_diff_preview()
    editor.update()
    assert editor.txt_mod.get("1.0", "end-1c").count("EHE+") == 2

    editor.pos_tree.selection_set(editor.pos_tree.get_children()[0])
    editor._delete_position()
    editor.update()

    assert editor.manual_content is None
    assert editor.txt_mod.get("1.0", "end-1c").count("EHE+") == 1
    assert len(editor.modifications[editor.active_belegnr]["positions"]) == 1


def test_record_view_is_read_only(editor):
    editor.diff_scope.set("beleg")
    editor._on_diff_scope_changed()

    assert editor.txt_mod.cget("state") == "disabled"
    assert "comparison" in editor.frame_mod.cget("text")
    assert "Whole file" in editor.lbl_diff_status.cget("text")


def test_manual_edit_is_detected_and_indicated(editor):
    original = editor.txt_mod.get("1.0", "end-1c")
    _type_text(editor, original.replace("Physio Praxis", "Praxis Neu"))

    assert editor.manual_content is not None
    assert "Praxis Neu" in editor.manual_content
    assert "EDITED MANUALLY" in editor.frame_mod.cget("text")
    assert "NOT" in editor.lbl_diff_status.cget("text")


def test_manual_edit_survives_preview_rebuild(editor):
    """
    A change to positions must not silently overwrite manual edits — otherwise
    work is lost without anyone noticing.
    """
    original = editor.txt_mod.get("1.0", "end-1c")
    _type_text(editor, original.replace("Physio Praxis", "Praxis Neu"))

    editor._update_diff_preview()

    assert "Praxis Neu" in editor.txt_mod.get("1.0", "end-1c")
    assert editor.manual_content is not None


def test_valid_manual_edit_is_approved_for_saving(editor):
    original = editor.txt_mod.get("1.0", "end-1c")
    _type_text(editor, original.replace("Physio Praxis", "Praxis Neu"))

    result = editor._pruefe_und_bestaetige_handarbeit()

    assert isinstance(result, str)
    assert "Praxis Neu" in result


def test_broken_unt_counter_blocks_saving(editor, dialog_log):
    original = editor.txt_mod.get("1.0", "end-1c")
    _type_text(editor, original.replace("UNT+000007", "UNT+000099"))

    assert editor._pruefe_und_bestaetige_handarbeit() is False
    assert dialog_log.was_called("showerror")


def test_unencodable_character_blocks_saving(editor, dialog_log):
    original = editor.txt_mod.get("1.0", "end-1c")
    _type_text(editor, original.replace("Physio Praxis", "Praxis „Neu“"))

    assert editor._pruefe_und_bestaetige_handarbeit() is False
    assert dialog_log.was_called("showerror")


def test_empty_manual_edit_blocks_saving(editor, dialog_log):
    _type_text(editor, "   ")

    assert editor._pruefe_und_bestaetige_handarbeit() is False
    assert dialog_log.was_called("showerror")


def test_without_manual_edit_generates_normally(editor):
    assert editor._pruefe_und_bestaetige_handarbeit() is None


def test_generate_writes_manual_edit(editor, tmp_path: Path):
    original = editor.txt_mod.get("1.0", "end-1c")
    _type_text(editor, original.replace("Physio Praxis", "Praxis Neu"))

    editor._generate_correction()

    out_dir = tmp_path / "out"
    generated = list(out_dir.iterdir())
    assert len(generated) == 1, [p.name for p in generated]

    content = generated[0].read_text(encoding="iso-8859-1")
    assert "Praxis Neu" in content
    # And the file must still be valid
    from py_esol.core.validator import EsolValidator

    validator = EsolValidator()
    validator.register_default_rules()
    assert validator.validate_string(content).is_valid()


# ----------------------------------- VKZ 03: Total gross amount 0,00 (1.3.13.5)

def test_editor_shows_zeroed_total_gross_amount(editor):
    """
    For VKZ 03, GES has 0,00 as the total gross amount (rule 1.3.13.5). The
    payer rejected a file where the gross amount remained non-zero
    (error code 30209, file 2209 dated 22.09.2026).
    """
    assert editor.target_vk == "03"

    preview = editor.txt_mod.get("1.0", "end-1c")
    ges_lines = [line for line in preview.split("\n") if line.startswith("GES+")]
    assert ges_lines
    for line in ges_lines:
        assert line.rstrip("'").split("+")[3] == "0,00", line


def test_manual_edit_with_nonzero_gross_amount_is_flagged(editor):
    """
    If someone manually re-enters the gross amount, validation must report it
    before saving.
    """
    original = editor.txt_mod.get("1.0", "end-1c")
    line = next(z for z in original.split("\n") if z.startswith("GES+00+"))
    fields = line.rstrip("'").split("+")
    fields[3] = "100,00"
    _type_text(editor, original.replace(line, "+".join(fields) + "'"))

    errors, _, _ = editor._pruefe_manuelle_fassung(editor.manual_content)

    assert any("1.3.13.5" in str(e) for e in errors), errors


def test_generated_version_is_error_free(editor):
    """
    The generated version (gross amount 0,00) must pass validation without
    findings.
    """
    original = editor.txt_mod.get("1.0", "end-1c")
    _type_text(editor, original.replace("Physio Praxis", "Praxis Neu"))

    errors, _, _ = editor._pruefe_manuelle_fassung(editor.manual_content)

    assert errors == [], errors
    assert isinstance(editor._pruefe_und_bestaetige_handarbeit(), str)


def test_no_gross_amount_warning_dialog_before_saving(editor, dialog_log):
    """
    No confirmation dialog for rule 1.3.13.5: the generator always zeroes the
    gross amount for VKZ 03, so there is nothing to decide.
    """
    editor._generate_correction()

    texts = " ".join(str(a) for entry in dialog_log for a in entry[1])
    assert "1.3.13.5" not in texts


def test_generate_writes_nothing_on_invalid_manual_edit(editor, tmp_path: Path,
                                                        dialog_log):
    original = editor.txt_mod.get("1.0", "end-1c")
    _type_text(editor, original.replace("UNT+000007", "UNT+000099"))

    editor._generate_correction()

    out_dir = tmp_path / "out"
    existing = list(out_dir.iterdir()) if out_dir.exists() else []
    assert existing == [], f"File was written despite error: {existing}"
    assert dialog_log.was_called("showerror")


def test_regenerate_discards_manual_edit(editor, dialog_log):
    original = editor.txt_mod.get("1.0", "end-1c")
    _type_text(editor, original.replace("Physio Praxis", "Praxis Neu"))
    assert editor.manual_content is not None

    # The conftest fixture answers askyesno with True
    editor._regenerate_diff_preview()

    assert editor.manual_content is None
    assert "Praxis Neu" not in editor.txt_mod.get("1.0", "end-1c")
    assert "HANDBEARBEITET" not in editor.frame_mod.cget("text")
