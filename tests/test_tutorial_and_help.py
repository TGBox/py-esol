"""Tests for the first-run interactive tutorial and detailed Help & Reference dialog."""

from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from typing import Any

import pytest

from py_esol import i18n
from py_esol import theme as theme_manager
from py_esol.gui import main_window
from py_esol.gui.help_dialog import HelpDialog, _get_help_sections
from py_esol.gui.tutorial_dialog import (
    TutorialDialog,
    _get_tutorial_steps,
    is_tutorial_completed,
    set_tutorial_completed,
    should_show_first_run_tutorial,
)


@pytest.fixture
def isolated_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Isolate ~/.pyesol_config.json and restore language state per test."""
    cfg = tmp_path / "pyesol_config.json"
    monkeypatch.setattr(theme_manager, "CONFIG_FILE", cfg)
    monkeypatch.setattr(i18n, "CONFIG_FILE", cfg)
    old_lang = i18n._language
    i18n._language = None
    yield cfg
    i18n._language = old_lang


def _make_root() -> tk.Tk:
    try:
        root = tk.Tk()
        root.withdraw()
        return root
    except Exception as exc:
        pytest.skip(f"Tkinter environment not available: {exc}")


def test_tutorial_completion_persistence_and_skip_env(
    isolated_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYESOL_SKIP_TUTORIAL", raising=False)
    assert is_tutorial_completed() is False
    assert should_show_first_run_tutorial() is True

    set_tutorial_completed(True)
    assert is_tutorial_completed() is True
    assert should_show_first_run_tutorial() is False

    data = json.loads(isolated_config.read_text(encoding="utf-8"))
    assert data["tutorial_completed"] is True

    set_tutorial_completed(False)
    assert should_show_first_run_tutorial() is True

    monkeypatch.setenv("PYESOL_SKIP_TUTORIAL", "1")
    assert should_show_first_run_tutorial() is False


def test_tutorial_dialog_navigation_language_and_fullscreen(
    isolated_config: Path,
) -> None:
    root = _make_root()
    opened_help: list[bool] = []
    lang_callbacks: list[bool] = []

    try:
        dlg = TutorialDialog(
            root,
            on_open_help=lambda: opened_help.append(True),
            on_language_changed=lambda: lang_callbacks.append(True),
        )
        dlg.withdraw()

        steps_en = _get_tutorial_steps()
        assert len(steps_en) == 7
        assert len(dlg._step_buttons) == 7
        assert dlg.current_step_index == 0
        assert str(dlg.btn_prev.cget("state")) == "disabled"

        # Click step 4 directly in the clickable sidebar menu
        dlg._step_buttons[3].invoke()
        assert dlg.current_step_index == 3
        assert 3 in dlg.visited_steps
        assert str(dlg.btn_prev.cget("state")) == "normal"

        # Navigate forward and backward
        dlg._next_step()
        assert dlg.current_step_index == 4
        dlg._prev_step()
        assert dlg.current_step_index == 3

        # Switch language live to German inside the tutorial dialog
        dlg._toggle_language()
        assert i18n.get_language() == "de"
        assert dlg.language_changed is True
        assert "Kurzeinführung" in dlg.title()
        assert "Schritt 4 von 7" in dlg.lbl_step_counter.cget("text")

        # Fullscreen toggle & Escape exits fullscreen without closing dialog
        assert dlg.is_fullscreen is False
        dlg._toggle_fullscreen()
        assert dlg.is_fullscreen is True
        dlg._on_escape()
        assert dlg.is_fullscreen is False
        assert dlg.winfo_exists()

        # Finish on last step persists tutorial_completed and fires language callback
        dlg._select_step(len(steps_en) - 1)
        assert dlg.btn_next.cget("text") == "Fertig"
        dlg.dont_show_again_var.set(True)
        dlg._next_step()
        assert is_tutorial_completed() is True
        assert lang_callbacks == [True]

        # Open detailed help handoff works
        dlg2 = TutorialDialog(root, on_open_help=lambda: opened_help.append(True))
        dlg2.withdraw()
        dlg2.btn_open_help.invoke()
        assert opened_help == [True]
    finally:
        root.destroy()


def test_help_dialog_sections_search_language_and_fullscreen(
    isolated_config: Path,
) -> None:
    root = _make_root()
    opened_tutorial: list[bool] = []

    try:
        dlg = HelpDialog(
            root,
            on_open_tutorial=lambda: opened_tutorial.append(True),
        )
        dlg.withdraw()

        sections_en = _get_help_sections()
        assert len(sections_en) == 8
        assert dlg.topic_listbox.size() == 8
        assert "Overview & Getting Started" in dlg.content_text.get("1.0", tk.END)

        # Programmatic topic jump displays VKZ content
        dlg.select_topic("corrections")
        assert "30209" in dlg.content_text.get("1.0", tk.END)

        # Real-time search filters topics cleanly
        dlg.search_var.set("Muster 13")
        root.update_idletasks()
        assert 1 <= dlg.topic_listbox.size() < 8

        # Non-matching query displays helpful empty message
        dlg.search_var.set("zzznonexistentkeywordzzz")
        root.update_idletasks()
        assert dlg.topic_listbox.size() == 0
        assert "No help topics match" in dlg.content_text.get("1.0", tk.END)

        # Clear search restores all sections
        dlg._clear_search()
        root.update_idletasks()
        assert dlg.topic_listbox.size() == 8

        # Switch language live to German
        dlg._toggle_language()
        assert i18n.get_language() == "de"
        assert "Hilfe & Referenz" in dlg.title()
        dlg.select_topic("validation")
        assert "Vierstufige ESOL-Prüfpipeline" in dlg.content_text.get("1.0", tk.END)

        # Copy section writes text to clipboard
        dlg._copy_current_section()
        assert "Vierstufige ESOL-Prüfpipeline" in root.clipboard_get()

        # Fullscreen toggle + Escape closes fullscreen first
        dlg._toggle_fullscreen()
        assert dlg.is_fullscreen is True
        dlg._on_escape()
        assert dlg.is_fullscreen is False
        assert dlg.winfo_exists()

        # Quick Tour button hands off back to tutorial
        dlg.btn_tutorial.invoke()
        assert opened_tutorial == [True]
    finally:
        root.destroy()


def test_main_window_auto_triggers_first_run_tutorial_once(
    isolated_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYESOL_SKIP_TUTORIAL", raising=False)

    try:
        app = main_window.EsolValidatorGUI()
        app.withdraw()
    except Exception as exc:
        pytest.skip(f"Tkinter environment not available: {exc}")

    try:
        assert app.btn_tutorial.winfo_exists()
        assert app.btn_help.winfo_exists()

        # Trigger scheduled first-run callback cleanly
        app._maybe_show_first_run_tutorial()
        first_dlg = app._tutorial_dialog
        assert first_dlg is not None
        assert first_dlg.winfo_exists()

        # Calling again does not open a duplicate tutorial window
        app._open_tutorial()
        assert app._tutorial_dialog is first_dlg

        # Dismiss tutorial -> marks completed
        first_dlg._finish_and_close()
        assert is_tutorial_completed() is True

        # Opening help works and also prevents duplicate windows
        app._open_help()
        help_dlg = app._help_dialog
        assert help_dlg is not None
        assert help_dlg.winfo_exists()
        app._open_help(topic_id="cli")
        assert app._help_dialog is help_dlg
        assert help_dlg.active_topic_id == "cli"
        help_dlg._close()
    finally:
        app.destroy()

    # Second launch on the same config does NOT schedule or open the tutorial
    monkeypatch.setattr(
        main_window.EsolValidatorGUI,
        "_maybe_show_first_run_tutorial",
        lambda self: pytest.fail("Tutorial should not trigger again after completion"),
    )
    app2: Any = main_window.EsolValidatorGUI()
    app2.withdraw()
    try:
        app2.update()
        assert app2._tutorial_dialog is None
    finally:
        app2.destroy()
