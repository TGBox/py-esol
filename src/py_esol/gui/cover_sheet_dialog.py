"""
GUI Dialog for creating Begleitzettel PDF documents in py-esol.
Provides an interactive input mask for user entries with auto-prefill support from ESOL files.
"""

import datetime
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, Any, Optional

from py_esol import theme as theme_manager

# Ensure project root is in sys.path
project_root = Path(__file__).resolve().parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from py_esol.parser.segment_tokenizer import SegmentTokenizer
from py_esol.core.cover_sheet import generate_begleitzettel_pdf
from py_esol.core.correction import parse_segment_fields, read_esol_file_text, format_date_german
from py_esol.i18n import tr

CONFIG_KEY = "begleitzettel"

# Felder, die sich von Abrechnung zu Abrechnung praktisch nicht ändern und
# deshalb nach dem Erstellen eines PDFs für das nächste Mal gemerkt werden.
GEMERKTE_FELDER = (
    "absender_name",
    "absender_strasse",
    "absender_plz_ort",
    "absender_telefon",
    "absender_email",
    "absender_fensterzeile",
    "empfaenger_zeile1",
    "empfaenger_zeile2",
    "empfaenger_zeile3",
    "name_rechnungssteller",
)

# Felder, die je Kostenträger (IK) unterschiedlich sind und pro IK gemerkt werden.
FELDER_JE_IK = (
    "name_krankenkasse",
    "empfaenger_zeile1",
    "empfaenger_zeile2",
    "empfaenger_zeile3",
)


def build_fensterzeile(*teile: str) -> str:
    """Baut die Kurzadresse fürs Brieffenster: nicht-leere Teile, mit Komma getrennt."""
    return ", ".join(t.strip() for t in teile if t and t.strip())


def load_gemerkte_werte() -> Dict[str, Any]:
    """Liest die zuletzt verwendeten Begleitzettel-Werte aus der Benutzerkonfiguration."""
    gespeichert = theme_manager.load_config().get(CONFIG_KEY, {})
    return gespeichert if isinstance(gespeichert, dict) else {}


def save_gemerkte_werte(data: Dict[str, str]) -> None:
    """Merkt sich die gleichbleibenden Felder sowie Kassenname und Empfänger je IK Kostenträger."""
    werte = load_gemerkte_werte()
    for key in GEMERKTE_FELDER:
        werte[key] = data.get(key, "")

    ik = data.get("ik_kostentraeger", "").strip()
    je_ik = {key: data.get(key, "").strip() for key in FELDER_JE_IK}
    if ik and any(je_ik.values()):
        kostentraeger = werte.get("kostentraeger")
        if not isinstance(kostentraeger, dict):
            kostentraeger = {}
        kostentraeger[ik] = je_ik
        werte["kostentraeger"] = kostentraeger

    theme_manager.save_config({CONFIG_KEY: werte})


def werte_fuer_ik(gemerkt: Dict[str, Any], ik: str) -> Dict[str, str]:
    """Liefert Kassenname und Empfängerzeilen, die für dieses IK gemerkt wurden (sonst {})."""
    kostentraeger = gemerkt.get("kostentraeger", {})
    if not isinstance(kostentraeger, dict):
        return {}
    eintrag = kostentraeger.get(ik.strip(), {})
    if not isinstance(eintrag, dict) or not eintrag:
        return {}
    return {key: str(eintrag.get(key, "")) for key in FELDER_JE_IK}


