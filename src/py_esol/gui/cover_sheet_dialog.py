"""GUI dialog for creating cover sheet PDF documents in py-esol.

Provides an interactive input form with auto-prefill support from ESOL files.
"""

import datetime
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from py_esol import theme as theme_manager
from py_esol.core.correction import format_date_german, parse_segment_fields, read_esol_file_text
from py_esol.core.cover_sheet import generate_cover_sheet_pdf
from py_esol.i18n import tr
from py_esol.parser.segment_tokenizer import SegmentTokenizer

CONFIG_KEY = "begleitzettel"

# Fields that rarely change between billing runs and are therefore remembered
# after generating a PDF.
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

# Fields that vary by payer (IK) and are stored per IK.
FELDER_JE_IK = (
    "name_krankenkasse",
    "empfaenger_zeile1",
    "empfaenger_zeile2",
    "empfaenger_zeile3",
)


def build_window_line(*teile: str) -> str:
    """Build the compact window return address from non-empty parts joined by commas."""
    return ", ".join(t.strip() for t in teile if t and t.strip())


def load_remembered_values() -> dict[str, Any]:
    """Load the most recently used cover sheet values from user config."""
    stored = theme_manager.load_config().get(CONFIG_KEY, {})
    return stored if isinstance(stored, dict) else {}


def save_remembered_values(data: dict[str, str]) -> None:
    """Persist constant fields as well as insurer name and recipient per payer IK."""
    values = load_remembered_values()
    for key in GEMERKTE_FELDER:
        values[key] = data.get(key, "")

    ik = data.get("ik_kostentraeger", "").strip()
    per_ik = {key: data.get(key, "").strip() for key in FELDER_JE_IK}
    if ik and any(per_ik.values()):
        payer_info = values.get("kostentraeger")
        if not isinstance(payer_info, dict):
            payer_info = {}
        payer_info[ik] = per_ik
        values["kostentraeger"] = payer_info

    theme_manager.save_config({CONFIG_KEY: values})


def values_for_ik(gemerkt: dict[str, Any], ik: str) -> dict[str, str]:
    """Return stored insurer name and recipient lines for this IK (or {} if none)."""
    payer_info = gemerkt.get("kostentraeger", {})
    if not isinstance(payer_info, dict):
        return {}
    entry = payer_info.get(ik.strip(), {})
    if not isinstance(entry, dict) or not entry:
        return {}
    return {key: str(entry.get(key, "")) for key in FELDER_JE_IK}


def extract_cover_sheet_defaults(file_path: Path) -> dict[str, str]:
    """Extract default billing values from an ESOL file for the cover sheet form."""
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

        record_numbers = []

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
                    record_numbers.append(str(fields[3]))
                elif len(fields) > 0 and fields[0]:
                    record_numbers.append(str(fields[0]))

        if record_numbers:
            defaults["erste_belegnummer"] = record_numbers[0]
            defaults["letzte_belegnummer"] = record_numbers[-1]
            defaults["anzahl_urbelege"] = str(len(record_numbers))

    except Exception as e:
        print(tr("Warning: Could not extract ESOL defaults: {e}").format(e=e))

    return defaults


