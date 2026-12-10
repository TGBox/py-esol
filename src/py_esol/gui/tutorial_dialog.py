"""Interactive first-run tutorial walkthrough for py-esol (EN / DE).

Automatically opens on first GUI startup (unless disabled in
``~/.pyesol_config.json`` or suppressed via ``PYESOL_SKIP_TUTORIAL=1``) and
can be reopened at any time from the main window.
"""

from __future__ import annotations

import contextlib
import os
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from tkinter import ttk
from typing import Any

from py_esol import i18n
from py_esol import theme as theme_manager
from py_esol.i18n import tr

TUTORIAL_CONFIG_KEY = "tutorial_completed"


def is_tutorial_completed() -> bool:
    """Return True if the user already completed or dismissed the tutorial."""
    config = theme_manager.load_config()
    return bool(config.get(TUTORIAL_CONFIG_KEY, False))


def set_tutorial_completed(completed: bool = True) -> None:
    """Persist whether the first-run tutorial has been completed."""
    theme_manager.save_config({TUTORIAL_CONFIG_KEY: bool(completed)})


def should_show_first_run_tutorial() -> bool:
    """Return True if the tutorial should open automatically on startup."""
    if os.environ.get("PYESOL_SKIP_TUTORIAL") == "1":
        return False
    return not is_tutorial_completed()


@dataclass(frozen=True)
class _TutorialStep:
    step_id: str
    menu_title: str
    heading: str
    summary: str
    highlights: tuple[str, ...]
    tip: str


