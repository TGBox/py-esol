from __future__ import annotations

import os
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path, PurePosixPath
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Any

from py_esol import i18n
from py_esol import theme as theme_manager
from py_esol.cli.dispatcher import (
    build_gui_argv,
    build_gui_restart_env,
    build_subcommand_argv,
)
from py_esol.core import anonymizer
from py_esol.core.correction import parse_esol_records_summary, read_esol_file_text
from py_esol.core.order_record import find_order_file
from py_esol.core.support import generate_html_report, generate_ticket_summary
from py_esol.gui.anonymization_dialog import ask_anonymization
from py_esol.gui.cover_sheet_dialog import CoverSheetDialog
from py_esol.gui.help_dialog import HelpDialog
from py_esol.gui.muster13_preview import Muster13PreviewFrame
from py_esol.gui.recipe_tree import RecipeTreeFrame
from py_esol.gui.record_dashboard import RecordDashboardFrame
from py_esol.gui.tutorial_dialog import TutorialDialog, should_show_first_run_tutorial
from py_esol.i18n import tr


def _iter_dir_esol_files(directory: Path, *, skip_cleaned: bool = False) -> list[str]:
    """Recursively collect candidate ESOL payload files inside ``directory``."""
    result: list[str] = []
    for entry in sorted(directory.iterdir()):
        if entry.is_dir():
            if skip_cleaned and entry.name == "bereinigt":
                continue
            result.extend(_iter_dir_esol_files(entry, skip_cleaned=skip_cleaned))
        elif (
            entry.is_file()
            and not entry.name.startswith(".")
            and not entry.name.endswith((".txt", ".auf"))
        ):
            result.append(str(entry))
    return result


