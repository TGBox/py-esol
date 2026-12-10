import datetime
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Callable, List, Optional

from py_esol import theme as theme_manager

# Ensure project root is in sys.path
project_root = Path(__file__).resolve().parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from py_esol.core.correction import parse_esol_belege_summary, read_esol_file_text, format_date_german
from py_esol.i18n import tr


class CorrectionSelectionDialog(tk.Toplevel):
    """
    Interactive Dialog window for selecting Belege, VKZ (02, 03, 04), and options
    when generating a correction invoice or co-payment demand.
    """

    def __init__(self, parent: tk.Tk, file_path: str, default_vk: str = "02", output_dir: Optional[str] = None, on_complete_callback: Optional[Callable[[str], None]] = None):
        super().__init__(parent)

        self.file_path = Path(file_path)
        self.default_vk = default_vk
        self.output_dir = output_dir
        self.on_complete_callback = on_complete_callback

        self.title(tr("Korrektur- & Zuzahlungs-Konfigurator"))
        self.geometry("850x720")
        self.minsize(800, 650)
        self.resizable(True, True)

        # Make dialog modal
        self.transient(parent)
        self.grab_set()

        theme_manager.apply_theme(self)

        self._load_belege_data()
        self._setup_ui()

    def _load_belege_data(self):
        try:
            content = read_esol_file_text(self.file_path)
            self.belege_list = parse_esol_belege_summary(content)
        except Exception as e:
            messagebox.showerror(tr("Fehler beim Lesen"), tr("Konnte ESOL-Datei nicht lesen:\n{e}").format(e=e))
            self.belege_list = []

    def _setup_ui(self):
        # Header Info
        header_frame = ttk.LabelFrame(self, text=tr(" Datei-Information "), padding=10)
        header_frame.pack(fill="x", padx=10, pady=5)

        ttk.Label(header_frame, text=tr("Quelldatei: {name}").format(name=self.file_path.name), font=("Consolas", 10, "bold")).pack(anchor="w")
        ttk.Label(header_frame, text=tr("Pfad: {file_path}").format(file_path=self.file_path), font=("Consolas", 9)).pack(anchor="w")

        # Step 1: Beleg-Auswahl
        beleg_frame = ttk.LabelFrame(self, text=tr(" 1. Belege auswählen "), padding=10)
        beleg_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # Buttons for Select All / Deselect All
        btn_bar = ttk.Frame(beleg_frame)
        btn_bar.pack(fill="x", pady=(0, 5))

        ttk.Button(btn_bar, text=tr("Alle auswählen"), command=self._select_all).pack(side="left", padx=2)
        ttk.Button(btn_bar, text=tr("Alle abwählen"), command=self._deselect_all).pack(side="left", padx=2)

        # Treeview Table
        columns = ("select", "belegnr", "name", "geburtstag", "brutto", "zuzahlung")
        self.tree = ttk.Treeview(beleg_frame, columns=columns, show="headings", selectmode="extended")

        self.tree.heading("select", text=tr("Auswahl"))
        self.tree.heading("belegnr", text=tr("Belegnummer"))
        self.tree.heading("name", text=tr("Versicherter Name"))
        self.tree.heading("geburtstag", text=tr("Geburtsdatum"))
        self.tree.heading("brutto", text=tr("Brutto (€)"))
        self.tree.heading("zuzahlung", text=tr("Zuzahlung (€)"))

        self.tree.column("select", width=70, anchor="center")
        self.tree.column("belegnr", width=120, anchor="w")
        self.tree.column("name", width=220, anchor="w")
        self.tree.column("geburtstag", width=100, anchor="center")
        self.tree.column("brutto", width=100, anchor="e")
        self.tree.column("zuzahlung", width=100, anchor="e")

        scrollbar = ttk.Scrollbar(beleg_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Populate tree items
        self.item_select_map = {}
        for b in self.belege_list:
            b_nr = b.get("belegnr", "")
            name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
            geb = format_date_german(b.get("geburtstag", ""))
            brutto_str = f"{b.get('brutto', 0.0):.2f}".replace(".", ",")
            zuz_str = f"{b.get('total_zuzahlung', 0.0):.2f}".replace(".", ",")

            item_id = self.tree.insert("", "end", values=("[X]", b_nr, name, geb, brutto_str, zuz_str))
            self.item_select_map[item_id] = {"selected": True, "belegnr": b_nr}

        self.tree.bind("<ButtonRelease-1>", self._on_tree_click)

        # Step 2: Options Frame
        opt_frame = ttk.LabelFrame(self, text=tr(" 2. Korrektur-Optionen "), padding=10)
        opt_frame.pack(fill="x", padx=10, pady=5)

        ttk.Label(opt_frame, text=tr("Verarbeitungskennzeichen (VKZ):")).grid(row=0, column=0, sticky="w", pady=5)

        self.vk_var = tk.StringVar(value=self.default_vk)
        r1 = ttk.Radiobutton(opt_frame, text=tr("VK 02 — Nachforderung (Teilnachforderung)"), value="02", variable=self.vk_var)
        r2 = ttk.Radiobutton(opt_frame, text=tr("VK 03 — Zuzahlungsforderung (§ 43c SGB V)"), value="03", variable=self.vk_var)
        r3 = ttk.Radiobutton(opt_frame, text=tr("VK 04 — Korrekturrechnung (Neuberechnung)"), value="04", variable=self.vk_var)
        r4 = ttk.Radiobutton(opt_frame, text=tr("VK 10 — Wiederaufnahme Blankoverordnung (§ 125a SGB V)"), value="10", variable=self.vk_var)

        r1.grid(row=0, column=1, columnspan=2, sticky="w", padx=5)
        r2.grid(row=1, column=1, columnspan=2, sticky="w", padx=5)
        r3.grid(row=2, column=1, columnspan=2, sticky="w", padx=5)
        r4.grid(row=3, column=1, columnspan=2, sticky="w", padx=5)

        ttk.Label(opt_frame, text=tr("Zuzahlungskennzeichen (ZHE):")).grid(row=4, column=0, sticky="w", pady=5)
        self.zkz_options = [
            tr("0 — keine gesetzliche Zuzahlung"),
            tr("1 — Zuzahlungsbefreit"),
            tr("2 — keine Zuzahlung trotz schriftlicher Zahlungsaufforderung"),
            tr("3 — Zuzahlungspflichtig"),
            tr("4 — Übergang zuzahlungspflichtig zu zuzahlungsfrei"),
            tr("5 — Übergang zuzahlungsfrei zu zuzahlungspflichtig"),
        ]
        self.zkz_combo = ttk.Combobox(opt_frame, values=self.zkz_options, state="readonly", width=55)
        self.zkz_combo.grid(row=4, column=1, columnspan=3, sticky="w", padx=5, pady=5)
        self.zkz_combo.current(2)  # Default option 2

        # Footer Buttons
        footer_frame = ttk.Frame(self)
        footer_frame.pack(side="bottom", fill="both", padx=10, pady=10, expand=True)

        btn_cancel = ttk.Button(footer_frame, text=tr("Abbrechen"), command=self.destroy)
        btn_cancel.pack(side="right", padx=5)

        self.btn_generate = ttk.Button(footer_frame, text=tr("▶ Datei generieren"), command=self._generate)
        self.btn_generate.pack(side="right", padx=5)

        # Update button text on VK selection change
        r1.configure(command=self._on_vk_changed)
        r2.configure(command=self._on_vk_changed)
        r3.configure(command=self._on_vk_changed)
        r4.configure(command=self._on_vk_changed)
        self._on_vk_changed()

    def _on_vk_changed(self):
        # All VKZ open the detail editor, so the button text is always the same.
        self.btn_generate.config(text=tr("Weiter zur Detail-Korrektur ▶"))

    def _on_tree_click(self, event):
        item_id = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if item_id and col == "#1":  # Column 1 is checkbox
            current = self.item_select_map[item_id]["selected"]
            new_state = not current
            self.item_select_map[item_id]["selected"] = new_state

            vals = list(self.tree.item(item_id, "values"))
            vals[0] = "[X]" if new_state else "[ ]"
            self.tree.item(item_id, values=vals)

    def _select_all(self):
        for item_id, data in self.item_select_map.items():
            data["selected"] = True
            vals = list(self.tree.item(item_id, "values"))
            vals[0] = "[X]"
            self.tree.item(item_id, values=vals)

    def _deselect_all(self):
        for item_id, data in self.item_select_map.items():
            data["selected"] = False
            vals = list(self.tree.item(item_id, "values"))
            vals[0] = "[ ]"
            self.tree.item(item_id, values=vals)

    def _generate(self):
        selected_belege = [
            data["belegnr"] for data in self.item_select_map.values() if data["selected"]
        ]

        if not selected_belege:
            messagebox.showwarning(tr("Keine Belege"), tr("Bitte wählen Sie mindestens einen Beleg aus."))
            return

        target_vk = self.vk_var.get()
        zkz_text = self.zkz_combo.get()
        selected_zkz = zkz_text.split(" ")[0] if zkz_text else "2"

        # All VKZ open the generic detail editor.
        from py_esol.gui.vkz_correction_editor import VKZCorrectionEditorDialog

        parent_tk = self.master
        cb = self.on_complete_callback
        f_path = str(self.file_path)
        o_dir = self.output_dir
        self.destroy()

        VKZCorrectionEditorDialog(
            parent=parent_tk,
            file_path=f_path,
            selected_belegnr_list=selected_belege,
            target_vk=target_vk,
            output_dir=o_dir,
            zuzahlungskennzeichen=selected_zkz,
            on_complete_callback=cb,
        )