def _get_tutorial_steps() -> list[_TutorialStep]:
    """Build localized tutorial steps dynamically for the active language."""
    return [
        _TutorialStep(
            step_id="welcome",
            menu_title=tr("Welcome & basics"),
            heading=tr("Welcome to py-esol"),
            summary=tr(
                "py-esol helps teams validate, troubleshoot, and correct German statutory "
                "health insurance ESOL billing files (§ 302 SGB V, Technical Annex 1 TP5 V21)."
            ),
            highlights=(
                tr("Switch the interface language anytime between English and German."),
                tr("Toggle Dark/Light mode or switch between Windowed and Full screen (F11)."),
                tr(
                    "Press F1 anywhere in the main window to open the detailed Help & "
                    "Reference manual."
                ),
                tr(
                    "Reference tables in data/*.json and translations in locale/de.json "
                    "can be dropped next to the EXE without rebuilding."
                ),
            ),
            tip=tr(
                "Domain terms such as ESOL, AUF, VKZ, IK, SLGA/SLLA, and Muster 13 follow "
                "the official German billing specification in both UI languages."
            ),
        ),
        _TutorialStep(
            step_id="files_options",
            menu_title=tr("Select files & options"),
            heading=tr("1. Selecting files, folders, and options"),
            summary=tr(
                "Start in the top panel by choosing one or more ESOL files or an entire "
                "batch folder."
            ),
            highlights=(
                tr(
                    "'Choose file(s)' loads one or multiple ESOL or .auf files "
                    "(semicolon-separated). Selecting a folder scans subfolders recursively."
                ),
                tr(
                    "The output folder is filled automatically from your input directory "
                    "unless you specify a custom output directory."
                ),
                tr(
                    "'Max. check level' (1–4) lets you stop early after syntax checks (1–2) "
                    "or run full content and cross-message checks (3–4)."
                ),
                tr(
                    "Keep 'Show warnings (-w)' enabled to also catch non-blocking level 4 "
                    "hints such as duplicate same-day EHE items."
                ),
            ),
            tip=tr(
                "If you select a .auf order file directly, py-esol automatically resolves and "
                "validates its companion ESOL payload file."
            ),
        ),
        _TutorialStep(
            step_id="validate",
            menu_title=tr("Validate ESOL & .auf"),
            heading=tr("2. Validating ESOL files & .auf order records"),
            summary=tr(
                "Click 'Validate' to run all configured check levels in an isolated child "
                "process and stream color-coded findings into the log."
            ),
            highlights=(
                tr("Green lines mark passing checks; red lines highlight errors to fix."),
                tr(
                    "Levels 1 and 2 stop progression if syntax or structure breaks, avoiding "
                    "misleading downstream level 3 messages."
                ),
                tr(
                    "When a matching .auf order file exists next to the ESOL file, its delivery "
                    "route and byte/segment counters are verified automatically."
                ),
                tr(
                    "Use 'Copy log' or 'Clear' in the bottom bar to manage terminal output "
                    "during support sessions."
                ),
            ),
            tip=tr(
                "You can keep working in the UI tabs while long batch validations run in the "
                "background."
            ),
        ),
        _TutorialStep(
            step_id="workbench",
            menu_title=tr("Dashboard & Muster 13"),
            heading=tr("3. Inspecting records, recipe tree & Muster 13"),
            summary=tr(
                "After validation completes, py-esol populates interactive inspection views "
                "in tabs 2 and 3 for the first validated file."
            ),
            highlights=(
                tr(
                    "Tab 2 ('Record dashboard & prescription tree') displays financial KPIs, "
                    "record status, and the hierarchical UNB/SLGA/SLLA segment tree."
                ),
                tr(
                    "Click a claim in the dashboard to synchronize both the recipe tree and "
                    "the visual prescription preview."
                ),
                tr(
                    "Tab 3 ('Virtual prescription form (Muster 13/18)') renders front and back "
                    "sides with highlighted validation issues, zoom, and PDF/PNG export."
                ),
            ),
            tip=tr(
                "Double-clicking a claim in the dashboard opens the VKZ correction editor "
                "directly for that prescription."
            ),
        ),
        _TutorialStep(
            step_id="prepare",
            menu_title=tr("Convert, .auf & merge EHE"),
            heading=tr("4. Converting encoding, generating .auf & merging EHE"),
            summary=tr(
                "Prepare draft or vendor files for compliant transmission without manually "
                "editing raw EDIFACT lines."
            ),
            highlights=(
                tr(
                    "'UTF-8 -> ISO' converts UTF-8 drafts into statutory ISO-8859-1 encoding "
                    "required by § 302 SGB V data centers."
                ),
                tr(
                    "'Create .auf' computes exact byte lengths and headers for a companion "
                    "order control file."
                ),
                tr(
                    "'Merge EHE items' combines identical same-day EHE service items into "
                    "aggregated quantities (Rule 1.4.1), saves a cleaned copy, and re-validates."
                ),
            ),
            tip=tr(
                "'Merge EHE items' never overwrites your original file; cleaned copies are "
                "written to your output folder or a 'bereinigt' subfolder."
            ),
        ),
        _TutorialStep(
            step_id="corrections",
            menu_title=tr("Corrections & cover sheets"),
            heading=tr("5. Generating VKZ corrections & cover sheet PDFs"),
            summary=tr(
                "Create compliant follow-up claims, co-payment reclaims, corrective "
                "invoices, and physical prescription cover sheets."
            ),
            highlights=(
                tr(
                    "'Correction / co-payment' supports VKZ 02 (follow-up, including 15-minute "
                    "time-interval quantity-diff mode), VKZ 03 (co-payment reclaim), VKZ 04 "
                    "(corrective invoice), and VKZ 10 (blank prescription resumption)."
                ),
                tr(
                    "Every generated correction file automatically upgrades UNH message versions "
                    "from 20 to 21, updates URI back-references, recalculates BES/GES totals, "
                    "and validates."
                ),
                tr(
                    "'Cover sheet PDF' creates print-ready § 302 Begleitzettel PDFs pre-filled "
                    "with sender, payer IK, and claim counts from your loaded ESOL file."
                ),
            ),
            tip=tr(
                "For VKZ 03 co-payment reclaims, py-esol preserves original exemption "
                "indicators 1 and 5 and sets the GES gross amount to 0,00 (rule 1.3.13.5, "
                "otherwise payer error 30209)."
            ),
        ),
        _TutorialStep(
            step_id="privacy_help",
            menu_title=tr("Anonymization & help"),
            heading=tr("6. Privacy-safe sharing & finding more help"),
            summary=tr(
                "Before pasting ESOL details into support tickets or sending samples to "
                "colleagues, strip sensitive personal data safely."
            ),
            highlights=(
                tr(
                    "'Copy support report' copies a concise plain-text ticket summary after "
                    "prompting for which personal field groups to pseudonymize."
                ),
                tr(
                    "'Export HTML report' writes a formatted, shareable validation report with "
                    "selectable anonymization."
                ),
                tr(
                    "'Anonymous copy of the file' creates a valid pseudonymized ESOL file with "
                    "intact segment structure, counts, and totals."
                ),
                tr(
                    "Need deeper reference material? Open 'Help (F1)' for full rule "
                    "explanations, EDIFACT segment tables, VKZ workflows, and CLI flags."
                ),
            ),
            tip=tr(
                "You can relaunch this Quick Tour anytime via the 'Tour' button in the "
                "top-right toolbar."
            ),
        ),
    ]


