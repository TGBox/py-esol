import os
import subprocess
import sys
import multiprocessing
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Any, Dict, List, Optional

import anonymisierung
import theme_manager
from gui_anonymisierung_dialog import frage_anonymisierung
from gui_beleg_dashboard import BelegDashboardFrame
from gui_begleitzettel_dialog import BegleitzettelDialog
from gui_muster13_preview import Muster13PreviewFrame
from gui_recipe_tree import RecipeTreeFrame
from auftragssatz import finde_auftragssatz
from support_helper import generate_html_report, generate_ticket_summary
from tools.generate_correction import parse_esol_belege_summary, read_esol_file_text
import i18n
from i18n import tr


class EsolValidatorGUI(tk.Tk):

    def __init__(self):
        super().__init__()

        self.title(tr("ESOL Datei-Validator & Support-Dashboard"))
        self.geometry("1100x820")
        self.minsize(900, 700)

        # Pfade zu den Skripten bestimmen
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.validate_script = os.path.join(self.base_dir, "validate.py")
        self.convert_script = os.path.join(self.base_dir, "tools", "convert_utf8_to_iso.py")
        self.generate_auf_script = os.path.join(self.base_dir, "tools", "generate_auf.py")
        self.correction_script = os.path.join(self.base_dir, "tools", "generate_correction.py")
        self.ehe_script = os.path.join(self.base_dir, "tools", "ehe_zusammenfassen.py")
        self.auftragssatz_script = os.path.join(self.base_dir, "tools", "pruefe_auftragssatz.py")

        self.user_selected_out_dir: bool = False
        self.last_belege_summary: List[Dict[str, Any]] = []
        self.last_validation_errors: List[str] = []
        self.last_processed_file: Optional[str] = None

        self.is_fullscreen: bool = False
        self._saved_geometry: str = "1100x820"

        # Keyboard shortcuts for fullscreen mode (User rule: fullscreen as well as windowed mode)
        self.bind("<F11>", lambda e: self._toggle_fullscreen())
        self.bind("<Escape>", lambda e: self._exit_fullscreen())

        self._setup_ui()
        self._apply_theme()

    def _setup_ui(self):
        # Frame oben: Dateiauswahl & Einstellungen
        top_frame = ttk.LabelFrame(self, text=tr(" Eingabe & Optionen "), padding=10)
        top_frame.pack(fill="x", padx=10, pady=10)

        # 1. Zeile: Dateiauswahl
        ttk.Label(top_frame, text=tr("Pfad / Datei(en):")).grid(
            row=0, column=0, sticky="w", pady=5
        )

        self.path_entry = ttk.Entry(top_frame, width=50)
        self.path_entry.grid(
            row=0, column=1, columnspan=2, sticky="ew", padx=5, pady=5
        )

        btn_files = ttk.Button(
            top_frame, text=tr("Datei(en) wählen"), command=self._select_files
        )
        btn_files.grid(row=0, column=3, padx=2, pady=5)

        btn_dir = ttk.Button(
            top_frame, text=tr("Ordner wählen"), command=self._select_directory
        )
        btn_dir.grid(row=0, column=4, padx=2, pady=5)

        # 2. Zeile: Ausgabeordner (Optional)
        ttk.Label(top_frame, text=tr("Ausgabeordner (opt.):")).grid(
            row=1, column=0, sticky="w", pady=5
        )

        self.out_dir_entry = ttk.Entry(top_frame, width=50)
        self.out_dir_entry.grid(
            row=1, column=1, columnspan=2, sticky="ew", padx=5, pady=5
        )
        self.out_dir_entry.bind("<KeyRelease>", self._on_out_dir_key_release)

        btn_out_dir = ttk.Button(
            top_frame, text=tr("Ausgabeordner wählen"), command=self._select_out_directory
        )
        btn_out_dir.grid(row=1, column=3, columnspan=2, sticky="ew", padx=2, pady=5)

        # 3. Zeile: Optionen & Ansichtssteuerung (Vollbild / Theme)
        ttk.Label(top_frame, text=tr("Max. Prüfstufe:")).grid(
            row=2, column=0, sticky="w", pady=5
        )

        self.stufe_var = tk.IntVar(value=4)
        stufe_spin = ttk.Spinbox(
            top_frame, from_=1, to=4, textvariable=self.stufe_var, width=5
        )
        stufe_spin.grid(row=2, column=1, sticky="w", padx=5, pady=5)

        self.warnings_var = tk.BooleanVar(value=True)
        chk_warnings = ttk.Checkbutton(
            top_frame, text=tr("Warnungen anzeigen (-w)"), variable=self.warnings_var
        )
        chk_warnings.grid(row=2, column=2, sticky="w", padx=5, pady=5)

        view_btn_box = ttk.Frame(top_frame)
        view_btn_box.grid(row=2, column=3, columnspan=2, sticky="e", padx=2, pady=5)

        self.btn_fullscreen = ttk.Button(
            view_btn_box, text=tr("⛶ Vollbild (F11)"), command=self._toggle_fullscreen
        )
        self.btn_fullscreen.pack(side="left", padx=2)

        self.btn_theme = ttk.Button(
            view_btn_box, text=tr("🌙 Dark Mode"), command=self._toggle_theme
        )
        self.btn_theme.pack(side="left", padx=2)

        # Sprachumschaltung: der Button nennt immer die ANDERE Sprache, damit
        # ihn auch findet, wer die aktuelle Sprache nicht liest.
        andere = "en" if i18n.get_language() == "de" else "de"
        self.btn_lang = ttk.Button(
            view_btn_box, text=f"🌐 {i18n.LANGUAGE_NAMES[andere]}", command=self._toggle_language
        )
        self.btn_lang.pack(side="left", padx=2)

        # Grid-Weight für Anpassung bei Fenstergrößenänderung
        top_frame.columnconfigure(1, weight=1)

        # 4. Zeile: Strukturierte Aktions-Buttons
        btn_frame = ttk.Frame(top_frame)
        btn_frame.grid(row=3, column=0, columnspan=5, sticky="ew", pady=10)

        # Gruppe 1: Validierung (Primary Action)
        self.btn_run = ttk.Button(
            btn_frame, text=tr("▶ Validieren"), style="Accent.TButton", command=self._start_validation
        )
        self.btn_run.pack(side="left", fill="x", expand=True, padx=2)

        sep1 = ttk.Separator(btn_frame, orient="vertical")
        sep1.pack(side="left", fill="y", padx=6, pady=2)

        # Gruppe 2: Dateikonvertierung & Bereinigung
        self.btn_convert = ttk.Button(
            btn_frame, text=tr("🔄 UTF-8 ➔ ISO"), command=self._start_conversion
        )
        self.btn_convert.pack(side="left", fill="x", expand=True, padx=2)

        self.btn_auf = ttk.Button(
            btn_frame, text=tr("📄 .auf erstellen"), command=self._start_generate_auf
        )
        self.btn_auf.pack(side="left", fill="x", expand=True, padx=2)

        self.btn_ehe = ttk.Button(
            btn_frame, text=tr("🧩 EHE zusammenfassen"), command=self._start_ehe_zusammenfassen
        )
        self.btn_ehe.pack(side="left", fill="x", expand=True, padx=2)

        sep2 = ttk.Separator(btn_frame, orient="vertical")
        sep2.pack(side="left", fill="y", padx=6, pady=2)

        # Gruppe 3: Korrekturabrechnung & Belege
        self.btn_correction = ttk.Button(
            btn_frame, text=tr("🛠️ Korrektur / Zuzahlung"), command=self._start_correction_dialog
        )
        self.btn_correction.pack(side="left", fill="x", expand=True, padx=2)

        self.btn_begleitzettel = ttk.Button(
            btn_frame, text=tr("📄 Begleitzettel PDF"), command=self._start_begleitzettel_dialog
        )
        self.btn_begleitzettel.pack(side="left", fill="x", expand=True, padx=2)

        # Progressbar (optional/visuell)
        self.progress = ttk.Progressbar(top_frame, mode="indeterminate")

        # Main Tabbed Notebook Container
        self.main_notebook = ttk.Notebook(self)
        self.main_notebook.pack(fill="both", expand=True, padx=10, pady=(0, 5))

        # Tab 1: Validierungs-Log & Ausgabe
        self.tab_log = ttk.Frame(self.main_notebook, padding=5)
        self.main_notebook.add(self.tab_log, text=tr(" 📋 Validierung & Log "))

        self.log_text = ScrolledText(
            self.tab_log, wrap="word", font=("Consolas", 10)
        )
        self.log_text.pack(fill="both", expand=True)

        # Tab 2: Beleg-Dashboard & Rezept-Baum (Master-Detail Split)
        self.tab_dashboard = ttk.Frame(self.main_notebook, padding=5)
        self.main_notebook.add(self.tab_dashboard, text=tr(" 📊 Beleg-Dashboard & Rezept-Baum "))

        dash_paned = ttk.PanedWindow(self.tab_dashboard, orient="vertical")
        dash_paned.pack(fill="both", expand=True)

        self.dashboard_view = BelegDashboardFrame(
            dash_paned,
            on_select_beleg_cb=self._on_dashboard_beleg_selected,
            on_open_editor_cb=self._open_editor_for_beleg,
        )
        dash_paned.add(self.dashboard_view, weight=3)

        self.recipe_tree_view = RecipeTreeFrame(dash_paned)
        dash_paned.add(self.recipe_tree_view, weight=2)

        # Tab 3: Virtuelles Verordnungsblatt (Muster 13/18)
        self.tab_muster13 = ttk.Frame(self.main_notebook, padding=5)
        self.main_notebook.add(self.tab_muster13, text=tr(" 📜 Virtuelles Verordnungsblatt (Muster 13/18) "))

        self.muster13_view = Muster13PreviewFrame(self.tab_muster13)
        self.muster13_view.pack(fill="both", expand=True)

        # Footer Action Toolbar
        footer_frame = ttk.Frame(self, padding=(10, 5))
        footer_frame.pack(fill="x", side="bottom")

        btn_ticket = ttk.Button(
            footer_frame, text=tr("📋 Support-Bericht kopieren"), command=self._copy_ticket_summary
        )
        btn_ticket.pack(side="left", padx=3)

        btn_html = ttk.Button(
            footer_frame, text=tr("🌐 HTML-Bericht exportieren"), command=self._export_html_report
        )
        btn_html.pack(side="left", padx=3)

        btn_anonym = ttk.Button(
            footer_frame, text=tr("🕶 Anonyme Kopie der Datei"), command=self._export_anonyme_datei
        )
        btn_anonym.pack(side="left", padx=3)

        btn_copy_log = ttk.Button(
            footer_frame, text=tr("📋 Log kopieren"), command=self._copy_to_clipboard
        )
        btn_copy_log.pack(side="right", padx=3)

        btn_clear = ttk.Button(
            footer_frame, text=tr("Löschen"), command=self._clear_log
        )
        btn_clear.pack(side="right", padx=3)

    def _toggle_fullscreen(self):
        """Toggles between fullscreen and windowed mode (User rule requirement)."""
        self.is_fullscreen = not self.is_fullscreen
        if self.is_fullscreen:
            self._saved_geometry = self.geometry()
            self.attributes("-fullscreen", True)
            if hasattr(self, "btn_fullscreen"):
                self.btn_fullscreen.config(text=tr("🗗 Fenstermodus (F11)"))
        else:
            self.attributes("-fullscreen", False)
            self.geometry(self._saved_geometry)
            if hasattr(self, "btn_fullscreen"):
                self.btn_fullscreen.config(text=tr("⛶ Vollbild (F11)"))

    def _exit_fullscreen(self):
        """Exits fullscreen mode when pressing Escape."""
        if self.is_fullscreen:
            self._toggle_fullscreen()

    def _toggle_language(self):
        """Sprache wechseln, speichern und auf Wunsch neu starten."""
        neu = "en" if i18n.get_language() == "de" else "de"
        i18n.set_language(neu)
        # Zweisprachig, weil die Oberfläche noch in der alten Sprache läuft.
        if messagebox.askyesno(
            "Sprache / Language",
            "Die Sprache wird nach einem Neustart aktiv. Jetzt neu starten?\n\n"
            "The new language takes effect after a restart. Restart now?",
        ):
            self._restart_app()

    def _restart_app(self):
        if getattr(sys, "frozen", False):
            cmd = [sys.executable]
        else:
            cmd = [sys.executable, os.path.abspath(__file__)]
        subprocess.Popen(cmd, close_fds=True)
        self.destroy()

    def _toggle_theme(self):
        current = theme_manager.get_current_theme()
        new_mode = "light" if current == "dark" else "dark"
        theme_manager.set_current_theme(new_mode)
        self._apply_theme()

    def _apply_theme(self):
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
        self.log_text.tag_config("HEADER", foreground=colors["log_header"], font=("Consolas", 10, "bold"))

        if hasattr(self, "dashboard_view"):
            self.dashboard_view.apply_theme(mode)
        if hasattr(self, "muster13_view"):
            self.muster13_view.apply_theme(mode)

    def _on_out_dir_key_release(self, event=None):
        val = self.out_dir_entry.get().strip()
        self.user_selected_out_dir = bool(val)

    def _select_files(self):
        files = filedialog.askopenfilenames(
            title=tr("ESOL-Dateien auswählen"),
            filetypes=[(tr("Alle Dateien"), "*.*")]
        )
        if files:
            # Pfade durch Semikolon getrennt eintragen
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, "; ".join(files))
            self.path_entry.xview_moveto(1.0)
            self.path_entry.icursor(tk.END)
            # Automatisch das Verzeichnis der ersten Quelldatei als Ausgabeordner eintragen (falls nicht selbst gewählt)
            if not self.user_selected_out_dir or not self.out_dir_entry.get().strip():
                source_dir = os.path.dirname(files[0])
                if source_dir:
                    self.out_dir_entry.delete(0, tk.END)
                    self.out_dir_entry.insert(0, source_dir)
                    self.out_dir_entry.xview_moveto(1.0)
                    self.out_dir_entry.icursor(tk.END)

    def _select_directory(self):
        directory = filedialog.askdirectory(title=tr("Batch-Ordner auswählen"))
        if directory:
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, directory)
            self.path_entry.xview_moveto(1.0)
            self.path_entry.icursor(tk.END)
            # Automatisch den Quellordner als Ausgabeordner eintragen (falls nicht selbst gewählt)
            if not self.user_selected_out_dir or not self.out_dir_entry.get().strip():
                self.out_dir_entry.delete(0, tk.END)
                self.out_dir_entry.insert(0, directory)
                self.out_dir_entry.xview_moveto(1.0)
                self.out_dir_entry.icursor(tk.END)

    def _select_out_directory(self):
        directory = filedialog.askdirectory(title=tr("Ausgabeordner auswählen"))
        if directory:
            self.out_dir_entry.delete(0, tk.END)
            self.out_dir_entry.insert(0, directory)
            self.out_dir_entry.xview_moveto(1.0)
            self.out_dir_entry.icursor(tk.END)
            self.user_selected_out_dir = True

    def _clear_log(self):
        self.log_text.delete("1.0", tk.END)

    def _copy_to_clipboard(self):
        content = self.log_text.get("1.0", tk.END)
        self.clipboard_clear()
        self.clipboard_append(content)
        messagebox.showinfo(tr("Erfolg"), tr("Ergebnisse wurden in die Zwischenablage kopiert!"))

    def _set_buttons_state(self, state: str):
        self.btn_run.config(state=state)
        self.btn_convert.config(state=state)
        self.btn_auf.config(state=state)
        self.btn_ehe.config(state=state)
        self.btn_correction.config(state=state)
        self.btn_begleitzettel.config(state=state)

    def _start_validation(self):
        raw_path = self.path_entry.get().strip()

        if not raw_path:
            messagebox.showwarning(tr("Fehler"), tr("Bitte wählen Sie eine Datei oder einen Ordner aus!"))
            return

        self._set_buttons_state("disabled")
        self.progress.grid(row=3, column=0, columnspan=5, sticky="ew", pady=2)
        self.progress.start(10)
        self._clear_log()

        # In separatem Thread ausführen, damit GUI reagiert
        threading.Thread(target=self._run_process, args=(raw_path,), daemon=True).start()

    def _start_conversion(self):
        raw_path = self.path_entry.get().strip()

        if not raw_path:
            messagebox.showwarning(tr("Fehler"), tr("Bitte wählen Sie eine Datei oder einen Ordner aus!"))
            return

        self._set_buttons_state("disabled")
        self.progress.grid(row=3, column=0, columnspan=5, sticky="ew", pady=2)
        self.progress.start(10)
        self._clear_log()

        threading.Thread(target=self._run_conversion_process, args=(raw_path,), daemon=True).start()

    def _start_generate_auf(self):
        raw_path = self.path_entry.get().strip()

        if not raw_path:
            messagebox.showwarning(tr("Fehler"), tr("Bitte wählen Sie eine Datei oder einen Ordner aus!"))
            return

        self._set_buttons_state("disabled")
        self.progress.grid(row=3, column=0, columnspan=5, sticky="ew", pady=2)
        self.progress.start(10)
        self._clear_log()

        threading.Thread(target=self._run_generate_auf_process, args=(raw_path,), daemon=True).start()

    def _start_ehe_zusammenfassen(self):
        raw_path = self.path_entry.get().strip()

        if not raw_path:
            messagebox.showwarning(tr("Fehler"), tr("Bitte wählen Sie eine Datei oder einen Ordner aus!"))
            return

        self._set_buttons_state("disabled")
        self.progress.grid(row=3, column=0, columnspan=5, sticky="ew", pady=2)
        self.progress.start(10)
        self._clear_log()

        threading.Thread(target=self._run_ehe_process, args=(raw_path,), daemon=True).start()

    def _run_ehe_process(self, path_input: str):
        """
        Fasst gleiche EHE-Positionen am gleichen Tag zusammen (Regel 1.4.1) und
        validiert jede bereinigte Datei gleich danach. Das Original bleibt immer
        unverändert; die Kopie landet im Ausgabeordner bzw. unter "bereinigt".
        """
        from tools.ehe_zusammenfassen import zielpfad

        try:
            paths = [p.strip() for p in path_input.split(";") if p.strip()]
            files: list[str] = []
            for path in paths:
                if os.path.isdir(path):
                    for root, dirs, names in os.walk(path):
                        # bereits bereinigte Kopien nicht erneut verarbeiten
                        dirs[:] = [d for d in dirs if d != "bereinigt"]
                        for name in names:
                            if not name.endswith((".txt", ".auf")) and not name.startswith("."):
                                files.append(os.path.join(root, name))
                elif os.path.isfile(path) and not path.endswith((".txt", ".auf")):
                    files.append(path)

            if not files:
                self._append_log(tr("Keine ESOL-Dateien gefunden.\n"), tag="ERROR")
                return

            self._append_log(
                tr("Fasse gleiche EHE-Positionen in {n_files} Datei(en) zusammen...\n\n").format(n_files=len(files)), tag="HEADER"
            )
            out_dir = self.out_dir_entry.get().strip()

            for file_path in files:
                cmd = [sys.executable, self.ehe_script, file_path]
                if out_dir:
                    cmd.extend(["--out-dir", out_dir])

                self._append_log(tr("=== EHE zusammenfassen: {name} ===\n").format(name=os.path.basename(file_path)), tag="HEADER")
                start = time.time()
                self._execute_cmd(cmd)

                # Nur nachvalidieren, wenn in diesem Lauf wirklich geschrieben wurde -
                # nicht eine ältere Kopie aus einem früheren Lauf.
                ziel = zielpfad(Path(file_path), Path(out_dir) if out_dir else None)
                if ziel.is_file() and ziel.stat().st_mtime >= start - 1:
                    self._append_log(tr("\nNachvalidierung der bereinigten Datei:\n"), tag="HEADER")
                    cmd = [sys.executable, self.validate_script, str(ziel), f"--stufe={self.stufe_var.get()}"]
                    if self.warnings_var.get():
                        cmd.append("--warnings")
                    self._execute_cmd(cmd)
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _start_correction_dialog(self):
        self._open_correction_dialog(default_vk="02")

    def _open_correction_dialog(self, default_vk: str):
        raw_path = self.path_entry.get().strip()
        if not raw_path:
            messagebox.showwarning(tr("Fehler"), tr("Bitte wählen Sie eine Datei aus!"))
            return

        # Take first file if multiple selected
        paths = [p.strip() for p in raw_path.split(";") if p.strip()]
        first_file = None
        for p in paths:
            if os.path.isfile(p):
                first_file = p
                break
            elif os.path.isdir(p):
                for root, _, files in os.walk(p):
                    for file in files:
                        if not file.endswith(".txt") and not file.endswith(".auf") and not file.startswith("."):
                            first_file = os.path.join(root, file)
                            break
                    if first_file:
                        break

        if not first_file:
            messagebox.showwarning(tr("Fehler"), tr("Keine gültige ESOL-Datei gefunden."))
            return

        from gui_correction_dialog import CorrectionSelectionDialog

        def on_generated(generated_path: str):
            self._clear_log()
            self._append_log(tr("=== Korrekturdatei generiert: {name} ===\n").format(name=os.path.basename(generated_path)), tag="HEADER")
            self._append_log(tr("Pfad: {generated_path}\n\n").format(generated_path=generated_path), tag="OK")
            # Automatically validate generated file
            cmd = [
                sys.executable,
                self.validate_script,
                generated_path,
                f"--stufe={self.stufe_var.get()}"
            ]
            if self.warnings_var.get():
                cmd.append("--warnings")
            self._append_log(tr("=== Validierung der generierten Datei ===\n"), tag="HEADER")
            self._execute_cmd(cmd)

        out_dir = self.out_dir_entry.get().strip() or None
        CorrectionSelectionDialog(
            self,
            file_path=first_file,
            default_vk=default_vk,
            output_dir=out_dir,
            on_complete_callback=on_generated,
        )

    def _start_begleitzettel_dialog(self):
        raw_path = self.path_entry.get().strip()
        first_file = None
        if raw_path:
            paths = [p.strip() for p in raw_path.split(";") if p.strip()]
            for p in paths:
                if os.path.isfile(p):
                    first_file = p
                    break
                elif os.path.isdir(p):
                    for root, _, files in os.walk(p):
                        for file in files:
                            if not file.endswith(".txt") and not file.endswith(".auf") and not file.startswith("."):
                                first_file = os.path.join(root, file)
                                break
                        if first_file:
                            break

        BegleitzettelDialog(self, esol_file_path=first_file)

    def _run_process(self, path_input: str):
        try:
            paths = [p.strip() for p in path_input.split(";") if p.strip()]

            files_to_validate: list[str] = []

            for path in paths:
                if os.path.isdir(path):
                    for root, _, files in os.walk(path):
                        for file in files:
                            if not file.endswith(".txt") and not file.endswith(".auf") and not file.startswith("."):
                                files_to_validate.append(os.path.join(root, file))
                elif os.path.isfile(path):
                    if path.lower().endswith(".auf"):
                        # Auftragssatz gewählt: die Nutzdatendatei daneben prüfen
                        nutzdatei = path[:-4]
                        if os.path.isfile(nutzdatei) and nutzdatei not in files_to_validate:
                            files_to_validate.append(nutzdatei)
                    elif not path.endswith(".txt"):
                        files_to_validate.append(path)

            if not files_to_validate:
                self._append_log(tr("Keine gültigen ESOL-Dateien zur Validierung gefunden.\n"), tag="ERROR")
                return

            self._append_log(tr("Starte Validierung von {n_files_to_validate} Datei(en)...\n\n").format(n_files_to_validate=len(files_to_validate)), tag="HEADER")

            for file_path in files_to_validate:
                cmd = [
                    sys.executable,
                    self.validate_script,
                    file_path,
                    f"--stufe={self.stufe_var.get()}"
                ]
                if self.warnings_var.get():
                    cmd.append("--warnings")

                self._append_log(tr("=== Datei: {name} ===\n").format(name=os.path.basename(file_path)), tag="HEADER")
                self._execute_cmd(cmd)

                # Liegt der Auftragssatz daneben, gleich mitprüfen: Fehler darin
                # führen zur Abweisung, bevor der Inhalt angesehen wird.
                if finde_auftragssatz(Path(file_path)):
                    self._append_log(tr("\n--- Auftragssatz und Versandweg ---\n"), tag="HEADER")
                    self._execute_cmd([sys.executable, self.auftragssatz_script, file_path])
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _run_conversion_process(self, path_input: str):
        try:
            paths = [p.strip() for p in path_input.split(";") if p.strip()]
            files_to_convert: list[str] = []

            for path in paths:
                if os.path.isdir(path):
                    for root, _, files in os.walk(path):
                        for file in files:
                            if not file.endswith(".txt") and not file.endswith(".auf") and not file.startswith("."):
                                files_to_convert.append(os.path.join(root, file))
                elif os.path.isfile(path):
                    if not path.endswith(".txt") and not path.endswith(".auf"):
                        files_to_convert.append(path)

            if not files_to_convert:
                self._append_log(tr("Keine Dateien zur Konvertierung gefunden.\n"), tag="ERROR")
                return

            self._append_log(tr("Starte Konvertierung von {n_files_to_convert} Datei(en) nach ISO-8859-1...\n\n").format(n_files_to_convert=len(files_to_convert)), tag="HEADER")

            out_dir = self.out_dir_entry.get().strip()

            for file_path in files_to_convert:
                cmd = [
                    sys.executable,
                    self.convert_script,
                    file_path,
                ]
                if out_dir:
                    cmd.extend(["--out-dir", out_dir])

                self._append_log(tr("=== Konvertiere: {name} ===\n").format(name=os.path.basename(file_path)), tag="HEADER")
                self._execute_cmd(cmd)
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _run_generate_auf_process(self, path_input: str):
        try:
            paths = [p.strip() for p in path_input.split(";") if p.strip()]
            files_to_process: list[str] = []

            for path in paths:
                if os.path.isdir(path):
                    for root, _, files in os.walk(path):
                        for file in files:
                            if not file.endswith(".txt") and not file.endswith(".auf") and not file.startswith("."):
                                files_to_process.append(os.path.join(root, file))
                elif os.path.isfile(path):
                    if not path.endswith(".txt") and not path.endswith(".auf"):
                        files_to_process.append(path)

            if not files_to_process:
                self._append_log(tr("Keine ESOL-Dateien zur Erstellung von Auftragsdateien gefunden.\n"), tag="ERROR")
                return

            self._append_log(tr("Erstelle Auftragsdateien (.auf) für {n_files_to_process} Datei(en)...\n\n").format(n_files_to_process=len(files_to_process)), tag="HEADER")

            out_dir = self.out_dir_entry.get().strip()

            for file_path in files_to_process:
                cmd = [
                    sys.executable,
                    self.generate_auf_script,
                    file_path
                ]
                if out_dir:
                    cmd.extend(["--out-dir", out_dir])

                self._append_log(tr("=== Generiere .auf: {name} ===\n").format(name=os.path.basename(file_path)), tag="HEADER")
                self._execute_cmd(cmd)
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _run_correction_process(self, target_vk: str, path_input: str):
        try:
            paths = [p.strip() for p in path_input.split(";") if p.strip()]
            files_to_process: list[str] = []

            for path in paths:
                if os.path.isdir(path):
                    for root, _, files in os.walk(path):
                        for file in files:
                            if not file.endswith(".txt") and not file.endswith(".auf") and not file.startswith("."):
                                files_to_process.append(os.path.join(root, file))
                elif os.path.isfile(path):
                    if not path.endswith(".txt") and not path.endswith(".auf"):
                        files_to_process.append(path)

            if not files_to_process:
                self._append_log(tr("Keine ESOL-Dateien zur Korrektur-Generierung gefunden.\n"), tag="ERROR")
                return

            label = "Zuzahlungsforderung (VKZ 03)" if target_vk == "03" else "Korrekturrechnung (VKZ 04)"
            self._append_log(tr("Erstelle {label} für {n_files_to_process} Datei(en)...\n\n").format(label=label, n_files_to_process=len(files_to_process)), tag="HEADER")

            out_dir = self.out_dir_entry.get().strip()

            for file_path in files_to_process:
                cmd = [
                    sys.executable,
                    self.correction_script,
                    file_path,
                    f"--type={target_vk}"
                ]
                if out_dir:
                    cmd.extend(["--out-dir", out_dir])

                self._append_log(tr("=== Generiere VKZ {target_vk}: {name} ===\n").format(target_vk=target_vk, name=os.path.basename(file_path)), tag="HEADER")
                self._execute_cmd(cmd)
                self._append_log("\n" + "-" * 60 + "\n\n")

        finally:
            self.after(0, self._finish_process)

    def _execute_cmd(self, cmd: list[str]):
        # PYTHONIOENCODING erzwingt UTF-8 für die Standard-Streams (stdout/stderr) der GUI
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        # Werkzeuge in derselben Sprache laufen lassen wie die GUI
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
                tag: Optional[str] = None
                if ("FEHLER" in line or "UNGÜLTIG" in line or "PARSE-FEHLER" in line
                        or "ERROR" in line or "INVALID" in line):
                    tag = "ERROR"
                elif "GÜLTIG" in line or "VALID" in line or "OK" in line:
                    tag = "OK"

                self._append_log(line, tag)

        proc.wait()

    def _append_log(self, text: str, tag: Optional[str] = None):
        def write():
            if tag:
                self.log_text.insert(tk.END, text, tag)
            else:
                self.log_text.insert(tk.END, text)
            self.log_text.see(tk.END)

        self.after(0, write)

    def _on_dashboard_beleg_selected(self, belegnr: str):
        b = next((x for x in self.last_belege_summary if str(x.get("belegnr")) == belegnr), None)
        if b:
            self.muster13_view.load_beleg(b, self.last_validation_errors)
        self.recipe_tree_view.focus_beleg(belegnr)

    def _open_editor_for_beleg(self, belegnr: str):
        if self.last_processed_file and os.path.isfile(self.last_processed_file):
            from vkz_correction_editor import VKZCorrectionEditorDialog

            def on_done(out_path: str):
                self._clear_log()
                self._append_log(tr("=== Korrekturdatei generiert: {name} ===\n").format(name=os.path.basename(out_path)), tag="HEADER")
                self._append_log(tr("Pfad: {out_path}\n\n").format(out_path=out_path), tag="OK")
                self._populate_support_tabs(out_path, [])

            VKZCorrectionEditorDialog(
                parent=self,
                file_path=self.last_processed_file,
                selected_belegnr_list=[belegnr],
                target_vk="02",
                on_complete_callback=on_done,
            )

    def _anonymisierte_daten(self, titel: str, zweck: str, gruppen=None):
        """
        Fragt den Umfang der Anonymisierung ab und liefert die Daten für den
        Bericht zurück: (Belege, Fehlerliste, Kopfzeilen).

        Rückgabe None heißt: abgebrochen, es wird nichts exportiert.

        'gruppen' übergeht den Dialog. Gedacht für Tests und für Aufrufe, die
        den Umfang schon kennen — ohne diese Naht wäre der Export nur noch mit
        Mausklick auslösbar und damit nicht mehr automatisiert prüfbar.

        Die Fehlerliste muss mit durch — mehrere Prüfregeln zitieren den Wert
        im Meldungstext, etwa `Versichertennummer "E430685837" hat ungültiges
        Format`. Sonst stünde der Klartext trotz Anonymisierung im Bericht.
        """
        if gruppen is None:
            gruppen = frage_anonymisierung(self, titel, zweck)
        if gruppen is None:
            return None

        anon = anonymisierung.Anonymisierer(gruppen=gruppen)
        belege = anon.belege(self.last_belege_summary)
        fehler = anon.texte(self.last_validation_errors)
        return belege, fehler, anon.bericht()

    def _export_anonyme_datei(self):
        """
        Schreibt eine anonymisierte Kopie der geprüften ESOL-Datei — für den
        Fall, dass eine Kundendatei an Kollegen oder den Hersteller gehen soll.
        """
        if not self.last_processed_file or not os.path.isfile(self.last_processed_file):
            messagebox.showwarning(
                tr("Keine Datei"),
                tr(
                    "Es ist keine geprüfte ESOL-Datei geladen, von der eine Kopie erzeugt "
                    "werden könnte."
                ),
            )
            return

        gruppen = frage_anonymisierung(
            self,
            tr("Anonyme Kopie der ESOL-Datei"),
            tr(
                "Die Kopie behält Struktur, Zähler und Summen und lässt sich genauso "
                "prüfen wie das Original. Was soll ersetzt werden?"
            ),
        )
        if gruppen is None:
            return
        if not gruppen:
            messagebox.showinfo(
                tr("Nichts zu tun"),
                tr(
                    "Ohne gewählte Feldgruppen wäre die Kopie mit dem Original identisch. Es "
                    "wurde keine Datei erzeugt."
                ),
            )
            return

        from tools.anonymisiere_esol import anonymisiere_datei

        quelle = Path(self.last_processed_file)
        out_dir = self.out_dir_entry.get().strip()
        ziel_dir = Path(out_dir) if out_dir and os.path.isdir(out_dir) else quelle.parent
        ziel = ziel_dir / f"{quelle.name}_anonym"

        try:
            ziel, anon = anonymisiere_datei(
                quelle, ziel, gruppen, begleitdatei=True
            )
        except Exception as e:
            messagebox.showerror(tr("Fehler"), tr("Die anonyme Kopie konnte nicht erzeugt werden:\n{e}").format(e=e))
            return

        # Die Kopie gegenprüfen: wird sie durch die Ersetzung ungültig, ist der
        # Ersatzwert schuld — das soll hier auffallen und nicht beim Empfänger.
        from esol_validator import EsolValidator

        validator = EsolValidator()
        validator.register_default_rules()
        vorher = validator.validate_string(read_esol_file_text(quelle))
        nachher = validator.validate_string(ziel.read_text(encoding="iso-8859-1"))
        neue = {str(e) for e in nachher.get_errors()} - {str(e) for e in vorher.get_errors()}

        text = tr("Anonyme Kopie erzeugt:\n\n{ziel}\n\n{liste}").format(ziel=ziel, liste="\n".join(anon.bericht()))
        if neue:
            # Kann zwei Ursachen haben: ein unpassender Ersatzwert, oder ein
            # vorher VERDECKTER Fehler. Die Prüfung bricht nach einer Stufe ab —
            # verschwindet mit dem ersetzten Namen ein Syntaxfehler der Stufe 2,
            # läuft Stufe 3 erstmals durch und meldet, was dahinter lag.
            stufe12 = [e for e in vorher.get_errors()
                       if str(e).startswith(("ERROR [1.1", "ERROR [1.2"))]
            text += (tr("\n\nDie Kopie zeigt Fehler, die das Original nicht zeigte:\n{liste}").format(liste="\n".join(sorted(neue)[:5])))
            text += (tr(
                "\n\nDas Original hatte Fehler auf Stufe 1/2 — die Prüfung brach dort "
                "ab. Die Meldungen waren daher vermutlich schon vorher vorhanden, nur "
                "verdeckt."
            )
                     if stufe12 else
                     tr(
                         "\n\nDas Original war auf Stufe 1/2 fehlerfrei — hier ist eher ein "
                         "Ersatzwert schuld. Die Kopie vor der Weitergabe prüfen."
                     ))
            messagebox.showwarning(tr("Anonyme Kopie mit Auffälligkeiten"), text)
        else:
            text += tr("\n\nDie Kopie darf NICHT abgerechnet werden.")
            messagebox.showinfo(tr("Anonyme Kopie"), text)

    def _copy_ticket_summary(self, gruppen=None):
        daten = self._anonymisierte_daten(
            tr("Support-Bericht kopieren"),
            tr(
                "Der Bericht landet in der Zwischenablage und von dort meist im "
                "Ticketsystem. Was soll ersetzt werden?"
            ),
            gruppen,
        )
        if daten is None:
            return
        belege, fehler, kopf = daten

        file_name = os.path.basename(self.last_processed_file) if self.last_processed_file else tr("ESOL-Datei")
        ticket_text = generate_ticket_summary(
            file_name=file_name,
            validation_errors=fehler,
            belege_summary=belege,
        )
        # Der Kopf sagt, was ersetzt wurde — ohne diese Angabe weiß der
        # Empfänger nicht, ob ein fehlender Name Absicht oder Datenfehler ist.
        ticket_text = "\n".join(kopf) + "\n\n" + ticket_text

        self.clipboard_clear()
        self.clipboard_append(ticket_text)
        messagebox.showinfo(
            tr("Support-Bericht"),
            tr("Der Support-Bericht wurde in die Zwischenablage kopiert.\n\n{liste}").format(liste="\n".join(kopf)),
        )

    def _export_html_report(self, gruppen=None):
        daten = self._anonymisierte_daten(
            tr("HTML-Prüfbericht exportieren"),
            tr(
                "Der Bericht wird als Datei gespeichert und weitergegeben. Was soll "
                "ersetzt werden?"
            ),
            gruppen,
        )
        if daten is None:
            return
        belege, fehler, kopf = daten

        file_name = os.path.basename(self.last_processed_file) if self.last_processed_file else tr("ESOL-Datei")
        html_content = generate_html_report(
            file_name=file_name,
            validation_errors=fehler,
            belege_summary=belege,
            anonymisierung_kopf=kopf,
        )

        out_dir = self.out_dir_entry.get().strip()
        default_name = f"ESOL_Pruefbericht_{file_name}.html"

        if out_dir and os.path.isdir(out_dir):
            out_path = os.path.join(out_dir, default_name)
        else:
            out_path = filedialog.asksaveasfilename(
                title=tr("HTML-Prüfbericht speichern"),
                initialfile=default_name,
                defaultextension=".html",
                filetypes=[(tr("HTML-Dateien"), "*.html"), (tr("Alle Dateien"), "*.*")],
            )

        if out_path:
            Path(out_path).write_text(html_content, encoding="utf-8")
            messagebox.showinfo(tr("Export Erfolgreich"), tr("Der HTML-Prüfbericht wurde erfolgreich gespeichert:\n\n{out_path}").format(out_path=out_path))

    def _populate_support_tabs(self, file_path: str, errors: List[str]):
        if not os.path.isfile(file_path):
            return

        try:
            raw_content = read_esol_file_text(Path(file_path))
            belege = parse_esol_belege_summary(raw_content)

            self.last_processed_file = file_path
            self.last_belege_summary = belege
            self.last_validation_errors = errors

            # Populate Dashboard
            self.dashboard_view.load_data(belege, errors)

            # Populate Recipe Tree
            self.recipe_tree_view.load_tree(raw_content)

            # Populate Muster 13 preview with first Beleg
            if belege:
                self.muster13_view.load_beleg(belege[0], errors)
        except Exception as e:
            self._append_log(tr("Konnte Support-Tabs für {file_path} nicht befüllen: {e}\n").format(file_path=file_path, e=e), tag="ERROR")

    def _finish_process(self):
        self.progress.stop()
        self.progress.grid_forget()
        self._set_buttons_state("normal")

        # Automatically parse and populate support tabs for the first valid input file
        raw_path = self.path_entry.get().strip()
        if raw_path:
            paths = [p.strip() for p in raw_path.split(";") if p.strip()]
            for p in paths:
                if os.path.isfile(p):
                    # Gather errors logged in output text
                    log_content = self.log_text.get("1.0", tk.END)
                    errors = [
                        line.strip()
                        for line in log_content.splitlines()
                        if ("FEHLER" in line or "UNGÜLTIG" in line or "Stufe" in line
                            or "ERROR" in line or "INVALID" in line)
                        and not line.startswith("===")
                    ]
                    self._populate_support_tabs(p, errors)
                    break


if __name__ == "__main__":
    multiprocessing.freeze_support()

    if len(sys.argv) > 1:
        if sys.stdout and hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if sys.stderr and hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")

        target_script = sys.argv[1]
        sys.argv.pop(1)

        if "validate" in target_script:
            import validate
            validate.main()
        elif "convert" in target_script:
            from tools import convert_utf8_to_iso
            convert_utf8_to_iso.main()
        elif "generate_auf" in target_script:
            from tools import generate_auf
            generate_auf.main()
        elif "ehe_zusammenfassen" in target_script:
            from tools import ehe_zusammenfassen
            ehe_zusammenfassen.main()
        elif "generate_correction" in target_script:
            from tools import generate_correction
            generate_correction.main()
        elif "auftragssatz" in target_script:
            from tools import pruefe_auftragssatz
            pruefe_auftragssatz.main()
        else:
            print(tr("Unbekanntes CLI-Skript: {target_script}").format(target_script=target_script), file=sys.stderr)
            sys.exit(1)
    else:
        app = EsolValidatorGUI()
        app.mainloop()