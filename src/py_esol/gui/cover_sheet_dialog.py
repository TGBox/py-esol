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
from py_esol.core.code_lists import payer_info, receiving_office
from py_esol.core.correction import format_date_german, parse_segment_fields, read_esol_file_text
from py_esol.core.cover_sheet import generate_cover_sheet_pdf
from py_esol.i18n import tr
from py_esol.parser.segment_tokenizer import SegmentTokenizer

CONFIG_KEY = "begleitzettel"

# Fields that rarely change between billing runs and are therefore remembered
# after generating a PDF.
REMEMBERED_FIELDS = (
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
FIELDS_PER_IK = (
    "name_krankenkasse",
    "empfaenger_zeile1",
    "empfaenger_zeile2",
    "empfaenger_zeile3",
)
RECIPIENT_FIELDS = FIELDS_PER_IK[1:]

# Practice details the ESOL file does not (fully) contain. They are stored per
# invoicing party IK so they only have to be looked up once per practice.
FIELDS_PER_PRACTICE = (
    "absender_name",
    "absender_strasse",
    "absender_plz_ort",
    "absender_telefon",
    "absender_email",
    "absender_fensterzeile",
    "name_rechnungssteller",
)

_TOKENIZER = SegmentTokenizer()


def build_window_line(*split: str) -> str:
    """Build the compact window return address from non-empty parts joined by commas."""
    return ", ".join(t.strip() for t in split if t and t.strip())


def load_remembered_values() -> dict[str, Any]:
    """Load the most recently used cover sheet values from user config."""
    stored = theme_manager.load_config().get(CONFIG_KEY, {})
    return stored if isinstance(stored, dict) else {}


def _store_per_ik(
    values: dict[str, Any], group: str, ik: str, fields: tuple[str, ...], data: dict[str, str]
) -> None:
    """Store *fields* of *data* under ``values[group][ik]`` unless IK or all fields are empty."""
    entry = {key: data.get(key, "").strip() for key in fields}
    if not ik or not any(entry.values()):
        return
    per_ik = values.get(group)
    if not isinstance(per_ik, dict):
        per_ik = {}
    per_ik[ik] = entry
    values[group] = per_ik


def _stored_per_ik(
    remembered: dict[str, Any], group: str, ik: str, fields: tuple[str, ...]
) -> dict[str, str]:
    """Return the entry stored under ``remembered[group][ik]`` (or {} if none)."""
    per_ik = remembered.get(group, {})
    if not isinstance(per_ik, dict):
        return {}
    entry = per_ik.get(ik.strip(), {})
    if not isinstance(entry, dict) or not entry:
        return {}
    return {key: str(entry.get(key, "")) for key in fields}


def save_remembered_values(data: dict[str, str]) -> None:
    """Persist last-used fields, practice details per invoicing IK and recipient per payer IK."""
    values = load_remembered_values()
    for key in REMEMBERED_FIELDS:
        values[key] = data.get(key, "")

    _store_per_ik(
        values, "kostentraeger", data.get("ik_kostentraeger", "").strip(), FIELDS_PER_IK, data
    )
    _store_per_ik(
        values, "praxen", data.get("ik_rechnungssteller", "").strip(), FIELDS_PER_PRACTICE, data
    )

    theme_manager.save_config({CONFIG_KEY: values})


def values_for_ik(remembered: dict[str, Any], ik: str) -> dict[str, str]:
    """Return stored insurer name and recipient lines for this IK (or {} if none)."""
    return _stored_per_ik(remembered, "kostentraeger", ik, FIELDS_PER_IK)


def values_for_practice(remembered: dict[str, Any], ik: str) -> dict[str, str]:
    """Return the stored practice details for this invoicing party IK (or {} if none)."""
    return _stored_per_ik(remembered, "praxen", ik, FIELDS_PER_PRACTICE)


def practice_defaults(
    remembered: dict[str, Any], ik: str, esol: dict[str, str] | None = None
) -> dict[str, str]:
    """Return the sender fields to prefill for the invoicing party *ik*.

    Stored details for the IK win. Without an IK the last-used values are
    returned. For a practice that is not stored yet only the values from the
    ESOL file (*esol*: name cut to 30 characters, e-mail) are returned, so the
    address of the previously used practice never ends up on the sheet.
    """
    stored = values_for_practice(remembered, ik)
    if stored:
        return stored

    last_used = {key: str(remembered.get(key, "")) for key in FIELDS_PER_PRACTICE}
    if not ik.strip():
        return last_used

    esol = esol or {}
    esol_name = esol.get("name_rechnungssteller", "")
    # Values saved before practices were stored per IK: keep them if they
    # evidently belong to this practice (NAM holds the cut-off practice name).
    if esol_name and last_used["name_rechnungssteller"].startswith(esol_name):
        return last_used
    return {
        "absender_name": esol_name,
        "name_rechnungssteller": esol_name,
        "absender_email": esol.get("absender_email", ""),
    }


def payer_defaults(remembered: dict[str, Any], ik: str, insurer_ik: str = "") -> dict[str, str]:
    """Return insurer name and recipient lines to prefill for the payer *ik*.

    Values the user stored for the IK win. Otherwise the name comes from the
    payer directory (*insurer_ik* if given) and the recipient is the paper
    receiving office listed there for the payer, if any.
    """
    stored = values_for_ik(remembered, ik)
    result = {
        "name_krankenkasse": stored.get("name_krankenkasse")
        or payer_info(insurer_ik or ik).get("name", "")
    }
    if any(stored.get(key) for key in RECIPIENT_FIELDS):
        result.update({key: stored[key] for key in RECIPIENT_FIELDS})
        return result

    office_ik = receiving_office(ik, "papier").get("ik") or receiving_office(
        insurer_ik, "papier"
    ).get("ik")
    office = payer_info(office_ik) if office_ik else {}
    if office.get("strasse") and office.get("ort"):
        result["empfaenger_zeile1"] = str(office.get("name", ""))
        result["empfaenger_zeile2"] = str(office["strasse"])
        result["empfaenger_zeile3"] = f"{office.get('plz', '')} {office['ort']}".strip()
    return result


def _field_text(fields: list[Any], index: int) -> str:
    """Return field *index* (first component of a composite) without EDIFACT escapes."""
    if index >= len(fields):
        return ""
    value = fields[index]
    if isinstance(value, list):
        value = value[0] if value else ""
    return _TOKENIZER.unescape(str(value)).strip()


def extract_cover_sheet_defaults(file_path: Path) -> dict[str, str]:
    """Extract default billing values from an ESOL file for the cover sheet form.

    Besides the form fields the result holds ``ik_krankenkasse`` (for the
    insurer name lookup) and ``absender_email`` (from NAM).
    """
    defaults = {
        "ik_kostentraeger": "",
        "ik_krankenkasse": "",
        "name_krankenkasse": "",
        "ik_rechnungssteller": "",
        "name_rechnungssteller": "",
        "absender_email": "",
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
        segments = _TOKENIZER.tokenize_segments(content)

        record_numbers = []
        seen: set[str] = set()

        for seg_str in segments:
            tag, fields = parse_segment_fields(seg_str)
            first = tag not in seen
            seen.add(tag)

            if tag == "UNB":
                # UNB+UNOC:3+sender IK+receiver IK+...; the receiver is the data
                # receiving office, so both are only a fallback for a missing FKT.
                defaults["ik_rechnungssteller"] = _field_text(fields, 1)
                defaults["ik_kostentraeger"] = _field_text(fields, 2)

            elif tag == "FKT" and first:
                # SLGA: FKT+01++service provider IK+payer IK+insurer IK+invoicing party IK
                payer_ik = _field_text(fields, 3)
                if payer_ik:
                    defaults["ik_kostentraeger"] = payer_ik
                defaults["ik_krankenkasse"] = _field_text(fields, 4) or payer_ik
                invoicing_ik = _field_text(fields, 5) or _field_text(fields, 2)
                if invoicing_ik:
                    defaults["ik_rechnungssteller"] = invoicing_ik

            elif tag == "REC" and first:
                # REC+invoice number:single invoice number+invoice date+invoice kind
                defaults["rechnungsnummer"] = _field_text(fields, 0)
                invoice_date = _field_text(fields, 1)
                if len(invoice_date) == 8 and invoice_date.isdigit():
                    defaults["rechnungsdatum"] = format_date_german(invoice_date)

            elif tag == "NAM" and first:
                # NAM+name 1+name 2+name 3+e-mail (each name line is cut to 30 characters)
                defaults["name_rechnungssteller"] = " ".join(
                    part for part in (_field_text(fields, i) for i in range(3)) if part
                )
                defaults["absender_email"] = _field_text(fields, 3)

            elif tag == "INV":
                record_number = _field_text(fields, 3) or _field_text(fields, 0)
                if record_number:
                    record_numbers.append(record_number)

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
        self.ent_abs_street = ttk.Entry(sec_sender)
        self.ent_abs_street.grid(row=0, column=3, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_sender, text=tr("Postal code & city:")).grid(
            row=1, column=0, sticky="w", pady=2
        )
        self.ent_abs_plz_ort = ttk.Entry(sec_sender)
        self.ent_abs_plz_ort.grid(row=1, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_sender, text=tr("Phone:")).grid(row=1, column=2, sticky="w", pady=2)
        self.ent_abs_phone = ttk.Entry(sec_sender)
        self.ent_abs_phone.grid(row=1, column=3, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_sender, text=tr("E-mail:")).grid(row=2, column=0, sticky="w", pady=2)
        self.ent_abs_email = ttk.Entry(sec_sender)
        self.ent_abs_email.grid(row=2, column=1, columnspan=3, sticky="ew", padx=4, pady=2)

        self.lbl_practice_hint = ttk.Label(sec_sender, text="", wraplength=680)
        self.lbl_practice_hint.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 0))

        # --- Section 2: Envelope window sender line (short address) ---
        sec_window = ttk.LabelFrame(
            main_frame, text=tr(" 2. Sender line (in the envelope window) "), padding=8
        )
        sec_window.pack(fill="x", padx=5, pady=4)
        sec_window.columnconfigure(1, weight=1)

        ttk.Label(sec_window, text=tr("Short address:")).grid(row=0, column=0, sticky="w", pady=2)
        self.ent_window_line = ttk.Entry(sec_window)
        self.ent_window_line.grid(row=0, column=1, sticky="ew", padx=4, pady=2)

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
        self.ent_recv_1 = ttk.Entry(sec_recipient)
        self.ent_recv_1.grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_recipient, text=tr("Street / line 2:")).grid(
            row=1, column=0, sticky="w", pady=2
        )
        self.ent_recv_2 = ttk.Entry(sec_recipient)
        self.ent_recv_2.grid(row=1, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(sec_recipient, text=tr("Postal code city / line 3:")).grid(
            row=2, column=0, sticky="w", pady=2
        )
        self.ent_recv_3 = ttk.Entry(sec_recipient)
        self.ent_recv_3.grid(row=2, column=1, sticky="ew", padx=4, pady=2)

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

        self.entries_data = {}
        for label_text, key, r, c in fields_meta:
            ttk.Label(sec_data, text=label_text).grid(row=r, column=c, sticky="w", pady=2)
            entry = ttk.Entry(sec_data)
            entry.grid(row=r, column=c + 1, sticky="ew", padx=4, pady=2)
            self.entries_data[key] = entry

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

        for key, entry in self.entries_data.items():
            self._set_entry(entry, defaults.get(key, ""))

        self.recipient_fields = {
            "empfaenger_zeile1": self.ent_recv_1,
            "empfaenger_zeile2": self.ent_recv_2,
            "empfaenger_zeile3": self.ent_recv_3,
        }
        self.practice_fields = {
            "absender_name": self.ent_abs_name,
            "absender_strasse": self.ent_abs_street,
            "absender_plz_ort": self.ent_abs_plz_ort,
            "absender_telefon": self.ent_abs_phone,
            "absender_email": self.ent_abs_email,
            "absender_fensterzeile": self.ent_window_line,
            "name_rechnungssteller": self.entries_data["name_rechnungssteller"],
        }

        # Sender: stored details of this practice, otherwise only what the ESOL file knows.
        practice_ik = defaults.get("ik_rechnungssteller", "")
        for key, value in practice_defaults(remembered, practice_ik, defaults).items():
            self._set_entry(self.practice_fields[key], value)
        self._last_practice_ik = practice_ik
        self._update_practice_hint(remembered, practice_ik)
        self.entries_data["ik_rechnungssteller"].bind(
            "<FocusOut>", lambda _e: self._apply_values_for_practice()
        )

        # Recipient: without a payer IK fall back to the last-used address.
        self._last_ik = ""
        if defaults.get("ik_kostentraeger"):
            self._apply_values_for_ik(defaults.get("ik_krankenkasse", ""))
        else:
            for key, entry in self.recipient_fields.items():
                self._set_entry(entry, str(remembered.get(key, "")))
        self.entries_data["ik_kostentraeger"].bind(
            "<FocusOut>", lambda _e: self._apply_values_for_ik()
        )

    @staticmethod
    def _set_entry(entry: ttk.Entry, value: str) -> None:
        entry.delete(0, tk.END)
        entry.insert(0, value)

    def _update_practice_hint(self, remembered: dict[str, Any], ik: str) -> None:
        """Tell the user whether the sender fields come from stored practice details."""
        if not ik:
            text = ""
        elif values_for_practice(remembered, ik):
            text = tr("Practice details for IK {ik} were filled in from your saved data.").format(
                ik=ik
            )
        else:
            text = tr(
                "No practice details saved for IK {ik} yet. Complete the sender fields; "
                "they are saved for this practice when the PDF is created."
            ).format(ik=ik)
        self.lbl_practice_hint.config(text=text)

    def _apply_values_for_practice(self) -> None:
        """Fill the sender fields when details are stored for the (changed) invoicing IK."""
        ik = self.entries_data["ik_rechnungssteller"].get().strip()
        if not ik or ik == self._last_practice_ik:
            return
        self._last_practice_ik = ik

        remembered = load_remembered_values()
        for key, value in values_for_practice(remembered, ik).items():
            self._set_entry(self.practice_fields[key], value)
        self._update_practice_hint(remembered, ik)

    def _apply_values_for_ik(self, insurer_ik: str = "") -> None:
        """Fill insurer name and recipient for the (changed) payer IK.

        Uses the values stored for the IK, otherwise the payer directory. Fields
        without a value keep what the user typed.
        """
        ik = self.entries_data["ik_kostentraeger"].get().strip()
        if not ik or ik == self._last_ik:
            return
        self._last_ik = ik

        values = payer_defaults(load_remembered_values(), ik, insurer_ik)
        targets = {
            "name_krankenkasse": self.entries_data["name_krankenkasse"],
            **self.recipient_fields,
        }
        for key, entry in targets.items():
            if values.get(key):
                self._set_entry(entry, values[key])

    def _generate_window_line(self) -> None:
        """Build a formatted window sender line from the main sender fields."""
        line = build_window_line(
            self.ent_abs_name.get(),
            self.ent_abs_street.get(),
            self.ent_abs_plz_ort.get(),
        )
        self.ent_window_line.delete(0, tk.END)
        self.ent_window_line.insert(0, line)

    def _on_generate_pdf(self) -> None:
        """Collects form inputs, prompts for output file location, and creates PDF."""
        # Compile dictionary of values
        data = {
            "absender_name": self.ent_abs_name.get().strip(),
            "absender_strasse": self.ent_abs_street.get().strip(),
            "absender_plz_ort": self.ent_abs_plz_ort.get().strip(),
            "absender_telefon": self.ent_abs_phone.get().strip(),
            "absender_email": self.ent_abs_email.get().strip(),
            "absender_fensterzeile": self.ent_window_line.get().strip(),
            "empfaenger_zeile1": self.ent_recv_1.get().strip(),
            "empfaenger_zeile2": self.ent_recv_2.get().strip(),
            "empfaenger_zeile3": self.ent_recv_3.get().strip(),
        }

        for key, entry in self.entries_data.items():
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
