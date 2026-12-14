from __future__ import annotations

import contextlib
import copy
import datetime
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk
from typing import Any, Literal

from py_esol import theme as theme_manager
from py_esol.core import code_lists
from py_esol.core.correction import (
    check_iso_8859_1,
    copayment_without_flat_fee,
    format_date_german,
    generate_correction_esol,
    generate_correction_file,
    next_free_esol_number,
    parse_date_to_iso,
    parse_esol_records_summary,
    quantity_diff_modifications,
    read_esol_file_text,
    vk02_unchanged_records,
    vk03_excluded_records,
)
from py_esol.core.validator import EsolValidator
from py_esol.i18n import tr

# Human-readable labels for each supported VKZ
_VKZ_LABELS: dict[str, str] = {
    "02": "Nachforderung (VKZ 02)",
    "03": "Zuzahlungsforderung (VKZ 03)",
    "04": "Korrekturrechnung (VKZ 04)",
    "10": "Wiederaufnahme Blankoverordnung (VKZ 10)",
}


class PositionSearchDialog(tk.Toplevel):
    """Search and selection dialog for official service codes.

    Supports full-text search by code, description, and specialty area.
    """

    def __init__(self, parent: tk.Misc, initial_search: str = "") -> None:
        super().__init__(parent)
        self.title(tr("Search & select service item"))
        self.geometry("780x520")
        self.minsize(620, 400)
        top = parent if isinstance(parent, tk.Wm) else parent.winfo_toplevel()
        if isinstance(top, tk.Wm):
            self.transient(top)
        self.grab_set()

        theme_manager.apply_theme(self)

        self.selected_code: str | None = None
        self.selected_bez: str | None = None
        self._all_positions = code_lists.all_positions()

        self._setup_ui(initial_search)

    def _setup_ui(self, initial_search: str) -> None:
        top_frame = ttk.Frame(self, padding=10)
        top_frame.pack(fill="x")

        ttk.Label(top_frame, text=tr("🔍 Search:")).pack(side="left", padx=5)
        self.search_entry = ttk.Entry(top_frame, width=35)
        self.search_entry.pack(side="left", padx=5, fill="x", expand=True)
        self.search_entry.insert(0, initial_search)
        self.search_entry.bind("<KeyRelease>", lambda e: self._filter())

        self.lbl_count = ttk.Label(top_frame, text="", font=("Segoe UI", 9))
        self.lbl_count.pack(side="right", padx=5)

        table_frame = ttk.Frame(self, padding=(10, 0, 10, 10))
        table_frame.pack(fill="both", expand=True)

        cols = ("code", "bezeichnung", "bereich", "quelle")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("code", text=tr("Code"))
        self.tree.heading("bezeichnung", text=tr("Description (plain text)"))
        self.tree.heading("bereich", text=tr("Area / group"))
        self.tree.heading("quelle", text=tr("Source"))

        self.tree.column("code", width=100, minwidth=80, anchor="w")
        self.tree.column("bezeichnung", width=400, minwidth=220, anchor="w")
        self.tree.column("bereich", width=170, minwidth=100, anchor="w")
        self.tree.column("quelle", width=80, minwidth=60, anchor="center")

        sb_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self._select())
        self.tree.bind("<Return>", lambda e: self._select())

        btn_frame = ttk.Frame(self, padding=10)
        btn_frame.pack(fill="x", side="bottom")

        ttk.Button(btn_frame, text=tr("Cancel"), command=self.destroy).pack(side="right", padx=5)
        ttk.Button(btn_frame, text=tr("✓ Select"), command=self._select).pack(side="right", padx=5)

        self._filter()
        self.search_entry.focus_set()

    def _filter(self) -> None:
        term = self.search_entry.get().strip().lower()
        for item in self.tree.get_children():
            self.tree.delete(item)

        matches = code_lists.all_positions(term)

        for pos in matches[:350]:
            self.tree.insert(
                "",
                "end",
                values=(pos["code"], pos["bezeichnung"], pos["bereich"] or "—", pos["quelle"]),
            )

        total = len(self._all_positions)
        visible = len(matches)
        if term:
            self.lbl_count.config(
                text=tr("{visible} of {total} items").format(visible=visible, total=total)
            )
        else:
            self.lbl_count.config(text=tr("{total} items").format(total=total))

        children = self.tree.get_children()
        if children:
            self.tree.selection_set(children[0])

    def _select(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        if vals:
            self.selected_code = vals[0]
            self.selected_bez = vals[1]
        self.destroy()


class PositionEditDialog(tk.Toplevel):
    """
    Sub-dialog to add or edit an individual billing position (EHE, ENF, EHI, EHK, etc.).
    Includes live clear-text description and official code catalog search.
    """

    def __init__(
        self,
        parent: tk.Misc,
        position_data: dict[str, Any] | None = None,
        default_tariff_code: str = "",
        default_abr_code: str = "",
        title: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.title(
            title or (tr("Edit service item") if position_data else tr("Add new service item"))
        )
        self.geometry("540x560")
        self.minsize(480, 450)
        self.resizable(True, True)
        top = parent if isinstance(parent, tk.Wm) else parent.winfo_toplevel()
        if isinstance(top, tk.Wm):
            self.transient(top)
        self.grab_set()

        theme_manager.apply_theme(self)

        self.result: dict[str, Any] | None = None
        self.position_data = position_data or {}
        self.default_tariff_code = default_tariff_code
        # Billing code for plain-text lookup (codelisten.json is indexed by it)
        self.abr_code = str(self.position_data.get("abr_code") or default_abr_code or "")

        self._setup_ui()

    def _setup_ui(self) -> None:
        pad: dict[str, Any] = {"padx": 10, "pady": 5}

        frame = ttk.Frame(self, padding=15)
        frame.pack(fill="both", expand=True)

        # Segment type
        ttk.Label(frame, text=tr("Segment type:")).grid(row=0, column=0, sticky="w", **pad)
        self.tag_combo = ttk.Combobox(
            frame,
            values=["EHE", "ENF", "EHI", "EHK", "EKT", "EHB", "ESP"],
            state="readonly",
            width=15,
        )
        self.tag_combo.set(self.position_data.get("tag", "EHE"))
        self.tag_combo.grid(row=0, column=1, sticky="w", **pad)

        # Service code + search button
        ttk.Label(frame, text=tr("Service code:")).grid(row=1, column=0, sticky="w", **pad)
        code_box = ttk.Frame(frame)
        code_box.grid(row=1, column=1, sticky="w", **pad)

        self.code_entry = ttk.Entry(code_box, width=16)
        self.code_entry.insert(0, str(self.position_data.get("code", "")))
        self.code_entry.pack(side="left")
        self.code_entry.bind("<KeyRelease>", self._on_code_changed)

        btn_search = ttk.Button(code_box, text=tr("🔍 Search..."), command=self._open_code_search)
        btn_search.pack(side="left", padx=(6, 0))

        # Dynamic plain-text preview
        self.lbl_code_desc = ttk.Label(
            frame, text="", font=("Segoe UI", 9, "italic"), wraplength=360, justify="left"
        )
        self.lbl_code_desc.grid(row=2, column=1, sticky="w", padx=10, pady=(0, 6))

        # Tariff code
        ttk.Label(frame, text=tr("Tariff code (10 digits):")).grid(
            row=3, column=0, sticky="w", **pad
        )
        self.tariff_entry = ttk.Entry(frame, width=25)
        tkz = self.position_data.get("tarif_kz") or self.default_tariff_code
        self.tariff_entry.insert(0, str(tkz))
        self.tariff_entry.grid(row=3, column=1, sticky="w", **pad)

        # Treatment date (DD.MM.YYYY)
        ttk.Label(frame, text=tr("Treatment date (DD.MM.YYYY):")).grid(
            row=4, column=0, sticky="w", **pad
        )
        self.date_entry = ttk.Entry(frame, width=20)
        raw_date = str(self.position_data.get("datum", datetime.datetime.now().strftime("%Y%m%d")))
        format_date = format_date_german(raw_date) if raw_date else ""
        self.date_entry.insert(0, format_date)
        self.date_entry.grid(row=4, column=1, sticky="w", **pad)

        # Quantity
        ttk.Label(frame, text=tr("Quantity:")).grid(row=5, column=0, sticky="w", **pad)
        self.count_entry = ttk.Entry(frame, width=15)
        self.count_entry.insert(0, f"{self.position_data.get('anzahl', 1.0):g}")
        self.count_entry.grid(row=5, column=1, sticky="w", **pad)

        # Unit price (€)
        ttk.Label(frame, text=tr("Unit price (€):")).grid(row=6, column=0, sticky="w", **pad)
        self.single_entry = ttk.Entry(frame, width=15)
        unit_val = self.position_data.get("einzelbetrag", 0.0)
        self.single_entry.insert(0, f"{unit_val:.2f}".replace(".", ","))
        self.single_entry.grid(row=6, column=1, sticky="w", **pad)

        # Co-payment per unit (€)
        ttk.Label(frame, text=tr("Co-payment per unit (€):")).grid(
            row=7, column=0, sticky="w", **pad
        )
        self.zuz_entry = ttk.Entry(frame, width=15)
        copay_val = self.position_data.get("zuzahlung", 0.0)
        self.zuz_entry.insert(0, f"{copay_val:.2f}".replace(".", ","))
        self.zuz_entry.grid(row=7, column=1, sticky="w", **pad)

        # Buttons
        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=8, column=0, columnspan=2, pady=18, sticky="e")

        ttk.Button(btn_frame, text=tr("Cancel"), command=self.destroy).pack(side="right", padx=5)
        ttk.Button(btn_frame, text=tr("Save"), command=self._save).pack(side="right", padx=5)

        self._on_code_changed()

    def _on_code_changed(self, event: tk.Event[Any] | None = None) -> None:
        code = self.code_entry.get().strip()
        if not code:
            self.lbl_code_desc.config(text="", foreground="")
            return
        info = code_lists.position_info(code, self.abr_code)
        desc = info.get("bezeichnung", "")
        if desc:
            area = f" ({info['bereich']})" if info.get("bereich") else ""
            self.lbl_code_desc.config(text=f"✓ {desc}{area}", foreground="#2e7d32")
        else:
            self.lbl_code_desc.config(
                text=tr("ℹ️ No plain text in the code list"), foreground="#888888"
            )

    def _open_code_search(self) -> None:
        current_code = self.code_entry.get().strip()
        dlg = PositionSearchDialog(self, initial_search=current_code)
        self.wait_window(dlg)
        if dlg.selected_code:
            self.code_entry.delete(0, tk.END)
            self.code_entry.insert(0, dlg.selected_code)
            self._on_code_changed()

    def _save(self) -> None:
        try:
            tag = self.tag_combo.get().strip()
            code = self.code_entry.get().strip()
            tariff_code = self.tariff_entry.get().strip()
            date_raw = self.date_entry.get().strip()
            date_iso = parse_date_to_iso(date_raw)

            qty_str = self.count_entry.get().strip().replace(",", ".")
            qty = float(qty_str) if qty_str else 0.0

            unit_str = self.single_entry.get().strip().replace(",", ".")
            unit_price = float(unit_str) if unit_str else 0.0

            copay_str = self.zuz_entry.get().strip().replace(",", ".")
            copay = float(copay_str) if copay_str else 0.0

            if not code:
                messagebox.showwarning(tr("Input error"), tr("Please enter a service code."))
                return

            if date_raw and not (len(date_iso) == 8 and date_iso.isdigit()):
                messagebox.showwarning(
                    tr("Input error"),
                    tr(
                        "Please enter a valid treatment date in the format DD.MM.YYYY "
                        "(e.g. 04.12.2025)."
                    ),
                )
                return

            self.result = {
                "tag": tag,
                "code": code,
                "code_klartext": code_lists.lookup_position(code, self.abr_code),
                # Without it the generator falls back to billing code "26"
                "abr_code": self.abr_code,
                "tarif_kz": tariff_code,
                "datum": date_iso,
                "anzahl": qty,
                "einzelbetrag": round(unit_price, 2),
                "gesamtbetrag": round(qty * unit_price, 2),
                "zuzahlung": round(copay, 2),
                "zuzahlung_gesamt": round(qty * copay, 2),
            }
            self.destroy()
        except ValueError:
            messagebox.showerror(
                tr("Input error"),
                tr("Please enter valid numbers for quantity, unit price and co-payment."),
            )


class VKZCorrectionEditorDialog(tk.Toplevel):
    """Generic master-detail editor dialog for all VKZ (02, 03, 04, 10).

    Allows targeted selection and adjustment of prices, items, dates, and
    tariffs for all types of correction invoices.
    """

    def __init__(
        self,
        parent: tk.Misc,
        file_path: str,
        selected_record_nr_list: list[str],
        target_vk: str = "02",
        output_dir: str | None = None,
        new_rec_nr: str | None = None,
        new_rec_date: str | None = None,
        copayment_indicator: str | None = None,
        on_complete_callback: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)

        self.file_path = Path(file_path)
        self.selected_record_nr_list = selected_record_nr_list
        self.target_vk = target_vk
        self.output_dir = output_dir
        self.new_rec_nr = new_rec_nr
        self.new_rec_date = new_rec_date
        self.copayment_indicator = copayment_indicator
        self.on_complete_callback = on_complete_callback

        vkz_label = _VKZ_LABELS.get(target_vk, f"VKZ {target_vk}")
        self.title(
            tr("VKZ {target_vk} — detailed correction editor ({vkz_label})").format(
                target_vk=target_vk, vkz_label=vkz_label
            )
        )
        self.geometry("1280x820")
        self.minsize(950, 650)
        self.resizable(True, True)

        # Make dialog modal
        top = parent if isinstance(parent, tk.Wm) else parent.winfo_toplevel()
        if isinstance(top, tk.Wm):
            self.transient(top)
        self.grab_set()

        theme_manager.apply_theme(self)

        # Load raw content and parse Belege
        self.raw_content = read_esol_file_text(self.file_path)
        self.all_records = parse_esol_records_summary(self.raw_content)

        # Filter to selected Belege
        selected_set = set(self.selected_record_nr_list)
        self.records = [b for b in self.all_records if b["belegnr"] in selected_set]

        # Apply global pre-selection if provided by the user
        if self.copayment_indicator is not None:
            for b in self.records:
                b["zuzahlungskennzeichen"] = self.copayment_indicator

        self.records_map: dict[str, dict[str, Any]] = {b["belegnr"]: b for b in self.records}

        # Keep track of original copies for restore
        self.original_records_map: dict[str, dict[str, Any]] = copy.deepcopy(self.records_map)

        # Storage for user modifications per Beleg
        # belegnr -> {"tarifkennzeichen": str, "zuzahlungskennzeichen": str, "positions": list}
        self.modifications: dict[str, dict[str, Any]] = {}

        # Manually edited version of the full correction file.
        # When set, THIS version is saved instead of regenerating.
        self.manual_content: str | None = None
        # Guard against self-triggering: while the preview is filled
        # programmatically, <<Modified>> must not count as manual editing.
        self._filling_preview: bool = False
        # Most recently populated preview text. Tk delivers <<Modified>>
        # asynchronously from the event loop after _filling_preview is False
        # again, so only actual deviations from this text count as manual edits.
        self._last_preview: str | None = None

        self.active_record_nr: str | None = self.records[0]["belegnr"] if self.records else None

        self._setup_ui()
        if self.active_record_nr:
            self._select_record(self.active_record_nr)

    def _setup_ui(self) -> None:
        vkz_label = _VKZ_LABELS.get(self.target_vk, f"VKZ {self.target_vk}")

        # Top Header Info
        header = ttk.Frame(self, padding=(10, 8))
        header.pack(fill="x")

        ttk.Label(
            header,
            text=tr("VKZ {target_vk} correction specification for {n_records} records").format(
                target_vk=self.target_vk, n_records=len(self.records)
            ),
            font=("Consolas", 12, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            header,
            text=tr("Source file: {name}  |  Type: {vkz_label}").format(
                name=self.file_path.name, vkz_label=vkz_label
            ),
            font=("Consolas", 9),
        ).pack(anchor="w")

        # Main PanedWindow (Master-Detail Split)
        main_paned = ttk.PanedWindow(self, orient="horizontal")
        main_paned.pack(fill="both", expand=True, padx=10, pady=5)

        # -------------------------------------------------------------
        # Left Pane: Beleg List (Master)
        # -------------------------------------------------------------
        left_frame = ttk.LabelFrame(main_paned, text=tr(" Records (selection) "), padding=5)
        main_paned.add(left_frame, weight=1)

        tree_cols = ("belegnr", "name", "status")
        self.record_tree = ttk.Treeview(
            left_frame, columns=tree_cols, show="headings", selectmode="browse"
        )
        self.record_tree.heading("belegnr", text=tr("Record no."))
        self.record_tree.heading("name", text=tr("Insured person"))
        self.record_tree.heading("status", text=tr("Status"))

        self.record_tree.column("belegnr", width=90, anchor="w")
        self.record_tree.column("name", width=140, anchor="w")
        self.record_tree.column("status", width=80, anchor="center")

        b_scroll = ttk.Scrollbar(left_frame, orient="vertical", command=self.record_tree.yview)
        self.record_tree.configure(yscrollcommand=b_scroll.set)

        self.record_tree.pack(side="left", fill="both", expand=True)
        b_scroll.pack(side="right", fill="y")

        self.record_tree.bind("<<TreeviewSelect>>", self._on_record_selected)

        # Populate left tree
        for b in self.records:
            b_nr = b["belegnr"]
            name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
            self.record_tree.insert("", "end", iid=b_nr, values=(b_nr, name, tr("Unchanged")))

        # -------------------------------------------------------------
        # Right Pane: Tabs / Detail Editor (Detail)
        # -------------------------------------------------------------
        right_frame = ttk.Frame(main_paned)
        main_paned.add(right_frame, weight=3)

        self.notebook = ttk.Notebook(right_frame)
        self.notebook.pack(fill="both", expand=True)

        # Tab 1: Master data & tariff
        self.tab_meta = ttk.Frame(self.notebook, padding=15)
        self.notebook.add(self.tab_meta, text=tr(" 📋 Master data & tariff "))
        self._setup_meta_tab()

        # Tab 2: Service items & appointments
        self.tab_pos = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.tab_pos, text=tr(" 💶 Service items & appointments "))
        self._setup_positions_tab()

        # Tab 3: Preview & EDIFACT diff
        self.tab_diff = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.tab_diff, text=tr(" 🔍 Preview & EDIFACT diff "))
        self._setup_diff_tab()

        # Automatically update preview when switching to preview tab
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # -------------------------------------------------------------
        # Footer Action Bar
        # -------------------------------------------------------------
        footer = ttk.Frame(self, padding=10)
        footer.pack(fill="x", side="bottom")

        btn_cancel = ttk.Button(footer, text=tr("Cancel"), command=self.destroy)
        btn_cancel.pack(side="right", padx=5)

        btn_generate = ttk.Button(
            footer,
            text=tr("▶ Generate correction file (VKZ {target_vk})").format(
                target_vk=self.target_vk
            ),
            command=self._generate_correction,
        )
        btn_generate.pack(side="right", padx=5)

    def _confirm_excluded_records(self, is_manual: bool) -> bool:
        """Inform the user before saving about records with nothing to claim.

        Records without claimable co-payments are omitted from the output file.
        Returning False aborts saving.
        """
        if self.target_vk != "03" or is_manual:
            return True

        try:
            excluded = vk03_excluded_records(
                self.raw_content,
                selected_record_nr_list=self.selected_record_nr_list,
                copayment_indicator=self.copayment_indicator,
                record_modifications=self.modifications,
            )
        except Exception:
            return True  # Informational check; must not block saving

        if not excluded:
            return True

        lines = "\n".join(
            tr("  • Record {record_nr} ({copayment} €): {reason}").format(
                record_nr=e["belegnr"], copayment=e["zuzahlung"], reason=e["grund"]
            )
            for e in excluded[:12]
        )
        if len(excluded) > 12:
            lines += tr("\n  • … and {v2} more").format(v2=len(excluded) - 12)

        remaining = len(self.selected_record_nr_list) - len(excluded)
        if remaining <= 0:
            messagebox.showerror(
                tr("No claimable record"),
                tr(
                    "None of the {n_selected_record_nr_list} selected records has a co-payment "
                    "that "
                    "could be claimed:\n\n{lines}\n\nA co-payment claim under § 43c SGB V "
                    "requires a co-payment that could not be collected. No file is created."
                ).format(n_selected_record_nr_list=len(self.selected_record_nr_list), lines=lines),
            )
            return False

        return messagebox.askokcancel(
            tr("Records without a claim will be left out"),
            tr(
                "{n_excluded} of {n_selected_record_nr_list} records are not included in "
                "the file:\n\n{lines}\n\nThe file therefore contains {remaining} record(s). "
                "Continue?"
            ).format(
                n_excluded=len(excluded),
                n_selected_record_nr_list=len(self.selected_record_nr_list),
                lines=lines,
                remaining=remaining,
            ),
        )

    def _confirm_unchanged_records(self, is_manual_edit: bool) -> bool:
        """VKZ 02: warn about records copied unchanged from the initial invoice.

        Per TA1 section 7.4.1, a supplementary claim may only contain items,
        quantity, or price differences missing from the initial invoice.
        Returning False aborts saving.
        """
        if self.target_vk != "02" or is_manual_edit:
            return True
        try:
            matches = vk02_unchanged_records(
                self.raw_content,
                selected_record_nr_list=self.selected_record_nr_list,
                record_modifications=self.modifications,
            )
        except Exception:
            return True  # Informational check; must not block saving
        if not matches:
            return True

        lines = "\n".join(
            tr("  • Record {record_nr} ({name}): {reason}").format(
                record_nr=t["belegnr"], name=t["name"], reason=t["grund"]
            )
            for t in matches[:12]
        )
        if len(matches) > 12:
            lines += tr("\n  • … and {v2} more").format(v2=len(matches) - 12)
        return messagebox.askyesno(
            tr("Supplementary claim contains items already billed"),
            tr(
                "{n_hits} of {n_selected_record_nr_list} records appear in the supplementary "
                "claim exactly as in the initial invoice:\n\n{lines}\n\nAccording to "
                "Annex 1, section 7.4.1, a supplementary claim (VKZ 02) may only contain "
                "items, quantity or price differences that were missing from the initial "
                "invoice. Saved like this, the file claims these records a second time.\n\n"
                'If a quantity is missing per appointment, use the button "Quantity difference '
                'per appointment".\n\nSave anyway?'
            ).format(
                n_hits=len(matches),
                n_selected_record_nr_list=len(self.selected_record_nr_list),
                lines=lines,
            ),
            default="no",
        )

    def _apply_quantity_diff(self, difference: float | None = None, ask: bool = True) -> None:
        """VKZ 02: apply a quantity-difference supplementary claim to all records.

        Keeps only time-interval items (from data/zeitintervall_positionen.json)
        with quantity = differenz, drops other items and the €10 flat co-payment,
        and removes records without time-interval items from the selection.
        ``differenz`` and ``nachfragen`` allow non-interactive use in tests.
        """
        if difference is None:
            difference = simpledialog.askfloat(
                tr("Quantity difference per appointment"),
                tr(
                    "How many time intervals (15 minutes each) are missing per appointment?\n\n"
                    "Every time-interval item of every record is claimed\nwith this quantity.\n\n"
                    "All other items (needs analysis, flat fee per\nprescription, home visit, "
                    "report …) are dropped, as is\nthe €10 co-payment per prescription — both "
                    "were already\nbilled with the initial invoice (Annex 1, 7.4.1)."
                ),
                parent=self,
                initialvalue=1,
                minvalue=0.01,
            )
            if difference is None:
                return

        try:
            mods, report = quantity_diff_modifications(
                self.raw_content,
                selected_record_nr_list=self.selected_record_nr_list,
                difference=float(difference),
            )
        except ValueError as e:
            if ask:
                messagebox.showerror(tr("Quantity difference not possible"), str(e), parent=self)
            return

        if not mods:
            if ask:
                messagebox.showerror(
                    tr("No time-interval items"),
                    tr(
                        "None of the selected records contains an item from "
                        "data/zeitintervall_positionen.json. Nothing was changed."
                    ),
                    parent=self,
                )
            return

        if (
            ask
            and self.modifications
            and not messagebox.askyesno(
                tr("Overwrite previous changes?"),
                tr(
                    "{n_modifications} record(s) have already been edited. The quantity "
                    "difference replaces their items. Continue?"
                ).format(n_modifications=len(self.modifications)),
                parent=self,
            )
        ):
            return

        # Remove records without time-interval items from selection
        omitted = [b for b in report if b["ausgelassen"]]
        removed_ids = {b["belegnr"] for b in omitted}
        if removed_ids:
            self.selected_record_nr_list = [
                n for n in self.selected_record_nr_list if n not in removed_ids
            ]
            self.records = [b for b in self.records if b["belegnr"] not in removed_ids]
            for b_nr in removed_ids:
                self.records_map.pop(b_nr, None)
                self.modifications.pop(b_nr, None)
                if self.record_tree.exists(b_nr):
                    self.record_tree.delete(b_nr)

        for b_nr, mod in mods.items():
            b = self.records_map.get(b_nr)
            if not b:
                continue
            b["positions"] = copy.deepcopy(mod["positions"])
            b["zuzahlung_pausch"] = 0.0
            self.modifications[b_nr] = {
                "positions": b["positions"],
                "zuzahlung_pausch": 0.0,
            }
            if self.record_tree.exists(b_nr):
                name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
                self.record_tree.item(
                    b_nr,
                    values=(
                        b_nr,
                        name,
                        tr("+{difference:g} per appointment").format(difference=difference),
                    ),
                )

        # Any prior manual preview edit no longer applies
        self.manual_content = None

        if self.active_record_nr not in self.records_map:
            self.active_record_nr = self.records[0]["belegnr"] if self.records else None
        if self.active_record_nr:
            self._select_record(self.active_record_nr)

        if not ask:
            return

        item_count = sum(b["positionen"] for b in report if not b["ausgelassen"])
        text = tr(
            "Quantity difference {difference:g} per appointment set: {n_mods} record(s), "
            "{anz_pos} item(s)."
        ).format(difference=difference, n_mods=len(mods), anz_pos=item_count)
        if omitted:
            text += tr(
                "\n\nWithout a time-interval item, therefore removed from the selection:\n{listing}"
            ).format(
                listing="\n".join(
                    tr("  • Record {record_nr} ({name})").format(
                        record_nr=b["belegnr"], name=b["name"]
                    )
                    for b in omitted[:12]
                )
            )
        with_freetext = [b for b in report if b["freitext"] and not b["ausgelassen"]]
        if with_freetext:
            text += tr(
                "\n\nAttention — these records contain free texts (TXT/MWS) for individual items. "
                "Please check in the preview that they still belong to the right item:\n{listing}"
            ).format(
                listing="\n".join(
                    tr("  • Record {record_nr}").format(record_nr=b["belegnr"])
                    for b in with_freetext[:12]
                )
            )
        messagebox.showinfo(tr("Quantity difference"), text, parent=self)

    def _on_tab_changed(self, event: tk.Event[Any]) -> None:
        selected_tab = self.notebook.select()
        if selected_tab == str(self.tab_diff):
            self._update_diff_preview()

    def _setup_meta_tab(self) -> None:
        pad: dict[str, Any] = {"padx": 10, "pady": 8}

        # Invoice & file settings
        rec_frame = ttk.LabelFrame(self.tab_meta, text=tr(" Invoice & file settings "), padding=10)
        rec_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(rec_frame, text=tr("New invoice number / file name:")).grid(
            row=0, column=0, sticky="w", **pad
        )
        self.entry_rec_nr = ttk.Entry(rec_frame, width=25)
        self.entry_rec_nr.grid(row=0, column=1, sticky="w", **pad)

        # Default: next free ESOL number across source and output folders
        default_rec_nr = self.new_rec_nr or next_free_esol_number(
            self.file_path.parent, Path(self.output_dir) if self.output_dir else None
        )
        self.entry_rec_nr.insert(0, default_rec_nr)
        self.entry_rec_nr.bind("<FocusOut>", lambda e: self._on_meta_changed())

        ttk.Label(rec_frame, text=tr("New invoice date (DD.MM.YYYY):")).grid(
            row=0, column=2, sticky="w", **pad
        )
        self.entry_rec_date = ttk.Entry(rec_frame, width=15)
        self.entry_rec_date.grid(row=0, column=3, sticky="w", **pad)

        if self.new_rec_date:
            default_rec_date = format_date_german(self.new_rec_date)
        else:
            default_rec_date = datetime.datetime.now().strftime("%d.%m.%Y")
        self.entry_rec_date.insert(0, default_rec_date)
        self.entry_rec_date.bind("<FocusOut>", lambda e: self._on_meta_changed())

        # Info Box (Readonly)
        info_frame = ttk.LabelFrame(
            self.tab_meta, text=tr(" Insured person data (original) "), padding=10
        )
        info_frame.pack(fill="x", pady=10)

        self.lbl_ins_name = ttk.Label(
            info_frame, text=tr("Insured person: -"), font=("Consolas", 10, "bold")
        )
        self.lbl_ins_name.grid(row=0, column=0, sticky="w", **pad)

        self.lbl_insured_nr = ttk.Label(info_frame, text=tr("Insurance no.: -"))
        self.lbl_insured_nr.grid(row=0, column=1, sticky="w", **pad)

        self.lbl_birthday = ttk.Label(info_frame, text=tr("Date of birth: -"))
        self.lbl_birthday.grid(row=0, column=2, sticky="w", **pad)

        # Edit Box
        edit_frame = ttk.LabelFrame(
            self.tab_meta, text=tr(" Tariff & billing parameters "), padding=10
        )
        edit_frame.pack(fill="x", pady=10)

        ttk.Label(edit_frame, text=tr("Tariff code (10 digits):")).grid(
            row=0, column=0, sticky="w", **pad
        )
        self.entry_tariff_code = ttk.Entry(edit_frame, width=25)
        self.entry_tariff_code.grid(row=0, column=1, sticky="w", **pad)
        self.entry_tariff_code.bind("<FocusOut>", lambda e: self._on_meta_changed())

        ttk.Label(edit_frame, text=tr("Co-payment indicator (ZHE):")).grid(
            row=1, column=0, sticky="w", **pad
        )
        self.zkz_options = [
            tr("0 — no statutory co-payment"),
            tr("1 — Exempt from co-payment"),
            tr("2 — no co-payment despite written payment request"),
            tr("3 — Co-payment required"),
            tr("4 — Change from co-payment required to exempt"),
            tr("5 — Change from exempt to co-payment required"),
        ]
        self.combo_zkz = ttk.Combobox(
            edit_frame, values=self.zkz_options, state="readonly", width=55
        )
        self.combo_zkz.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
        self.combo_zkz.bind("<<ComboboxSelected>>", lambda e: self._on_meta_changed())

        ttk.Label(edit_frame, text=tr("€10 prescription co-payment:")).grid(
            row=2, column=0, sticky="w", **pad
        )
        self.var_flat = tk.BooleanVar(value=True)
        self.chk_flat = ttk.Checkbutton(
            edit_frame,
            text=tr("Include €10.00 flat fee (patient has not yet paid the €10 fee)"),
            variable=self.var_flat,
            command=self._on_meta_changed,
        )
        self.chk_flat.grid(row=2, column=1, columnspan=2, sticky="w", **pad)

        # Recalculated Sums Display Box
        sum_frame = ttk.LabelFrame(self.tab_meta, text=tr(" Calculated record totals "), padding=10)
        sum_frame.pack(fill="x", pady=10)

        self.lbl_sum_gross = ttk.Label(
            sum_frame, text=tr("Gross: 0,00 €"), font=("Consolas", 10, "bold")
        )
        self.lbl_sum_gross.grid(row=0, column=0, sticky="w", **pad)

        self.lbl_sum_zuz = ttk.Label(
            sum_frame, text=tr("Co-payment: 0,00 €"), font=("Consolas", 10)
        )
        self.lbl_sum_zuz.grid(row=0, column=1, sticky="w", **pad)

        self.lbl_sum_inv = ttk.Label(
            sum_frame, text=tr("Invoice amount (net): 0,00 €"), font=("Consolas", 10, "bold")
        )
        self.lbl_sum_inv.grid(row=0, column=2, sticky="w", **pad)

    def _setup_positions_tab(self) -> None:
        # Action Toolbar
        bar = ttk.Frame(self.tab_pos)
        bar.pack(fill="x", pady=(0, 5))

        ttk.Button(bar, text=tr("➕ Add item"), command=self._add_position).pack(
            side="left", padx=2
        )
        ttk.Button(bar, text=tr("✏ Edit item"), command=self._edit_position).pack(
            side="left", padx=2
        )
        ttk.Button(bar, text=tr("📋 Duplicate item"), command=self._duplicate_position).pack(
            side="left", padx=2
        )
        ttk.Button(bar, text=tr("❌ Remove item"), command=self._delete_position).pack(
            side="left", padx=2
        )
        btn_prices_label = (
            tr("Zero prices — keep co-payment (VKZ 03 claim)")
            if self.target_vk == "03"
            else tr("Zero all prices (co-payment only)")
        )
        ttk.Button(bar, text=btn_prices_label, command=self._zero_prices).pack(side="left", padx=2)
        ttk.Button(
            bar, text=tr("Zero co-payments (keep prices)"), command=self._zero_copayments
        ).pack(side="left", padx=2)
        if self.target_vk == "02":
            ttk.Button(
                bar,
                text=tr("Quantity difference per appointment (all records) …"),
                command=self._apply_quantity_diff,
            ).pack(side="left", padx=2)
        ttk.Button(bar, text=tr("🔄 Restore original"), command=self._restore_original_record).pack(
            side="right", padx=2
        )

        # Positions Treeview Table
        cols = (
            "tag",
            "code",
            "bezeichnung",
            "tarif_kz",
            "datum",
            "anzahl",
            "einzel",
            "gesamt",
            "zuz",
            "zuz_gesamt",
        )
        self.pos_tree = ttk.Treeview(
            self.tab_pos, columns=cols, show="headings", selectmode="extended"
        )

        self.pos_tree.heading("tag", text=tr("Tag"))
        self.pos_tree.heading("code", text=tr("Code"))
        self.pos_tree.heading("bezeichnung", text=tr("Description (plain text)"))
        self.pos_tree.heading("tarif_kz", text=tr("Tariff code"))
        self.pos_tree.heading("datum", text=tr("Date"))
        self.pos_tree.heading("anzahl", text=tr("Count"))
        self.pos_tree.heading("einzel", text=tr("Unit €"))
        self.pos_tree.heading("gesamt", text=tr("Total €"))
        self.pos_tree.heading("zuz", text=tr("Co-pay €"))
        self.pos_tree.heading("zuz_gesamt", text=tr("Co-pay total €"))

        self.pos_tree.column("tag", width=55, minwidth=45, anchor="center")
        self.pos_tree.column("code", width=85, minwidth=70, anchor="w")
        self.pos_tree.column("bezeichnung", width=240, minwidth=150, anchor="w")
        self.pos_tree.column("tarif_kz", width=95, minwidth=75, anchor="center")
        self.pos_tree.column("datum", width=95, minwidth=75, anchor="center")
        self.pos_tree.column("anzahl", width=65, minwidth=45, anchor="e")
        self.pos_tree.column("einzel", width=85, minwidth=65, anchor="e")
        self.pos_tree.column("gesamt", width=95, minwidth=75, anchor="e")
        self.pos_tree.column("zuz", width=75, minwidth=55, anchor="e")
        self.pos_tree.column("zuz_gesamt", width=90, minwidth=70, anchor="e")

        p_scroll_y = ttk.Scrollbar(self.tab_pos, orient="vertical", command=self.pos_tree.yview)
        p_scroll_x = ttk.Scrollbar(self.tab_pos, orient="horizontal", command=self.pos_tree.xview)
        self.pos_tree.configure(yscrollcommand=p_scroll_y.set, xscrollcommand=p_scroll_x.set)

        p_scroll_y.pack(side="right", fill="y")
        p_scroll_x.pack(side="bottom", fill="x")
        self.pos_tree.pack(side="left", fill="both", expand=True)

        self.pos_tree.bind("<Double-1>", lambda e: self._edit_position())
        self.pos_tree.bind("<Control-d>", lambda e: self._duplicate_position())

    def _setup_diff_tab(self) -> None:
        bar = ttk.Frame(self.tab_diff)
        bar.pack(fill="x", pady=(0, 5))

        # --- View scope ----------------------------------------------------
        # "datei": right pane shows the complete correction file (what is written
        #          on generate, and therefore editable).
        # "beleg": right pane shows only the active record for comparison
        #          (read-only, as partial edits cannot be merged back cleanly).
        ttk.Label(bar, text=tr("View:")).pack(side="left", padx=(0, 5))
        self.diff_scope = tk.StringVar(value="datei")
        ttk.Radiobutton(
            bar,
            text=tr("Whole file (editable)"),
            value="datei",
            variable=self.diff_scope,
            command=self._on_diff_scope_changed,
        ).pack(side="left")
        ttk.Radiobutton(
            bar,
            text=tr("This record only (comparison)"),
            value="beleg",
            variable=self.diff_scope,
            command=self._on_diff_scope_changed,
        ).pack(side="left", padx=(5, 15))

        self.btn_diff_regen = ttk.Button(
            bar, text=tr("🔄 Regenerate"), command=self._regenerate_diff_preview
        )
        self.btn_diff_regen.pack(side="left", padx=2)

        self.btn_diff_check = ttk.Button(
            bar, text=tr("✓ Check edited version"), command=self._validate_manual_content
        )
        self.btn_diff_check.pack(side="left", padx=2)

        # Status line indicating whether the right pane shows generated or
        # manually edited content and what will be saved.
        self.lbl_diff_status = ttk.Label(
            self.tab_diff, text="", font=("Segoe UI", 9), wraplength=1000, justify="left"
        )
        self.lbl_diff_status.pack(fill="x", pady=(0, 5))

        paned = ttk.PanedWindow(self.tab_diff, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # Original Segments Pane
        self.frame_orig = ttk.LabelFrame(paned, text=tr(" Original "), padding=5)
        paned.add(self.frame_orig, weight=1)

        self.txt_orig = tk.Text(self.frame_orig, wrap="none", font=("Consolas", 9), width=50)
        sb_orig = ttk.Scrollbar(self.frame_orig, orient="vertical", command=self.txt_orig.yview)
        self.txt_orig.configure(yscrollcommand=sb_orig.set)
        self.txt_orig.pack(side="left", fill="both", expand=True)
        sb_orig.pack(side="right", fill="y")

        # Modified Segments Pane
        self.frame_mod = ttk.LabelFrame(paned, text=tr(" New version "), padding=5)
        paned.add(self.frame_mod, weight=1)

        self.txt_mod = tk.Text(
            self.frame_mod, wrap="none", font=("Consolas", 9), width=50, undo=True
        )
        sb_mod = ttk.Scrollbar(self.frame_mod, orient="vertical", command=self.txt_mod.yview)
        self.txt_mod.configure(yscrollcommand=sb_mod.set)
        self.txt_mod.pack(side="left", fill="both", expand=True)
        sb_mod.pack(side="right", fill="y")

        # Any manual typing on the right switches to manual edit mode.
        self.txt_mod.bind("<<Modified>>", self._on_mod_text_modified)

        colors = theme_manager.get_theme_colors()
        self.txt_orig.config(
            bg=colors["entry_bg"],
            fg=colors["entry_fg"],
            insertbackground=colors["entry_fg"],
        )
        self.txt_mod.config(
            bg=colors["entry_bg"],
            fg=colors["entry_fg"],
            insertbackground=colors["entry_fg"],
        )
        self.lbl_diff_status.config(foreground=colors["fg_subdued"])

        self._update_diff_controls()

    def _on_record_selected(self, event: tk.Event[Any]) -> None:
        sel = self.record_tree.selection()
        if sel:
            b_nr = sel[0]
            self.active_record_nr = b_nr
            self._select_record(b_nr)

    def _select_record(self, record_nr: str) -> None:
        b = self.records_map.get(record_nr)
        if not b:
            return

        # Update metadata tab info
        name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
        self.lbl_ins_name.config(text=tr("Insured person: {name}").format(name=name))
        self.lbl_insured_nr.config(
            text=tr("Insurance no.: {insured_number}").format(
                insured_number=b.get("versichertennummer", "-")
            )
        )
        birth_raw = b.get("geburtstag", "")
        birth_fmt = format_date_german(birth_raw) if birth_raw else "-"
        self.lbl_birthday.config(text=tr("Date of birth: {birth_fmt}").format(birth_fmt=birth_fmt))

        # Fill edit fields
        self.entry_tariff_code.delete(0, "end")
        self.entry_tariff_code.insert(0, b.get("tarifkennzeichen", ""))

        zkz = b.get("zuzahlungskennzeichen", "2")
        idx = 2
        for i, opt in enumerate(self.zkz_options):
            if opt.startswith(zkz):
                idx = i
                break
        self.combo_zkz.current(idx)

        # Set pauschale checkbox state based on Beleg data
        p_val = b.get("zuzahlung_pausch", 10.0)
        self.var_flat.set(p_val > 0.0)

        # Refresh position table
        self._refresh_positions_table()
        self._update_sums_display()
        self._update_diff_preview()

    def _refresh_positions_table(self) -> None:
        for item in self.pos_tree.get_children():
            self.pos_tree.delete(item)

        if not self.active_record_nr:
            return

        b = self.records_map[self.active_record_nr]
        for idx, pos in enumerate(b.get("positions", [])):
            p_id = str(idx)
            tag = pos.get("tag", "EHE")
            code = pos.get("code", "")
            tariff_code = pos.get("tarif_kz", "")
            date_value = format_date_german(pos.get("datum", ""))
            count = f"{pos.get('anzahl', 0.0):g}"
            single = f"{pos.get('einzelbetrag', 0.0):.2f}".replace(".", ",")
            total = f"{pos.get('gesamtbetrag', 0.0):.2f}".replace(".", ",")
            zuz = f"{pos.get('zuzahlung', 0.0):.2f}".replace(".", ",")
            zuz_ges = f"{pos.get('zuzahlung_gesamt', 0.0):.2f}".replace(".", ",")

            description = (
                pos.get("code_klartext")
                or pos.get("bezeichnung")
                or code_lists.lookup_position(
                    code, pos.get("abr_code") or b.get("abrechnungscode", "")
                )
                or "—"
            )

            self.pos_tree.insert(
                "",
                "end",
                iid=p_id,
                values=(
                    tag,
                    code,
                    description,
                    tariff_code,
                    date_value,
                    count,
                    single,
                    total,
                    zuz,
                    zuz_ges,
                ),
            )

    def _update_sums_display(self) -> None:
        if not self.active_record_nr:
            return
        b = self.records_map[self.active_record_nr]
        positions = b.get("positions", [])

        zkz = str(b.get("zuzahlungskennzeichen", "2"))
        gross = sum(round(p.get("anzahl", 0.0) * p.get("einzelbetrag", 0.0), 2) for p in positions)
        copay_pct = sum(round(p.get("anzahl", 0.0) * p.get("zuzahlung", 0.0), 2) for p in positions)

        # Same rule as the generator: under VKZ 03, "1" is the TA1 7.4.2.2 case,
        # where the flat fee follows the checkbox.
        if zkz in copayment_without_flat_fee(self.target_vk):
            copay_flat = 0.0
        elif "zuzahlung_pausch" in b:
            copay_flat = float(b["zuzahlung_pausch"])
        else:
            copay_flat = 10.0 if self.var_flat.get() else 0.0

        tot_zuz = round(copay_pct + copay_flat, 2)
        net = round(gross - tot_zuz, 2)

        b["brutto"] = gross
        b["zuzahlung_proz"] = copay_pct
        b["zuzahlung_pausch"] = copay_flat
        b["total_zuzahlung"] = tot_zuz

        self.lbl_sum_gross.config(
            text=tr("Gross: {gross:.2f} €").format(gross=gross).replace(".", ",")
        )
        self.lbl_sum_zuz.config(
            text=tr("Co-payment: {tot_zuz:.2f} €").format(tot_zuz=tot_zuz).replace(".", ",")
        )
        if self.target_vk == "03":
            # For VKZ 03, the Rechnungsbetrag IS the Zuzahlung demand, not Brutto minus Zuzahlung.
            self.lbl_sum_inv.config(
                text=tr("Claimed co-payment: {tot_zuz:.2f} €")
                .format(tot_zuz=tot_zuz)
                .replace(".", ",")
            )
        else:
            self.lbl_sum_inv.config(
                text=tr("Invoice amount (net): {net:.2f} €").format(net=net).replace(".", ",")
            )

    def _mark_active_record_modified(self) -> None:
        if not self.active_record_nr:
            return
        b_nr = self.active_record_nr
        b = self.records_map[b_nr]

        # Record modifications dict for generator
        zkz_text = self.combo_zkz.get()
        selected_zkz = zkz_text.split(" ")[0] if zkz_text else "2"
        tariff_code = self.entry_tariff_code.get().strip()
        flat_val = 10.0 if self.var_flat.get() else 0.0

        self.modifications[b_nr] = {
            "tarifkennzeichen": tariff_code,
            "zuzahlungskennzeichen": selected_zkz,
            "zuzahlung_pausch": flat_val,
            "positions": b.get("positions", []),
        }

        # Update left tree status
        if self.record_tree.exists(b_nr):
            name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
            self.record_tree.item(b_nr, values=(b_nr, name, tr("Changed")))

    def _on_meta_changed(self) -> None:
        if not self.active_record_nr:
            return
        b = self.records_map[self.active_record_nr]
        b["tarifkennzeichen"] = self.entry_tariff_code.get().strip()
        zkz_text = self.combo_zkz.get()
        b["zuzahlungskennzeichen"] = zkz_text.split(" ")[0] if zkz_text else "2"
        b["zuzahlung_pausch"] = 10.0 if self.var_flat.get() else 0.0

        self._update_sums_display()
        self._mark_active_record_modified()
        self._update_diff_preview()

    def _add_position(self) -> None:
        if not self.active_record_nr:
            return
        b = self.records_map[self.active_record_nr]
        def_tk = b.get("tarifkennzeichen", "")

        dlg = PositionEditDialog(
            self,
            position_data=None,
            default_tariff_code=def_tk,
            default_abr_code=b.get("abrechnungscode", ""),
        )
        self.wait_window(dlg)

        if dlg.result:
            new_pos = dlg.result
            new_pos["id"] = len(b.get("positions", []))
            b["positions"].append(new_pos)
            self._refresh_positions_table()
            self._update_sums_display()
            self._mark_active_record_modified()
            self._update_diff_preview()

    def _edit_position(self) -> None:
        if not self.active_record_nr:
            return
        sel = self.pos_tree.selection()
        if not sel:
            messagebox.showwarning(tr("No item"), tr("Please select a service item to edit."))
            return
        if len(sel) > 1:
            messagebox.showwarning(
                tr("Multiple selection"), tr("Please select exactly one service item to edit.")
            )
            return

        p_idx = int(sel[0])
        b = self.records_map[self.active_record_nr]
        positions = b.get("positions", [])

        if not (0 <= p_idx < len(positions)):
            return

        target_pos = positions[p_idx]
        def_tk = b.get("tarifkennzeichen", "")
        dlg = PositionEditDialog(
            self,
            position_data=target_pos,
            default_tariff_code=def_tk,
            default_abr_code=b.get("abrechnungscode", ""),
        )
        self.wait_window(dlg)

        if dlg.result:
            updated = dlg.result
            updated["id"] = target_pos.get("id", p_idx)
            positions[p_idx] = updated
            self._refresh_positions_table()
            self._update_sums_display()
            self._mark_active_record_modified()
            self._update_diff_preview()

    def _duplicate_position(self) -> None:
        """Copy the selected items within the active record.

        A single item opens the edit dialog pre-filled with the copy (cancel
        discards it); several items are copied unchanged. Each copy is placed
        directly below its original.
        """
        if not self.active_record_nr:
            return
        sel = self.pos_tree.selection()
        if not sel:
            messagebox.showwarning(
                tr("No item"), tr("Please select at least one service item to duplicate.")
            )
            return

        b = self.records_map[self.active_record_nr]
        positions = b.get("positions", [])

        copies: dict[int, dict[str, Any]] = {}
        for p_idx in sorted(int(x) for x in sel):
            if 0 <= p_idx < len(positions):
                duplicate = copy.deepcopy(positions[p_idx])
                # The parsed segment fields describe the original, not the copy
                duplicate.pop("raw_fields", None)
                copies[p_idx] = duplicate
        if not copies:
            return

        if len(copies) == 1:
            p_idx, duplicate = next(iter(copies.items()))
            dlg = PositionEditDialog(
                self,
                position_data=duplicate,
                default_tariff_code=b.get("tarifkennzeichen", ""),
                default_abr_code=b.get("abrechnungscode", ""),
                title=tr("Duplicate service item"),
            )
            self.wait_window(dlg)
            if not dlg.result:
                return
            # Keep keys the dialog does not know (e.g. abr_code, verordnungskz)
            copies[p_idx] = {**duplicate, **dlg.result}

        next_id = max((int(p.get("id", -1)) for p in positions), default=-1) + 1
        new_positions: list[dict[str, Any]] = []
        new_rows: list[str] = []
        for p_idx, pos in enumerate(positions):
            new_positions.append(pos)
            if p_idx in copies:
                copies[p_idx]["id"] = next_id
                next_id += 1
                new_rows.append(str(len(new_positions)))
                new_positions.append(copies[p_idx])
        b["positions"] = new_positions

        self._refresh_positions_table()
        self._update_sums_display()
        self._mark_active_record_modified()
        self._update_diff_preview()

        self.pos_tree.selection_set(new_rows)
        self.pos_tree.see(new_rows[-1])

    def _delete_position(self) -> None:
        if not self.active_record_nr:
            return
        sel = self.pos_tree.selection()
        if not sel:
            messagebox.showwarning(
                tr("No item"), tr("Please select at least one service item to remove.")
            )
            return

        b = self.records_map[self.active_record_nr]
        positions = b.get("positions", [])

        indices_to_remove = sorted([int(x) for x in sel], reverse=True)
        for p_idx in indices_to_remove:
            if 0 <= p_idx < len(positions):
                positions.pop(p_idx)

        b["positions"] = positions

        self._refresh_positions_table()
        self._update_sums_display()
        self._mark_active_record_modified()
        self._update_diff_preview()

    def _zero_prices(self) -> None:
        if not self.active_record_nr:
            return

        b = self.records_map[self.active_record_nr]
        positions = b.get("positions", [])

        if not positions:
            return

        if not messagebox.askyesno(
            tr("Zero prices"),
            tr(
                "Do you really want to set the prices (unit amount) of all items in this record "
                "to 0,00 €? The co-payments are kept."
            ),
        ):
            return

        for pos in positions:
            pos["einzelbetrag"] = 0.0
            pos["gesamtbetrag"] = 0.0

        b["positions"] = positions

        self._refresh_positions_table()
        self._update_sums_display()
        self._mark_active_record_modified()
        self._update_diff_preview()

    def _zero_copayments(self) -> None:
        if not self.active_record_nr:
            return

        b = self.records_map[self.active_record_nr]
        positions = b.get("positions", [])

        if not positions:
            return

        if self.target_vk == "03":
            # For VKZ 03, the Rechnungsbetrag IS the Zuzahlung. Zeroing it results
            # in a 0-demand file. Warn the user explicitly before proceeding.
            if not messagebox.askyesno(
                tr("⚠️ Zero co-payments — VKZ 03"),
                tr(
                    "Attention: with VKZ 03 the co-payment IS the claimed amount!\n\n"
                    "If you zero the co-payments, the invoice amount of the generated file "
                    "will be 0,00 €.\n\nIf you would rather zero the unit prices and keep the "
                    'co-payments,\nuse the button "Zero prices — keep co-payment (VKZ 03 claim)".'
                    "\n\nContinue anyway and set co-payments to 0,00 €?"
                ),
            ):
                return
        else:
            if not messagebox.askyesno(
                tr("Zero co-payments"),
                tr(
                    "Do you really want to set the co-payments of all items in this record to "
                    "0,00 €? The regular prices are kept."
                ),
            ):
                return

        for pos in positions:
            pos["zuzahlung"] = 0.0
            pos["zuzahlung_gesamt"] = 0.0

        b["positions"] = positions

        self._refresh_positions_table()
        self._update_sums_display()
        self._mark_active_record_modified()
        self._update_diff_preview()

    def _restore_original_record(self) -> None:
        if not self.active_record_nr:
            return
        b_nr = self.active_record_nr
        if b_nr in self.original_records_map:
            self.records_map[b_nr] = copy.deepcopy(self.original_records_map[b_nr])
            if b_nr in self.modifications:
                del self.modifications[b_nr]

            record = self.records_map[b_nr]
            name = f"{record.get('nachname', '')}, {record.get('vorname', '')}".strip(", ")
            self.record_tree.item(b_nr, values=(b_nr, name, tr("Unchanged")))
            self._select_record(b_nr)

    def get_current_rec_nr(self) -> str | None:
        if hasattr(self, "entry_rec_nr"):
            val = self.entry_rec_nr.get().strip()
            return val if val else None
        return self.new_rec_nr

    def get_current_rec_date_iso(self) -> str | None:
        if hasattr(self, "entry_rec_date"):
            raw_val = self.entry_rec_date.get().strip()
            if not raw_val:
                return None
            return parse_date_to_iso(raw_val)
        return parse_date_to_iso(self.new_rec_date) if self.new_rec_date else None

    # ------------------------------------------------------------------
    # Preview & Diff
    # ------------------------------------------------------------------

    def _is_file_view(self) -> bool:
        return self.diff_scope.get() == "datei"

    def _on_diff_scope_changed(self) -> None:
        self._update_diff_preview()

    def _regenerate_diff_preview(self) -> None:
        """Discard any manual edits and regenerate the preview."""
        if self.manual_content is not None:
            if not messagebox.askyesno(
                tr("Discard manual edits"),
                tr(
                    "The version on the right was edited manually.\n\n"
                    "These changes are lost when regenerating. Continue?"
                ),
            ):
                return
            self.manual_content = None
        self._update_diff_preview()

    def _generate_preview(self, only_active_record: bool) -> str:
        """Generate the EDIFACT text of the correction file for preview."""
        records = (
            [self.active_record_nr]
            if (only_active_record and self.active_record_nr is not None)
            else list(self.selected_record_nr_list)
        )
        return generate_correction_esol(
            raw_content=self.raw_content,
            target_vk=self.target_vk,
            selected_record_nr_list=records,
            new_rec_nr=self.get_current_rec_nr(),
            new_rec_date=self.get_current_rec_date_iso(),
            copayment_indicator=self.copayment_indicator,
            record_modifications=self.modifications,
        )

    def _original_text(self, active_record_only: bool) -> str:
        """Left pane: raw segments of the active record or the entire source file."""
        if not active_record_only:
            # Break by segment so left and right panes can be compared line by line
            return "\n".join(s.strip() + "'" for s in self.raw_content.split("'") if s.strip())

        orig_record = self.original_records_map.get(self.active_record_nr or "", {})
        lines = []
        for tag, fields in orig_record.get("raw_segments", []):
            parts = [tag]
            for f in fields:
                if isinstance(f, list):
                    parts.append(":".join(str(x) for x in f))
                else:
                    parts.append(str(f))
            lines.append("+".join(parts) + "'")
        return "\n".join(lines)

    def _fill_preview(self, text: str) -> None:
        """Populate the right pane text without marking it as manual editing."""
        self._filling_preview = True
        try:
            self.txt_mod.config(state="normal")
            self.txt_mod.delete("1.0", "end")
            self.txt_mod.insert("1.0", text)
            self.txt_mod.edit_modified(False)
            self._last_preview = self.txt_mod.get("1.0", "end-1c")
        finally:
            self._filling_preview = False

    def _update_diff_preview(self) -> None:
        if not self.active_record_nr:
            return

        record_only = not self._is_file_view()

        self.txt_orig.config(state="normal")
        self.txt_orig.delete("1.0", "end")
        self.txt_orig.insert("1.0", self._original_text(active_record_only=record_only))
        self.txt_orig.config(state="disabled")

        if self.manual_content is not None and not record_only:
            # Keep manually edited version — it takes precedence.
            self._fill_preview(self.manual_content)
        else:
            try:
                self._fill_preview(self._generate_preview(only_active_record=record_only))
            except Exception as e:
                self._fill_preview(tr("Preview could not be generated:\n{e}").format(e=e))

        self._update_diff_controls()

    def _update_diff_controls(self) -> None:
        """Update labels, editability, and status line to match current state."""
        record_only = not self._is_file_view()
        b_nr = self.active_record_nr or "-"
        count = len(self.selected_record_nr_list)

        if record_only:
            self.frame_orig.config(text=tr(" Original — record {b_nr} ").format(b_nr=b_nr))
            self.frame_mod.config(
                text=tr(" New version — record {b_nr} (comparison only) ").format(b_nr=b_nr)
            )
            # Read-only: partial edits cannot be merged back cleanly into the full file.
            self.txt_mod.config(state="disabled")
            self.btn_diff_check.state(["disabled"])
            status = tr("Comparison view for one record. Switch to 'Whole file' to edit.")
        else:
            self.frame_orig.config(text=tr(" Original — {name} ").format(name=self.file_path.name))
            self.txt_mod.config(state="normal")
            self.btn_diff_check.state(["!disabled"])
            if self.manual_content is not None:
                self.frame_mod.config(
                    text=tr(" New version — EDITED MANUALLY ({count} records) ").format(count=count)
                )
                status = tr(
                    "⚠ Edited manually. This version is saved unchanged when generating — "
                    "changes to master data or items are NOT included. 'Regenerate' discards "
                    "the manual edits."
                )
            else:
                self.frame_mod.config(
                    text=tr(" New version — preview ({count} records) ").format(count=count)
                )
                status = tr(
                    "This version is saved when generating. It is editable — it is checked "
                    "before saving."
                )

        self.lbl_diff_status.config(text=status)

        colors = theme_manager.get_theme_colors()
        if not record_only and self.manual_content is not None:
            self.lbl_diff_status.config(foreground=colors["log_error"])
        else:
            self.lbl_diff_status.config(foreground=colors["fg_subdued"])

    def _on_mod_text_modified(self, event: tk.Event[Any] | None = None) -> None:
        """Triggered whenever the user edits the right-hand preview pane."""
        if self._filling_preview:
            return
        # Reset the modified flag; otherwise Tk fires <<Modified>> only once.
        with contextlib.suppress(Exception):
            self.txt_mod.edit_modified(False)

        if not self._is_file_view():
            return

        new_text = self.txt_mod.get("1.0", "end-1c")
        if new_text == self._last_preview:
            # Delayed event from programmatic fill, not a manual edit
            return
        was_manual = self.manual_content is not None
        self.manual_content = new_text
        if not was_manual:
            self._update_diff_controls()

    def _check_manual_version(self, text: str) -> tuple[list[str], list[str], list[str]]:
        """Validate a manually edited version.

        Returns:
            Tuple of (errors, warnings, encoding_issues) as plain-text strings.
        """
        encoding_issues: list[str] = []
        for line_no, col_no, ch in check_iso_8859_1(text)[:10]:
            encoding_issues.append(
                tr(
                    "Line {line}, column {column}: '{chars}' (U+{v2:04X}) cannot be saved "
                    "in ISO-8859-1"
                ).format(line=line_no, column=col_no, chars=ch, v2=ord(ch))
            )

        errors: list[str] = []
        warnings: list[str] = []
        try:
            validator = EsolValidator()
            validator.register_default_rules()
            result = validator.validate_string(text)
            errors = [str(e) for e in result.get_errors()]
            warnings = [str(w) for w in result.get_warnings()]
        except Exception as e:
            errors.append(tr("The file could not be checked: {e}").format(e=e))

        return errors, warnings, encoding_issues

    def _validate_manual_content(self) -> None:
        """Handler for 'Check edited version' — validates without saving."""
        text = self.txt_mod.get("1.0", "end-1c")
        if not text.strip():
            messagebox.showwarning(tr("Nothing to check"), tr("The right-hand side is empty."))
            return

        errors, warnings, enc = self._check_manual_version(text)

        if enc:
            messagebox.showerror(
                tr("Character cannot be saved"),
                tr(
                    "The version contains characters that ISO-8859-1 does not know:\n\n"
                    "{listing}\n\nTypical cause: text pasted from Word or Outlook "
                    "(typographic quotes, dashes)."
                ).format(listing="\n".join(enc)),
            )
            return

        if errors:
            messagebox.showerror(
                tr("Check failed"),
                tr("{n_errors} errors found:\n\n{listing}").format(
                    n_errors=len(errors), listing="\n".join(f"• {f}" for f in errors[:15])
                ),
            )
            return

        if warnings:
            messagebox.showwarning(
                tr("Valid with warnings"),
                tr("No errors, but {n_warnings} warnings:\n\n{listing}").format(
                    n_warnings=len(warnings), listing="\n".join(f"• {w}" for w in warnings[:15])
                ),
            )
            return

        messagebox.showinfo(
            tr("Check successful"), tr("The version is valid — no errors, no warnings.")
        )

    def _check_and_confirm_manual_edit(self) -> Literal[False] | str | None:
        """Validate and confirm manually edited text before saving.

        Returns the text to save when edited manually, None when standard
        generation should proceed, or False if saving must be aborted.
        """
        if self.manual_content is None:
            return None

        text = self.manual_content
        if not text.strip():
            messagebox.showerror(
                tr("Empty version"),
                tr("The edited version is empty. Please restore the preview via 'Regenerate'."),
            )
            return False

        errors, warnings, enc = self._check_manual_version(text)

        if enc:
            messagebox.showerror(
                tr("Character cannot be saved"),
                tr(
                    "The edited version contains characters that ISO-8859-1 does not know and "
                    "that therefore cannot be saved:\n\n{listing}\n\nTypical cause: text pasted "
                    "from Word or Outlook."
                ).format(listing="\n".join(enc)),
            )
            return False

        if errors:
            messagebox.showerror(
                tr("Edited version is invalid"),
                tr(
                    "The file was NOT saved. {n_errors} errors:\n\n{listing}{v2}\n\n"
                    "Most common cause after manual editing: segment counter in UNT, totals "
                    "in GES or the message count in UNZ no longer match the changed content."
                ).format(
                    n_errors=len(errors),
                    listing="\n".join(f"• {f}" for f in errors[:15]),
                    v2="\n…" if len(errors) > 15 else "",
                ),
            )
            return False

        if warnings and not messagebox.askyesno(
            tr("Warnings in the edited version"),
            tr("No errors, but {n_warnings} warnings:\n\n{listing}{v2}\n\nSave anyway?").format(
                n_warnings=len(warnings),
                listing="\n".join(f"• {w}" for w in warnings[:10]),
                v2="\n…" if len(warnings) > 10 else "",
            ),
        ):
            return False

        return text

    def _generate_correction(self) -> None:
        if not self.selected_record_nr_list:
            messagebox.showwarning(tr("No records"), tr("No records selected for the correction."))
            return

        rec_nr = self.get_current_rec_nr()
        rec_date_iso = self.get_current_rec_date_iso()

        if rec_date_iso and not (len(rec_date_iso) == 8 and rec_date_iso.isdigit()):
            messagebox.showwarning(
                tr("Input error"),
                tr("Please enter a valid invoice date in the format DD.MM.YYYY (e.g. 27.08.2026)."),
            )
            return

        # If the preview was edited manually, save THAT version — but only if it
        # passes validation (manual edits can break derived UNT/GES/UNZ counters).
        content_override = self._check_and_confirm_manual_edit()
        if content_override is False:
            return

        if not self._confirm_excluded_records(bool(content_override)):
            return

        if not self._confirm_unchanged_records(bool(content_override)):
            return

        try:
            res_path = generate_correction_file(
                input_path=self.file_path,
                output_path=None,
                target_vk=self.target_vk,
                selected_record_nr_list=self.selected_record_nr_list,
                new_rec_nr=rec_nr,
                new_rec_date=rec_date_iso,
                copayment_indicator=self.copayment_indicator,
                out_dir=Path(self.output_dir) if self.output_dir else None,
                record_modifications=self.modifications,
                content_override=content_override or None,
            )

            hint = "\n\n(Von Hand bearbeitete Fassung)" if content_override else ""
            msg = (
                f"Korrekturdatei (VKZ {self.target_vk}) wurde erfolgreich erstellt:"
                f"\n\n{res_path}{hint}"
            )
            messagebox.showinfo(tr("Success"), msg)

            if self.on_complete_callback:
                self.on_complete_callback(str(res_path))

            self.destroy()
        except Exception as e:
            messagebox.showerror(
                tr("Error"),
                tr("Error while creating the VKZ {target_vk} correction file:\n{e}").format(
                    target_vk=self.target_vk, e=e
                ),
            )