class EsolValidatorGUI(tk.Tk):
    def __init__(self) -> None:
        super().__init__()

        self.title(tr("ESOL File Validator & Support Dashboard"))
        self.geometry("1100x820")
        self.minsize(900, 700)

        self.user_selected_out_dir: bool = False
        self.last_records_summary: list[dict[str, Any]] = []
        self.last_validation_errors: list[str] = []
        self.last_processed_file: str | None = None

        self.is_fullscreen: bool = False
        self._saved_geometry: str = "1100x820"
        self._startup_lang: str = i18n.get_language()
        self._tutorial_dialog: TutorialDialog | None = None
        self._help_dialog: HelpDialog | None = None

        # Keyboard shortcuts for fullscreen mode and help
        self.bind("<F1>", lambda _e: self._open_help())
        self.bind("<F11>", lambda e: self._toggle_fullscreen())
        self.bind("<Escape>", lambda e: self._exit_fullscreen())

        self._setup_ui()
        self._apply_theme()

        if should_show_first_run_tutorial():
            self.after(250, self._maybe_show_first_run_tutorial)

    def _setup_ui(self) -> None:
        # Top frame: file selection & settings
        top_frame = ttk.LabelFrame(self, text=tr(" Input & options "), padding=10)
        top_frame.pack(fill="x", padx=10, pady=10)

        # Row 1: File selection
        ttk.Label(top_frame, text=tr("Path / file(s):")).grid(row=0, column=0, sticky="w", pady=5)

        self.path_entry = ttk.Entry(top_frame, width=50)
        self.path_entry.grid(row=0, column=1, columnspan=2, sticky="ew", padx=5, pady=5)

        btn_files = ttk.Button(top_frame, text=tr("Choose file(s)"), command=self._select_files)
        btn_files.grid(row=0, column=3, padx=2, pady=5)

        btn_dir = ttk.Button(top_frame, text=tr("Choose folder"), command=self._select_directory)
        btn_dir.grid(row=0, column=4, padx=2, pady=5)

        # Row 2: Output folder (optional)
        ttk.Label(top_frame, text=tr("Output folder (opt.):")).grid(
            row=1, column=0, sticky="w", pady=5
        )

        self.out_dir_entry = ttk.Entry(top_frame, width=50)
        self.out_dir_entry.grid(row=1, column=1, columnspan=2, sticky="ew", padx=5, pady=5)
        self.out_dir_entry.bind("<KeyRelease>", self._on_out_dir_key_release)

        btn_out_dir = ttk.Button(
            top_frame, text=tr("Choose output folder"), command=self._select_out_directory
        )
        btn_out_dir.grid(row=1, column=3, columnspan=2, sticky="ew", padx=2, pady=5)

        # Row 3: Options & view controls (fullscreen / theme)
        ttk.Label(top_frame, text=tr("Max. check level:")).grid(row=2, column=0, sticky="w", pady=5)

        self.level_var = tk.IntVar(value=4)
        level_spin = ttk.Spinbox(top_frame, from_=1, to=4, textvariable=self.level_var, width=5)
        level_spin.grid(row=2, column=1, sticky="w", padx=5, pady=5)

        self.warnings_var = tk.BooleanVar(value=True)
        chk_warnings = ttk.Checkbutton(
            top_frame, text=tr("Show warnings (-w)"), variable=self.warnings_var
        )
        chk_warnings.grid(row=2, column=2, sticky="w", padx=5, pady=5)

        view_btn_box = ttk.Frame(top_frame)
        view_btn_box.grid(row=2, column=3, columnspan=2, sticky="e", padx=2, pady=5)

        self.btn_tutorial = ttk.Button(view_btn_box, text=tr("▶ Tour"), command=self._open_tutorial)
        self.btn_tutorial.pack(side="left", padx=2)

        self.btn_help = ttk.Button(view_btn_box, text=tr("? Help (F1)"), command=self._open_help)
        self.btn_help.pack(side="left", padx=2)

        self.btn_fullscreen = ttk.Button(
            view_btn_box, text=tr("⛶ Full screen (F11)"), command=self._toggle_fullscreen
        )
        self.btn_fullscreen.pack(side="left", padx=2)

        self.btn_theme = ttk.Button(
            view_btn_box, text=tr("🌙 Dark Mode"), command=self._toggle_theme
        )
        self.btn_theme.pack(side="left", padx=2)

        # Language switch: always display the OTHER language so users who do not
        # understand the active language can still find the toggle.
        other_lang = "en" if i18n.get_language() == "de" else "de"
        self.btn_lang = ttk.Button(
            view_btn_box,
            text=f"🌐 {i18n.LANGUAGE_NAMES[other_lang]}",
            command=self._toggle_language,
        )
        self.btn_lang.pack(side="left", padx=2)

        # Grid weight for responsive window resizing
        top_frame.columnconfigure(1, weight=1)

        # Row 4: Action button groups
        btn_frame = ttk.Frame(top_frame)
        btn_frame.grid(row=3, column=0, columnspan=5, sticky="ew", pady=10)

        # Group 1: Validation (Primary Action)
        self.btn_run = ttk.Button(
            btn_frame, text=tr("▶ Validate"), style="Accent.TButton", command=self._start_validation
        )
        self.btn_run.pack(side="left", fill="x", expand=True, padx=2)

        sep1 = ttk.Separator(btn_frame, orient="vertical")
        sep1.pack(side="left", fill="y", padx=6, pady=2)

        # Group 2: File conversion & cleanup
        self.btn_convert = ttk.Button(
            btn_frame, text=tr("🔄 UTF-8 ➔ ISO"), command=self._start_conversion
        )
        self.btn_convert.pack(side="left", fill="x", expand=True, padx=2)

        self.btn_auf = ttk.Button(
            btn_frame, text=tr("📄 Create .auf"), command=self._start_generate_auf
        )
        self.btn_auf.pack(side="left", fill="x", expand=True, padx=2)

        self.btn_ehe = ttk.Button(
            btn_frame, text=tr("🧩 Merge EHE items"), command=self._start_merge_ehe
        )
        self.btn_ehe.pack(side="left", fill="x", expand=True, padx=2)

        sep2 = ttk.Separator(btn_frame, orient="vertical")
        sep2.pack(side="left", fill="y", padx=6, pady=2)

        # Group 3: Correction billing & cover sheets
        self.btn_correction = ttk.Button(
            btn_frame, text=tr("🛠️ Correction / co-payment"), command=self._start_correction_dialog
        )
        self.btn_correction.pack(side="left", fill="x", expand=True, padx=2)

        self.btn_cover_sheet = ttk.Button(
            btn_frame, text=tr("📄 Cover sheet PDF"), command=self._start_cover_sheet_dialog
        )
        self.btn_cover_sheet.pack(side="left", fill="x", expand=True, padx=2)

        # Progress bar (indeterminate)
        self.progress = ttk.Progressbar(top_frame, mode="indeterminate")

        # Main Tabbed Notebook Container
        self.main_notebook = ttk.Notebook(self)
        self.main_notebook.pack(fill="both", expand=True, padx=10, pady=(0, 5))

        # Tab 1: Validation log & output
        self.tab_log = ttk.Frame(self.main_notebook, padding=5)
        self.main_notebook.add(self.tab_log, text=tr(" 📋 Validation & log "))

        self.log_text = ScrolledText(self.tab_log, wrap="word", font=("Consolas", 10))
        self.log_text.pack(fill="both", expand=True)

        # Tab 2: Record dashboard & prescription tree (Master-Detail Split)
        self.tab_dashboard = ttk.Frame(self.main_notebook, padding=5)
        self.main_notebook.add(
            self.tab_dashboard, text=tr(" 📊 Record dashboard & prescription tree ")
        )

        dash_paned = ttk.PanedWindow(self.tab_dashboard, orient="vertical")
        dash_paned.pack(fill="both", expand=True)

        self.dashboard_view = RecordDashboardFrame(
            dash_paned,
            on_select_record_cb=self._on_dashboard_record_selected,
            on_open_editor_cb=self._open_editor_for_record,
        )
        dash_paned.add(self.dashboard_view, weight=3)

        self.recipe_tree_view = RecipeTreeFrame(dash_paned)
        dash_paned.add(self.recipe_tree_view, weight=2)

        # Tab 3: Virtual prescription form (Muster 13/18)
        self.tab_muster13 = ttk.Frame(self.main_notebook, padding=5)
        self.main_notebook.add(
            self.tab_muster13, text=tr(" 📜 Virtual prescription form (Muster 13/18) ")
        )

        self.muster13_view = Muster13PreviewFrame(self.tab_muster13)
        self.muster13_view.pack(fill="both", expand=True)

        # Footer Action Toolbar
        footer_frame = ttk.Frame(self, padding=(10, 5))
        footer_frame.pack(fill="x", side="bottom")

        btn_ticket = ttk.Button(
            footer_frame, text=tr("📋 Copy support report"), command=self._copy_ticket_summary
        )
        btn_ticket.pack(side="left", padx=3)

        btn_html = ttk.Button(
            footer_frame, text=tr("🌐 Export HTML report"), command=self._export_html_report
        )
        btn_html.pack(side="left", padx=3)

        btn_anonym = ttk.Button(
            footer_frame,
            text=tr("🕶 Anonymous copy of the file"),
            command=self._export_anonymous_file,
        )
        btn_anonym.pack(side="left", padx=3)

        btn_copy_log = ttk.Button(
            footer_frame, text=tr("📋 Copy log"), command=self._copy_to_clipboard
        )
        btn_copy_log.pack(side="right", padx=3)

        btn_clear = ttk.Button(footer_frame, text=tr("Clear"), command=self._clear_log)
        btn_clear.pack(side="right", padx=3)

    def _toggle_fullscreen(self) -> None:
        """Toggles between fullscreen and windowed mode (User rule requirement)."""
        self.is_fullscreen = not self.is_fullscreen
        if self.is_fullscreen:
            self._saved_geometry = self.geometry()
            self.attributes("-fullscreen", True)
            if hasattr(self, "btn_fullscreen"):
                self.btn_fullscreen.config(text=tr("🗗 Window mode (F11)"))
        else:
            self.attributes("-fullscreen", False)
            self.geometry(self._saved_geometry)
            if hasattr(self, "btn_fullscreen"):
                self.btn_fullscreen.config(text=tr("⛶ Full screen (F11)"))

    def _exit_fullscreen(self) -> None:
        """Exits fullscreen mode when pressing Escape."""
        if self.is_fullscreen:
            self._toggle_fullscreen()

    def _toggle_language(self) -> None:
        """Switch language, persist selection, and restart on confirmation."""
        new_lang = "en" if i18n.get_language() == "de" else "de"
        i18n.set_language(new_lang)
        # Bilingual prompt because the UI is still running in the previous language.
        if messagebox.askyesno(
            "Sprache / Language",
            "Die Sprache wird nach einem Neustart aktiv. Jetzt neu starten?\n\n"
            "The new language takes effect after a restart. Restart now?",
        ):
            self._restart_app()

    def _restart_app(self) -> None:
        subprocess.Popen(
            build_gui_argv(),
            env=build_gui_restart_env(),
            close_fds=True,
        )
        self.destroy()

    def _maybe_show_first_run_tutorial(self) -> None:
        if should_show_first_run_tutorial():
            self._open_tutorial()

    def _open_tutorial(self) -> None:
        if self._tutorial_dialog is not None and self._tutorial_dialog.winfo_exists():
            self._tutorial_dialog.lift()
            self._tutorial_dialog.focus_set()
            return
        self._tutorial_dialog = TutorialDialog(
            self,
            on_open_help=self._open_help,
            on_language_changed=self._on_dialog_language_changed,
        )

    def _open_help(self, topic_id: str | None = None) -> None:
        if self._help_dialog is not None and self._help_dialog.winfo_exists():
            if topic_id is not None:
                self._help_dialog.select_topic(topic_id)
            self._help_dialog.lift()
            self._help_dialog.focus_set()
            return
        self._help_dialog = HelpDialog(
            self,
            on_open_tutorial=self._open_tutorial,
            on_language_changed=self._on_dialog_language_changed,
            initial_topic_id=topic_id,
        )

    def _on_dialog_language_changed(self) -> None:
        current = i18n.get_language()
        other_lang = "en" if current == "de" else "de"
        self.btn_lang.config(text=f"🌐 {i18n.LANGUAGE_NAMES[other_lang]}")
        if current != self._startup_lang and messagebox.askyesno(
            "Sprache / Language",
            "Die Sprache wird nach einem Neustart im Hauptfenster aktiv. Jetzt neu starten?\n\n"
            "The new language takes effect in the main window after a restart. Restart now?",
        ):
            self._restart_app()

    def _toggle_theme(self) -> None:
        current = theme_manager.get_current_theme()
        new_mode = "light" if current == "dark" else "dark"
        theme_manager.set_current_theme(new_mode)
        self._apply_theme()

    def _apply_theme(self) -> None:
        mode = theme_manager.apply_theme(self)
        colors = theme_manager.get_theme_colors(mode)

        if mode == "dark":
            self.btn_theme.config(text=tr("☀️ Light Mode"))
        else:
            self.btn_theme.config(text=tr("🌙 Dark Mode"))

        self.log_text.config(
            bg=colors["log_bg"],
            fg=colors["log_fg"],
            insertbackground=colors["log_fg"],
        )
        self.log_text.tag_config("ERROR", foreground=colors["log_error"])
        self.log_text.tag_config("OK", foreground=colors["log_ok"])
        self.log_text.tag_config(
            "HEADER", foreground=colors["log_header"], font=("Consolas", 10, "bold")
        )

        if hasattr(self, "dashboard_view"):
            self.dashboard_view.apply_theme(mode)
        if hasattr(self, "muster13_view"):
            self.muster13_view.apply_theme(mode)

    def _on_out_dir_key_release(self, event: tk.Event[Any] | None = None) -> None:
        val = self.out_dir_entry.get().strip()
        self.user_selected_out_dir = bool(val)

    def _select_files(self) -> None:
        files = filedialog.askopenfilenames(
            title=tr("Select ESOL files"), filetypes=[(tr("All files"), "*.*")]
        )
        if files:
            # Join selected paths with semicolons
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, "; ".join(files))
            self.path_entry.xview_moveto(1.0)
            self.path_entry.icursor(tk.END)
            # Automatically set output folder to the first file's directory (if not chosen manually)
            if not self.user_selected_out_dir or not self.out_dir_entry.get().strip():
                first = files[0]
                parent = (
                    PurePosixPath(first).parent
                    if "/" in first and "\\" not in first
                    else Path(first).parent
                )
                source_dir = str(parent)
                if source_dir and source_dir != ".":
                    self.out_dir_entry.delete(0, tk.END)
                    self.out_dir_entry.insert(0, source_dir)
                    self.out_dir_entry.xview_moveto(1.0)
                    self.out_dir_entry.icursor(tk.END)

    def _select_directory(self) -> None:
        directory = filedialog.askdirectory(title=tr("Select batch folder"))
        if directory:
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, directory)
            self.path_entry.xview_moveto(1.0)
            self.path_entry.icursor(tk.END)
            # Automatically set output folder to the selected source folder (if not chosen manually)
            if not self.user_selected_out_dir or not self.out_dir_entry.get().strip():
                self.out_dir_entry.delete(0, tk.END)
                self.out_dir_entry.insert(0, directory)
                self.out_dir_entry.xview_moveto(1.0)
                self.out_dir_entry.icursor(tk.END)

    def _select_out_directory(self) -> None:
        directory = filedialog.askdirectory(title=tr("Select output folder"))
        if directory:
            self.out_dir_entry.delete(0, tk.END)
            self.out_dir_entry.insert(0, directory)
            self.out_dir_entry.xview_moveto(1.0)
            self.out_dir_entry.icursor(tk.END)
            self.user_selected_out_dir = True

    def _clear_log(self) -> None:
        self.log_text.delete("1.0", tk.END)

    def _copy_to_clipboard(self) -> None:
        content = self.log_text.get("1.0", tk.END)
        self.clipboard_clear()
        self.clipboard_append(content)
        messagebox.showinfo(tr("Success"), tr("Results were copied to the clipboard!"))

    def _set_buttons_state(self, state: str) -> None:
        self.btn_run.config(state=state)
        self.btn_convert.config(state=state)
        self.btn_auf.config(state=state)
        self.btn_ehe.config(state=state)
        self.btn_correction.config(state=state)
        self.btn_cover_sheet.config(state=state)

    def _start_validation(self) -> None:
        raw_path = self.path_entry.get().strip()

        if not raw_path:
            messagebox.showwarning(tr("Error"), tr("Please select a file or a folder!"))
            return

        self._set_buttons_state("disabled")
        self.progress.grid(row=3, column=0, columnspan=5, sticky="ew", pady=2)
        self.progress.start(10)
        self._clear_log()

        # Run in background thread to keep the GUI responsive
        threading.Thread(target=self._run_process, args=(raw_path,), daemon=True).start()

    def _start_conversion(self) -> None:
        raw_path = self.path_entry.get().strip()

        if not raw_path:
            messagebox.showwarning(tr("Error"), tr("Please select a file or a folder!"))
            return

        self._set_buttons_state("disabled")
        self.progress.grid(row=3, column=0, columnspan=5, sticky="ew", pady=2)
        self.progress.start(10)
        self._clear_log()

        threading.Thread(target=self._run_conversion_process, args=(raw_path,), daemon=True).start()

    def _start_generate_auf(self) -> None:
        raw_path = self.path_entry.get().strip()

        if not raw_path:
            messagebox.showwarning(tr("Error"), tr("Please select a file or a folder!"))
            return

        self._set_buttons_state("disabled")
        self.progress.grid(row=3, column=0, columnspan=5, sticky="ew", pady=2)
        self.progress.start(10)
        self._clear_log()

        threading.Thread(
            target=self._run_generate_auf_process, args=(raw_path,), daemon=True
        ).start()

    def _start_merge_ehe(self) -> None:
        raw_path = self.path_entry.get().strip()

        if not raw_path:
            messagebox.showwarning(tr("Error"), tr("Please select a file or a folder!"))
            return

        self._set_buttons_state("disabled")
        self.progress.grid(row=3, column=0, columnspan=5, sticky="ew", pady=2)
        self.progress.start(10)
        self._clear_log()

        threading.Thread(target=self._run_ehe_process, args=(raw_path,), daemon=True).start()

    @staticmethod
    def _collect_esol_files(
        path_input: str, *, skip_cleaned: bool = False, resolve_auf: bool = False
    ) -> list[str]:
        collected: list[str] = []
        for raw in (p.strip() for p in path_input.split(";") if p.strip()):
            path = Path(raw)
            if path.is_dir():
                collected.extend(_iter_dir_esol_files(path, skip_cleaned=skip_cleaned))
            elif path.is_file():
                if resolve_auf and raw.lower().endswith(".auf"):
                    payload = Path(raw[:-4])
                    if payload.is_file() and str(payload) not in collected:
                        collected.append(str(payload))
                elif (
                    resolve_auf
                    and not raw.endswith(".txt")
                    or not resolve_auf
                    and not raw.endswith((".txt", ".auf"))
                ):
                    collected.append(raw)
        return collected

    @staticmethod
    def _first_esol_file(raw_path: str) -> str | None:
        for raw in (p.strip() for p in raw_path.split(";") if p.strip()):
            path = Path(raw)
            if path.is_file():
                return raw
            if path.is_dir():
                found = _iter_dir_esol_files(path)
                if found:
                    return found[0]
        return None

    def _run_ehe_process(self, path_input: str) -> None:
        """Merge identical EHE items on the same date (Rule 1.4.1) and re-validate.

        The original file remains untouched; the cleaned copy is written to the
        output directory or the "bereinigt" subdirectory.
        """
        from py_esol.core.ehe_merger import target_path

        try:
            files = self._collect_esol_files(path_input, skip_cleaned=True)

            if not files:
                self._append_log(tr("No ESOL files found.\n"), tag="ERROR")
                return

            self._append_log(
                tr("Merging identical EHE items in {n_files} file(s)...\n\n").format(
                    n_files=len(files)
                ),
                tag="HEADER",
            )
            out_dir = self.out_dir_entry.get().strip()

            for file_path in files:
                args = [file_path]
                if out_dir:
                    args.extend(["--out-dir", out_dir])
                cmd = build_subcommand_argv("merge-ehe", *args)

                self._append_log(
                    tr("=== Merge EHE items: {name} ===\n").format(name=Path(file_path).name),
                    tag="HEADER",
                )
                start = time.time()
                self._execute_cmd(cmd)

                # Only re-validate if this run actually wrote a fresh file, not an older copy.
                target = target_path(Path(file_path), Path(out_dir) if out_dir else None)
                if target.is_file() and target.stat().st_mtime >= start - 1:
                    self._append_log(tr("\nRe-validation of the cleaned file:\n"), tag="HEADER")
                    val_args = [str(target), f"--level={self.level_var.get()}"]
                    if self.warnings_var.get():
                        val_args.append("--warnings")
                    self._execute_cmd(build_subcommand_argv("validate", *val_args))
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _start_correction_dialog(self) -> None:
        self._open_correction_dialog(default_vk="02")

    def _open_correction_dialog(self, default_vk: str) -> None:
        raw_path = self.path_entry.get().strip()
        if not raw_path:
            messagebox.showwarning(tr("Error"), tr("Please select a file!"))
            return

        # Take first file if multiple selected
        first_file = self._first_esol_file(raw_path)

        if not first_file:
            messagebox.showwarning(tr("Error"), tr("No valid ESOL file found."))
            return

        from py_esol.gui.correction_dialog import CorrectionSelectionDialog

        def on_generated(generated_path: str) -> None:
            self._clear_log()
            self._append_log(
                tr("=== Correction file generated: {name} ===\n").format(
                    name=Path(generated_path).name
                ),
                tag="HEADER",
            )
            self._append_log(
                tr("Path: {generated_path}\n\n").format(generated_path=generated_path), tag="OK"
            )
            # Automatically validate generated file
            val_args = [generated_path, f"--level={self.level_var.get()}"]
            if self.warnings_var.get():
                val_args.append("--warnings")
            self._append_log(tr("=== Validation of the generated file ===\n"), tag="HEADER")
            self._execute_cmd(build_subcommand_argv("validate", *val_args))

        out_dir = self.out_dir_entry.get().strip() or None
        CorrectionSelectionDialog(
            self,
            file_path=first_file,
            default_vk=default_vk,
            output_dir=out_dir,
            on_complete_callback=on_generated,
        )

    def _start_cover_sheet_dialog(self) -> None:
        raw_path = self.path_entry.get().strip()
        first_file = self._first_esol_file(raw_path) if raw_path else None

        CoverSheetDialog(self, esol_file_path=first_file)

    def _run_process(self, path_input: str) -> None:
        try:
            files_to_validate = self._collect_esol_files(path_input, resolve_auf=True)

            if not files_to_validate:
                self._append_log(tr("No valid ESOL files found for validation.\n"), tag="ERROR")
                return

            self._append_log(
                tr("Starting validation of {n_files_to_validate} file(s)...\n\n").format(
                    n_files_to_validate=len(files_to_validate)
                ),
                tag="HEADER",
            )

            for file_path in files_to_validate:
                val_args = [file_path, f"--level={self.level_var.get()}"]
                if self.warnings_var.get():
                    val_args.append("--warnings")
                cmd = build_subcommand_argv("validate", *val_args)

                self._append_log(
                    tr("=== File: {name} ===\n").format(name=Path(file_path).name),
                    tag="HEADER",
                )
                self._execute_cmd(cmd)

                # If an accompanying .auf order record exists, validate it as well:
                # errors there cause rejection before payload inspection.
                if find_order_file(Path(file_path)):
                    self._append_log(
                        tr("\n--- Order record and delivery route ---\n"), tag="HEADER"
                    )
                    self._execute_cmd(build_subcommand_argv("check-auf", file_path))
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _run_conversion_process(self, path_input: str) -> None:
        try:
            files_to_convert = self._collect_esol_files(path_input)

            if not files_to_convert:
                self._append_log(tr("No files found for conversion.\n"), tag="ERROR")
                return

            self._append_log(
                tr(
                    "Starting conversion of {n_files_to_convert} file(s) to ISO-8859-1...\n\n"
                ).format(n_files_to_convert=len(files_to_convert)),
                tag="HEADER",
            )

            out_dir = self.out_dir_entry.get().strip()

            for file_path in files_to_convert:
                args = [file_path]
                if out_dir:
                    args.extend(["--out-dir", out_dir])
                cmd = build_subcommand_argv("convert", *args)

                self._append_log(
                    tr("=== Converting: {name} ===\n").format(name=Path(file_path).name),
                    tag="HEADER",
                )
                self._execute_cmd(cmd)
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _run_generate_auf_process(self, path_input: str) -> None:
        try:
            files_to_process = self._collect_esol_files(path_input)

            if not files_to_process:
                self._append_log(tr("No ESOL files found for creating order files.\n"), tag="ERROR")
                return

            self._append_log(
                tr("Creating order files (.auf) for {n_files_to_process} file(s)...\n\n").format(
                    n_files_to_process=len(files_to_process)
                ),
                tag="HEADER",
            )

            out_dir = self.out_dir_entry.get().strip()

            for file_path in files_to_process:
                args = [file_path]
                if out_dir:
                    args.extend(["--out-dir", out_dir])
                cmd = build_subcommand_argv("generate-auf", *args)

                self._append_log(
                    tr("=== Generating .auf: {name} ===\n").format(name=Path(file_path).name),
                    tag="HEADER",
                )
                self._execute_cmd(cmd)
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _run_correction_process(self, target_vk: str, path_input: str) -> None:
        try:
            files_to_process = self._collect_esol_files(path_input)

            if not files_to_process:
                self._append_log(
                    tr("No ESOL files found for generating corrections.\n"), tag="ERROR"
                )
                return

            label = (
                "Zuzahlungsforderung (VKZ 03)"
                if target_vk == "03"
                else "Korrekturrechnung (VKZ 04)"
            )
            self._append_log(
                tr("Creating {label} for {n_files_to_process} file(s)...\n\n").format(
                    label=label, n_files_to_process=len(files_to_process)
                ),
                tag="HEADER",
            )

            out_dir = self.out_dir_entry.get().strip()

            for file_path in files_to_process:
                args = [file_path, f"--type={target_vk}"]
                if out_dir:
                    args.extend(["--out-dir", out_dir])
                cmd = build_subcommand_argv("generate-correction", *args)

                self._append_log(
                    tr("=== Generating VKZ {target_vk}: {name} ===\n").format(
                        target_vk=target_vk, name=Path(file_path).name
                    ),
                    tag="HEADER",
                )
                self._execute_cmd(cmd)
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _execute_cmd(self, cmd: list[str]) -> None:
        # PYTHONIOENCODING enforces UTF-8 on child stdout/stderr for the GUI
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        # Run CLI tools in the same language as the GUI
        env["PYESOL_LANG"] = i18n.get_language()

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )

        if proc.stdout:
            for line in proc.stdout:
                tag: str | None = None
                if (
                    "FEHLER" in line
                    or "UNGÜLTIG" in line
                    or "PARSE-FEHLER" in line
                    or "ERROR" in line
                    or "INVALID" in line
                ):
                    tag = "ERROR"
                elif "GÜLTIG" in line or "VALID" in line or "OK" in line:
                    tag = "OK"

                self._append_log(line, tag)

        proc.wait()

    def _append_log(self, text: str, tag: str | None = None) -> None:
        def write() -> None:
            if tag:
                self.log_text.insert(tk.END, text, tag)
            else:
                self.log_text.insert(tk.END, text)
            self.log_text.see(tk.END)

        self.after(0, write)

    def _on_dashboard_record_selected(self, record_nr: str) -> None:
        b = next((x for x in self.last_records_summary if str(x.get("belegnr")) == record_nr), None)
        if b:
            self.muster13_view.load_record(b, self.last_validation_errors)
        self.recipe_tree_view.focus_record(record_nr)

    def _open_editor_for_record(self, record_nr: str) -> None:
        if self.last_processed_file and Path(self.last_processed_file).is_file():
            from py_esol.gui.vkz_correction_editor import VKZCorrectionEditorDialog

            def on_done(out_path: str) -> None:
                self._clear_log()
                self._append_log(
                    tr("=== Correction file generated: {name} ===\n").format(
                        name=Path(out_path).name
                    ),
                    tag="HEADER",
                )
                self._append_log(tr("Path: {out_path}\n\n").format(out_path=out_path), tag="OK")
                self._populate_support_tabs(out_path, [])

            VKZCorrectionEditorDialog(
                parent=self,
                file_path=self.last_processed_file,
                selected_record_nr_list=[record_nr],
                target_vk="02",
                on_complete_callback=on_done,
            )

    def _anonymized_data(
        self, title: str, purpose: str, groups: set[str] | None = None
    ) -> tuple[list[dict[str, Any]], list[str], list[str]] | None:
        """Prompt for anonymization scope and return report data.

        Returns (records, errors, header_lines), or None if cancelled.

        ``groups`` bypasses the dialog for tests and callers that already know
        the desired field groups. Error messages are anonymized too because rules
        quote raw field values in their text.
        """
        if groups is None:
            groups = ask_anonymization(self, title, purpose)
        if groups is None:
            return None

        anon = anonymizer.Anonymizer(groups=groups)
        records = anon.records(self.last_records_summary)
        errors = anon.texts(self.last_validation_errors)
        return records, errors, anon.report()

    def _export_anonymous_file(self) -> None:
        """Write an anonymized copy of the checked ESOL file for sharing."""
        if not self.last_processed_file or not Path(self.last_processed_file).is_file():
            messagebox.showwarning(
                tr("No file"),
                tr("No checked ESOL file is loaded from which a copy could be created."),
            )
            return

        groups = ask_anonymization(
            self,
            tr("Anonymous copy of the ESOL file"),
            tr(
                "The copy keeps structure, counters and totals and can be checked just like "
                "the original. What should be replaced?"
            ),
        )
        if groups is None:
            return
        if not groups:
            messagebox.showinfo(
                tr("Nothing to do"),
                tr(
                    "Without selected field groups the copy would be identical to the original. "
                    "No file was created."
                ),
            )
            return

        from py_esol.core.anonymizer import anonymize_file

        source = Path(self.last_processed_file)
        out_dir = self.out_dir_entry.get().strip()
        target_dir = Path(out_dir) if out_dir and Path(out_dir).is_dir() else source.parent
        target = target_dir / f"{source.name}_anonym"

        try:
            target, anon = anonymize_file(source, target, groups, companion_file=True)
        except Exception as e:
            messagebox.showerror(
                tr("Error"), tr("The anonymous copy could not be created:\n{e}").format(e=e)
            )
            return

        # Re-validate the copy to ensure replacements did not introduce errors.
        from py_esol.core.validator import EsolValidator

        validator = EsolValidator()
        validator.register_default_rules()
        before = validator.validate_string(read_esol_file_text(source))
        after = validator.validate_string(target.read_text(encoding="iso-8859-1"))
        new_errors = {str(e) for e in after.get_errors()} - {str(e) for e in before.get_errors()}

        text = tr("Anonymous copy created:\n\n{target}\n\n{listing}").format(
            target=target, listing="\n".join(anon.report())
        )
        if new_errors:
            # Either a replacement value is invalid, or fixing a level 1/2
            # syntax error unmasked a level 3 error that had been skipped.
            level12_errors = [
                e for e in before.get_errors() if str(e).startswith(("ERROR [1.1", "ERROR [1.2"))
            ]
            text += tr(
                "\n\nThe copy shows errors that the original did not show:\n{listing}"
            ).format(listing="\n".join(sorted(new_errors)[:5]))
            text += (
                tr(
                    "\n\nThe original had errors at level 1/2 — the check stopped there. "
                    "The messages were therefore probably present before, just hidden."
                )
                if level12_errors
                else tr(
                    "\n\nThe original was error-free at level 1/2 — more likely a replacement "
                    "value is to blame. Check the copy before passing it on."
                )
            )
            messagebox.showwarning(tr("Anonymous copy with issues"), text)
        else:
            text += tr("\n\nThe copy must NOT be billed.")
            messagebox.showinfo(tr("Anonymous copy"), text)

    def _copy_ticket_summary(self, groups: set[str] | None = None) -> None:
        data = self._anonymized_data(
            tr("Copy support report"),
            tr(
                "The report goes to the clipboard and from there usually into the ticket system. "
                "What should be replaced?"
            ),
            groups,
        )
        if data is None:
            return
        records, errors, header_lines = data

        file_name = (
            Path(self.last_processed_file).name if self.last_processed_file else tr("ESOL file")
        )
        ticket_text = generate_ticket_summary(
            file_name=file_name,
            validation_errors=errors,
            records_summary=records,
        )
        # Prepend the anonymization header so recipients can distinguish
        # anonymized placeholders from missing data.
        ticket_text = "\n".join(header_lines) + "\n\n" + ticket_text

        self.clipboard_clear()
        self.clipboard_append(ticket_text)
        messagebox.showinfo(
            tr("Support report"),
            tr("The support report was copied to the clipboard.\n\n{listing}").format(
                listing="\n".join(header_lines)
            ),
        )

    def _export_html_report(self, groups: set[str] | None = None) -> None:
        data = self._anonymized_data(
            tr("Export HTML check report"),
            tr("The report is saved as a file and passed on. What should be replaced?"),
            groups,
        )
        if data is None:
            return
        records, errors, header_lines = data

        file_name = (
            Path(self.last_processed_file).name if self.last_processed_file else tr("ESOL file")
        )
        html_content = generate_html_report(
            file_name=file_name,
            validation_errors=errors,
            records_summary=records,
            anonymization_header=header_lines,
        )

        out_dir = self.out_dir_entry.get().strip()
        default_name = f"ESOL_Pruefbericht_{file_name}.html"

        if out_dir and Path(out_dir).is_dir():
            out_path = str(Path(out_dir) / default_name)
        else:
            out_path = filedialog.asksaveasfilename(
                title=tr("Save HTML check report"),
                initialfile=default_name,
                defaultextension=".html",
                filetypes=[(tr("HTML files"), "*.html"), (tr("All files"), "*.*")],
            )

        if out_path:
            Path(out_path).write_text(html_content, encoding="utf-8")
            messagebox.showinfo(
                tr("Export successful"),
                tr("The HTML check report was saved successfully:\n\n{out_path}").format(
                    out_path=out_path
                ),
            )

    def _populate_support_tabs(self, file_path: str, errors: list[str]) -> None:
        if not Path(file_path).is_file():
            return

        try:
            raw_content = read_esol_file_text(Path(file_path))
            records = parse_esol_records_summary(raw_content)

            self.last_processed_file = file_path
            self.last_records_summary = records
            self.last_validation_errors = errors

            # Populate Dashboard
            self.dashboard_view.load_data(records, errors)

            # Populate Recipe Tree
            self.recipe_tree_view.load_tree(raw_content)

            # Populate Muster 13 preview with first Beleg
            if records:
                self.muster13_view.load_record(records[0], errors)
        except Exception as e:
            self._append_log(
                tr("Could not fill support tabs for {file_path}: {e}\n").format(
                    file_path=file_path, e=e
                ),
                tag="ERROR",
            )

    def _finish_process(self) -> None:
        self.progress.stop()
        self.progress.grid_forget()
        self._set_buttons_state("normal")

        # Automatically parse and populate support tabs for the first valid input file
        raw_path = self.path_entry.get().strip()
        if raw_path:
            paths = [p.strip() for p in raw_path.split(";") if p.strip()]
            for p in paths:
                if Path(p).is_file():
                    # Gather errors logged in output text
                    log_content = self.log_text.get("1.0", tk.END)
                    errors = [
                        line.strip()
                        for line in log_content.splitlines()
                        if (
                            "FEHLER" in line
                            or "UNGÜLTIG" in line
                            or "Stufe" in line
                            or "ERROR" in line
                            or "INVALID" in line
                        )
                        and not line.startswith("===")
                    ]
                    self._populate_support_tabs(p, errors)
                    break