def extract_begleitzettel_defaults(file_path: Path) -> Dict[str, str]:
    """
    Extracts default billing/invoice values from an ESOL file to populate the Begleitzettel form.
    """
    defaults = {
        "ik_kostentraeger": "",
        "name_krankenkasse": "",
        "ik_rechnungssteller": "",
        "name_rechnungssteller": "",
        "rechnungsnummer": "",
        "rechnungsdatum": datetime.date.today().strftime("%d.%m.%Y"),
        "erste_belegnummer": "",
        "letzte_belegnummer": "",
        "anzahl_urbelege": "0",
    }

    if not file_path.exists() or not file_path.is_file():
        return defaults

    try:
        content = read_esol_file_text(file_path)
        tokenizer = SegmentTokenizer()
        segments = tokenizer.tokenize_segments(content)

        beleg_numbers = []

        for seg_str in segments:
            tag, fields = parse_segment_fields(seg_str)

            if tag == "UNB":
                # UNB+UNOA:2+SenderIK:Qual+ReceiverIK:Qual+Date:Time+Ref'
                if len(fields) > 1:
                    sender_field = fields[1]
                    if isinstance(sender_field, list) and len(sender_field) > 0:
                        defaults["ik_rechnungssteller"] = sender_field[0]
                    elif isinstance(sender_field, str):
                        defaults["ik_rechnungssteller"] = sender_field.split(":")[0]

                if len(fields) > 2:
                    rec_field = fields[2]
                    if isinstance(rec_field, list) and len(rec_field) > 0:
                        defaults["ik_kostentraeger"] = rec_field[0]
                    elif isinstance(rec_field, str):
                        defaults["ik_kostentraeger"] = rec_field.split(":")[0]

            elif tag in ["FKT", "SLD"]:
                if len(fields) > 1 and fields[1]:
                    defaults["rechnungsnummer"] = str(fields[1])

                # Search for date in FKT/SLD if present
                for f in fields:
                    if isinstance(f, str) and len(f) == 8 and f.isdigit():
                        defaults["rechnungsdatum"] = format_date_german(f)

            elif tag == "INV":
                if len(fields) > 3 and fields[3]:
                    beleg_numbers.append(str(fields[3]))
                elif len(fields) > 0 and fields[0]:
                    beleg_numbers.append(str(fields[0]))

        if beleg_numbers:
            defaults["erste_belegnummer"] = beleg_numbers[0]
            defaults["letzte_belegnummer"] = beleg_numbers[-1]
            defaults["anzahl_urbelege"] = str(len(beleg_numbers))

    except Exception as e:
        print(tr("Warning: Could not extract ESOL defaults: {e}").format(e=e))

    return defaults


