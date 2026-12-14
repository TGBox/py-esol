from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from py_esol import theme as theme_manager
from py_esol.core.correction import (
    format_date_german,
    parse_esol_records_summary,
    read_esol_file_text,
)
from py_esol.i18n import tr


class CorrectionSelectionDialog(tk.Toplevel):
    """Interactive dialog for selecting records, VKZ (02, 03, 04, 10), and options
    when generating a correction invoice or co-payment claim.
    """

    def __init__(
        self,
        parent: tk.Misc,
        file_path: str,
        default_vk: str = "02",
        output_dir: str | None = None,
        on_complete_callback: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)

        self.file_path = Path(file_path)
        self.default_vk = default_vk
        self.output_dir = output_dir
        self.on_complete_callback = on_complete_callback

        self.title(tr("Correction & co-payment configurator"))
        self.geometry("850x720")
        self.minsize(800, 650)
        self.resizable(True, True)

        # Make dialog modal
        top = parent if isinstance(parent, tk.Wm) else parent.winfo_toplevel()
        if isinstance(top, tk.Wm):
            self.transient(top)
        self.grab_set()

        theme_manager.apply_theme(self)

        self._load_records_data()
        self._setup_ui()

    def _load_records_data(self) -> None:
        try:
            content = read_esol_file_text(self.file_path)
            self.records_list = parse_esol_records_summary(content)
        except Exception as e:
            messagebox.showerror(tr("Read error"), tr("Could not read ESOL file:\n{e}").format(e=e))
            self.records_list = []

    def _setup_ui(self) -> None:
        # Header Info
        header_frame = ttk.LabelFrame(self, text=tr(" File information "), padding=10)
        header_frame.pack(fill="x", padx=10, pady=5)

        ttk.Label(
            header_frame,
            text=tr("Source file: {name}").format(name=self.file_path.name),
            font=("Consolas", 10, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            header_frame,
            text=tr("Path: {file_path}").format(file_path=self.file_path),
            font=("Consolas", 9),
        ).pack(anchor="w")

        # Step 1: Record selection
        record_frame = ttk.LabelFrame(self, text=tr(" 1. Select records "), padding=10)
        record_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # Buttons for Select All / Deselect All
        btn_bar = ttk.Frame(record_frame)
        btn_bar.pack(fill="x", pady=(0, 5))

        ttk.Button(btn_bar, text=tr("Select all"), command=self._select_all).pack(
            side="left", padx=2
        )
        ttk.Button(btn_bar, text=tr("Deselect all"), command=self._deselect_all).pack(
            side="left", padx=2
        )

        # Treeview Table
        columns = ("select", "belegnr", "name", "geburtstag", "brutto", "zuzahlung")
        self.tree = ttk.Treeview(
            record_frame, columns=columns, show="headings", selectmode="extended"
        )

        self.tree.heading("select", text=tr("Selection"))
        self.tree.heading("belegnr", text=tr("Record number"))
        self.tree.heading("name", text=tr("Insured person name"))
        self.tree.heading("geburtstag", text=tr("Date of birth"))
        self.tree.heading("brutto", text=tr("Gross (€)"))
        self.tree.heading("zuzahlung", text=tr("Co-payment (€)"))

        self.tree.column("select", width=70, anchor="center")
        self.tree.column("belegnr", width=120, anchor="w")
        self.tree.column("name", width=220, anchor="w")
        self.tree.column("geburtstag", width=100, anchor="center")
        self.tree.column("brutto", width=100, anchor="e")
        self.tree.column("zuzahlung", width=100, anchor="e")

        scrollbar = ttk.Scrollbar(record_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Populate tree items
        self.item_select_map = {}
        for record in self.records_list:
            record_nr = record.get("belegnr", "")
            name = f"{record.get('nachname', '')}, {record.get('vorname', '')}".strip(", ")
            dob_str = format_date_german(record.get("geburtstag", ""))
            gross_str = f"{record.get('brutto', 0.0):.2f}".replace(".", ",")
            copay_str = f"{record.get('total_zuzahlung', 0.0):.2f}".replace(".", ",")

            item_id = self.tree.insert(
                "", "end", values=("[X]", record_nr, name, dob_str, gross_str, copay_str)
            )
            self.item_select_map[item_id] = {"selected": True, "belegnr": record_nr}

        self.tree.bind("<ButtonRelease-1>", self._on_tree_click)

        # Step 2: Options Frame
        opt_frame = ttk.LabelFrame(self, text=tr(" 2. Correction options "), padding=10)
        opt_frame.pack(fill="x", padx=10, pady=5)

        ttk.Label(opt_frame, text=tr("Processing code (VKZ):")).grid(
            row=0, column=0, sticky="w", pady=5
        )

        self.vk_var = tk.StringVar(value=self.default_vk)
        r1 = ttk.Radiobutton(
            opt_frame,
            text=tr("VK 02 — Supplementary claim (partial)"),
            value="02",
            variable=self.vk_var,
        )
        r2 = ttk.Radiobutton(
            opt_frame,
            text=tr("VK 03 — Co-payment claim (§ 43c SGB V)"),
            value="03",
            variable=self.vk_var,
        )
        r3 = ttk.Radiobutton(
            opt_frame,
            text=tr("VK 04 — Corrective invoice (recalculation)"),
            value="04",
            variable=self.vk_var,
        )
        r4 = ttk.Radiobutton(
            opt_frame,
            text=tr("VK 10 — Resumption of blank prescription (§ 125a SGB V)"),
            value="10",
            variable=self.vk_var,
        )

        r1.grid(row=0, column=1, columnspan=2, sticky="w", padx=5)
        r2.grid(row=1, column=1, columnspan=2, sticky="w", padx=5)
        r3.grid(row=2, column=1, columnspan=2, sticky="w", padx=5)
        r4.grid(row=3, column=1, columnspan=2, sticky="w", padx=5)

        ttk.Label(opt_frame, text=tr("Co-payment indicator (ZHE):")).grid(
            row=4, column=0, sticky="w", pady=5
        )
        self.zkz_options = [
            tr("0 — no statutory co-payment"),
            tr("1 — Exempt from co-payment"),
            tr("2 — no co-payment despite written payment request"),
            tr("3 — Co-payment required"),
            tr("4 — Change from co-payment required to exempt"),
            tr("5 — Change from exempt to co-payment required"),
        ]
        self.zkz_combo = ttk.Combobox(
            opt_frame, values=self.zkz_options, state="readonly", width=55
        )
        self.zkz_combo.grid(row=4, column=1, columnspan=3, sticky="w", padx=5, pady=5)
        self.zkz_combo.current(2)  # Default option 2

        # Footer Buttons
        footer_frame = ttk.Frame(self)
        footer_frame.pack(side="bottom", fill="both", padx=10, pady=10, expand=True)

        btn_cancel = ttk.Button(footer_frame, text=tr("Cancel"), command=self.destroy)
        btn_cancel.pack(side="right", padx=5)

        self.btn_generate = ttk.Button(
            footer_frame, text=tr("▶ Generate file"), command=self._generate
        )
        self.btn_generate.pack(side="right", padx=5)

        # Update button text on VK selection change
        r1.configure(command=self._on_vk_changed)
        r2.configure(command=self._on_vk_changed)
        r3.configure(command=self._on_vk_changed)
        r4.configure(command=self._on_vk_changed)
        self._on_vk_changed()

    def _on_vk_changed(self) -> None:
        # All VKZ open the detail editor, so the button text is always the same.
        self.btn_generate.config(text=tr("Continue to detailed correction ▶"))

    def _on_tree_click(self, event: tk.Event[Any]) -> None:
        item_id = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if item_id and col == "#1":  # Column 1 is checkbox
            current = self.item_select_map[item_id]["selected"]
            new_state = not current
            self.item_select_map[item_id]["selected"] = new_state

            vals = list(self.tree.item(item_id, "values"))
            vals[0] = "[X]" if new_state else "[ ]"
            self.tree.item(item_id, values=vals)

    def _select_all(self) -> None:
        for item_id, data in self.item_select_map.items():
            data["selected"] = True
            vals = list(self.tree.item(item_id, "values"))
            vals[0] = "[X]"
            self.tree.item(item_id, values=vals)

    def _deselect_all(self) -> None:
        for item_id, data in self.item_select_map.items():
            data["selected"] = False
            vals = list(self.tree.item(item_id, "values"))
            vals[0] = "[ ]"
            self.tree.item(item_id, values=vals)

    def _generate(self) -> None:
        selected_records = [
            data["belegnr"] for data in self.item_select_map.values() if data["selected"]
        ]

        if not selected_records:
            messagebox.showwarning(tr("No records"), tr("Please select at least one record."))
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
            selected_record_nr_list=selected_records,
            target_vk=target_vk,
            output_dir=o_dir,
            copayment_indicator=selected_zkz,
            on_complete_callback=cb,
        )