class CoverSheetDialog(tk.Toplevel):
    """Modal dialog for configuring and generating cover sheet PDF documents."""

    def __init__(self, parent: tk.Misc, esol_file_path: str | None = None) -> None:
        super().__init__(parent)

        self.esol_file_path = Path(esol_file_path) if esol_file_path else None
        self.title(tr("Create cover sheet PDF"))
        self.geometry("750x700")
        self.minsize(700, 620)

        # Make window modal
        top = parent if isinstance(parent, tk.Wm) else parent.winfo_toplevel()
        if isinstance(top, tk.Wm):
            self.transient(top)
        self.grab_set()

        theme_manager.apply_theme(self)

        self._setup_ui()
        self._load_defaults()

    def _setup_ui(self) -> None:
        # Outer container with padding & canvas scrollbar if screen is small
        main_frame = ttk.Frame(self, padding=10)
        main_frame.pack(fill="both", expand=True)

        # --- Section 1: Sender (practice information) ---
        sec_sender = ttk.LabelFrame(
            main_frame, text=tr(" 1. Sender (practice information) "), padding=8
        )
        sec_sender.pack(fill="x", padx=5, pady=4)

        sec_sender.columnconfigure(1, weight=1)
        sec_sender.columnconfigure(3, weight=1)

        ttk.Label(sec_sender, text=tr("Name / practice:")).grid(row=0, column=0, sticky="w", pady=2)
        self.ent_abs_name = ttk.Entry(sec_sender)
        self.ent_abs_name.grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_sender, text=tr("Street & no.:")).grid(row=0, column=2, sticky="w", pady=2)
        self.ent_abs_strasse = ttk.Entry(sec_sender)
        self.ent_abs_strasse.grid(row=0, column=3, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_sender, text=tr("Postal code & city:")).grid(
            row=1, column=0, sticky="w", pady=2
        )
        self.ent_abs_plz_ort = ttk.Entry(sec_sender)
        self.ent_abs_plz_ort.grid(row=1, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_sender, text=tr("Phone:")).grid(row=1, column=2, sticky="w", pady=2)
        self.ent_abs_telefon = ttk.Entry(sec_sender)
        self.ent_abs_telefon.grid(row=1, column=3, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_sender, text=tr("E-mail:")).grid(row=2, column=0, sticky="w", pady=2)
        self.ent_abs_email = ttk.Entry(sec_sender)
        self.ent_abs_email.grid(row=2, column=1, columnspan=3, sticky="ew", padx=4, pady=2)

        # --- Section 2: Envelope window sender line (short address) ---
        sec_window = ttk.LabelFrame(
            main_frame, text=tr(" 2. Sender line (in the envelope window) "), padding=8
        )
        sec_window.pack(fill="x", padx=5, pady=4)
        sec_window.columnconfigure(1, weight=1)

        ttk.Label(sec_window, text=tr("Short address:")).grid(row=0, column=0, sticky="w", pady=2)
        self.ent_fensterzeile = ttk.Entry(sec_window)
        self.ent_fensterzeile.grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        # Sync button to generate window line from sender details
        btn_sync = ttk.Button(
            sec_window, text=tr("Generate from sender"), command=self._generate_window_line
        )
        btn_sync.grid(row=0, column=2, padx=4, pady=2)

        # --- Section 3: Recipient (clearing center / receiving office) ---
        sec_recipient = ttk.LabelFrame(
            main_frame, text=tr(" 3. Recipient (address field) "), padding=8
        )
        sec_recipient.pack(fill="x", padx=5, pady=4)
        sec_recipient.columnconfigure(1, weight=1)

        ttk.Label(sec_recipient, text=tr("Name / line 1:")).grid(
            row=0, column=0, sticky="w", pady=2
        )
        self.ent_empf_1 = ttk.Entry(sec_recipient)
        self.ent_empf_1.grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_recipient, text=tr("Street / line 2:")).grid(
            row=1, column=0, sticky="w", pady=2
        )
        self.ent_empf_2 = ttk.Entry(sec_recipient)
        self.ent_empf_2.grid(row=1, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_recipient, text=tr("Postal code city / line 3:")).grid(
            row=2, column=0, sticky="w", pady=2
        )
        self.ent_empf_3 = ttk.Entry(sec_recipient)
        self.ent_empf_3.grid(row=2, column=1, sticky="ew", padx=4, pady=2)

        # --- Section 4: Billing & record data ---
        sec_data = ttk.LabelFrame(main_frame, text=tr(" 4. Billing & record data "), padding=8)
        sec_data.pack(fill="x", padx=5, pady=4)

        sec_data.columnconfigure(1, weight=1)
        sec_data.columnconfigure(3, weight=1)

        fields_meta = [
            (tr("IK payer:"), "ik_kostentraeger", 0, 0),
            (tr("Name of health insurer:"), "name_krankenkasse", 0, 2),
            (tr("IK invoicing party:"), "ik_rechnungssteller", 1, 0),
            (tr("Name of invoicing party:"), "name_rechnungssteller", 1, 2),
            (tr("Invoice number:"), "rechnungsnummer", 2, 0),
            (tr("Invoice date:"), "rechnungsdatum", 2, 2),
            (tr("first record number:"), "erste_belegnummer", 3, 0),
            (tr("last record number:"), "letzte_belegnummer", 3, 2),
            (tr("Number of original documents:"), "anzahl_urbelege", 4, 0),
        ]

        self.entries_daten = {}
        for label_text, key, r, c in fields_meta:
            ttk.Label(sec_data, text=label_text).grid(row=r, column=c, sticky="w", pady=2)
            entry = ttk.Entry(sec_data)
            entry.grid(row=r, column=c + 1, sticky="ew", padx=4, pady=2)
            self.entries_daten[key] = entry

        # --- Footer Actions ---
        btn_bar = ttk.Frame(main_frame, padding=(0, 10))
        btn_bar.pack(fill="x", side="bottom")

        btn_cancel = ttk.Button(btn_bar, text=tr("Cancel"), command=self.destroy)
        btn_cancel.pack(side="right", padx=4)

        btn_generate = ttk.Button(
            btn_bar, text=tr("📄 Create & save PDF"), command=self._on_generate_pdf
        )
        btn_generate.pack(side="right", padx=4)

    def _load_defaults(self) -> None:
        """Load default values into form entries."""
        defaults = {}
        if self.esol_file_path:
            defaults = extract_cover_sheet_defaults(self.esol_file_path)

        remembered = load_remembered_values()

        # ESOL file values take precedence; empty fields fall back to the
        # most recently used values.
        if not defaults.get("name_rechnungssteller"):
            defaults["name_rechnungssteller"] = remembered.get("name_rechnungssteller", "")

        for key, entry in self.entries_daten.items():
            val = defaults.get(key, "")
            entry.delete(0, tk.END)
            entry.insert(0, val)

        self.empfaenger_felder = {
            "empfaenger_zeile1": self.ent_empf_1,
            "empfaenger_zeile2": self.ent_empf_2,
            "empfaenger_zeile3": self.ent_empf_3,
        }
        fixed_fields = {
            "absender_name": self.ent_abs_name,
            "absender_strasse": self.ent_abs_strasse,
            "absender_plz_ort": self.ent_abs_plz_ort,
            "absender_telefon": self.ent_abs_telefon,
            "absender_email": self.ent_abs_email,
            "absender_fensterzeile": self.ent_fensterzeile,
            **self.empfaenger_felder,
        }
        for key, entry in fixed_fields.items():
            entry.delete(0, tk.END)
            entry.insert(0, str(remembered.get(key, "")))

        # If values are already stored for this payer IK, they override the last-used values.
        self._last_ik = ""
        self._apply_values_for_ik()
        self.entries_daten["ik_kostentraeger"].bind(
            "<FocusOut>", lambda _e: self._apply_values_for_ik()
        )

    def _apply_values_for_ik(self) -> None:
        """Fill insurer name and recipient when values are stored for the (changed) IK."""
        ik = self.entries_daten["ik_kostentraeger"].get().strip()
        if not ik or ik == self._last_ik:
            return
        self._last_ik = ik

        values = values_for_ik(load_remembered_values(), ik)
        if not values:
            return

        targets = {
            "name_krankenkasse": self.entries_daten["name_krankenkasse"],
            **self.empfaenger_felder,
        }
        for key, entry in targets.items():
            if values.get(key):
                entry.delete(0, tk.END)
                entry.insert(0, values[key])

    def _generate_window_line(self) -> None:
        """Build a formatted window sender line from the main sender fields."""
        line = build_window_line(
            self.ent_abs_name.get(),
            self.ent_abs_strasse.get(),
            self.ent_abs_plz_ort.get(),
        )
        self.ent_fensterzeile.delete(0, tk.END)
        self.ent_fensterzeile.insert(0, line)

    def _on_generate_pdf(self) -> None:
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
        inv_nr = data.get("rechnungsnummer", "1") or "1"
        date_str = data.get("rechnungsdatum", "").replace(
            ".", "_"
        ) or datetime.date.today().strftime("%d_%m_%Y")
        default_filename = f"Begleitzettel_{inv_nr}_{date_str}.pdf"

        # Show Save As file dialog
        output_file = filedialog.asksaveasfilename(
            parent=self,
            title=tr("Save cover sheet PDF as"),
            initialfile=default_filename,
            defaultextension=".pdf",
            filetypes=[(tr("PDF file"), "*.pdf"), (tr("All files"), "*.*")],
        )

        if not output_file:
            return

        try:
            generated_path = generate_cover_sheet_pdf(data, output_file)
            save_remembered_values(data)
            messagebox.showinfo(
                tr("PDF created successfully"),
                tr("The cover sheet was saved successfully to:\n{generated_path}").format(
                    generated_path=generated_path
                ),
                parent=self,
            )

            # Open PDF in default viewer
            if sys.platform == "win32":
                os.startfile(generated_path)
            else:
                import subprocess

                subprocess.Popen(
                    ["open" if sys.platform == "darwin" else "xdg-open", generated_path]
                )

            self.destroy()

        except Exception as e:
            messagebox.showerror(
                tr("PDF creation error"), tr("Could not create PDF:\n{e}").format(e=e), parent=self
            )
