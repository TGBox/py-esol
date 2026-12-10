import copy
import datetime
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk, simpledialog
from typing import Any, Callable, Dict, List, Optional, Tuple

from py_esol.core import code_lists as codelisten
from py_esol import theme as theme_manager

# Ensure project root is in sys.path
project_root = Path(__file__).resolve().parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from py_esol.core.validator import EsolValidator
from py_esol.core.correction import (
    parse_esol_belege_summary,
    generate_correction_esol,
    generate_correction_file,
    vk03_ausgeschlossene_belege,
    vk02_unveraenderte_belege,
    zkz_ohne_pauschale,
    mengendifferenz_modifikationen,
    pruefe_iso_8859_1,
    read_esol_file_text,
    format_date_german,
    parse_date_to_iso,
    naechste_freie_esol_nummer,
)
from py_esol.i18n import tr

# Human-readable labels for each supported VKZ
_VKZ_LABELS: Dict[str, str] = {
    "02": "Nachforderung (VKZ 02)",
    "03": "Zuzahlungsforderung (VKZ 03)",
    "04": "Korrekturrechnung (VKZ 04)",
    "10": "Wiederaufnahme Blankoverordnung (VKZ 10)",
}


class PositionSearchDialog(tk.Toplevel):
    """
    Such- und Auswahldialog für amtliche Leistungsschlüssel.
    Erlaubt Volltextsuche nach Code, Bezeichnung und Fachbereich.
    """

    def __init__(self, parent: tk.Widget, initial_search: str = ""):
        super().__init__(parent)
        self.title(tr("Leistungsposition suchen & auswählen"))
        self.geometry("780x520")
        self.minsize(620, 400)
        self.transient(parent)
        self.grab_set()

        theme_manager.apply_theme(self)

        self.selected_code: Optional[str] = None
        self.selected_bez: Optional[str] = None
        self._all_positions = codelisten.alle_positionen()

        self._setup_ui(initial_search)

    def _setup_ui(self, initial_search: str):
        top_frame = ttk.Frame(self, padding=10)
        top_frame.pack(fill="x")

        ttk.Label(top_frame, text=tr("🔍 Suchen:")).pack(side="left", padx=5)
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
        self.tree.heading("bezeichnung", text=tr("Bezeichnung (Klartext)"))
        self.tree.heading("bereich", text=tr("Bereich / Gruppe"))
        self.tree.heading("quelle", text=tr("Quelle"))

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

        ttk.Button(btn_frame, text=tr("Abbrechen"), command=self.destroy).pack(side="right", padx=5)
        ttk.Button(btn_frame, text=tr("✓ Auswählen"), command=self._select).pack(side="right", padx=5)

        self._filter()
        self.search_entry.focus_set()

    def _filter(self):
        term = self.search_entry.get().strip().lower()
        for item in self.tree.get_children():
            self.tree.delete(item)

        matches = codelisten.alle_positionen(term)

        for p in matches[:350]:
            self.tree.insert("", "end", values=(p["code"], p["bezeichnung"], p["bereich"] or "—", p["quelle"]))

        total = len(self._all_positions)
        visible = len(matches)
        if term:
            self.lbl_count.config(text=tr("{visible} von {total} Positionen").format(visible=visible, total=total))
        else:
            self.lbl_count.config(text=tr("{total} Positionen").format(total=total))

        children = self.tree.get_children()
        if children:
            self.tree.selection_set(children[0])

    def _select(self):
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

    def __init__(self, parent: tk.Widget, position_data: Optional[Dict[str, Any]] = None, default_tarif_kz: str = "",
                 default_abr_code: str = ""):
        super().__init__(parent)
        self.title(tr("Leistungsposition bearbeiten") if position_data else tr("Neue Leistungsposition hinzufügen"))
        self.geometry("540x560")
        self.minsize(480, 450)
        self.resizable(True, True)
        self.transient(parent)
        self.grab_set()

        theme_manager.apply_theme(self)

        self.result: Optional[Dict[str, Any]] = None
        self.position_data = position_data or {}
        self.default_tarif_kz = default_tarif_kz
        # Abrechnungscode für den Klartext-Lookup (codelisten.json ist danach gestaffelt)
        self.abr_code = str(self.position_data.get("abr_code") or default_abr_code or "")

        self._setup_ui()

    def _setup_ui(self):
        pad = {"padx": 10, "pady": 5}

        frame = ttk.Frame(self, padding=15)
        frame.pack(fill="both", expand=True)

        # Segment-Typ
        ttk.Label(frame, text=tr("Segment-Typ:")).grid(row=0, column=0, sticky="w", **pad)
        self.tag_combo = ttk.Combobox(
            frame, values=["EHE", "ENF", "EHI", "EHK", "EKT", "EHB", "ESP"], state="readonly", width=15
        )
        self.tag_combo.set(self.position_data.get("tag", "EHE"))
        self.tag_combo.grid(row=0, column=1, sticky="w", **pad)

        # Leistungsschlüssel / Code + Suchbutton
        ttk.Label(frame, text=tr("Leistungsschlüssel (Code):")).grid(row=1, column=0, sticky="w", **pad)
        code_box = ttk.Frame(frame)
        code_box.grid(row=1, column=1, sticky="w", **pad)

        self.code_entry = ttk.Entry(code_box, width=16)
        self.code_entry.insert(0, str(self.position_data.get("code", "")))
        self.code_entry.pack(side="left")
        self.code_entry.bind("<KeyRelease>", self._on_code_changed)

        btn_search = ttk.Button(code_box, text=tr("🔍 Suchen..."), command=self._open_code_search)
        btn_search.pack(side="left", padx=(6, 0))

        # Dynamische Klartext-Vorschau
        self.lbl_code_desc = ttk.Label(
            frame, text="", font=("Segoe UI", 9, "italic"), wraplength=360, justify="left"
        )
        self.lbl_code_desc.grid(row=2, column=1, sticky="w", padx=10, pady=(0, 6))

        # Tarifkennzeichen
        ttk.Label(frame, text=tr("Tarifkennzeichen (10-stellig):")).grid(row=3, column=0, sticky="w", **pad)
        self.tarif_entry = ttk.Entry(frame, width=25)
        tkz = self.position_data.get("tarif_kz") or self.default_tarif_kz
        self.tarif_entry.insert(0, str(tkz))
        self.tarif_entry.grid(row=3, column=1, sticky="w", **pad)

        # Behandlungsdatum (TT.MM.JJJJ)
        ttk.Label(frame, text=tr("Behandlungsdatum (TT.MM.JJJJ):")).grid(row=4, column=0, sticky="w", **pad)
        self.datum_entry = ttk.Entry(frame, width=20)
        raw_datum = str(self.position_data.get("datum", datetime.datetime.now().strftime("%Y%m%d")))
        fmt_datum = format_date_german(raw_datum) if raw_datum else ""
        self.datum_entry.insert(0, fmt_datum)
        self.datum_entry.grid(row=4, column=1, sticky="w", **pad)

        # Anzahl
        ttk.Label(frame, text=tr("Anzahl (Menge):")).grid(row=5, column=0, sticky="w", **pad)
        self.anzahl_entry = ttk.Entry(frame, width=15)
        self.anzahl_entry.insert(0, f"{self.position_data.get('anzahl', 1.0):g}")
        self.anzahl_entry.grid(row=5, column=1, sticky="w", **pad)

        # Einzelpreis (€)
        ttk.Label(frame, text=tr("Einzelpreis (€):")).grid(row=6, column=0, sticky="w", **pad)
        self.einzel_entry = ttk.Entry(frame, width=15)
        einzel_val = self.position_data.get("einzelbetrag", 0.0)
        self.einzel_entry.insert(0, f"{einzel_val:.2f}".replace(".", ","))
        self.einzel_entry.grid(row=6, column=1, sticky="w", **pad)

        # Zuzahlung pro Einheit (€)
        ttk.Label(frame, text=tr("Zuzahlung pro Einheit (€):")).grid(row=7, column=0, sticky="w", **pad)
        self.zuz_entry = ttk.Entry(frame, width=15)
        zuz_val = self.position_data.get("zuzahlung", 0.0)
        self.zuz_entry.insert(0, f"{zuz_val:.2f}".replace(".", ","))
        self.zuz_entry.grid(row=7, column=1, sticky="w", **pad)

        # Buttons
        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=8, column=0, columnspan=2, pady=18, sticky="e")

        ttk.Button(btn_frame, text=tr("Abbrechen"), command=self.destroy).pack(side="right", padx=5)
        ttk.Button(btn_frame, text=tr("Speichern"), command=self._save).pack(side="right", padx=5)

        self._on_code_changed()

    def _on_code_changed(self, event=None):
        code = self.code_entry.get().strip()
        if not code:
            self.lbl_code_desc.config(text="", foreground="")
            return
        info = codelisten.position_info(code, self.abr_code)
        bez = info.get("bezeichnung", "")
        if bez:
            bereich = f" ({info['bereich']})" if info.get("bereich") else ""
            self.lbl_code_desc.config(text=f"✓ {bez}{bereich}", foreground="#2e7d32")
        else:
            self.lbl_code_desc.config(text=tr("ℹ️ Kein Klartext in Codeliste hinterlegt"), foreground="#888888")

    def _open_code_search(self):
        current_code = self.code_entry.get().strip()
        dlg = PositionSearchDialog(self, initial_search=current_code)
        self.wait_window(dlg)
        if dlg.selected_code:
            self.code_entry.delete(0, tk.END)
            self.code_entry.insert(0, dlg.selected_code)
            self._on_code_changed()

    def _save(self):
        try:
            tag = self.tag_combo.get().strip()
            code = self.code_entry.get().strip()
            tarif_kz = self.tarif_entry.get().strip()
            datum_raw = self.datum_entry.get().strip()
            datum_iso = parse_date_to_iso(datum_raw)

            anzahl_str = self.anzahl_entry.get().strip().replace(",", ".")
            anzahl = float(anzahl_str) if anzahl_str else 0.0

            einzel_str = self.einzel_entry.get().strip().replace(",", ".")
            einzel = float(einzel_str) if einzel_str else 0.0

            zuz_str = self.zuz_entry.get().strip().replace(",", ".")
            zuz = float(zuz_str) if zuz_str else 0.0

            if not code:
                messagebox.showwarning(tr("Eingabefehler"), tr("Bitte geben Sie einen Leistungsschlüssel (Code) ein."))
                return

            if datum_raw and not (len(datum_iso) == 8 and datum_iso.isdigit()):
                messagebox.showwarning(
                    tr("Eingabefehler"), tr("Bitte geben Sie ein gültiges Behandlungsdatum im Format TT.MM.JJJJ (z.B. 04.12.2025) ein.")
                )
                return

            self.result = {
                "tag": tag,
                "code": code,
                "code_klartext": codelisten.lookup_position(code, self.abr_code),
                "tarif_kz": tarif_kz,
                "datum": datum_iso,
                "anzahl": anzahl,
                "einzelbetrag": round(einzel, 2),
                "gesamtbetrag": round(anzahl * einzel, 2),
                "zuzahlung": round(zuz, 2),
                "zuzahlung_gesamt": round(anzahl * zuz, 2),
            }
            self.destroy()
        except ValueError:
            messagebox.showerror(tr("Eingabefehler"), tr("Bitte gültige Zahlen für Anzahl, Einzelpreis und Zuzahlung eingeben."))