class BegleitzettelDialog(tk.Toplevel):
    """
    Modal Dialog window for configuring and generating Begleitzettel PDF documents.
    """

    def __init__(self, parent: tk.Tk, esol_file_path: Optional[str] = None):
        super().__init__(parent)

        self.esol_file_path = Path(esol_file_path) if esol_file_path else None
        self.title(tr("Begleitzettel PDF erstellen"))
        self.geometry("750x700")
        self.minsize(700, 620)

        # Make window modal
        self.transient(parent)
        self.grab_set()

        theme_manager.apply_theme(self)

        self._setup_ui()
        self._load_defaults()

    def _setup_ui(self):
        # Outer container with padding & canvas scrollbar if screen is small
        main_frame = ttk.Frame(self, padding=10)
        main_frame.pack(fill="both", expand=True)

        # --- Section 1: Absender (Praxis-Informationen) ---
        sec_absender = ttk.LabelFrame(main_frame, text=tr(" 1. Absender (Praxis-Informationen) "), padding=8)
        sec_absender.pack(fill="x", padx=5, pady=4)

        sec_absender.columnconfigure(1, weight=1)
        sec_absender.columnconfigure(3, weight=1)

        ttk.Label(sec_absender, text=tr("Name / Praxis:")).grid(row=0, column=0, sticky="w", pady=2)
        self.ent_abs_name = ttk.Entry(sec_absender)
        self.ent_abs_name.grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_absender, text=tr("Straße & Hausnr.:")).grid(row=0, column=2, sticky="w", pady=2)
        self.ent_abs_strasse = ttk.Entry(sec_absender)
        self.ent_abs_strasse.grid(row=0, column=3, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_absender, text=tr("PLZ & Ort:")).grid(row=1, column=0, sticky="w", pady=2)
        self.ent_abs_plz_ort = ttk.Entry(sec_absender)
        self.ent_abs_plz_ort.grid(row=1, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_absender, text=tr("Telefon:")).grid(row=1, column=2, sticky="w", pady=2)
        self.ent_abs_telefon = ttk.Entry(sec_absender)
        self.ent_abs_telefon.grid(row=1, column=3, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_absender, text=tr("E-Mail:")).grid(row=2, column=0, sticky="w", pady=2)
        self.ent_abs_email = ttk.Entry(sec_absender)
        self.ent_abs_email.grid(row=2, column=1, columnspan=3, sticky="ew", padx=4, pady=2)

        # --- Section 2: Fenster-Absenderzeile (Kurzadresse) ---
        sec_fenster = ttk.LabelFrame(main_frame, text=tr(" 2. Absenderzeile (im Brieffenster oben) "), padding=8)
        sec_fenster.pack(fill="x", padx=5, pady=4)
        sec_fenster.columnconfigure(1, weight=1)

        ttk.Label(sec_fenster, text=tr("Kurzadresse:")).grid(row=0, column=0, sticky="w", pady=2)
        self.ent_fensterzeile = ttk.Entry(sec_fenster)
        self.ent_fensterzeile.grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        # Sync button to generate window line from absender details
        btn_sync = ttk.Button(sec_fenster, text=tr("Aus Absender erzeugen"), command=self._generate_fensterzeile)
        btn_sync.grid(row=0, column=2, padx=4, pady=2)

        # --- Section 3: Empfänger (DLZ / Annahmestelle) ---
        sec_empf = ttk.LabelFrame(main_frame, text=tr(" 3. Empfänger (Anschriftfeld) "), padding=8)
        sec_empf.pack(fill="x", padx=5, pady=4)
        sec_empf.columnconfigure(1, weight=1)

        ttk.Label(sec_empf, text=tr("Name / Zeile 1:")).grid(row=0, column=0, sticky="w", pady=2)
        self.ent_empf_1 = ttk.Entry(sec_empf)
        self.ent_empf_1.grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_empf, text=tr("Straße / Zeile 2:")).grid(row=1, column=0, sticky="w", pady=2)
        self.ent_empf_2 = ttk.Entry(sec_empf)
        self.ent_empf_2.grid(row=1, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_empf, text=tr("PLZ Ort / Zeile 3:")).grid(row=2, column=0, sticky="w", pady=2)
        self.ent_empf_3 = ttk.Entry(sec_empf)
        self.ent_empf_3.grid(row=2, column=1, sticky="ew", padx=4, pady=2)

        # --- Section 4: Abrechnungsdaten ---
        sec_daten = ttk.LabelFrame(main_frame, text=tr(" 4. Abrechnungs- & Belegdaten "), padding=8)
        sec_daten.pack(fill="x", padx=5, pady=4)

        sec_daten.columnconfigure(1, weight=1)
        sec_daten.columnconfigure(3, weight=1)

        fields_meta = [
            (tr("IK Kostenträger:"), "ik_kostentraeger", 0, 0),
            (tr("Name der Krankenkasse:"), "name_krankenkasse", 0, 2),
            (tr("IK Rechnungssteller:"), "ik_rechnungssteller", 1, 0),
            (tr("Name d. Rechnungsstellers:"), "name_rechnungssteller", 1, 2),
            (tr("Rechnungsnummer:"), "rechnungsnummer", 2, 0),
            (tr("Rechnungsdatum:"), "rechnungsdatum", 2, 2),
            (tr("erste Belegnummer:"), "erste_belegnummer", 3, 0),
            (tr("letzte Belegnummer:"), "letzte_belegnummer", 3, 2),
            (tr("Anzahl Urbelege:"), "anzahl_urbelege", 4, 0),
        ]

        self.entries_daten = {}
        for label_text, key, r, c in fields_meta:
            ttk.Label(sec_daten, text=label_text).grid(row=r, column=c, sticky="w", pady=2)
            entry = ttk.Entry(sec_daten)
            entry.grid(row=r, column=c + 1, sticky="ew", padx=4, pady=2)
            self.entries_daten[key] = entry

        # --- Footer Actions ---
        btn_bar = ttk.Frame(main_frame, padding=(0, 10))
        btn_bar.pack(fill="x", side="bottom")

        btn_cancel = ttk.Button(btn_bar, text=tr("Abbrechen"), command=self.destroy)
        btn_cancel.pack(side="right", padx=4)

        btn_generate = ttk.Button(btn_bar, text=tr("📄 PDF erstellen & speichern"), command=self._on_generate_pdf)
        btn_generate.pack(side="right", padx=4)

    def _load_defaults(self):
        """Loads default values into form entries."""
        defaults = {}
        if self.esol_file_path:
            defaults = extract_begleitzettel_defaults(self.esol_file_path)

        gemerkt = load_gemerkte_werte()

        # Werte aus der ESOL-Datei haben Vorrang; leere Felder werden mit den
        # zuletzt verwendeten Angaben gefüllt.
        if not defaults.get("name_rechnungssteller"):
            defaults["name_rechnungssteller"] = gemerkt.get("name_rechnungssteller", "")

        for key, entry in self.entries_daten.items():
            val = defaults.get(key, "")
            entry.delete(0, tk.END)
            entry.insert(0, val)

        self.empfaenger_felder = {
            "empfaenger_zeile1": self.ent_empf_1,
            "empfaenger_zeile2": self.ent_empf_2,
            "empfaenger_zeile3": self.ent_empf_3,
        }
        feste_felder = {
            "absender_name": self.ent_abs_name,
            "absender_strasse": self.ent_abs_strasse,
            "absender_plz_ort": self.ent_abs_plz_ort,
            "absender_telefon": self.ent_abs_telefon,
            "absender_email": self.ent_abs_email,
            "absender_fensterzeile": self.ent_fensterzeile,
            **self.empfaenger_felder,
        }
        for key, entry in feste_felder.items():
            entry.delete(0, tk.END)
            entry.insert(0, str(gemerkt.get(key, "")))

        # Ist für den Kostenträger schon etwas gemerkt, gilt das statt der zuletzt verwendeten Werte.
        self._letztes_ik = ""
        self._uebernehme_werte_fuer_ik()
        self.entries_daten["ik_kostentraeger"].bind("<FocusOut>", lambda _e: self._uebernehme_werte_fuer_ik())

    def _uebernehme_werte_fuer_ik(self):
        """Füllt Kassenname und Empfänger, wenn für das (geänderte) IK Werte gemerkt sind."""
        ik = self.entries_daten["ik_kostentraeger"].get().strip()
        if not ik or ik == self._letztes_ik:
            return
        self._letztes_ik = ik

        werte = werte_fuer_ik(load_gemerkte_werte(), ik)
        if not werte:
            return

        ziele = {"name_krankenkasse": self.entries_daten["name_krankenkasse"], **self.empfaenger_felder}
        for key, entry in ziele.items():
            if werte.get(key):
                entry.delete(0, tk.END)
                entry.insert(0, werte[key])

    def _generate_fensterzeile(self):
        """Builds a formatted window sender line from the main sender fields."""
        zeile = build_fensterzeile(
            self.ent_abs_name.get(),
            self.ent_abs_strasse.get(),
            self.ent_abs_plz_ort.get(),
        )
        self.ent_fensterzeile.delete(0, tk.END)
        self.ent_fensterzeile.insert(0, zeile)

    def _on_generate_pdf(self):
        """Collects form inputs, prompts for output file location, and creates PDF."""
        # Compile dictionary of values
        data = {
            "absender_name": self.ent_abs_name.get().strip(),
            "absender_strasse": self.ent_abs_strasse.get().strip(),
            "absender_plz_ort": self.ent_abs_plz_ort.get().strip(),
            "absender_telefon": self.ent_abs_telefon.get().strip(),
            "absender_email": self.ent_abs_email.get().strip(),
            "absender_fensterzeile": self.ent_fensterzeile.get().strip(),
            "empfaenger_zeile1": self.ent_empf_1.get().strip(),
            "empfaenger_zeile2": self.ent_empf_2.get().strip(),
            "empfaenger_zeile3": self.ent_empf_3.get().strip(),
        }

        for key, entry in self.entries_daten.items():
            data[key] = entry.get().strip()

        # Suggest default file name based on invoice number & date
        rechnr = data.get("rechnungsnummer", "1") or "1"
        datum_str = data.get("rechnungsdatum", "").replace(".", "_") or datetime.date.today().strftime("%d_%m_%Y")
        default_filename = f"Begleitzettel_{rechnr}_{datum_str}.pdf"

        # Show Save As file dialog
        output_file = filedialog.asksaveasfilename(
            parent=self,
            title=tr("Begleitzettel PDF speichern unter"),
            initialfile=default_filename,
            defaultextension=".pdf",
            filetypes=[(tr("PDF Datei"), "*.pdf"), (tr("Alle Dateien"), "*.*")],
        )

        if not output_file:
            return

        try:
            generated_path = generate_begleitzettel_pdf(data, output_file)
            save_gemerkte_werte(data)
            messagebox.showinfo(
                tr("PDF erfolgreich erstellt"),
                tr("Der Begleitzettel wurde erfolgreich gespeichert unter:\n{generated_path}").format(generated_path=generated_path),
                parent=self,
            )

            # Open PDF in default viewer
            if sys.platform == "win32":
                os.startfile(generated_path)
            else:
                import subprocess
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", generated_path])

            self.destroy()

        except Exception as e:
            messagebox.showerror(tr("Fehler bei PDF-Erstellung"), tr("Konnte PDF nicht erstellen:\n{e}").format(e=e), parent=self)