class TutorialDialog(tk.Toplevel):
    """Clickable first-run walkthrough dialog explaining py-esol features."""

    def __init__(
        self,
        parent: tk.Misc,
        on_open_help: Callable[[], None] | None = None,
        on_language_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.on_open_help = on_open_help
        self.on_language_changed = on_language_changed

        self.geometry("860x600")
        self.minsize(700, 500)
        top = parent if isinstance(parent, tk.Wm) else parent.winfo_toplevel()
        if isinstance(top, tk.Wm):
            self.transient(top)

        self.is_fullscreen: bool = False
        self._saved_geometry: str = "860x600"
        self.language_changed: bool = False
        self.current_step_index: int = 0
        self.visited_steps: set[int] = {0}
        self._step_buttons: list[ttk.Button] = []

        self.dont_show_again_var = tk.BooleanVar(value=True)

        self.bind("<F11>", lambda _e: self._toggle_fullscreen())
        self.bind("<Escape>", lambda _e: self._on_escape())
        self.bind("<Left>", lambda _e: self._prev_step())
        self.bind("<Right>", lambda _e: self._next_step())
        self.protocol("WM_DELETE_WINDOW", self._finish_and_close)

        self._build_ui()
        self._render_all()

    def _build_ui(self) -> None:
        theme_manager.apply_theme(self)

        outer = ttk.Frame(self, padding=14)
        outer.pack(fill="both", expand=True)
        self._outer = outer

        # Top header bar
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 10))

        title_col = ttk.Frame(header)
        title_col.pack(side="left", fill="x", expand=True)

        self.lbl_dialog_heading = ttk.Label(
            title_col, text="", font=("Segoe UI", 13, "bold"), anchor="w"
        )
        self.lbl_dialog_heading.pack(anchor="w")

        self.lbl_step_counter = ttk.Label(title_col, text="", font=("Segoe UI", 9), anchor="w")
        self.lbl_step_counter.pack(anchor="w", pady=(2, 0))

        ctrl_col = ttk.Frame(header)
        ctrl_col.pack(side="right", anchor="ne")

        self.btn_fullscreen = ttk.Button(ctrl_col, text="", command=self._toggle_fullscreen)
        self.btn_fullscreen.pack(side="left", padx=(0, 6))

        self.btn_lang = ttk.Button(ctrl_col, text="", command=self._toggle_language)
        self.btn_lang.pack(side="left")

        # Main two-pane area: clickable step menu (left) + step content (right)
        body = ttk.Frame(outer)
        body.pack(fill="both", expand=True)

        self.menu_frame = ttk.LabelFrame(body, text="", padding=8)
        self.menu_frame.pack(side="left", fill="y", padx=(0, 12))

        self.content_frame = ttk.LabelFrame(body, text="", padding=14)
        self.content_frame.pack(side="left", fill="both", expand=True)

        self.lbl_step_title = ttk.Label(
            self.content_frame,
            text="",
            font=("Segoe UI", 12, "bold"),
            wraplength=520,
            justify="left",
            anchor="w",
        )
        self.lbl_step_title.pack(anchor="w", pady=(0, 8))

        self.lbl_step_summary = ttk.Label(
            self.content_frame,
            text="",
            font=("Segoe UI", 10),
            wraplength=520,
            justify="left",
            anchor="w",
        )
        self.lbl_step_summary.pack(anchor="w", pady=(0, 10))

        self.highlights_box = ttk.Frame(self.content_frame)
        self.highlights_box.pack(fill="both", expand=True)

        self.tip_frame = ttk.LabelFrame(self.content_frame, text="", padding=10)
        self.tip_frame.pack(fill="x", side="bottom", pady=(10, 0))

        self.lbl_tip = ttk.Label(
            self.tip_frame,
            text="",
            font=("Segoe UI", 9),
            wraplength=500,
            justify="left",
            anchor="w",
        )
        self.lbl_tip.pack(fill="x", anchor="w")

        # Dynamic text wrapping on resize
        self.content_frame.bind("<Configure>", self._on_content_resize)

        # Footer controls
        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(12, 0))

        self.chk_dont_show = ttk.Checkbutton(
            footer,
            text="",
            variable=self.dont_show_again_var,
        )
        self.chk_dont_show.pack(side="left")

        nav_box = ttk.Frame(footer)
        nav_box.pack(side="right")

        self.btn_open_help = ttk.Button(nav_box, text="", command=self._open_help_from_tutorial)
        self.btn_open_help.pack(side="left", padx=(0, 8))

        self.btn_prev = ttk.Button(nav_box, text="", command=self._prev_step)
        self.btn_prev.pack(side="left", padx=(0, 6))

        self.btn_next = ttk.Button(
            nav_box, text="", style="Accent.TButton", command=self._next_step
        )
        self.btn_next.pack(side="left")

    def _on_content_resize(self, event: tk.Event[Any]) -> None:
        wrap = max(280, event.width - 42)
        self.lbl_step_title.config(wraplength=wrap)
        self.lbl_step_summary.config(wraplength=wrap)
        self.lbl_tip.config(wraplength=max(260, wrap - 16))
        for child in self.highlights_box.winfo_children():
            if isinstance(child, ttk.Label):
                child.config(wraplength=wrap - 12)

    def _toggle_fullscreen(self) -> None:
        """Toggle between fullscreen and windowed mode."""
        self.is_fullscreen = not self.is_fullscreen
        if self.is_fullscreen:
            self._saved_geometry = self.geometry()
            with contextlib.suppress(tk.TclError):
                self.attributes("-fullscreen", True)
        else:
            with contextlib.suppress(tk.TclError):
                self.attributes("-fullscreen", False)
            self.geometry(self._saved_geometry)
        self._update_fullscreen_label()

    def _update_fullscreen_label(self) -> None:
        if self.is_fullscreen:
            self.btn_fullscreen.config(text=tr("Window mode (F11)"))
        else:
            self.btn_fullscreen.config(text=tr("Full screen (F11)"))

    def _on_escape(self) -> None:
        if self.is_fullscreen:
            self._toggle_fullscreen()
        else:
            self._finish_and_close()

    def _toggle_language(self) -> None:
        new_lang = "en" if i18n.get_language() == "de" else "de"
        i18n.set_language(new_lang, persist=True)
        self.language_changed = True
        self._render_all()

    def _render_all(self) -> None:
        steps = _get_tutorial_steps()
        total = len(steps)
        self.current_step_index = max(0, min(self.current_step_index, total - 1))
        self.visited_steps.add(self.current_step_index)
        step = steps[self.current_step_index]

        colors = theme_manager.get_theme_colors()

        self.title(tr("Quick Tour — py-esol"))
        self.lbl_dialog_heading.config(
            text=tr("Quick Tour — py-esol"), foreground=colors["log_header"]
        )
        self.lbl_step_counter.config(
            text=tr("Step {current} of {total}: {title}").format(
                current=self.current_step_index + 1,
                total=total,
                title=step.menu_title,
            ),
            foreground=colors["fg_subdued"],
        )

        other_lang = "en" if i18n.get_language() == "de" else "de"
        self.btn_lang.config(text=f"{other_lang.upper()}: {i18n.LANGUAGE_NAMES[other_lang]}")
        self._update_fullscreen_label()

        self.menu_frame.config(text=tr(" Topics "))
        self.content_frame.config(text=f" {step.menu_title} ")
        self.tip_frame.config(text=tr(" Tip "))
        self.chk_dont_show.config(text=tr("Don't show automatically on next startup"))
        self.btn_open_help.config(text=tr("Open detailed help (F1)"))
        self.btn_prev.config(
            text=tr("<- Back"),
            state="disabled" if self.current_step_index == 0 else "normal",
        )
        is_last = self.current_step_index == total - 1
        self.btn_next.config(text=tr("Finish") if is_last else tr("Next ->"))

        # Rebuild clickable sidebar step menu
        for btn in self._step_buttons:
            btn.destroy()
        self._step_buttons.clear()

        for idx, item in enumerate(steps):
            prefix = "✓ " if idx in self.visited_steps else f"{idx + 1}. "
            style_name = "Accent.TButton" if idx == self.current_step_index else "TButton"
            btn = ttk.Button(
                self.menu_frame,
                text=f"{prefix}{item.menu_title}",
                style=style_name,
                width=26,
                command=self._make_step_command(idx),
            )
            btn.pack(fill="x", pady=2)
            self._step_buttons.append(btn)

        # Render active step content
        self.lbl_step_title.config(text=step.heading, foreground=colors["fg"])
        self.lbl_step_summary.config(text=step.summary, foreground=colors["fg"])

        for child in self.highlights_box.winfo_children():
            child.destroy()

        wrap = max(320, self.content_frame.winfo_width() - 54)
        for bullet_text in step.highlights:
            lbl = ttk.Label(
                self.highlights_box,
                text=f"• {bullet_text}",
                font=("Segoe UI", 9),
                foreground=colors["fg"],
                wraplength=wrap,
                justify="left",
                anchor="w",
            )
            lbl.pack(fill="x", anchor="w", pady=4)

        self.lbl_tip.config(text=step.tip, foreground=colors["log_ok"])

    def _make_step_command(self, index: int) -> Callable[[], None]:
        return lambda: self._select_step(index)

    def _select_step(self, index: int) -> None:
        self.current_step_index = index
        self._render_all()

    def _prev_step(self) -> None:
        if self.current_step_index > 0:
            self.current_step_index -= 1
            self._render_all()

    def _next_step(self) -> None:
        steps = _get_tutorial_steps()
        if self.current_step_index < len(steps) - 1:
            self.current_step_index += 1
            self._render_all()
        else:
            self._finish_and_close()

    def _open_help_from_tutorial(self) -> None:
        open_help = self.on_open_help
        self._finish_and_close()
        if open_help is not None:
            open_help()

    def _finish_and_close(self) -> None:
        set_tutorial_completed(bool(self.dont_show_again_var.get()))
        callback = self.on_language_changed if self.language_changed else None
        self.destroy()
        if callback is not None:
            callback()
