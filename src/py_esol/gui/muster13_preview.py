"""ESOL visual prescription preview — photorealistic virtual prescription form
(Muster 13/18) using template images in assets/Muster13_1280x1280.jpg (front)
and assets/Muster13_2_1280x1280.jpg (back).
"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageTk

from py_esol import theme as theme_manager
from py_esol.core import code_lists
from py_esol.core.correction import format_date_german
from py_esol.core.support import translate_error
from py_esol.i18n import tr

_MONO = ("Consolas", 10)
_MONO_B = ("Consolas", 10, "bold")
_UI = ("Segoe UI", 9)
_UI_B = ("Segoe UI", 9, "bold")

_LEVEL_ICON = {"fehler": "⛔", "warnung": "⚠️", "info": "ℹ️"}
_LEVEL_RANK = {"fehler": 0, "warnung": 1, "info": 2}
_FontType = ImageFont.FreeTypeFont | ImageFont.ImageFont

# Default fallback bounding boxes (abs_x, abs_y, abs_w, abs_h) for Muster 13 prescription
DEFAULT_MUSTER13_BOXES: dict[str, tuple] = {
    "krankenkasse": (249, 56, 478, 43),
    "versicherter_name": (252, 116, 334, 102),
    "geb_datum": (588, 151, 137, 69),
    "ik": (248, 231, 168, 39),
    "vers_nr": (419, 234, 187, 35),
    "status": (616, 234, 110, 36),
    "bsnr": (250, 285, 163, 38),
    "lanr": (420, 285, 163, 34),
    "verordnungsdatum": (588, 286, 138, 35),
    "zuz_frei": (205, 39, 42, 43),
    "zuz_pflicht": (206, 99, 42, 40),
    "unfallfolgen": (207, 158, 38, 46),
    "bvg": (207, 219, 39, 43),
    "v_art_erst": (752, 35, 30, 30),
    "v_art_folge": (752, 65, 30, 30),
    "hm_physio": (752, 100, 27, 31),
    "hm_podo": (754, 138, 28, 31),
    "hm_logo": (752, 175, 29, 31),
    "hm_ergo": (753, 212, 29, 31),
    "hm_ernaehrung": (752, 251, 30, 32),
    # Diagnoses: row 1 and row 2
    "diag_freitext": (416, 363, 626, 38),
    "diag_freitext_row1": (416, 363, 626, 38),
    "diag_freitext_row2": (416, 401, 626, 38),
    "diag_gruppe": (339, 441, 62, 33),
    "icd10": (248, 357, 154, 39),
    "icd10_row1": (248, 357, 154, 39),
    "icd10_row2": (248, 396, 154, 39),
    "leitsymp_code": (1011, 440, 32, 37),
    "leitsymp_a": (629, 443, 28, 31),
    "leitsymp_b": (691, 443, 31, 32),
    "leitsymp_c": (754, 442, 27, 33),
    "leitsymp_patientenindividuell": (1013, 444, 30, 31),
    "leitsymp_freitext": (246, 499, 797, 76),
    "therapiebericht": (247, 824, 32, 31),
    "hausbesuch_ja": (569, 826, 29, 28),
    "hausbesuch_nein": (644, 824, 33, 32),
    "therapiefrequenz": (836, 822, 209, 34),
    "therapieziele": (247, 947, 489, 213),
    # Primary remedy: 3 rows
    "hm_pos1_label": (246, 627, 657, 38),
    "hm_pos1_anzahl": (909, 627, 130, 38),
    "hm_pos1_row1_label": (246, 627, 657, 38),
    "hm_pos1_row1_anzahl": (909, 627, 130, 38),
    "hm_pos1_row2_label": (246, 665, 657, 38),
    "hm_pos1_row2_anzahl": (909, 665, 130, 38),
    "hm_pos1_row3_label": (246, 703, 657, 38),
    "hm_pos1_row3_anzahl": (909, 703, 130, 38),
    # Supplementary remedy
    "hm_pos2_label": (247, 766, 657, 39),
    "hm_pos2_anzahl": (908, 767, 134, 39),
    "ik_leistungserbringer": (461, 1174, 275, 38),
    "arztstempel": (756, 1000, 284, 193),
    "arztunterschrift": (789, 1063, 210, 74),
}


class ScrollableFrame(ttk.Frame):
    """Vertically scrollable container — the prescription sheet is taller than the tab."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent)

        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas, padding=15)

        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        self.bind_all("<MouseWheel>", self._on_wheel, add="+")
        self.bind_all("<Button-4>", self._on_wheel, add="+")
        self.bind_all("<Button-5>", self._on_wheel, add="+")

    def _on_inner_configure(self, _event: tk.Event[Any] | None = None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event: tk.Event[Any]) -> None:
        self.canvas.itemconfig(self._window, width=event.width)

    def _on_wheel(self, event: tk.Event[Any]) -> None:
        widget = getattr(event, "widget", None)
        if not self._handles(widget):
            return

        if getattr(event, "num", None) in (4, 5):
            steps = -1 if event.num == 4 else 1
        else:
            steps = int(-1 * (getattr(event, "delta", 0) / 120)) or 0
        if steps:
            self.canvas.yview_scroll(steps, "units")

    def _handles(self, widget: Any) -> bool:
        """Return True if mouse wheel events should scroll this container.

        The widget must lie inside this frame and not be a scrollable widget itself.
        """
        if widget is None:
            return False
        try:
            if not str(widget).startswith(str(self)):
                return False
        except Exception:
            return False
        # Let nested scrollable widgets (Treeview, Text, Listbox) handle their own scrolling
        node = widget
        while node is not None and str(node) != str(self):
            if isinstance(node, (ttk.Treeview, tk.Text, tk.Listbox)):
                return False
            node = getattr(node, "master", None)
        return True

    def scroll_to_top(self) -> None:
        self.canvas.yview_moveto(0.0)

    def apply_theme(self, colors: dict[str, str]) -> None:
        self.canvas.configure(background=colors["bg"])