class VKZCorrectionEditorDialog(tk.Toplevel):
    """
    Generischer Master-Detail-Editor-Dialog für alle VKZ (02, 03, 04, 10).
    Erlaubt die gezielte Auswahl und Anpassung von Preisen, Positionen, Terminen
    und Tarifen für Korrekturabrechnungen aller Art.
    """

    def __init__(
        self,
        parent: tk.Tk,
        file_path: str,
        selected_belegnr_list: List[str],
        target_vk: str = "02",
        output_dir: Optional[str] = None,
        new_rec_nr: Optional[str] = None,
        new_rec_date: Optional[str] = None,
        zuzahlungskennzeichen: Optional[str] = None,
        on_complete_callback: Optional[Callable[[str], None]] = None,
    ):
        super().__init__(parent)

        self.file_path = Path(file_path)
        self.selected_belegnr_list = selected_belegnr_list
        self.target_vk = target_vk
        self.output_dir = output_dir
        self.new_rec_nr = new_rec_nr
        self.new_rec_date = new_rec_date
        self.zuzahlungskennzeichen = zuzahlungskennzeichen
        self.on_complete_callback = on_complete_callback

        vkz_label = _VKZ_LABELS.get(target_vk, f"VKZ {target_vk}")
        self.title(tr("VKZ {target_vk} — Detail-Korrektureditor ({vkz_label})").format(target_vk=target_vk, vkz_label=vkz_label))
        self.geometry("1280x820")
        self.minsize(950, 650)
        self.resizable(True, True)

        # Make dialog modal
        self.transient(parent)
        self.grab_set()

        theme_manager.apply_theme(self)

        # Load raw content and parse Belege
        self.raw_content = read_esol_file_text(self.file_path)
        self.all_belege = parse_esol_belege_summary(self.raw_content)

        # Filter to selected Belege
        selected_set = set(self.selected_belegnr_list)
        self.belege = [b for b in self.all_belege if b["belegnr"] in selected_set]

        # Apply global pre-selection if provided by the user
        if self.zuzahlungskennzeichen is not None:
            for b in self.belege:
                b["zuzahlungskennzeichen"] = self.zuzahlungskennzeichen

        self.belege_map: Dict[str, Dict[str, Any]] = {b["belegnr"]: b for b in self.belege}

        # Keep track of original copies for restore
        self.original_belege_map: Dict[str, Dict[str, Any]] = copy.deepcopy(self.belege_map)

        # Storage for user modifications per Beleg
        # belegnr -> {"tarifkennzeichen": str, "zuzahlungskennzeichen": str, "positions": list}
        self.modifications: Dict[str, Dict[str, Any]] = {}

        # Von Hand bearbeitete Fassung der vollständigen Korrekturdatei.
        # Ist sie gesetzt, wird SIE gespeichert und nicht neu generiert.
        self.manual_content: Optional[str] = None
        # Schutz gegen Selbstauslösung: während die Vorschau programmatisch
        # gefüllt wird, darf das <<Modified>>-Ereignis nichts als Handarbeit werten.
        self._filling_preview: bool = False
        # Zuletzt programmatisch eingesetzter Vorschautext. Tk liefert
        # <<Modified>> erst aus der Ereignisschleife, also wenn _filling_preview
        # schon wieder False ist — deshalb zählt nur eine Abweichung von diesem
        # Text als Handarbeit.
        self._letzte_vorschau: Optional[str] = None

        self.active_belegnr: Optional[str] = self.belege[0]["belegnr"] if self.belege else None

        self._setup_ui()
        if self.active_belegnr:
            self._select_beleg(self.active_belegnr)

    def _setup_ui(self):
        vkz_label = _VKZ_LABELS.get(self.target_vk, f"VKZ {self.target_vk}")

        # Top Header Info
        header = ttk.Frame(self, padding=(10, 8))
        header.pack(fill="x")

        ttk.Label(
            header,
            text=tr("VKZ {target_vk} Korrektur-Spezifikation für {n_belege} Belege").format(target_vk=self.target_vk, n_belege=len(self.belege)),
            font=("Consolas", 12, "bold"),
        ).pack(anchor="w")
        ttk.Label(header, text=tr("Quelldatei: {name}  |  Typ: {vkz_label}").format(name=self.file_path.name, vkz_label=vkz_label), font=("Consolas", 9)).pack(anchor="w")

        # Main PanedWindow (Master-Detail Split)
        main_paned = ttk.PanedWindow(self, orient="horizontal")
        main_paned.pack(fill="both", expand=True, padx=10, pady=5)

        # -------------------------------------------------------------
        # Left Pane: Beleg List (Master)
        # -------------------------------------------------------------
        left_frame = ttk.LabelFrame(main_paned, text=tr(" Belege (Auswahl) "), padding=5)
        main_paned.add(left_frame, weight=1)

        tree_cols = ("belegnr", "name", "status")
        self.beleg_tree = ttk.Treeview(left_frame, columns=tree_cols, show="headings", selectmode="browse")
        self.beleg_tree.heading("belegnr", text=tr("Beleg-Nr."))
        self.beleg_tree.heading("name", text=tr("Versicherter"))
        self.beleg_tree.heading("status", text=tr("Status"))

        self.beleg_tree.column("belegnr", width=90, anchor="w")
        self.beleg_tree.column("name", width=140, anchor="w")
        self.beleg_tree.column("status", width=80, anchor="center")

        b_scroll = ttk.Scrollbar(left_frame, orient="vertical", command=self.beleg_tree.yview)
        self.beleg_tree.configure(yscrollcommand=b_scroll.set)

        self.beleg_tree.pack(side="left", fill="both", expand=True)
        b_scroll.pack(side="right", fill="y")

        self.beleg_tree.bind("<<TreeviewSelect>>", self._on_beleg_selected)

        # Populate left tree
        for b in self.belege:
            b_nr = b["belegnr"]
            name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
            self.beleg_tree.insert("", "end", iid=b_nr, values=(b_nr, name, tr("Unverändert")))

        # -------------------------------------------------------------
        # Right Pane: Tabs / Detail Editor (Detail)
        # -------------------------------------------------------------
        right_frame = ttk.Frame(main_paned)
        main_paned.add(right_frame, weight=3)

        self.notebook = ttk.Notebook(right_frame)
        self.notebook.pack(fill="both", expand=True)

        # Tab 1: Stammdaten & Tarif
        self.tab_meta = ttk.Frame(self.notebook, padding=15)
        self.notebook.add(self.tab_meta, text=tr(" 📋 Stammdaten & Tarif "))
        self._setup_meta_tab()

        # Tab 2: Leistungspositionen & Termine
        self.tab_pos = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.tab_pos, text=tr(" 💶 Leistungspositionen & Termine "))
        self._setup_positions_tab()

        # Tab 3: Vorschau & EDIFACT-Diff
        self.tab_diff = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.tab_diff, text=tr(" 🔍 Vorschau & EDIFACT-Diff "))
        self._setup_diff_tab()

        # Automatically update preview when switching to preview tab
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # -------------------------------------------------------------
        # Footer Action Bar
        # -------------------------------------------------------------
        footer = ttk.Frame(self, padding=10)
        footer.pack(fill="x", side="bottom")

        btn_cancel = ttk.Button(footer, text=tr("Abbrechen"), command=self.destroy)
        btn_cancel.pack(side="right", padx=5)

        btn_generate = ttk.Button(
            footer,
            text=tr("▶ Korrekturdatei (VKZ {target_vk}) generieren").format(target_vk=self.target_vk),
            command=self._generate_correction,
        )
        btn_generate.pack(side="right", padx=5)

    def _bestaetige_ausgeschlossene_belege(self, ist_handarbeit: bool) -> bool:
        """
        Nennt vor dem Speichern die Belege, für die es nichts zu fordern gibt.

        Sie fallen aus der Datei heraus — früher landeten sie darin, entweder mit
        einer Forderung über 0,00 € oder, bei global gesetzter Befreiung, mit
        einer Forderung über den vollen Betrag trotz Befreiungskennzeichen.
        Beides fiel keiner Prüfung auf. Wer die Belege bewusst dabei haben will,
        setzt das Zuzahlungskennzeichen am einzelnen Beleg.

        Rückgabe False bedeutet: nicht speichern.
        """
        if self.target_vk != "03" or ist_handarbeit:
            return True

        try:
            ausgeschlossen = vk03_ausgeschlossene_belege(
                self.raw_content,
                selected_belegnr_list=self.selected_belegnr_list,
                zuzahlungskennzeichen=self.zuzahlungskennzeichen,
                beleg_modifications=self.modifications,
            )
        except Exception:
            return True  # Auskunft ist Beiwerk; sie darf das Speichern nicht verhindern

        if not ausgeschlossen:
            return True

        zeilen = "\n".join(
            tr("  • Beleg {belegnr} ({zuzahlung} €): {grund}").format(belegnr=e['belegnr'], zuzahlung=e['zuzahlung'], grund=e['grund'])
            for e in ausgeschlossen[:12]
        )
        if len(ausgeschlossen) > 12:
            zeilen += tr("\n  • … und {v2} weitere").format(v2=len(ausgeschlossen) - 12)

        verbleibend = len(self.selected_belegnr_list) - len(ausgeschlossen)
        if verbleibend <= 0:
            messagebox.showerror(
                tr("Kein forderungsfähiger Beleg"),
                tr(
                    "Für keinen der {n_selected_belegnr_list} gewählten Belege gibt es eine "
                    "Zuzahlung, die nachgefordert werden könnte:\n\n{zeilen}\n\nEine "
                    "Zuzahlungsforderung nach § 43c SGB V setzt voraus, dass eine Zuzahlung "
                    "besteht, die nicht eingezogen werden konnte. Es wird keine Datei "
                    "erzeugt."
                ).format(n_selected_belegnr_list=len(self.selected_belegnr_list), zeilen=zeilen),
            )
            return False

        return bool(messagebox.askokcancel(
            tr("Belege ohne Forderung werden ausgelassen"),
            tr(
                "{n_ausgeschlossen} von {n_selected_belegnr_list} Belegen kommen nicht "
                "in die Datei:\n\n{zeilen}\n\nDie Datei enthält damit {verbleibend} "
                "Beleg(e). Fortfahren?"
            ).format(n_ausgeschlossen=len(ausgeschlossen), n_selected_belegnr_list=len(self.selected_belegnr_list), zeilen=zeilen, verbleibend=verbleibend),
        ))

    def _bestaetige_unveraenderte_belege(self, ist_handarbeit: bool) -> bool:
        """
        VKZ 02: warnt vor Belegen, die unverändert aus der Erstrechnung
        übernommen würden.

        Anlage 1, Abschnitt 7.4.1: In eine Nachforderung dürfen nur Positionen,
        Mengen- oder Preisdifferenzen, die in der Erstrechnung fehlten. Ein
        unveränderter Beleg fordert alles bereits Bezahlte noch einmal — die
        Datei ist trotzdem formal gültig, keine Prüfregel schlägt an.

        Rückgabe False bedeutet: nicht speichern.
        """
        if self.target_vk != "02" or ist_handarbeit:
            return True
        try:
            treffer = vk02_unveraenderte_belege(
                self.raw_content,
                selected_belegnr_list=self.selected_belegnr_list,
                beleg_modifications=self.modifications,
            )
        except Exception:
            return True  # Auskunft ist Beiwerk; sie darf das Speichern nicht verhindern
        if not treffer:
            return True

        zeilen = "\n".join(
            tr("  • Beleg {belegnr} ({name}): {grund}").format(belegnr=t['belegnr'], name=t['name'], grund=t['grund']) for t in treffer[:12]
        )
        if len(treffer) > 12:
            zeilen += tr("\n  • … und {v2} weitere").format(v2=len(treffer) - 12)
        return bool(messagebox.askyesno(
            tr("Nachforderung enthält bereits Abgerechnetes"),
            tr(
                "{n_treffer} von {n_selected_belegnr_list} Belegen stehen in der "
                "Nachforderung genau so wie in der Erstrechnung:\n\n{zeilen}\n\nEine "
                "Nachforderung (VKZ 02) darf nach Anlage 1, Abschnitt 7.4.1 nur "
                "Positionen, Mengen- oder Preisdifferenzen enthalten, die in der "
                "Erstrechnung fehlten. So gespeichert, fordert die Datei diese Belege "
                "ein zweites Mal an.\n\nFehlt je Termin eine Menge, hilft der Button "
                "„Mengendifferenz je Termin“.\n\nTrotzdem speichern?"
            ).format(n_treffer=len(treffer), n_selected_belegnr_list=len(self.selected_belegnr_list), zeilen=zeilen),
            default="no",
        ))

    def _apply_mengendifferenz(self, differenz: Optional[float] = None, nachfragen: bool = True):
        """
        VKZ 02: setzt in ALLEN Belegen die Nachforderung einer Mengendifferenz.

        Je Beleg bleiben nur die Zeitintervall-Positionen (data/
        zeitintervall_positionen.json), jede mit Menge = differenz; alle
        anderen Positionen entfallen, die 10-€-Zuzahlung je Verordnung wird
        nicht erneut abgezogen. Belege ohne Zeitintervall-Position kommen aus
        der Auswahl — unverändert würden sie doppelt abgerechnet.

        differenz/nachfragen sind für Tests: ohne Rückfragen und Meldungen.
        """
        if differenz is None:
            differenz = simpledialog.askfloat(
                tr("Mengendifferenz je Termin"),
                tr(
                    "Wie viele Zeitintervalle (je 15 Minuten) fehlen je Termin?\n\nJede "
                    "Zeitintervall-Position jedes Belegs wird mit\ndieser Menge "
                    "nachgefordert.\n\nAlle anderen Positionen (Bedarfsanalyse, Pauschale "
                    "je\nVerordnung, Hausbesuch, Bericht …) entfallen, ebenso\ndie "
                    "10-€-Zuzahlung je Verordnung — beides ist mit der\nErstrechnung schon "
                    "abgerechnet (Anlage 1, 7.4.1)."
                ),
                parent=self,
                initialvalue=1,
                minvalue=0.01,
            )
            if differenz is None:
                return

        try:
            mods, bericht = mengendifferenz_modifikationen(
                self.raw_content,
                selected_belegnr_list=self.selected_belegnr_list,
                differenz=float(differenz),
            )
        except ValueError as e:
            if nachfragen:
                messagebox.showerror(tr("Mengendifferenz nicht möglich"), str(e), parent=self)
            return

        if not mods:
            if nachfragen:
                messagebox.showerror(
                    tr("Keine Zeitintervall-Positionen"),
                    tr(
                        "Keiner der gewählten Belege enthält eine Position aus "
                        "data/zeitintervall_positionen.json. Es wurde nichts geändert."
                    ),
                    parent=self,
                )
            return

        if nachfragen and self.modifications:
            if not messagebox.askyesno(
                tr("Bisherige Änderungen überschreiben?"),
                tr(
                    "{n_modifications} Beleg(e) wurden bereits bearbeitet. Die "
                    "Mengendifferenz ersetzt deren Positionen. Fortfahren?"
                ).format(n_modifications=len(self.modifications)),
                parent=self,
            ):
                return

        # Belege ohne Zeitintervall-Position aus der Auswahl nehmen
        ausgelassen = [b for b in bericht if b["ausgelassen"]]
        raus = {b["belegnr"] for b in ausgelassen}
        if raus:
            self.selected_belegnr_list = [n for n in self.selected_belegnr_list if n not in raus]
            self.belege = [b for b in self.belege if b["belegnr"] not in raus]
            for b_nr in raus:
                self.belege_map.pop(b_nr, None)
                self.modifications.pop(b_nr, None)
                if self.beleg_tree.exists(b_nr):
                    self.beleg_tree.delete(b_nr)

        for b_nr, mod in mods.items():
            b = self.belege_map.get(b_nr)
            if not b:
                continue
            b["positions"] = copy.deepcopy(mod["positions"])
            b["zuzahlung_pausch"] = 0.0
            self.modifications[b_nr] = {
                "positions": b["positions"],
                "zuzahlung_pausch": 0.0,
            }
            if self.beleg_tree.exists(b_nr):
                name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
                self.beleg_tree.item(b_nr, values=(b_nr, name, tr("+{differenz:g} je Termin").format(differenz=differenz)))

        # Eine Handbearbeitung der Vorschau passt jetzt nicht mehr
        self.manual_content = None

        if self.active_belegnr not in self.belege_map:
            self.active_belegnr = self.belege[0]["belegnr"] if self.belege else None
        if self.active_belegnr:
            self._select_beleg(self.active_belegnr)

        if not nachfragen:
            return

        anz_pos = sum(b["positionen"] for b in bericht if not b["ausgelassen"])
        text = (tr(
            "Mengendifferenz {differenz:g} je Termin gesetzt: {n_mods} Beleg(e), "
            "{anz_pos} Position(en)."
        ).format(differenz=differenz, n_mods=len(mods), anz_pos=anz_pos))
        if ausgelassen:
            text += (tr(
                "\n\nOhne Zeitintervall-Position, daher aus der Auswahl "
                "genommen:\n{liste}"
            ).format(liste="\n".join(tr("  • Beleg {belegnr} ({name})").format(belegnr=b['belegnr'], name=b['name']) for b in ausgelassen[:12])))
        mit_text = [b for b in bericht if b["freitext"] and not b["ausgelassen"]]
        if mit_text:
            text += (tr(
                "\n\nAchtung — diese Belege enthalten Freitexte (TXT/MWS) zu einzelnen "
                "Positionen. Bitte in der Vorschau prüfen, ob sie noch zur richtigen "
                "Position gehören:\n{liste}"
            ).format(liste="\n".join(tr("  • Beleg {belegnr}").format(belegnr=b['belegnr']) for b in mit_text[:12])))
        messagebox.showinfo(tr("Mengendifferenz"), text, parent=self)

    def _on_tab_changed(self, event):
        selected_tab = self.notebook.select()
        if selected_tab == str(self.tab_diff):
            self._update_diff_preview()

    def _setup_meta_tab(self):
        pad = {"padx": 10, "pady": 8}

        # Rechnungs- & Dateieinstellungen
        rec_frame = ttk.LabelFrame(self.tab_meta, text=tr(" Rechnungs- & Dateieinstellungen "), padding=10)
        rec_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(rec_frame, text=tr("Neue Rechnungsnummer / Dateiname:")).grid(row=0, column=0, sticky="w", **pad)
        self.entry_rec_nr = ttk.Entry(rec_frame, width=25)
        self.entry_rec_nr.grid(row=0, column=1, sticky="w", **pad)

        # Vorgabe: nächste freie ESOL-Nummer aus Quell- und Ausgabeordner
        default_rec_nr = self.new_rec_nr or naechste_freie_esol_nummer(
            self.file_path.parent, Path(self.output_dir) if self.output_dir else None
        )
        self.entry_rec_nr.insert(0, default_rec_nr)
        self.entry_rec_nr.bind("<FocusOut>", lambda e: self._on_meta_changed())

        ttk.Label(rec_frame, text=tr("Neues Rechnungsdatum (TT.MM.JJJJ):")).grid(row=0, column=2, sticky="w", **pad)
        self.entry_rec_date = ttk.Entry(rec_frame, width=15)
        self.entry_rec_date.grid(row=0, column=3, sticky="w", **pad)

        if self.new_rec_date:
            default_rec_date = format_date_german(self.new_rec_date)
        else:
            default_rec_date = datetime.datetime.now().strftime("%d.%m.%Y")
        self.entry_rec_date.insert(0, default_rec_date)
        self.entry_rec_date.bind("<FocusOut>", lambda e: self._on_meta_changed())

        # Info Box (Readonly)
        info_frame = ttk.LabelFrame(self.tab_meta, text=tr(" Versichertendaten (Original) "), padding=10)
        info_frame.pack(fill="x", pady=10)

        self.lbl_vers_name = ttk.Label(info_frame, text=tr("Versicherter: -"), font=("Consolas", 10, "bold"))
        self.lbl_vers_name.grid(row=0, column=0, sticky="w", **pad)

        self.lbl_vers_nr = ttk.Label(info_frame, text=tr("Versichertennr: -"))
        self.lbl_vers_nr.grid(row=0, column=1, sticky="w", **pad)

        self.lbl_geburtstag = ttk.Label(info_frame, text=tr("Geburtsdatum: -"))
        self.lbl_geburtstag.grid(row=0, column=2, sticky="w", **pad)

        # Edit Box
        edit_frame = ttk.LabelFrame(self.tab_meta, text=tr(" Tarif- & Abrechnungsparameter "), padding=10)
        edit_frame.pack(fill="x", pady=10)

        ttk.Label(edit_frame, text=tr("Tarifkennzeichen (10-stellig):")).grid(row=0, column=0, sticky="w", **pad)
        self.entry_tarif_kz = ttk.Entry(edit_frame, width=25)
        self.entry_tarif_kz.grid(row=0, column=1, sticky="w", **pad)
        self.entry_tarif_kz.bind("<FocusOut>", lambda e: self._on_meta_changed())

        ttk.Label(edit_frame, text=tr("Zuzahlungskennzeichen (ZHE):")).grid(row=1, column=0, sticky="w", **pad)
        self.zkz_options = [
            tr("0 — keine gesetzliche Zuzahlung"),
            tr("1 — Zuzahlungsbefreit"),
            tr("2 — keine Zuzahlung trotz schriftlicher Zahlungsaufforderung"),
            tr("3 — Zuzahlungspflichtig"),
            tr("4 — Übergang zuzahlungspflichtig zu zuzahlungsfrei"),
            tr("5 — Übergang zuzahlungsfrei zu zuzahlungspflichtig"),
        ]
        self.combo_zkz = ttk.Combobox(edit_frame, values=self.zkz_options, state="readonly", width=55)
        self.combo_zkz.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
        self.combo_zkz.bind("<<ComboboxSelected>>", lambda e: self._on_meta_changed())

        ttk.Label(edit_frame, text=tr("10 € Verordnungs-Zuzahlung:")).grid(row=2, column=0, sticky="w", **pad)
        self.var_pausch = tk.BooleanVar(value=True)
        self.chk_pausch = ttk.Checkbutton(
            edit_frame,
            text=tr("10,00 € Pauschale einrechnen (Patient hat 10 € Gebühr noch nicht bezahlt)"),
            variable=self.var_pausch,
            command=self._on_meta_changed,
        )
        self.chk_pausch.grid(row=2, column=1, columnspan=2, sticky="w", **pad)

        # Recalculated Sums Display Box
        sum_frame = ttk.LabelFrame(self.tab_meta, text=tr(" Berechnete Belegsummen "), padding=10)
        sum_frame.pack(fill="x", pady=10)

        self.lbl_sum_brutto = ttk.Label(sum_frame, text=tr("Brutto: 0,00 €"), font=("Consolas", 10, "bold"))
        self.lbl_sum_brutto.grid(row=0, column=0, sticky="w", **pad)

        self.lbl_sum_zuz = ttk.Label(sum_frame, text=tr("Zuzahlung: 0,00 €"), font=("Consolas", 10))
        self.lbl_sum_zuz.grid(row=0, column=1, sticky="w", **pad)

        self.lbl_sum_rechn = ttk.Label(sum_frame, text=tr("Rechnungsbetrag (Netto): 0,00 €"), font=("Consolas", 10, "bold"))
        self.lbl_sum_rechn.grid(row=0, column=2, sticky="w", **pad)

    def _setup_positions_tab(self):
        # Action Toolbar
        bar = ttk.Frame(self.tab_pos)
        bar.pack(fill="x", pady=(0, 5))

        ttk.Button(bar, text=tr("➕ Position hinzufügen"), command=self._add_position).pack(side="left", padx=2)
        ttk.Button(bar, text=tr("✏ Position bearbeiten"), command=self._edit_position).pack(side="left", padx=2)
        ttk.Button(bar, text=tr("❌ Position entfernen"), command=self._delete_position).pack(side="left", padx=2)
        btn_prices_label = (
            tr("Preise nullen — Zuzahlung bleibt (VKZ 03 Nachforderung)")
            if self.target_vk == "03"
            else tr("Alle Preise nullen (nur Zuzahlung)")
        )
        ttk.Button(bar, text=btn_prices_label, command=self._zero_prices).pack(side="left", padx=2)
        ttk.Button(bar, text=tr("Zuzahlungen nullen (Preise behalten)"), command=self._zero_zuzahlungen).pack(side="left", padx=2)
        if self.target_vk == "02":
            ttk.Button(
                bar,
                text=tr("Mengendifferenz je Termin (alle Belege) …"),
                command=self._apply_mengendifferenz,
            ).pack(side="left", padx=2)
        ttk.Button(bar, text=tr("🔄 Original wiederherstellen"), command=self._restore_original_beleg).pack(
            side="right", padx=2
        )

        # Positions Treeview Table
        cols = ("tag", "code", "bezeichnung", "tarif_kz", "datum", "anzahl", "einzel", "gesamt", "zuz", "zuz_gesamt")
        self.pos_tree = ttk.Treeview(self.tab_pos, columns=cols, show="headings", selectmode="extended")

        self.pos_tree.heading("tag", text=tr("Tag"))
        self.pos_tree.heading("code", text=tr("Code"))
        self.pos_tree.heading("bezeichnung", text=tr("Bezeichnung (Klartext)"))
        self.pos_tree.heading("tarif_kz", text=tr("Tarif-KZ"))
        self.pos_tree.heading("datum", text=tr("Datum"))
        self.pos_tree.heading("anzahl", text=tr("Anzahl"))
        self.pos_tree.heading("einzel", text=tr("Einzel €"))
        self.pos_tree.heading("gesamt", text=tr("Gesamt €"))
        self.pos_tree.heading("zuz", text=tr("Zuz. €"))
        self.pos_tree.heading("zuz_gesamt", text=tr("Zuz. Ges €"))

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

    def _setup_diff_tab(self):
        bar = ttk.Frame(self.tab_diff)
        bar.pack(fill="x", pady=(0, 5))

        # --- Umfang der Anzeige --------------------------------------------
        # "datei": rechts steht die vollständige Korrekturdatei — genau das, was
        #          beim Generieren geschrieben wird, und daher bearbeitbar.
        # "beleg":  rechts steht nur der aktive Beleg, zum Vergleich mit links.
        #          Nicht bearbeitbar, weil eine Teilbearbeitung nicht sauber in
        #          die Gesamtdatei zurückgeführt werden kann.
        ttk.Label(bar, text=tr("Anzeige:")).pack(side="left", padx=(0, 5))
        self.diff_scope = tk.StringVar(value="datei")
        ttk.Radiobutton(
            bar, text=tr("Ganze Datei (bearbeitbar)"), value="datei",
            variable=self.diff_scope, command=self._on_diff_scope_changed,
        ).pack(side="left")
        ttk.Radiobutton(
            bar, text=tr("Nur dieser Beleg (Vergleich)"), value="beleg",
            variable=self.diff_scope, command=self._on_diff_scope_changed,
        ).pack(side="left", padx=(5, 15))

        self.btn_diff_regen = ttk.Button(
            bar, text=tr("🔄 Neu generieren"), command=self._regenerate_diff_preview
        )
        self.btn_diff_regen.pack(side="left", padx=2)

        self.btn_diff_check = ttk.Button(
            bar, text=tr("✓ Bearbeitete Fassung prüfen"), command=self._validate_manual_content
        )
        self.btn_diff_check.pack(side="left", padx=2)

        # Statuszeile: sagt jederzeit, ob rechts eine generierte oder eine von
        # Hand bearbeitete Fassung steht — und was davon gespeichert wird.
        self.lbl_diff_status = ttk.Label(self.tab_diff, text="", font=("Segoe UI", 9), wraplength=1000,
                                         justify="left")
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
        self.frame_mod = ttk.LabelFrame(paned, text=tr(" Neue Fassung "), padding=5)
        paned.add(self.frame_mod, weight=1)

        self.txt_mod = tk.Text(self.frame_mod, wrap="none", font=("Consolas", 9), width=50, undo=True)
        sb_mod = ttk.Scrollbar(self.frame_mod, orient="vertical", command=self.txt_mod.yview)
        self.txt_mod.configure(yscrollcommand=sb_mod.set)
        self.txt_mod.pack(side="left", fill="both", expand=True)
        sb_mod.pack(side="right", fill="y")

        # Tippt der Anwender rechts hinein, gilt ab dann seine Fassung.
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

    def _on_beleg_selected(self, event):
        sel = self.beleg_tree.selection()
        if sel:
            b_nr = sel[0]
            self.active_belegnr = b_nr
            self._select_beleg(b_nr)

    def _select_beleg(self, belegnr: str):
        b = self.belege_map.get(belegnr)
        if not b:
            return

        # Update metadata tab info
        name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
        self.lbl_vers_name.config(text=tr("Versicherter: {name}").format(name=name))
        self.lbl_vers_nr.config(text=tr("Versichertennr: {versichertennummer}").format(versichertennummer=b.get('versichertennummer', '-')))
        geb_raw = b.get("geburtstag", "")
        geb_fmt = format_date_german(geb_raw) if geb_raw else "-"
        self.lbl_geburtstag.config(text=tr("Geburtsdatum: {geb_fmt}").format(geb_fmt=geb_fmt))

        # Fill edit fields
        self.entry_tarif_kz.delete(0, "end")
        self.entry_tarif_kz.insert(0, b.get("tarifkennzeichen", ""))

        zkz = b.get("zuzahlungskennzeichen", "2")
        idx = 2
        for i, opt in enumerate(self.zkz_options):
            if opt.startswith(zkz):
                idx = i
                break
        self.combo_zkz.current(idx)

        # Set pauschale checkbox state based on Beleg data
        p_val = b.get("zuzahlung_pausch", 10.0)
        self.var_pausch.set(p_val > 0.0)

        # Refresh position table
        self._refresh_positions_table()
        self._update_sums_display()
        self._update_diff_preview()

    def _refresh_positions_table(self):
        for item in self.pos_tree.get_children():
            self.pos_tree.delete(item)

        if not self.active_belegnr:
            return

        b = self.belege_map[self.active_belegnr]
        for idx, pos in enumerate(b.get("positions", [])):
            p_id = str(idx)
            tag = pos.get("tag", "EHE")
            code = pos.get("code", "")
            tarif_kz = pos.get("tarif_kz", "")
            datum = format_date_german(pos.get("datum", ""))
            anzahl = f"{pos.get('anzahl', 0.0):g}"
            einzel = f"{pos.get('einzelbetrag', 0.0):.2f}".replace(".", ",")
            gesamt = f"{pos.get('gesamtbetrag', 0.0):.2f}".replace(".", ",")
            zuz = f"{pos.get('zuzahlung', 0.0):.2f}".replace(".", ",")
            zuz_ges = f"{pos.get('zuzahlung_gesamt', 0.0):.2f}".replace(".", ",")

            bezeichnung = (
                pos.get("code_klartext")
                or pos.get("bezeichnung")
                or codelisten.lookup_position(code, pos.get("abr_code") or b.get("abrechnungscode", ""))
                or "—"
            )

            self.pos_tree.insert(
                "",
                "end",
                iid=p_id,
                values=(tag, code, bezeichnung, tarif_kz, datum, anzahl, einzel, gesamt, zuz, zuz_ges),
            )

    def _update_sums_display(self):
        if not self.active_belegnr:
            return
        b = self.belege_map[self.active_belegnr]
        positions = b.get("positions", [])

        zkz = str(b.get("zuzahlungskennzeichen", "2"))
        brutto = sum(round(p.get("anzahl", 0.0) * p.get("einzelbetrag", 0.0), 2) for p in positions)
        zuz_proz = sum(round(p.get("anzahl", 0.0) * p.get("zuzahlung", 0.0), 2) for p in positions)

        # Gleiche Regel wie der Generator: bei VKZ 03 ist "1" der Fall 7.4.2.2,
        # dort zaehlt die Pauschale laut Checkbox.
        if zkz in zkz_ohne_pauschale(self.target_vk):
            zuz_pausch = 0.0
        elif "zuzahlung_pausch" in b:
            zuz_pausch = float(b["zuzahlung_pausch"])
        else:
            zuz_pausch = 10.0 if self.var_pausch.get() else 0.0

        tot_zuz = round(zuz_proz + zuz_pausch, 2)
        netto = round(brutto - tot_zuz, 2)

        b["brutto"] = brutto
        b["zuzahlung_proz"] = zuz_proz
        b["zuzahlung_pausch"] = zuz_pausch
        b["total_zuzahlung"] = tot_zuz

        self.lbl_sum_brutto.config(text=tr("Brutto: {brutto:.2f} €").format(brutto=brutto).replace(".", ","))
        self.lbl_sum_zuz.config(text=tr("Zuzahlung: {tot_zuz:.2f} €").format(tot_zuz=tot_zuz).replace(".", ","))
        if self.target_vk == "03":
            # For VKZ 03, the Rechnungsbetrag IS the Zuzahlung demand, not Brutto minus Zuzahlung.
            self.lbl_sum_rechn.config(text=tr("Nachgeforderte Zuzahlung: {tot_zuz:.2f} €").format(tot_zuz=tot_zuz).replace(".", ","))
        else:
            self.lbl_sum_rechn.config(text=tr("Rechnungsbetrag (Netto): {netto:.2f} €").format(netto=netto).replace(".", ","))

    def _mark_active_beleg_modified(self):
        if not self.active_belegnr:
            return
        b_nr = self.active_belegnr
        b = self.belege_map[b_nr]

        # Record modifications dict for generator
        zkz_text = self.combo_zkz.get()
        selected_zkz = zkz_text.split(" ")[0] if zkz_text else "2"
        tarif_kz = self.entry_tarif_kz.get().strip()
        pausch_val = 10.0 if self.var_pausch.get() else 0.0

        self.modifications[b_nr] = {
            "tarifkennzeichen": tarif_kz,
            "zuzahlungskennzeichen": selected_zkz,
            "zuzahlung_pausch": pausch_val,
            "positions": b.get("positions", []),
        }

        # Update left tree status
        if self.beleg_tree.exists(b_nr):
            name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
            self.beleg_tree.item(b_nr, values=(b_nr, name, tr("Geändert")))

    def _on_meta_changed(self):
        if not self.active_belegnr:
            return
        b = self.belege_map[self.active_belegnr]
        b["tarifkennzeichen"] = self.entry_tarif_kz.get().strip()
        zkz_text = self.combo_zkz.get()
        b["zuzahlungskennzeichen"] = zkz_text.split(" ")[0] if zkz_text else "2"
        b["zuzahlung_pausch"] = 10.0 if self.var_pausch.get() else 0.0

        self._update_sums_display()
        self._mark_active_beleg_modified()
        self._update_diff_preview()

    def _add_position(self):
        if not self.active_belegnr:
            return
        b = self.belege_map[self.active_belegnr]
        def_tk = b.get("tarifkennzeichen", "")

        dlg = PositionEditDialog(
            self, position_data=None, default_tarif_kz=def_tk,
            default_abr_code=b.get("abrechnungscode", ""),
        )
        self.wait_window(dlg)

        if dlg.result:
            new_pos = dlg.result
            new_pos["id"] = len(b.get("positions", []))
            b["positions"].append(new_pos)
            self._refresh_positions_table()
            self._update_sums_display()
            self._mark_active_beleg_modified()
            self._update_diff_preview()

    def _edit_position(self):
        if not self.active_belegnr:
            return
        sel = self.pos_tree.selection()
        if not sel:
            messagebox.showwarning(tr("Keine Position"), tr("Bitte wählen Sie eine Leistungsposition zum Bearbeiten aus."))
            return
        if len(sel) > 1:
            messagebox.showwarning(tr("Mehrfachauswahl"), tr("Bitte wählen Sie genau eine Leistungsposition zum Bearbeiten aus."))
            return

        p_idx = int(sel[0])
        b = self.belege_map[self.active_belegnr]
        positions = b.get("positions", [])

        if not (0 <= p_idx < len(positions)):
            return

        target_pos = positions[p_idx]
        def_tk = b.get("tarifkennzeichen", "")
        dlg = PositionEditDialog(
            self, position_data=target_pos, default_tarif_kz=def_tk,
            default_abr_code=b.get("abrechnungscode", ""),
        )
        self.wait_window(dlg)

        if dlg.result:
            updated = dlg.result
            updated["id"] = target_pos.get("id", p_idx)
            positions[p_idx] = updated
            self._refresh_positions_table()
            self._update_sums_display()
            self._mark_active_beleg_modified()
            self._update_diff_preview()

    def _delete_position(self):
        if not self.active_belegnr:
            return
        sel = self.pos_tree.selection()
        if not sel:
            messagebox.showwarning(tr("Keine Position"), tr("Bitte wählen Sie mindestens eine Leistungsposition zum Entfernen aus."))
            return

        b = self.belege_map[self.active_belegnr]
        positions = b.get("positions", [])

        indices_to_remove = sorted([int(x) for x in sel], reverse=True)
        for p_idx in indices_to_remove:
            if 0 <= p_idx < len(positions):
                positions.pop(p_idx)

        b["positions"] = positions

        self._refresh_positions_table()
        self._update_sums_display()
        self._mark_active_beleg_modified()
        self._update_diff_preview()

    def _zero_prices(self):
        if not self.active_belegnr:
            return

        b = self.belege_map[self.active_belegnr]
        positions = b.get("positions", [])

        if not positions:
            return

        if not messagebox.askyesno(tr("Preise nullen"), tr("Möchten Sie wirklich die Preise (Einzelbetrag) aller Positionen in diesem Beleg auf 0,00 € setzen? Die Zuzahlungen bleiben dabei erhalten.")):
            return

        for pos in positions:
            pos["einzelbetrag"] = 0.0
            pos["gesamtbetrag"] = 0.0

        b["positions"] = positions

        self._refresh_positions_table()
        self._update_sums_display()
        self._mark_active_beleg_modified()
        self._update_diff_preview()

    def _zero_zuzahlungen(self):
        if not self.active_belegnr:
            return

        b = self.belege_map[self.active_belegnr]
        positions = b.get("positions", [])

        if not positions:
            return

        if self.target_vk == "03":
            # For VKZ 03, the Rechnungsbetrag IS the Zuzahlung. Zeroing it results
            # in a 0-demand file. Warn the user explicitly before proceeding.
            if not messagebox.askyesno(
                tr("⚠️ Zuzahlungen nullen — VKZ 03"),
                tr(
                    "Achtung: Bei VKZ 03 ist die Zuzahlung der Nachforderungsbetrag!\n\nWenn "
                    "Sie die Zuzahlungen nullen, ist der Rechnungsbetrag der erzeugten Datei "
                    "0,00 €.\n\nMöchten Sie stattdessen die Einzelbeträge nullen und die "
                    "Zuzahlungen behalten,\nverwenden Sie den Button „Preise nullen — "
                    "Zuzahlung bleibt (VKZ 03 Nachforderung)“.\n\nTrotzdem fortfahren und "
                    "Zuzahlungen auf 0,00 € setzen?"
                ),
            ):
                return
        else:
            if not messagebox.askyesno(
                tr("Zuzahlungen nullen"),
                tr(
                    "Möchten Sie wirklich die Zuzahlungen aller Positionen in diesem Beleg "
                    "auf 0,00 € setzen? Die regulären Preise bleiben dabei erhalten."
                ),
            ):
                return

        for pos in positions:
            pos["zuzahlung"] = 0.0
            pos["zuzahlung_gesamt"] = 0.0

        b["positions"] = positions

        self._refresh_positions_table()
        self._update_sums_display()
        self._mark_active_beleg_modified()
        self._update_diff_preview()

    def _restore_original_beleg(self):
        if not self.active_belegnr:
            return
        b_nr = self.active_belegnr
        if b_nr in self.original_belege_map:
            self.belege_map[b_nr] = copy.deepcopy(self.original_belege_map[b_nr])
            if b_nr in self.modifications:
                del self.modifications[b_nr]

            name = f"{self.belege_map[b_nr].get('nachname', '')}, {self.belege_map[b_nr].get('vorname', '')}".strip(
                ", "
            )
            self.beleg_tree.item(b_nr, values=(b_nr, name, tr("Unverändert")))
            self._select_beleg(b_nr)

    def get_current_rec_nr(self) -> Optional[str]:
        if hasattr(self, "entry_rec_nr"):
            val = self.entry_rec_nr.get().strip()
            return val if val else None
        return self.new_rec_nr

    def get_current_rec_date_iso(self) -> Optional[str]:
        if hasattr(self, "entry_rec_date"):
            raw_val = self.entry_rec_date.get().strip()
            if not raw_val:
                return None
            return parse_date_to_iso(raw_val)
        return parse_date_to_iso(self.new_rec_date) if self.new_rec_date else None

    # ------------------------------------------------------------------
    # Vorschau & Diff
    # ------------------------------------------------------------------

    def _ist_dateiansicht(self) -> bool:
        return self.diff_scope.get() == "datei"

    def _on_diff_scope_changed(self):
        self._update_diff_preview()

    def _regenerate_diff_preview(self):
        """Verwirft eine etwaige Handbearbeitung und erzeugt die Vorschau neu."""
        if self.manual_content is not None:
            if not messagebox.askyesno(
                tr("Handbearbeitung verwerfen"),
                tr(
                    "Die rechts stehende Fassung wurde von Hand bearbeitet.\n\nBeim "
                    "Neu-Generieren gehen diese Änderungen verloren. Fortfahren?"
                ),
            ):
                return
            self.manual_content = None
        self._update_diff_preview()

    def _generiere_vorschau(self, nur_aktiver_beleg: bool) -> str:
        """Erzeugt den EDIFACT-Text der Korrekturdatei für die Vorschau."""
        belege = [self.active_belegnr] if nur_aktiver_beleg else list(self.selected_belegnr_list)
        return generate_correction_esol(
            raw_content=self.raw_content,
            target_vk=self.target_vk,
            selected_belegnr_list=belege,
            new_rec_nr=self.get_current_rec_nr(),
            new_rec_date=self.get_current_rec_date_iso(),
            zuzahlungskennzeichen=self.zuzahlungskennzeichen,
            beleg_modifications=self.modifications,
        )

    def _original_text(self, nur_aktiver_beleg: bool) -> str:
        """Linke Seite: Rohsegmente des aktiven Belegs bzw. die ganze Quelldatei."""
        if not nur_aktiver_beleg:
            # Segmentweise umbrechen, damit sich links und rechts vergleichen lassen
            return "\n".join(
                s.strip() + "'"
                for s in self.raw_content.split("'")
                if s.strip()
            )

        orig_b = self.original_belege_map.get(self.active_belegnr or "", {})
        zeilen = []
        for tag, fields in orig_b.get("raw_segments", []):
            parts = [tag]
            for f in fields:
                if isinstance(f, list):
                    parts.append(":".join(str(x) for x in f))
                else:
                    parts.append(str(f))
            zeilen.append("+".join(parts) + "'")
        return "\n".join(zeilen)

    def _fuelle_vorschau(self, text: str):
        """Setzt den Text der rechten Seite, ohne ihn als Handarbeit zu werten."""
        self._filling_preview = True
        try:
            self.txt_mod.config(state="normal")
            self.txt_mod.delete("1.0", "end")
            self.txt_mod.insert("1.0", text)
            self.txt_mod.edit_modified(False)
            self._letzte_vorschau = self.txt_mod.get("1.0", "end-1c")
        finally:
            self._filling_preview = False

    def _update_diff_preview(self):
        if not self.active_belegnr:
            return

        nur_beleg = not self._ist_dateiansicht()

        self.txt_orig.config(state="normal")
        self.txt_orig.delete("1.0", "end")
        self.txt_orig.insert("1.0", self._original_text(nur_aktiver_beleg=nur_beleg))
        self.txt_orig.config(state="disabled")

        if self.manual_content is not None and not nur_beleg:
            # Handbearbeitete Fassung stehen lassen — sie ist maßgeblich.
            self._fuelle_vorschau(self.manual_content)
        else:
            try:
                self._fuelle_vorschau(self._generiere_vorschau(nur_aktiver_beleg=nur_beleg))
            except Exception as e:
                self._fuelle_vorschau(tr("Vorschau konnte nicht generiert werden:\n{e}").format(e=e))

        self._update_diff_controls()

    def _update_diff_controls(self):
        """Beschriftungen, Bearbeitbarkeit und Statuszeile an den Zustand anpassen."""
        nur_beleg = not self._ist_dateiansicht()
        b_nr = self.active_belegnr or "-"
        anzahl = len(self.selected_belegnr_list)

        if nur_beleg:
            self.frame_orig.config(text=tr(" Original — Beleg {b_nr} ").format(b_nr=b_nr))
            self.frame_mod.config(text=tr(" Neue Fassung — Beleg {b_nr} (nur Vergleich) ").format(b_nr=b_nr))
            # Nur-Lesen: eine Teilbearbeitung liesse sich nicht sauber
            # in die Gesamtdatei zurückschreiben.
            self.txt_mod.config(state="disabled")
            self.btn_diff_check.state(["disabled"])
            status = (tr(
                "Vergleichsansicht für einen Beleg. Zum Bearbeiten auf 'Ganze Datei' "
                "umschalten."
            ))
        else:
            self.frame_orig.config(text=tr(" Original — {name} ").format(name=self.file_path.name))
            self.txt_mod.config(state="normal")
            self.btn_diff_check.state(["!disabled"])
            if self.manual_content is not None:
                self.frame_mod.config(text=tr(" Neue Fassung — HANDBEARBEITET ({anzahl} Belege) ").format(anzahl=anzahl))
                status = (tr(
                    "⚠ Von Hand bearbeitet. Diese Fassung wird beim Generieren unverändert "
                    "gespeichert — Änderungen in den Stammdaten oder Positionen sind darin "
                    "NICHT enthalten. 'Neu generieren' verwirft die Handarbeit."
                ))
            else:
                self.frame_mod.config(text=tr(" Neue Fassung — Vorschau ({anzahl} Belege) ").format(anzahl=anzahl))
                status = (tr(
                    "Diese Fassung wird beim Generieren gespeichert. Sie ist bearbeitbar — "
                    "vor dem Speichern wird sie geprüft."
                ))

        self.lbl_diff_status.config(text=status)

        colors = theme_manager.get_theme_colors()
        if not nur_beleg and self.manual_content is not None:
            self.lbl_diff_status.config(foreground=colors["log_error"])
        else:
            self.lbl_diff_status.config(foreground=colors["fg_subdued"])

    def _on_mod_text_modified(self, event=None):
        """Wird ausgelöst, sobald der Anwender die rechte Seite verändert."""
        if self._filling_preview:
            return
        # Das Modified-Flag muss zurückgesetzt werden, sonst feuert das
        # Ereignis nur ein einziges Mal.
        try:
            self.txt_mod.edit_modified(False)
        except Exception:
            pass

        if not self._ist_dateiansicht():
            return

        neu = self.txt_mod.get("1.0", "end-1c")
        if neu == self._letzte_vorschau:
            # Nachzügler-Ereignis vom programmatischen Füllen, keine Handarbeit
            return
        war_handarbeit = self.manual_content is not None
        self.manual_content = neu
        if not war_handarbeit:
            self._update_diff_controls()

    def _pruefe_manuelle_fassung(self, text: str) -> Tuple[List[str], List[str], List[str]]:
        """
        Prüft eine von Hand bearbeitete Fassung.
        Rückgabe: (Fehler, Warnungen, Encoding-Probleme) — jeweils als Klartext.
        """
        encoding_probleme: List[str] = []
        for zeile, spalte, zeichen in pruefe_iso_8859_1(text)[:10]:
            encoding_probleme.append(
                tr(
                    "Zeile {zeile}, Spalte {spalte}: '{zeichen}' (U+{v2:04X}) lässt sich "
                    "nicht in ISO-8859-1 speichern"
                ).format(zeile=zeile, spalte=spalte, zeichen=zeichen, v2=ord(zeichen))
            )

        fehler: List[str] = []
        warnungen: List[str] = []
        try:
            validator = EsolValidator()
            validator.register_default_rules()
            ergebnis = validator.validate_string(text)
            fehler = [str(e) for e in ergebnis.get_errors()]
            warnungen = [str(w) for w in ergebnis.get_warnings()]
        except Exception as e:
            fehler.append(tr("Die Datei konnte nicht geprüft werden: {e}").format(e=e))

        return fehler, warnungen, encoding_probleme

    def _validate_manual_content(self):
        """Button 'Bearbeitete Fassung prüfen' — prüft, ohne zu speichern."""
        text = self.txt_mod.get("1.0", "end-1c")
        if not text.strip():
            messagebox.showwarning(tr("Nichts zu prüfen"), tr("Die rechte Seite ist leer."))
            return

        fehler, warnungen, enc = self._pruefe_manuelle_fassung(text)

        if enc:
            messagebox.showerror(
                tr("Zeichen nicht speicherbar"),
                tr(
                    "Die Fassung enthält Zeichen, die ISO-8859-1 nicht "
                    "kennt:\n\n{liste}\n\nTypische Ursache: Text aus Word oder Outlook "
                    "eingefügt (typografische Anführungszeichen, Gedankenstriche)."
                ).format(liste="\n".join(enc)),
            )
            return

        if fehler:
            messagebox.showerror(
                tr("Prüfung fehlgeschlagen"),
                tr("{n_fehler} Fehler gefunden:\n\n{liste}").format(n_fehler=len(fehler), liste="\n".join(f"• {f}" for f in fehler[:15])),
            )
            return

        if warnungen:
            messagebox.showwarning(
                tr("Gültig mit Warnungen"),
                tr("Keine Fehler, aber {n_warnungen} Warnungen:\n\n{liste}").format(n_warnungen=len(warnungen), liste="\n".join(f"• {w}" for w in warnungen[:15])),
            )
            return

        messagebox.showinfo(tr("Prüfung erfolgreich"), tr("Die Fassung ist gültig — keine Fehler, keine Warnungen."))

    def _pruefe_und_bestaetige_handarbeit(self):
        """
        Liefert den zu speichernden Text, wenn von Hand bearbeitet wurde,
        None wenn regulär generiert werden soll, und False wenn abgebrochen
        werden muss (Fehler oder Abwahl durch den Anwender).
        """
        if self.manual_content is None:
            return None

        text = self.manual_content
        if not text.strip():
            messagebox.showerror(
                tr("Leere Fassung"),
                tr(
                    "Die bearbeitete Fassung ist leer. Bitte über 'Neu generieren' die "
                    "Vorschau wiederherstellen."
                ),
            )
            return False

        fehler, warnungen, enc = self._pruefe_manuelle_fassung(text)

        if enc:
            messagebox.showerror(
                tr("Zeichen nicht speicherbar"),
                tr(
                    "Die bearbeitete Fassung enthält Zeichen, die ISO-8859-1 nicht kennt und "
                    "die deshalb nicht gespeichert werden können:\n\n{liste}\n\nTypische "
                    "Ursache: Text aus Word oder Outlook eingefügt."
                ).format(liste="\n".join(enc)),
            )
            return False

        if fehler:
            messagebox.showerror(
                tr("Bearbeitete Fassung ist ungültig"),
                tr(
                    "Die Datei wurde NICHT gespeichert. {n_fehler} "
                    "Fehler:\n\n{liste}{v2}\n\nHäufigste Ursache nach Handarbeit: "
                    "Segmentzähler im UNT, Summen im GES oder die Nachrichtenzahl im UNZ "
                    "passen nicht mehr zum geänderten Inhalt."
                ).format(n_fehler=len(fehler), liste="\n".join(f"• {f}" for f in fehler[:15]), v2="\n…" if len(fehler) > 15 else ""),
            )
            return False

        if warnungen:
            if not messagebox.askyesno(
                tr("Warnungen in der bearbeiteten Fassung"),
                tr(
                    "Keine Fehler, aber {n_warnungen} Warnungen:\n\n{liste}{v2}\n\nTrotzdem "
                    "speichern?"
                ).format(n_warnungen=len(warnungen), liste="\n".join(f"• {w}" for w in warnungen[:10]), v2="\n…" if len(warnungen) > 10 else ""),
            ):
                return False

        return text

    def _generate_correction(self):
        if not self.selected_belegnr_list:
            messagebox.showwarning(tr("Keine Belege"), tr("Keine Belege für die Korrektur ausgewählt."))
            return

        rec_nr = self.get_current_rec_nr()
        rec_date_iso = self.get_current_rec_date_iso()

        if rec_date_iso and not (len(rec_date_iso) == 8 and rec_date_iso.isdigit()):
            messagebox.showwarning(
                tr("Eingabefehler"),
                tr("Bitte geben Sie ein gültiges Rechnungsdatum im Format TT.MM.JJJJ (z.B. 27.08.2026) ein."),
            )
            return

        # Wurde die Vorschau von Hand bearbeitet, wird SIE gespeichert — aber
        # nur, wenn sie die Validierung besteht. Eine handbearbeitete Datei kann
        # abgeleitete Werte (UNT-Segmentzähler, GES-Summen, UNZ) zerstören, und
        # das fällt sonst erst beim Abrechnungszentrum auf.
        content_override = self._pruefe_und_bestaetige_handarbeit()
        if content_override is False:
            return

        if not self._bestaetige_ausgeschlossene_belege(bool(content_override)):
            return

        if not self._bestaetige_unveraenderte_belege(bool(content_override)):
            return

        try:
            res_path = generate_correction_file(
                input_path=self.file_path,
                output_path=None,
                target_vk=self.target_vk,
                selected_belegnr_list=self.selected_belegnr_list,
                new_rec_nr=rec_nr,
                new_rec_date=rec_date_iso,
                zuzahlungskennzeichen=self.zuzahlungskennzeichen,
                out_dir=Path(self.output_dir) if self.output_dir else None,
                beleg_modifications=self.modifications,
                content_override=content_override or None,
            )

            hinweis = "\n\n(Von Hand bearbeitete Fassung)" if content_override else ""
            msg = (f"Korrekturdatei (VKZ {self.target_vk}) wurde erfolgreich erstellt:"
                   f"\n\n{res_path}{hinweis}")
            messagebox.showinfo(tr("Erfolg"), msg)

            if self.on_complete_callback:
                self.on_complete_callback(str(res_path))

            self.destroy()
        except Exception as e:
            messagebox.showerror(tr("Fehler"), tr("Fehler bei Erstellung der VKZ {target_vk} Korrekturdatei:\n{e}").format(target_vk=self.target_vk, e=e))
