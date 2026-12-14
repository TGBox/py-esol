"""ESOL record dashboard — interactive overview table with KPI tiles,
quick filter/full-text search, status indicators, and support action items.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk
from typing import Any

from py_esol import theme as theme_manager
from py_esol.core import code_lists
from py_esol.core.support import translate_error
from py_esol.i18n import tr


class RecordDashboardFrame(ttk.Frame):
    """Interactive dashboard for support staff to inspect billing records,
    filter items, and focus on validation errors.
    """

    def __init__(
        self,
        parent: tk.Misc,
        on_select_record_cb: Callable[[str], None] | None = None,
        on_open_editor_cb: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent, padding=10)

        self.on_select_record_cb = on_select_record_cb
        self.on_open_editor_cb = on_open_editor_cb

        self.records_list: list[dict[str, Any]] = []
        self.validation_errors: list[str] = []
        self.active_record_nr: str | None = None

        self._setup_ui()

    def _setup_ui(self) -> None:
        # -------------------------------------------------------------
        # 1. KPI tiles (header)
        # -------------------------------------------------------------
        kpi_frame = ttk.Frame(self)
        kpi_frame.pack(fill="x", pady=(0, 10))

        # Card 1: Number of records
        c1 = ttk.LabelFrame(kpi_frame, text=tr(" Number of records "), padding=8)
        c1.pack(side="left", fill="both", expand=True, padx=3)
        self.lbl_kpi_count = ttk.Label(c1, text="0", font=("Consolas", 14, "bold"))
        self.lbl_kpi_count.pack(anchor="center")

        # Card 2: Gross grand total
        c2 = ttk.LabelFrame(kpi_frame, text=tr(" Gross grand total "), padding=8)
        c2.pack(side="left", fill="both", expand=True, padx=3)
        self.lbl_kpi_gross = ttk.Label(c2, text="0,00 €", font=("Consolas", 14, "bold"))
        self.lbl_kpi_gross.pack(anchor="center")

        # Card 3: Total co-payment
        c3 = ttk.LabelFrame(kpi_frame, text=tr(" Total co-payment "), padding=8)
        c3.pack(side="left", fill="both", expand=True, padx=3)
        self.lbl_kpi_zuz = ttk.Label(c3, text="0,00 €", font=("Consolas", 14, "bold"))
        self.lbl_kpi_zuz.pack(anchor="center")

        # Card 4: Validation status
        c4 = ttk.LabelFrame(kpi_frame, text=tr(" Status "), padding=8)
        c4.pack(side="left", fill="both", expand=True, padx=3)
        self.lbl_kpi_status = ttk.Label(c4, text=tr("Not checked"), font=("Consolas", 12, "bold"))
        self.lbl_kpi_status.pack(anchor="center")

        # -------------------------------------------------------------
        # 2. Search & filter bar
        # -------------------------------------------------------------
        filter_bar = ttk.LabelFrame(self, text=tr(" Search & filter "), padding=8)
        filter_bar.pack(fill="x", pady=(0, 10))

        ttk.Label(filter_bar, text=tr("🔍 Full-text search:")).pack(side="left", padx=5)
        self.search_entry = ttk.Entry(filter_bar, width=30)
        self.search_entry.pack(side="left", padx=5)
        self.search_entry.bind("<KeyRelease>", lambda e: self._apply_filters())

        ttk.Label(filter_bar, text=tr("Status filter:")).pack(side="left", padx=(15, 5))
        self.combo_filter = ttk.Combobox(
            filter_bar,
            values=[tr("All records"), tr("Error-free only (green)"), tr("With errors only (red)")],
            state="readonly",
            width=22,
        )
        self.combo_filter.current(0)
        self.combo_filter.pack(side="left", padx=5)
        self.combo_filter.bind("<<ComboboxSelected>>", lambda e: self._apply_filters())

        ttk.Button(filter_bar, text=tr("Reset filters"), command=self._reset_filters).pack(
            side="right", padx=5
        )

        # -------------------------------------------------------------
        # 3. Master-Detail Paned Window
        # -------------------------------------------------------------
        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # Left Pane: Record table
        left_frame = ttk.LabelFrame(paned, text=tr(" Record overview "), padding=5)
        paned.add(left_frame, weight=3)

        cols = ("belegnr", "name", "versnr", "brutto", "zuzahlung", "status")
        self.record_tree = ttk.Treeview(
            left_frame, columns=cols, show="headings", selectmode="browse"
        )

        self.record_tree.heading("belegnr", text=tr("Record no."))
        self.record_tree.heading("name", text=tr("Insured person name"))
        self.record_tree.heading("versnr", text=tr("Insured person ID"))
        self.record_tree.heading("brutto", text=tr("Gross (€)"))
        self.record_tree.heading("zuzahlung", text=tr("Co-payment (€)"))
        self.record_tree.heading("status", text=tr("Status"))

        self.record_tree.column("belegnr", width=100, anchor="w")
        self.record_tree.column("name", width=180, anchor="w")
        self.record_tree.column("versnr", width=110, anchor="center")
        self.record_tree.column("brutto", width=90, anchor="e")
        self.record_tree.column("zuzahlung", width=90, anchor="e")
        self.record_tree.column("status", width=90, anchor="center")

        sb_y = ttk.Scrollbar(left_frame, orient="vertical", command=self.record_tree.yview)
        self.record_tree.configure(yscrollcommand=sb_y.set)

        self.record_tree.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")

        self.record_tree.bind("<<TreeviewSelect>>", self._on_record_selected)
        self.record_tree.bind("<Double-1>", lambda _e: self._trigger_editor())

        # Right Pane: Support instructions & detail focus
        right_frame = ttk.LabelFrame(paned, text=tr(" Support instructions & details "), padding=8)
        paned.add(right_frame, weight=2)

        self.lbl_selected_title = ttk.Label(
            right_frame, text=tr("No record selected"), font=("Consolas", 11, "bold")
        )
        self.lbl_selected_title.pack(anchor="w", pady=(0, 5))

        # Detail notebook with two tabs: Support/Errors and Prescribed services
        self.detail_notebook = ttk.Notebook(right_frame)
        self.detail_notebook.pack(fill="both", expand=True, pady=3)

        # Tab 1: Support instructions & errors
        self.tab_info = ttk.Frame(self.detail_notebook, padding=2)
        self.detail_notebook.add(self.tab_info, text=tr(" ⚠️ Hotline instructions & analysis "))

        self.info_box = tk.Text(
            self.tab_info, wrap="word", font=("Segoe UI", 9), height=11, state="disabled"
        )
        self.info_box.pack(fill="both", expand=True)

        # Tab 2: Prescribed services & items
        self.tab_positions = ttk.Frame(self.detail_notebook, padding=2)
        self.detail_notebook.add(self.tab_positions, text=tr(" 💶 Prescribed services "))

        pos_cols = ("tag", "code", "bezeichnung", "menge", "einzel", "gesamt")
        self.record_pos_tree = ttk.Treeview(
            self.tab_positions, columns=pos_cols, show="headings", selectmode="browse"
        )
        self.record_pos_tree.heading("tag", text=tr("Tag"))
        self.record_pos_tree.heading("code", text=tr("Code"))
        self.record_pos_tree.heading("bezeichnung", text=tr("Description (plain text)"))
        self.record_pos_tree.heading("menge", text=tr("Quantity"))
        self.record_pos_tree.heading("einzel", text=tr("Unit €"))
        self.record_pos_tree.heading("gesamt", text=tr("Total €"))

        self.record_pos_tree.column("tag", width=45, minwidth=35, anchor="center")
        self.record_pos_tree.column("code", width=70, minwidth=55, anchor="w")
        self.record_pos_tree.column("bezeichnung", width=180, minwidth=110, anchor="w")
        self.record_pos_tree.column("menge", width=55, minwidth=40, anchor="e")
        self.record_pos_tree.column("einzel", width=65, minwidth=50, anchor="e")
        self.record_pos_tree.column("gesamt", width=70, minwidth=55, anchor="e")

        sb_pos_y = ttk.Scrollbar(
            self.tab_positions, orient="vertical", command=self.record_pos_tree.yview
        )
        self.record_pos_tree.configure(yscrollcommand=sb_pos_y.set)
        self.record_pos_tree.pack(side="left", fill="both", expand=True)
        sb_pos_y.pack(side="right", fill="y")

        # Action Buttons below detail box
        btn_bar = ttk.Frame(right_frame)
        btn_bar.pack(fill="x", pady=(8, 0))

        self.btn_preview = ttk.Button(
            btn_bar, text=tr("📜 Show in prescription form"), command=self._trigger_preview
        )
        self.btn_preview.pack(fill="x", pady=2)

        self.btn_editor = ttk.Button(
            btn_bar, text=tr("🛠️ Edit in correction editor"), command=self._trigger_editor
        )
        self.btn_editor.pack(fill="x", pady=2)

    def apply_theme(self, mode: str | None = None) -> None:
        colors = theme_manager.get_theme_colors(mode)
        self.info_box.config(
            bg=colors["entry_bg"],
            fg=colors["entry_fg"],
            insertbackground=colors["entry_fg"],
        )
        self.info_box.tag_config("ERROR", foreground=colors["log_error"])
        self.info_box.tag_config("OK", foreground=colors["log_ok"])
        self.info_box.tag_config("HEADER", foreground=colors.get("log_header", "#0066cc"))

    def load_data(
        self, records_summary: list[dict[str, Any]], validation_errors: list[str]
    ) -> None:
        """Load record summary data and validation errors into the dashboard."""
        self.records_list = records_summary
        self.validation_errors = validation_errors

        # Update KPI tiles
        total_count = len(records_summary)
        total_gross = sum(b.get("brutto", 0.0) for b in records_summary)
        total_copay = sum(b.get("total_zuzahlung", 0.0) for b in records_summary)

        self.lbl_kpi_count.config(text=str(total_count))
        self.lbl_kpi_gross.config(text=f"{total_gross:.2f} €".replace(".", ","))
        self.lbl_kpi_zuz.config(text=f"{total_copay:.2f} €".replace(".", ","))

        colors = theme_manager.get_theme_colors()
        if validation_errors:
            self.lbl_kpi_status.config(
                text=tr("⚠️ {n_validation_errors} errors").format(
                    n_validation_errors=len(validation_errors)
                ),
                foreground=colors["log_error"],
            )
        else:
            self.lbl_kpi_status.config(text=tr("✅ Error-free"), foreground=colors["log_ok"])

        self._apply_filters()

    def _reset_filters(self) -> None:
        self.search_entry.delete(0, tk.END)
        self.combo_filter.current(0)
        self._apply_filters()

    def _apply_filters(self) -> None:
        for item in self.record_tree.get_children():
            self.record_tree.delete(item)

        search_term = self.search_entry.get().strip().lower()
        # Compare index rather than text because combo entries are translated
        filter_mode = self.combo_filter.current()

        for record in self.records_list:
            record_nr = str(record.get("belegnr", ""))
            last_name = str(record.get("nachname", ""))
            first_name = str(record.get("vorname", ""))
            insured_nr = str(record.get("versichertennummer", ""))
            name = f"{last_name}, {first_name}".strip(", ")
            gross_str = f"{record.get('brutto', 0.0):.2f}".replace(".", ",")
            copay_str = f"{record.get('total_zuzahlung', 0.0):.2f}".replace(".", ",")

            has_error = (
                any(record_nr in err for err in self.validation_errors)
                if self.validation_errors
                else False
            )
            status_text = tr("❌ Error") if has_error else tr("✅ OK")

            # Filter check 1: Status
            if filter_mode == 1 and has_error:
                continue
            if filter_mode == 2 and not has_error:
                continue

            # Filter check 2: Search term
            if search_term:
                match = (
                    search_term in record_nr.lower()
                    or search_term in name.lower()
                    or search_term in insured_nr.lower()
                )
                if not match:
                    continue

            self.record_tree.insert(
                "",
                "end",
                iid=record_nr,
                values=(record_nr, name, insured_nr, gross_str, copay_str, status_text),
            )

        # Select first item if available
        children = self.record_tree.get_children()
        if children:
            self.record_tree.selection_set(children[0])
            self._on_record_selected(None)

    def _on_record_selected(self, event: tk.Event[Any] | None) -> None:
        sel = self.record_tree.selection()
        if not sel:
            return

        record_nr = sel[0]
        self.active_record_nr = record_nr

        record = next((x for x in self.records_list if str(x.get("belegnr")) == record_nr), None)
        if not record:
            return

        name = f"{record.get('nachname', '')}, {record.get('vorname', '')}".strip(", ")
        self.lbl_selected_title.config(
            text=tr("Record no. {b_nr} — {name}").format(b_nr=record_nr, name=name)
        )

        # Update positions tree and info text
        for item in self.record_pos_tree.get_children():
            self.record_pos_tree.delete(item)

        positions = record.get("positions", [])
        # Nursing care entries in codelisten.json are grouped by billing code,
        # not by tariff code.
        record_billing_code = str(record.get("abrechnungscode", "") or "")

        for idx, pos in enumerate(positions):
            p_tag = str(pos.get("tag", "EHE"))
            p_code = str(pos.get("code", ""))
            p_desc = (
                pos.get("code_klartext")
                or pos.get("bezeichnung")
                or code_lists.lookup_position(p_code, pos.get("abr_code") or record_billing_code)
                or "—"
            )
            p_qty = f"{pos.get('anzahl', 0.0):g}"
            p_unit = f"{pos.get('einzelbetrag', 0.0):.2f}".replace(".", ",")
            p_total = f"{pos.get('gesamtbetrag', 0.0):.2f}".replace(".", ",")
            self.record_pos_tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(p_tag, p_code, p_desc, p_qty, p_unit, p_total),
            )

        self.detail_notebook.tab(
            self.tab_positions,
            text=tr(" 💶 Prescribed services ({n_positions}) ").format(n_positions=len(positions)),
        )

        # Build support instruction text
        self.info_box.config(state="normal")
        self.info_box.delete("1.0", tk.END)

        self.info_box.insert(tk.END, tr("PATIENT: {name}\n").format(name=name))
        self.info_box.insert(
            tk.END,
            tr("Insurance number: {insured_number}\n").format(
                insured_number=record.get("versichertennummer", "-")
            ),
        )
        self.info_box.insert(
            tk.END,
            tr("Tariff code: {tariff_indicator}\n\n").format(
                tariff_indicator=record.get("tarifkennzeichen", "-")
            ),
        )

        if positions:
            self.info_box.insert(tk.END, tr("PRESCRIBED SERVICES & ITEMS:\n"), "HEADER")
            for pos in positions:
                p_code = str(pos.get("code", ""))
                p_desc = (
                    pos.get("code_klartext")
                    or pos.get("bezeichnung")
                    or code_lists.lookup_position(
                        p_code, pos.get("abr_code") or record_billing_code
                    )
                    or tr("No plain text available")
                )
                p_qty = f"{pos.get('anzahl', 0.0):g}"
                p_unit = f"{pos.get('einzelbetrag', 0.0):.2f}".replace(".", ",")
                p_total = f"{pos.get('gesamtbetrag', 0.0):.2f}".replace(".", ",")
                self.info_box.insert(
                    tk.END,
                    tr(
                        "• {p_code}: {p_bez}\n   Quantity: {p_quantity} × {p_single} € = {p_ges} "
                        "€\n"
                    ).format(
                        p_code=p_code,
                        p_bez=p_desc,
                        p_quantity=p_qty,
                        p_single=p_unit,
                        p_ges=p_total,
                    ),
                )
            self.info_box.insert(tk.END, "\n")

        matching_errors = [err for err in self.validation_errors if record_nr in err]
        if matching_errors:
            self.info_box.insert(tk.END, tr("⚠️ RECORD-SPECIFIC ERRORS:\n"), "ERROR")
            for err in matching_errors:
                trans = translate_error(err)
                self.info_box.insert(tk.END, f"• {trans['title']}\n")
                self.info_box.insert(tk.END, tr("  Log: {err}\n").format(err=err))
                self.info_box.insert(
                    tk.END, tr("  Cause: {explanation}\n").format(explanation=trans["explanation"])
                )
                self.info_box.insert(
                    tk.END, tr("  👉 ACTION: {action}\n\n").format(action=trans["action"])
                )
            # If errors exist, make the error tab active
            self.detail_notebook.select(self.tab_info)
        elif self.validation_errors:
            self.info_box.insert(tk.END, tr("✅ This record is error-free.\n"))
            self.info_box.insert(tk.END, tr("However, there are general file/header errors:\n"))
            for err in self.validation_errors[:3]:
                trans = translate_error(err)
                self.info_box.insert(tk.END, f"• {trans['title']}: {trans['action']}\n")
        else:
            self.info_box.insert(tk.END, tr("✅ Record is completely valid and error-free.\n"))
            self.info_box.insert(tk.END, tr("No action required.\n"))

        self.info_box.config(state="disabled")

        if self.on_select_record_cb:
            self.on_select_record_cb(record_nr)

    def _trigger_preview(self) -> None:
        if self.active_record_nr and self.on_select_record_cb:
            self.on_select_record_cb(self.active_record_nr)

    def _trigger_editor(self) -> None:
        if self.active_record_nr and self.on_open_editor_cb:
            self.on_open_editor_cb(self.active_record_nr)