class Muster13PreviewFrame(ttk.Frame):
    """Graphical prescription sheet preview in the Muster 13/18 remedy form layout.

    Renders calibrated image overlays (front and back) with zoom and pan support.
    """

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=10)

        self.current_record: dict[str, Any] | None = None
        self.validation_errors: list[str] = []

        # Internal state
        self.active_side: str = "front"  # "front" or "back"
        self.zoom_mode: str = "fit"  # "fit" (fit to window) or "100" (original 1280x1280)
        self.zoom_factor: float = 1.0
        self.current_rendered_image: Image.Image | None = None
        self.photo_image: ImageTk.PhotoImage | None = None

        from py_esol.paths import get_asset_path

        self.path_front_asset = str(get_asset_path("Muster13_1280x1280.jpg"))
        self.path_back_asset = str(get_asset_path("Muster13_2_1280x1280.jpg"))

        self._setup_ui()

    def _setup_ui(self) -> None:
        # -------------------------------------------------------------
        # Header / Control Toolbar
        # -------------------------------------------------------------
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 8))

        # Title & record info
        ttk.Label(
            toolbar,
            text=tr("📋 Virtual prescription form Muster 13 / 18"),
            font=("Segoe UI", 11, "bold"),
        ).pack(side="left", padx=(0, 15))

        self.lbl_record_nr = ttk.Label(
            toolbar,
            text=tr("No record selected"),
            font=("Consolas", 10, "bold"),
            foreground="#0275d8",
        )
        self.lbl_record_nr.pack(side="left", padx=(0, 15))

        # Side switch buttons (front / back)
        side_frame = ttk.Frame(toolbar)
        side_frame.pack(side="left", padx=5)

        self.btn_side_front = ttk.Button(
            side_frame,
            text=tr("📜 Front (Muster 13)"),
            command=lambda: self._set_active_side("front"),
        )
        self.btn_side_front.pack(side="left", padx=2)

        self.btn_side_back = ttk.Button(
            side_frame, text=tr("📄 Back (billing)"), command=lambda: self._set_active_side("back")
        )
        self.btn_side_back.pack(side="left", padx=2)

        # Export Button
        self.btn_export = ttk.Button(
            toolbar, text=tr("💾 Export..."), command=self.export_prescription
        )
        self.btn_export.pack(side="right", padx=5)

        # Zoom Toggle Button
        self.btn_zoom = ttk.Button(toolbar, text=tr("🔍 Fit window"), command=self._toggle_zoom)
        self.btn_zoom.pack(side="right", padx=5)

        # Interactive Calibrator Button
        self.btn_calibrate = ttk.Button(
            toolbar, text=tr("🎯 Field calibrator"), command=self._open_calibrator
        )
        self.btn_calibrate.pack(side="right", padx=5)

        # -------------------------------------------------------------
        # Canvas container with scrollbars
        # -------------------------------------------------------------
        canvas_container = ttk.Frame(self)
        canvas_container.pack(fill="both", expand=True, pady=(0, 8))

        self.canvas = tk.Canvas(canvas_container, bg="#1e1e1e", highlightthickness=0)
        self.h_scroll = ttk.Scrollbar(
            canvas_container, orient="horizontal", command=self.canvas.xview
        )
        self.v_scroll = ttk.Scrollbar(
            canvas_container, orient="vertical", command=self.canvas.yview
        )

        self.canvas.configure(xscrollcommand=self.h_scroll.set, yscrollcommand=self.v_scroll.set)

        self.v_scroll.pack(side="right", fill="y")
        self.h_scroll.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.canvas.bind("<Configure>", self._on_canvas_configure)

        # Mouse interactions for scrolling, zooming, and panning
        self.canvas.bind("<Enter>", lambda e: self.canvas.focus_set())
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Control-MouseWheel>", self._on_ctrl_mousewheel)
        self.canvas.bind("<Alt-MouseWheel>", self._on_alt_mousewheel)
        self.canvas.bind("<Shift-MouseWheel>", self._on_alt_mousewheel)
        self.canvas.bind("<Button-4>", self._on_mousewheel)
        self.canvas.bind("<Button-5>", self._on_mousewheel)

        self.canvas.bind("<Alt-ButtonPress-1>", self._on_pan_start)
        self.canvas.bind("<Alt-B1-Motion>", self._on_pan_move)
        self.canvas.bind("<ButtonPress-2>", self._on_pan_start)
        self.canvas.bind("<B2-Motion>", self._on_pan_move)

        # -------------------------------------------------------------
        # Bottom totals & info panel
        # -------------------------------------------------------------
        sum_frame = ttk.LabelFrame(self, text=tr(" Master data & billing "), padding=6)
        sum_frame.pack(fill="x", pady=(0, 4))

        pad: dict[str, Any] = {"padx": 6, "pady": 2}

        # Row 0: Patient & health insurer (API contracts / test compatibility)
        ttk.Label(sum_frame, text=tr("Name:")).grid(row=0, column=0, sticky="w", **pad)
        self.lbl_name = ttk.Label(sum_frame, text="-", font=("Segoe UI", 9, "bold"))
        self.lbl_name.grid(row=0, column=1, sticky="w", **pad)

        ttk.Label(sum_frame, text=tr("Insurance no.:")).grid(row=0, column=2, sticky="w", **pad)
        self.lbl_ins_nr = ttk.Label(sum_frame, text="-")
        self.lbl_ins_nr.grid(row=0, column=3, sticky="w", **pad)

        ttk.Label(sum_frame, text=tr("Date of birth:")).grid(row=0, column=4, sticky="w", **pad)
        self.lbl_birth = ttk.Label(sum_frame, text="-")
        self.lbl_birth.grid(row=0, column=5, sticky="w", **pad)

        ttk.Label(sum_frame, text=tr("IK:")).grid(row=0, column=6, sticky="w", **pad)
        self.lbl_ik = ttk.Label(sum_frame, text="-")
        self.lbl_ik.grid(row=0, column=7, sticky="w", **pad)

        # Row 1: Co-payment status & amounts
        self.lbl_zuz_status = ttk.Label(sum_frame, text="-", font=("Segoe UI", 9))
        self.lbl_zuz_status.grid(row=1, column=0, columnspan=2, sticky="w", **pad)

        self.lbl_gross = ttk.Label(
            sum_frame, text=tr("Gross: 0,00 €"), font=("Consolas", 9, "bold")
        )
        self.lbl_gross.grid(row=1, column=2, columnspan=2, sticky="w", **pad)

        self.lbl_pct_copay = ttk.Label(sum_frame, text="10%: 0,00 €", font=("Segoe UI", 9))
        self.lbl_pct_copay.grid(row=1, column=4, sticky="w", **pad)

        self.lbl_flat_copay = ttk.Label(
            sum_frame, text=tr("€10 flat fee: 10,00 €"), font=("Segoe UI", 9)
        )
        self.lbl_flat_copay.grid(row=1, column=5, sticky="w", **pad)

        self.lbl_total_zuz = ttk.Label(
            sum_frame,
            text=tr("Co-payment: 0,00 €"),
            font=("Consolas", 9, "bold"),
            foreground="#d9534f",
        )
        self.lbl_total_zuz.grid(row=1, column=6, sticky="w", **pad)

        self.lbl_net = ttk.Label(
            sum_frame,
            text=tr("Insurer share: 0,00 €"),
            font=("Consolas", 9, "bold"),
            foreground="#5cb85c",
        )
        self.lbl_net.grid(row=1, column=7, sticky="w", **pad)

        # Row 2: Code lists & HMP plain-text status
        self.lbl_code_lists = ttk.Label(
            sum_frame, text="", font=("Segoe UI", 8), foreground="#666666"
        )
        self.lbl_code_lists.grid(row=2, column=0, columnspan=8, sticky="w", **pad)
        self._update_code_lists_hint()

        # Error notification banner inside Muster 13 form
        self.err_banner = ttk.Label(
            self,
            text="",
            font=("Segoe UI", 9, "bold"),
            background="#f8d7da",
            foreground="#721c24",
            padding=6,
        )

    def _update_code_lists_hint(self) -> None:
        """Update the hint line showing loaded code lists and HMP prices."""
        err = code_lists.last_error()
        if err:
            self.lbl_code_lists.config(text=tr("Code lists contain errors: {err}").format(err=err))
            return

        parts = []
        path = code_lists.source_path()
        if path:
            parts.append(tr("Custom plain texts: {name}").format(name=path.name))
        else:
            parts.append(tr("No codelisten.json found"))

        if code_lists.hmp_source_path():
            parts.append(code_lists.hmp_description())
        else:
            parts.append(
                tr("No remedy price descriptions (run python -m py_esol.tools.import_hmp)")
            )

        self.lbl_code_lists.config(text="   ·   ".join(parts))

    def _open_calibrator(self) -> None:
        try:
            from py_esol.tools.calibrate_muster13 import Muster13CalibratorDialog

            dlg = Muster13CalibratorDialog(self)
            dlg.grab_set()
        except Exception as err:
            messagebox.showerror(
                tr("Error opening"), tr("Calibrator could not be opened: {err}").format(err=err)
            )

    def apply_theme(self, mode: str | None = None) -> None:
        colors = theme_manager.get_theme_colors(mode)
        active_mode = mode or theme_manager.get_current_theme()
        if active_mode == "dark":
            self.lbl_record_nr.config(foreground=colors["log_header"])
            self.lbl_total_zuz.config(foreground=colors["log_error"])
            self.lbl_net.config(foreground=colors["log_ok"])
            self.lbl_code_lists.config(foreground="#888888")
            self.err_banner.config(background="#5c1d24", foreground="#f8d7da")
            self.canvas.config(bg="#1e1e1e")
        else:
            self.lbl_record_nr.config(foreground="#0275d8")
            self.lbl_total_zuz.config(foreground="#d9534f")
            self.lbl_net.config(foreground="#5cb85c")
            self.lbl_code_lists.config(foreground="#666666")
            self.err_banner.config(background="#f8d7da", foreground="#721c24")
            self.canvas.config(bg="#d0d0d0")

        # Re-render
        if self.current_record:
            self._render_active_record()

    def _set_active_side(self, side: str) -> None:
        if self.active_side != side:
            self.active_side = side
            self._render_active_record()

    def _on_pan_start(self, event: tk.Event[Any]) -> None:
        self.canvas.scan_mark(event.x, event.y)

    def _on_pan_move(self, event: tk.Event[Any]) -> None:
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _on_mousewheel(self, event: tk.Event[Any]) -> None:
        state = getattr(event, "state", 0)
        # Control key held -> zoom
        if state & 0x0004:
            self._on_ctrl_mousewheel(event)
            return
        # Alt or Shift key held -> horizontal scroll
        if (state & 0x20000) or (state & 0x0008) or (state & 0x0001):
            self._on_alt_mousewheel(event)
            return

        # Vertical scroll
        delta = getattr(event, "delta", 0)
        if getattr(event, "num", None) == 4:
            steps = -1
        elif getattr(event, "num", None) == 5:
            steps = 1
        else:
            steps = -1 if delta > 0 else 1
        self.canvas.yview_scroll(steps, "units")

    def _on_alt_mousewheel(self, event: tk.Event[Any]) -> None:
        delta = getattr(event, "delta", 0)
        steps = -1 if delta > 0 else 1
        self.canvas.xview_scroll(steps, "units")

    def _on_ctrl_mousewheel(self, event: tk.Event[Any]) -> None:
        delta = getattr(event, "delta", 0)
        if delta > 0 or getattr(event, "num", None) == 4:
            self._zoom_by(1.15)
        else:
            self._zoom_by(1.0 / 1.15)

    def _zoom_by(self, factor: float) -> None:
        self.zoom_mode = "custom"
        self.zoom_factor = max(0.2, min(self.zoom_factor * factor, 4.0))
        pct = int(self.zoom_factor * 100)
        self.btn_zoom.config(text=f"🔍 {pct}%")
        self._update_canvas_display()

    def _toggle_zoom(self) -> None:
        if self.zoom_mode == "fit":
            self.zoom_mode = "100"
            self.zoom_factor = 1.0
            self.btn_zoom.config(text=tr("🔍 100% zoom"))
        else:
            self.zoom_mode = "fit"
            self.zoom_factor = 1.0
            self.btn_zoom.config(text=tr("🔍 Fit window"))
        self._update_canvas_display()

    def _on_canvas_configure(self, event: tk.Event[Any]) -> None:
        if self.zoom_mode == "fit" and self.current_rendered_image:
            new_size = (event.width, event.height)
            if getattr(self, "_last_canvas_size", None) != new_size:
                self._last_canvas_size = new_size
                self._update_canvas_display()

    def load_record(
        self, record: dict[str, Any], validation_errors: list[str] | None = None
    ) -> None:
        """Populate the virtual prescription sheet with the selected record's data."""
        self.current_record = record
        self.validation_errors = validation_errors or []

        record_nr = str(record.get("belegnr", "-"))
        self.lbl_record_nr.config(text=tr("Record no. {b_nr}").format(b_nr=record_nr))

        # Update master data labels
        last_name = record.get("nachname", "")
        first_name = record.get("vorname", "")
        full_name = f"{last_name}, {first_name}".strip(", ")
        self.lbl_name.config(text=full_name or "-")
        self.lbl_ins_nr.config(text=str(record.get("versichertennummer", "-")))
        dob_raw = str(record.get("geburtstag", ""))
        self.lbl_birth.config(text=format_date_german(dob_raw) if dob_raw else "-")
        self.lbl_ik.config(text=str(record.get("ik", "-")))

        # Co-payment status
        zkz = str(record.get("zuzahlungskennzeichen", "2"))
        zhe = record.get("verordnung") or {}
        zkz_text = ""
        if isinstance(zhe, dict) and zhe.get("zuzahlungskennzeichen_text"):
            zkz_text = str(zhe["zuzahlungskennzeichen_text"])
        if not zkz_text:
            zkz_text = code_lists.describe("zuzahlungskennzeichen", zkz, empty_text="")
        if not zkz_text:
            zkz_labels = {
                "0": tr("0 — No co-payment"),
                "1": tr("1 — Exempt from co-payment"),
                "2": tr("2 — Co-payment required"),
                "3": tr("3 — Co-payment required"),
                "4": tr("4 — Change to exempt"),
                "5": tr("5 — Change to co-payment required"),
            }
            zkz_text = zkz_labels.get(zkz, tr("Indicator {zkz}").format(zkz=zkz))
        self.lbl_zuz_status.config(text=zkz_text)

        # Update totals
        gross = float(record.get("brutto", 0.0))
        pct_copay = float(record.get("zuzahlung_proz", 0.0))
        flat_copay = float(record.get("zuzahlung_pausch", 10.0))
        total_copay = float(record.get("total_zuzahlung", 0.0))
        net = round(gross - total_copay, 2)

        self.lbl_gross.config(text=tr("Gross: {gross:.2f} €").format(gross=gross).replace(".", ","))
        self.lbl_pct_copay.config(text=f"10%: {pct_copay:.2f} €".replace(".", ","))
        self.lbl_flat_copay.config(
            text=tr("€10 flat fee: {flat_copay:.2f} €")
            .format(flat_copay=flat_copay)
            .replace(".", ",")
        )
        self.lbl_total_zuz.config(
            text=tr("Co-payment: {tot_zuz:.2f} €").format(tot_zuz=total_copay).replace(".", ",")
        )
        self.lbl_net.config(text=tr("Insurer share: {net:.2f} €").format(net=net).replace(".", ","))

        # Error banner if errors apply to this record
        matching = [e for e in self.validation_errors if record_nr in e]
        if matching:
            trans = translate_error(matching[0])
            self.err_banner.config(text=f"⚠️ {trans['title']} — {trans['action']}")
            self.err_banner.pack(fill="x", pady=(4, 0))
        else:
            self.err_banner.pack_forget()

        # Rebuild and render image overlay
        self._render_active_record()

    def _get_fonts(self) -> tuple[_FontType, _FontType, _FontType]:
        """Monospace fonts for prescription printing."""
        font_regular: _FontType
        font_bold: _FontType
        font_small: _FontType
        try:
            font_regular = ImageFont.truetype("consola.ttf", 20)
            font_bold = ImageFont.truetype("consolab.ttf", 21)
            font_small = ImageFont.truetype("consola.ttf", 16)
        except OSError:
            try:
                font_regular = ImageFont.truetype("arial.ttf", 18)
                font_bold = ImageFont.truetype("arialbd.ttf", 19)
                font_small = ImageFont.truetype("arial.ttf", 15)
            except OSError:
                font_regular = font_bold = font_small = ImageFont.load_default()

        return font_regular, font_bold, font_small

    @classmethod
    def _get_handwriting_font(cls, size: int = 22) -> Any:
        """Handwriting font for signatures (e.g. Segoe Script, Ink Free, or italic fallback)."""
        candidates = (
            "segoesc.ttf",
            "Inkfree.ttf",
            "segoescb.ttf",
            "BRUSHSCI.TTF",
            "LHANDW.TTF",
            "ariali.ttf",
        )
        for fname in candidates:
            try:
                return ImageFont.truetype(fname, size)
            except OSError:
                continue
        try:
            return ImageFont.truetype("arial.ttf", size)
        except OSError:
            return ImageFont.load_default()

    @classmethod
    def _get_stamp_font(cls, size: int = 13) -> Any:
        """Compact sans-serif font for practice stamps."""
        try:
            return ImageFont.truetype("arial.ttf", size)
        except OSError:
            try:
                return ImageFont.truetype("consola.ttf", size)
            except OSError:
                return ImageFont.load_default()

    def _render_active_record(self) -> None:
        if not self.current_record:
            return

        record = self.current_record
        font_regular, font_bold, font_small = self._get_fonts()

        if self.active_side == "front":
            img = self._render_front_side(record, font_regular, font_bold, font_small)
        else:
            img = self._render_back_side(record, font_regular, font_bold, font_small)

        self.current_rendered_image = img
        self._update_canvas_display()

    def _get_insurer_name(self, record: dict[str, Any]) -> str:
        """Resolve the health insurer / payer name from the IK."""
        for key in ("krankenkasse_name", "name_krankenkasse", "kassenname"):
            val = str(record.get(key, "")).strip()
            if val:
                return val

        ik = str(
            record.get("krankenkasse_ik")
            or record.get("kostentraeger_ik")
            or record.get("ik")
            or ""
        ).strip()
        name = code_lists.ik_name(ik)
        return name if name else (f"Krankenkasse (IK {ik})" if ik else "Krankenkasse")

    def _load_calibrated_coords(self) -> dict[str, tuple]:
        """Load custom calibration coordinates (abs_x, abs_y, abs_w, abs_h) from JSON."""
        from py_esol.paths import get_asset_path

        coords = dict(DEFAULT_MUSTER13_BOXES)
        json_path = get_asset_path("muster13_coords.json")
        if json_path.exists():
            try:
                import json

                with json_path.open(encoding="utf-8") as f:
                    data = json.load(f)
                    fields = data.get("fields", {})
                    for k, v in fields.items():
                        x = int(v["abs_x"])
                        y = int(v["abs_y"])
                        w = int(v.get("abs_w", DEFAULT_MUSTER13_BOXES.get(k, (0, 0, 30, 30))[2]))
                        h = int(v.get("abs_h", DEFAULT_MUSTER13_BOXES.get(k, (0, 0, 30, 30))[3]))

                        if k == "hm_pos1_label":
                            row_h = (h // 3) if h > 50 else h
                            coords["hm_pos1_label"] = (x, y, w, row_h)
                            coords["hm_pos1_row1_label"] = (x, y, w, row_h)
                            coords["hm_pos1_row2_label"] = (x, y + row_h, w, row_h)
                            coords["hm_pos1_row3_label"] = (x, y + 2 * row_h, w, row_h)
                        elif k == "hm_pos1_anzahl":
                            row_h = (h // 3) if h > 50 else h
                            coords["hm_pos1_anzahl"] = (x, y, w, row_h)
                            coords["hm_pos1_row1_anzahl"] = (x, y, w, row_h)
                            coords["hm_pos1_row2_anzahl"] = (x, y + row_h, w, row_h)
                            coords["hm_pos1_row3_anzahl"] = (x, y + 2 * row_h, w, row_h)
                        elif k == "icd10":
                            row_h = (h // 2) if h > 50 else h
                            coords["icd10"] = (x, y, w, row_h)
                            coords["icd10_row1"] = (x, y, w, row_h)
                            coords["icd10_row2"] = (x, y + row_h, w, row_h)
                        elif k == "diag_freitext":
                            row_h = (h // 2) if h > 50 else h
                            coords["diag_freitext"] = (x, y, w, row_h)
                            coords["diag_freitext_row1"] = (x, y, w, row_h)
                            coords["diag_freitext_row2"] = (x, y + row_h, w, row_h)
                        else:
                            coords[k] = (x, y, w, h)
            except Exception:
                pass
        return coords

    @staticmethod
    def _draw_checkbox(
        draw: ImageDraw.ImageDraw,
        box: tuple[int, ...],
        char: str = "X",
        fill: tuple[int, ...] = (180, 20, 20),
        font: Any = None,
    ) -> None:
        """Center an 'X' mark horizontally and vertically inside the checkbox (x, y, w, h)."""
        if len(box) >= 4:
            x, y, w, h = box[0], box[1], box[2], box[3]
        else:
            x, y = box[0], box[1]
            w, h = 30, 30

        bb = draw.textbbox((0, 0), char, font=font)
        tw = bb[2] - bb[0]
        th = bb[3] - bb[1]

        center_x = x + (w - tw) / 2.0 - bb[0]
        center_y = y + (h - th) / 2.0 - bb[1]

        draw.text((center_x, center_y), char, fill=fill, font=font)

    @staticmethod
    def _wrap_text_lines(
        draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: int
    ) -> list[str]:
        """Wrap text at existing newlines and max pixel width (word wrap)."""
        lines = []
        for raw_line in str(text).split("\n"):
            raw_line = raw_line.strip()
            if not raw_line:
                lines.append("")
                continue

            words = raw_line.split(" ")
            current_line = ""
            for word in words:
                candidate = f"{current_line} {word}".strip() if current_line else word
                bbox = draw.textbbox((0, 0), candidate, font=font)
                cand_w = bbox[2] - bbox[0]
                if cand_w <= max_width:
                    current_line = candidate
                else:
                    if current_line:
                        lines.append(current_line)
                        current_line = word
                    else:
                        lines.append(word)
                        current_line = ""
            if current_line:
                lines.append(current_line)
        return lines or [""]

    @classmethod
    def _draw_text_in_box(
        cls,
        draw: ImageDraw.ImageDraw,
        box: tuple[int, ...],
        text: str,
        font: Any,
        fill: tuple[int, ...] = (5, 20, 90),
        pad_x: int = 4,
        align_h: str = "left",
    ) -> None:
        """Render single-line or multi-line text inside a bounding box (x, y, w, h).

        - Multi-line text wraps automatically at max_width (w - 2 * pad_x).
        - The entire text block is centered vertically in the box.
        - Horizontally left-aligned with pad_x (or centered if align_h == 'center').
        """
        if not text:
            return

        if len(box) >= 4:
            x, y, w, h = box[0], box[1], box[2], box[3]
        else:
            x, y = box[0], box[1]
            w, h = 200, 30

        max_w = max(w - 2 * pad_x, 10)
        lines = cls._wrap_text_lines(draw, text, font, max_w)

        sample_bb = draw.textbbox((0, 0), "Ag123q", font=font)
        line_h = max(sample_bb[3] - sample_bb[1], 12)
        line_spacing = max(int(line_h * 1.25), line_h + 4)

        n_lines = len(lines)
        # Vertical start: center of text block aligns with vertical center of box
        y_start = (y + h / 2.0) - (
            (n_lines - 1) * line_spacing / 2.0 + (sample_bb[1] + sample_bb[3]) / 2.0
        )

        for i, line in enumerate(lines):
            cur_y = y_start + i * line_spacing
            if align_h == "center":
                l_bb = draw.textbbox((0, 0), line, font=font)
                lw = l_bb[2] - l_bb[0]
                cur_x = x + (w - lw) / 2.0 - l_bb[0]
            else:
                cur_x = x + pad_x

            draw.text((cur_x, cur_y), line, fill=fill, font=font)

    @classmethod
    def _draw_comb_digits(
        cls,
        draw: ImageDraw.ImageDraw,
        dividers: list[int],
        y: int,
        h: int,
        text: str,
        font: Any,
        fill: tuple[int, ...] = (5, 20, 90),
    ) -> None:
        """Place individual digits centered inside the comb boxes defined by dividers.

        dividers: list of X coordinates for vertical divider lines (N+1 for N boxes).
        """
        digits = [c for c in str(text or "") if c.isdigit()]
        n_boxes = max(len(dividers) - 1, 0)
        for i, digit in enumerate(digits[:n_boxes]):
            x0 = dividers[i]
            x1 = dividers[i + 1]
            w = x1 - x0
            cls._draw_text_in_box(
                draw,
                (x0, y, w, h),
                digit,
                font=font,
                fill=fill,
                pad_x=1,
                align_h="center",
            )

    @classmethod
    def _draw_fitted_text(
        cls,
        img_target: Image.Image,
        box: tuple[int, ...],
        text: str,
        font: Any,
        fill: tuple[int, ...] = (5, 20, 90),
        pad_x: int = 4,
        align_h: str = "center",
    ) -> None:
        """Render single-line text in a bounding box (x, y, w, h).

        If the text width exceeds box width (w - 2 * pad_x), scales the rendered
        text horizontally so it fits without clipping.
        """
        if not text:
            return

        x, y, w, h = box[0], box[1], box[2], box[3]
        max_w = max(w - 2 * pad_x, 10)

        dummy_draw = ImageDraw.Draw(img_target)
        bb = dummy_draw.textbbox((0, 0), text, font=font)
        tw = max(int(bb[2] - bb[0]), 1)
        th = max(int(bb[3] - bb[1]), 1)

        if tw <= max_w:
            cls._draw_text_in_box(
                dummy_draw,
                box,
                text,
                font=font,
                fill=fill,
                pad_x=pad_x,
                align_h=align_h,
            )
        else:
            scale_x = max_w / tw
            target_w = max(int(tw * scale_x), 1)

            txt_surface = Image.new("RGBA", (tw + 10, th + 10), (0, 0, 0, 0))
            d_txt = ImageDraw.Draw(txt_surface)
            rgba_fill = fill + (255,) if len(fill) == 3 else fill
            d_txt.text((-bb[0], -bb[1]), text, font=font, fill=rgba_fill)

            txt_crop = txt_surface.crop((0, 0, tw, th))
            txt_scaled = txt_crop.resize((target_w, th), Image.Resampling.LANCZOS)

            if align_h == "center":
                pos_x = int(x + (w - target_w) / 2.0)
            elif align_h == "right":
                pos_x = int(x + w - pad_x - target_w)
            else:
                pos_x = int(x + pad_x)

            sample_bb = dummy_draw.textbbox((0, 0), "Ag123q", font=font)
            line_glyph_h = sample_bb[3] - sample_bb[1]
            pos_y = int(y + (h - line_glyph_h) / 2.0)
            img_target.paste(txt_scaled, (pos_x, pos_y), txt_scaled)

    def _render_front_side(
        self,
        record: dict[str, Any],
        font_reg: _FontType,
        font_bold: _FontType,
        font_small: _FontType,
    ) -> Image.Image:
        """Render the front side of the Muster 13 prescription sheet with dark ink."""
        if Path(self.path_front_asset).exists():
            base_img = Image.open(self.path_front_asset).convert("RGB")
        else:
            base_img = Image.new("RGB", (1280, 1280), color=(245, 245, 220))

        draw = ImageDraw.Draw(base_img)

        # Always use dark prescription ink (dark blue/black)
        ink_color = (5, 20, 90)  # Dark blue dot-matrix / laser ink
        check_color = (180, 20, 20)  # Red checkmark

        # Dynamically loaded mouse-calibrated coordinates (if present)
        c = self._load_calibrated_coords()

        # 1. Health insurer / payer
        insurer_name = self._get_insurer_name(record)
        self._draw_text_in_box(
            draw,
            c.get("krankenkasse", DEFAULT_MUSTER13_BOXES["krankenkasse"]),
            insurer_name,
            font=font_reg,
            fill=ink_color,
        )

        # 2. Insured person name
        last_name = record.get("nachname", "")
        first_name = record.get("vorname", "")
        full_name = f"{last_name}, {first_name}".strip(", ")
        self._draw_text_in_box(
            draw,
            c.get("versicherter_name", DEFAULT_MUSTER13_BOXES["versicherter_name"]),
            full_name or "-",
            font=font_bold,
            fill=ink_color,
        )

        # 3. Date of birth
        dob_raw = str(record.get("geburtstag", ""))
        dob_fmt = format_date_german(dob_raw)
        self._draw_text_in_box(
            draw,
            c.get("geb_datum", DEFAULT_MUSTER13_BOXES["geb_datum"]),
            dob_fmt or "-",
            font=font_reg,
            fill=ink_color,
        )

        # 4. Payer IK / insured ID / status
        ik_str = str(
            record.get("kostentraeger_ik") or record.get("krankenkasse_ik") or record.get("ik", "")
        )
        self._draw_text_in_box(
            draw,
            c.get("ik", DEFAULT_MUSTER13_BOXES["ik"]),
            ik_str or "-",
            font=font_reg,
            fill=ink_color,
        )
        insured_nr = str(record.get("versichertennummer", ""))
        self._draw_text_in_box(
            draw,
            c.get("vers_nr", DEFAULT_MUSTER13_BOXES["vers_nr"]),
            insured_nr or "-",
            font=font_reg,
            fill=ink_color,
        )
        status = str(record.get("versichertenstatus", ""))
        self._draw_text_in_box(
            draw,
            c.get("status", DEFAULT_MUSTER13_BOXES["status"]),
            status or "-",
            font=font_reg,
            fill=ink_color,
        )

        # 5. BSNR / LANR / prescription date
        bsnr = str(record.get("bsnr", ""))
        self._draw_text_in_box(
            draw,
            c.get("bsnr", DEFAULT_MUSTER13_BOXES["bsnr"]),
            bsnr or "-",
            font=font_reg,
            fill=ink_color,
        )
        lanr = str(record.get("lanr", ""))
        self._draw_text_in_box(
            draw,
            c.get("lanr", DEFAULT_MUSTER13_BOXES["lanr"]),
            lanr or "-",
            font=font_reg,
            fill=ink_color,
        )
        presc_date_raw = str(record.get("verordnungsdatum", ""))
        presc_date_fmt = format_date_german(presc_date_raw)
        self._draw_text_in_box(
            draw,
            c.get("verordnungsdatum", DEFAULT_MUSTER13_BOXES["verordnungsdatum"]),
            presc_date_fmt or "-",
            font=font_reg,
            fill=ink_color,
        )

        # 6. Checkboxes: co-payment / accident / BVG
        zkz = str(record.get("zuzahlungskennzeichen", "2"))
        if zkz in ["0", "1"]:
            self._draw_checkbox(
                draw,
                c.get("zuz_frei", DEFAULT_MUSTER13_BOXES["zuz_frei"]),
                "X",
                fill=check_color,
                font=font_bold,
            )
        else:
            self._draw_checkbox(
                draw,
                c.get("zuz_pflicht", DEFAULT_MUSTER13_BOXES["zuz_pflicht"]),
                "X",
                fill=check_color,
                font=font_bold,
            )

        if record.get("unfallfolgen"):
            self._draw_checkbox(
                draw,
                c.get("unfallfolgen", DEFAULT_MUSTER13_BOXES["unfallfolgen"]),
                "X",
                fill=check_color,
                font=font_bold,
            )
        if record.get("bvg"):
            self._draw_checkbox(
                draw,
                c.get("bvg", DEFAULT_MUSTER13_BOXES["bvg"]),
                "X",
                fill=check_color,
                font=font_bold,
            )

        # 7. Checkboxes: prescription type
        presc_type = str(record.get("verordnungsart", "1"))
        if presc_type in ("1", "01"):
            self._draw_checkbox(
                draw,
                c.get("v_art_erst", DEFAULT_MUSTER13_BOXES["v_art_erst"]),
                "X",
                fill=check_color,
                font=font_bold,
            )
        elif presc_type in ("2", "02"):
            self._draw_checkbox(
                draw,
                c.get("v_art_folge", DEFAULT_MUSTER13_BOXES["v_art_folge"]),
                "X",
                fill=check_color,
                font=font_bold,
            )

        # 8. Checkboxes: remedy area
        remedy_area = str(record.get("heilmittelbereich", ""))
        zhe = record.get("verordnung") or {}
        if not remedy_area and isinstance(zhe, dict):
            remedy_area = str(zhe.get("heilmittelbereich", ""))

        if "54001" in str(record.get("positions", [])) or remedy_area == "2":
            self._draw_checkbox(
                draw,
                c.get("hm_ergo", DEFAULT_MUSTER13_BOXES["hm_ergo"]),
                "X",
                fill=check_color,
                font=font_bold,
            )
        elif "40101" in str(record.get("positions", [])) or remedy_area == "3":
            self._draw_checkbox(
                draw,
                c.get("hm_logo", DEFAULT_MUSTER13_BOXES["hm_logo"]),
                "X",
                fill=check_color,
                font=font_bold,
            )
        else:
            self._draw_checkbox(
                draw,
                c.get("hm_physio", DEFAULT_MUSTER13_BOXES["hm_physio"]),
                "X",
                fill=check_color,
                font=font_bold,
            )

        # 9. Diagnoses & leading symptoms
        diag = str(record.get("diagnosegruppe", ""))
        icd = str(record.get("icd10", ""))
        leading_sym = str(record.get("leitsymptomatik", ""))

        # Diagnosis centered in the first table field
        diag_text = f"{icd} {leading_sym}".strip() if icd or leading_sym else ""
        box_diag = c.get(
            "diag_freitext_row1",
            c.get("diag_freitext", DEFAULT_MUSTER13_BOXES["diag_freitext_row1"]),
        )
        self._draw_text_in_box(
            draw,
            box_diag,
            diag_text,
            font=font_reg,
            fill=ink_color,
        )
        self._draw_text_in_box(
            draw,
            c.get("diag_gruppe", DEFAULT_MUSTER13_BOXES["diag_gruppe"]),
            diag or "-",
            font=font_bold,
            fill=ink_color,
            align_h="center",
        )
        box_icd = c.get("icd10_row1", c.get("icd10", DEFAULT_MUSTER13_BOXES["icd10_row1"]))
        self._draw_text_in_box(
            draw,
            box_icd,
            icd or "-",
            font=font_reg,
            fill=ink_color,
        )

        # Leading symptoms checkboxes a, b, c
        ls_combo = str(record.get("leitsymptomatik_kombi", "a")).lower()
        if "a" in ls_combo:
            self._draw_checkbox(
                draw,
                c.get("leitsymp_a", DEFAULT_MUSTER13_BOXES["leitsymp_a"]),
                "X",
                fill=check_color,
                font=font_bold,
            )
        if "b" in ls_combo:
            self._draw_checkbox(
                draw,
                c.get("leitsymp_b", DEFAULT_MUSTER13_BOXES["leitsymp_b"]),
                "X",
                fill=check_color,
                font=font_bold,
            )
        if "c" in ls_combo:
            self._draw_checkbox(
                draw,
                c.get("leitsymp_c", DEFAULT_MUSTER13_BOXES["leitsymp_c"]),
                "X",
                fill=check_color,
                font=font_bold,
            )

        if leading_sym:
            self._draw_text_in_box(
                draw,
                c.get("leitsymp_freitext", DEFAULT_MUSTER13_BOXES["leitsymp_freitext"]),
                leading_sym,
                font=font_reg,
                fill=ink_color,
            )

        # 10. Therapy options (therapy report, home visit, frequency, therapy goals)
        tb_req = record.get("therapiebericht", True)
        if tb_req:
            self._draw_checkbox(
                draw,
                c.get("therapiebericht", DEFAULT_MUSTER13_BOXES["therapiebericht"]),
                "X",
                fill=check_color,
                font=font_bold,
            )

        hb_req = record.get("hausbesuch", False)
        if hb_req:
            self._draw_checkbox(
                draw,
                c.get("hausbesuch_ja", DEFAULT_MUSTER13_BOXES["hausbesuch_ja"]),
                "X",
                fill=check_color,
                font=font_bold,
            )
        else:
            self._draw_checkbox(
                draw,
                c.get("hausbesuch_nein", DEFAULT_MUSTER13_BOXES["hausbesuch_nein"]),
                "X",
                fill=check_color,
                font=font_bold,
            )

        frequency = str(record.get("therapiefrequenz", "1-2x wöchentlich"))
        self._draw_text_in_box(
            draw,
            c.get("therapiefrequenz", DEFAULT_MUSTER13_BOXES["therapiefrequenz"]),
            frequency,
            font=font_reg,
            fill=ink_color,
        )

        goals = str(record.get("therapieziele", ""))
        if goals:
            self._draw_text_in_box(
                draw,
                c.get("therapieziele", DEFAULT_MUSTER13_BOXES["therapieziele"]),
                goals,
                font=font_reg,
                fill=ink_color,
            )

        # 11. Remedy table
        # Split into primary remedies (rows 1-3) and supplementary remedies
        positions = record.get("positions", [])
        supplementary_codes = {"29901", "29701", "29801", "29802", "29803"}

        primary_pos = []
        supplementary_pos = []
        for p in positions:
            p_code = str(p.get("code", "")).strip()
            if p_code in supplementary_codes:
                supplementary_pos.append(p)
            else:
                primary_pos.append(p)

        if not primary_pos and supplementary_pos:
            primary_pos.append(supplementary_pos.pop(0))

        code_labels = {
            "20501": "Krankengymnastik (Einzelbehandlung)",
            "29901": "Wärmetherapie / Fango",
            "54001": "Motorisch-funktionelle Behandlung",
            "40101": "Sprachtherapie (Einzelbehandlung 45 Min)",
            "59702": "Ergotherapeutische Schienenbehandlung",
        }

        def _resolve_pos_label(pos_dict: dict[str, Any]) -> str:
            code = str(pos_dict.get("code", "")).strip()
            if code in code_labels:
                return code_labels[code]
            if pos_dict.get("code_klartext"):
                return str(pos_dict["code_klartext"])
            abr = pos_dict.get("abr_code") or record.get("abrechnungscode")
            info = code_lists.position_info(code, abr)
            if info.get("bezeichnung"):
                return info["bezeichnung"]
            return (
                f"Heilmittel Pos. {code}" if code else f"Behandlung ({pos_dict.get('tag', 'EHE')})"
            )

        # 1. Primary remedies in rows 1, 2, 3
        primary_rows = [
            (
                c.get("hm_pos1_row1_label", DEFAULT_MUSTER13_BOXES["hm_pos1_row1_label"]),
                c.get("hm_pos1_row1_anzahl", DEFAULT_MUSTER13_BOXES["hm_pos1_row1_anzahl"]),
            ),
            (
                c.get("hm_pos1_row2_label", DEFAULT_MUSTER13_BOXES["hm_pos1_row2_label"]),
                c.get("hm_pos1_row2_anzahl", DEFAULT_MUSTER13_BOXES["hm_pos1_row2_anzahl"]),
            ),
            (
                c.get("hm_pos1_row3_label", DEFAULT_MUSTER13_BOXES["hm_pos1_row3_label"]),
                c.get("hm_pos1_row3_anzahl", DEFAULT_MUSTER13_BOXES["hm_pos1_row3_anzahl"]),
            ),
        ]

        for idx, pos in enumerate(primary_pos[:3]):
            qty = pos.get("anzahl", 0.0)
            label = _resolve_pos_label(pos)
            lbl_box, qty_box = primary_rows[idx]
            self._draw_text_in_box(draw, lbl_box, label, font=font_bold, fill=ink_color)
            self._draw_text_in_box(
                draw, qty_box, f"{qty:g}", font=font_bold, fill=ink_color, align_h="center"
            )

        # 2. Supplementary remedy (if present)
        if supplementary_pos:
            pos_supp = supplementary_pos[0]
            qty_supp = pos_supp.get("anzahl", 0.0)
            label_supp = _resolve_pos_label(pos_supp)
            lbl_supp_box = c.get("hm_pos2_label", DEFAULT_MUSTER13_BOXES["hm_pos2_label"])
            qty_supp_box = c.get("hm_pos2_anzahl", DEFAULT_MUSTER13_BOXES["hm_pos2_anzahl"])
            self._draw_text_in_box(draw, lbl_supp_box, label_supp, font=font_bold, fill=ink_color)
            self._draw_text_in_box(
                draw,
                qty_supp_box,
                f"{qty_supp:g}",
                font=font_bold,
                fill=ink_color,
                align_h="center",
            )

        # 12. Footer (service provider IK, physician stamp & signature)
        ik_provider = str(
            record.get("leistungserbringer_ik")
            or record.get("ik_leistungserbringer", record.get("ik", ""))
        )
        dividers_provider = [462, 492, 522, 553, 584, 614, 645, 675, 706, 736]
        self._draw_comb_digits(
            draw,
            dividers_provider,
            y=1174,
            h=38,
            text=ik_provider,
            font=font_bold,
            fill=ink_color,
        )

        # Physician stamp centered in the upper 60% of the field;
        # signature centered in the lower 40% (in handwriting font).
        box_doctor = c.get("arztstempel", DEFAULT_MUSTER13_BOXES["arztstempel"])
        bx, by, bw, bh = box_doctor
        h_stamp = int(bh * 0.60)
        h_sig = bh - h_stamp
        box_stamp = (bx, by, bw, h_stamp)
        box_sig = (bx, by + h_stamp, bw, h_sig)

        bsnr = str(record.get("bsnr", "")).strip()
        lanr = str(record.get("lanr", "")).strip()
        meta_stamp = f"BSNR: {bsnr} • LANR: {lanr}" if (bsnr or lanr) else "Musterstadt"
        stamp_text = f"Praxis Dr. med. Musterarzt\nFacharzt für Allgemeinmedizin\n{meta_stamp}"
        font_stamp = self._get_stamp_font(13)
        self._draw_text_in_box(
            draw,
            box_stamp,
            stamp_text,
            font=font_stamp,
            fill=(20, 30, 110),
            align_h="center",
        )

        font_hand = self._get_handwriting_font(22)
        self._draw_text_in_box(
            draw,
            box_sig,
            "Dr. Musterarzt",
            font=font_hand,
            fill=(10, 20, 90),
            align_h="center",
        )

        return base_img

    def _render_back_side(
        self,
        record: dict[str, Any],
        font_reg: _FontType,
        font_bold: _FontType,
        font_small: _FontType,
    ) -> Image.Image:
        """Render the back side of the Muster 13 prescription sheet."""
        if Path(self.path_back_asset).exists():
            base_img = Image.open(self.path_back_asset).convert("RGB")
        else:
            base_img = Image.new("RGB", (1280, 1280), color=(245, 245, 220))

        draw = ImageDraw.Draw(base_img)
        ink_color = (5, 20, 90)

        # 1. Treatment confirmation table (20 rows, y=203, 236, 269... up to y=830)
        # Form columns:
        # Col 1 (Date): x=235, w=143
        # Col 2 (Measures / remedies received): x=379, w=327
        # Col 3 (Service provider): x=708, w=136
        # Col 4 (Signature of insured): x=846, w=196
        positions = record.get("positions", [])
        last_name = str(record.get("nachname", "Versicherter")).strip()
        first_name = str(record.get("vorname", "")).strip()
        patient_sig = f"{first_name[0]}. {last_name}" if first_name else last_name
        if not patient_sig:
            patient_sig = "M. Mustermann"

        code_labels = {
            "20501": "Krankengymnastik (Einzelbehandlung)",
            "29901": "Wärmetherapie / Fango",
            "54001": "Motorisch-funktionelle Behandlung",
            "40101": "Sprachtherapie (Einzelbehandlung 45 Min)",
            "59702": "Ergotherapeutische Schienenbehandlung",
        }

        def _resolve_pos_label(pos_dict: dict[str, Any]) -> str:
            code = str(pos_dict.get("code", "")).strip()
            if code in code_labels:
                return code_labels[code]
            if pos_dict.get("code_klartext"):
                return str(pos_dict["code_klartext"])
            abr = pos_dict.get("abr_code") or record.get("abrechnungscode")
            info = code_lists.position_info(code, abr)
            if info.get("bezeichnung"):
                return info["bezeichnung"]
            return (
                f"Heilmittel Pos. {code}" if code else f"Behandlung ({pos_dict.get('tag', 'EHE')})"
            )

        font_hand_patient = self._get_handwriting_font(18)

        row_y_start = 170
        row_height = 33
        max_rows = 20
        row_idx = 0

        for pos in positions:
            label = _resolve_pos_label(pos)
            qty = int(pos.get("anzahl", 1))
            raw_date = str(pos.get("datum", "")).strip()
            date_base = format_date_german(raw_date) if raw_date else ""

            parsed_dt = None
            if len(raw_date) == 8 and raw_date.isdigit():
                try:
                    parsed_dt = datetime.strptime(raw_date, "%Y%m%d")
                except Exception:
                    parsed_dt = None

            for i_sess in range(qty):
                if row_idx >= max_rows:
                    break
                y_r = row_y_start + row_idx * row_height

                if parsed_dt:
                    # 2-3 days spacing between treatment appointments
                    sess_dt = parsed_dt + timedelta(days=i_sess * 3 + (1 if i_sess % 2 == 1 else 0))
                    cur_date = sess_dt.strftime("%d.%m.%Y")
                else:
                    cur_date = date_base or format_date_german(
                        str(record.get("verordnungsdatum", ""))
                    )

                # 1. Date centered in column 1 (x=264..378)
                self._draw_text_in_box(
                    draw,
                    (265, y_r, 112, row_height),
                    cur_date or "-",
                    font=font_small,
                    fill=ink_color,
                    align_h="center",
                )

                # 2. Measures: treatment label, fitted & centered
                self._draw_fitted_text(
                    base_img,
                    (379, y_r, 327, row_height),
                    label,
                    font=font_reg,
                    fill=ink_color,
                    align_h="center",
                )

                # 3. Service provider centered (therapist initials)
                self._draw_text_in_box(
                    draw,
                    (708, y_r, 136, row_height),
                    "TH",
                    font=font_reg,
                    fill=ink_color,
                    align_h="center",
                )

                # 4. Insured person signature centered in handwriting font
                self._draw_text_in_box(
                    draw,
                    (846, y_r, 196, row_height),
                    patient_sig,
                    font=font_hand_patient,
                    fill=(10, 20, 80),
                    align_h="center",
                )

                row_idx += 1

        # 2. Billing data of the remedy provider (bottom block)
        # Invoice number (18 boxes at y=907, h=38)
        invoice_nr = str(record.get("rechnungsnummer", "")).strip()
        if invoice_nr:
            dividers_inv = [
                234,
                264,
                295,
                325,
                356,
                386,
                417,
                448,
                478,
                509,
                539,
                570,
                601,
                631,
                661,
                692,
                723,
                753,
                784,
            ]
            self._draw_comb_digits(
                draw,
                dividers_inv,
                y=907,
                h=38,
                text=invoice_nr,
                font=font_bold,
                fill=ink_color,
            )

        # Service provider IK (9 boxes at y=958, h=38)
        ik_provider = str(
            record.get("leistungserbringer_ik")
            or record.get("ik_leistungserbringer", record.get("ik", ""))
        ).strip()
        if ik_provider:
            dividers_ik_back = [234, 264, 295, 325, 356, 386, 417, 448, 478, 509]
            self._draw_comb_digits(
                draw,
                dividers_ik_back,
                y=958,
                h=38,
                text=ik_provider,
                font=font_bold,
                fill=ink_color,
            )

        # Record number (10 boxes at y=958, h=38)
        record_nr = str(record.get("belegnr", "")).strip()
        if record_nr:
            dividers_record = [539, 570, 601, 631, 661, 692, 723, 753, 784, 814, 845]
            self._draw_comb_digits(
                draw,
                dividers_record,
                y=958,
                h=38,
                text=record_nr,
                font=font_bold,
                fill=ink_color,
            )

        # Provider stamp/signature (right box at x=746, y=1021, w=297, h=191)
        stamp_le_box = (746, 1021, 297, 114)
        sig_le_box = (746, 1135, 297, 75)

        therapy_practice = (
            "Physiotherapie & Heilmittelpraxis\n"
            f"Zugelassene Praxis für Heilmittel\nIK: {ik_provider}"
            if ik_provider
            else "Physiotherapie & Heilmittelpraxis\nZugelassene Praxis für Heilmittel"
        )
        font_stamp_le = self._get_stamp_font(13)
        self._draw_text_in_box(
            draw,
            stamp_le_box,
            therapy_practice,
            font=font_stamp_le,
            fill=(20, 30, 110),
            align_h="center",
        )

        font_sig_le = self._get_handwriting_font(20)
        self._draw_text_in_box(
            draw,
            sig_le_box,
            "Therapeut / Praxisleitung",
            font=font_sig_le,
            fill=(10, 20, 90),
            align_h="center",
        )

        return base_img

    def _update_canvas_display(self) -> None:
        """Update the canvas display according to the selected zoom mode."""
        if not self.current_rendered_image:
            self.canvas.delete("all")
            return

        img = self.current_rendered_image

        canvas_w = max(self.canvas.winfo_width(), 300)
        canvas_h = max(self.canvas.winfo_height(), 300)

        if self.zoom_mode == "fit":
            scale_w = canvas_w / img.width
            scale_h = canvas_h / img.height
            scale = min(scale_w, scale_h)
        elif self.zoom_mode == "100":
            scale = 1.0
        else:
            # Custom zoom (Ctrl + mouse wheel)
            scale_w = canvas_w / img.width
            scale_h = canvas_h / img.height
            base_scale = min(scale_w, scale_h)
            scale = base_scale * self.zoom_factor

        new_w = max(int(img.width * scale), 20)
        new_h = max(int(img.height * scale), 20)

        display_img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        self.photo_image = ImageTk.PhotoImage(display_img)

        self.canvas.delete("all")

        pos_x = max(0, (canvas_w - new_w) // 2) if new_w < canvas_w else 0
        pos_y = max(0, (canvas_h - new_h) // 2) if new_h < canvas_h else 0

        self.canvas.create_image(pos_x, pos_y, image=self.photo_image, anchor="nw")
        self.canvas.config(scrollregion=(0, 0, max(new_w, canvas_w), max(new_h, canvas_h)))

        # Update button styling
        if self.active_side == "front":
            self.btn_side_front.state(["disabled"])
            self.btn_side_back.state(["!disabled"])
        else:
            self.btn_side_front.state(["!disabled"])
            self.btn_side_back.state(["disabled"])

    def export_prescription(self, target_path: str | None = None) -> str | None:
        """Export the prescription sheet as a multi-page PDF or images (PNG/JPEG)."""
        if not self.current_record:
            messagebox.showwarning(
                tr("No record selected"),
                tr("Please select a record first to export the prescription."),
            )
            return None

        record_nr = str(self.current_record.get("belegnr", "Unbekannt"))

        if not target_path:
            from tkinter import filedialog

            init_file = f"Muster13_Beleg_{record_nr}.pdf"
            filetypes = [
                ("PDF-Dokument (*.pdf)", "*.pdf"),
                ("PNG-Bild (*.png)", "*.png"),
                ("JPEG-Bild (*.jpg)", "*.jpg"),
                ("Alle Dateien (*.*)", "*.*"),
            ]
            target_path = filedialog.asksaveasfilename(
                title=tr("Export prescription"),
                initialfile=init_file,
                defaultextension=".pdf",
                filetypes=filetypes,
            )
            if not target_path:
                return None

        try:
            font_regular, font_bold, font_small = self._get_fonts()
            img_front = self._render_front_side(
                self.current_record, font_regular, font_bold, font_small
            ).convert("RGB")
            img_back = self._render_back_side(
                self.current_record, font_regular, font_bold, font_small
            ).convert("RGB")

            lower_path = target_path.lower()
            if lower_path.endswith(".pdf"):
                img_front.save(
                    target_path, "PDF", resolution=150.0, save_all=True, append_images=[img_back]
                )
            elif (
                lower_path.endswith(".png")
                or lower_path.endswith(".jpg")
                or lower_path.endswith(".jpeg")
            ):
                target_p = Path(target_path)
                front_path = str(
                    target_p.with_name(f"{target_p.stem}_vorderseite{target_p.suffix}")
                )
                back_path = str(target_p.with_name(f"{target_p.stem}_rueckseite{target_p.suffix}"))
                img_front.save(front_path)
                img_back.save(back_path)
                target_path = f"{front_path}, {back_path}"
            else:
                target_path = f"{target_path}.pdf"
                img_front.save(
                    target_path, "PDF", resolution=150.0, save_all=True, append_images=[img_back]
                )

            messagebox.showinfo(
                tr("Export successful"),
                tr(
                    "The prescription for record no. {record_nr} was exported successfully:\n"
                    "{target_path}"
                ).format(record_nr=record_nr, target_path=target_path),
            )
            return target_path
        except Exception as err:
            messagebox.showerror(
                tr("Export error"),
                tr("Error while exporting the prescription:\n{err}").format(err=err),
            )
            return None
