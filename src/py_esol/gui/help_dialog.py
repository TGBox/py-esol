"""Detailed Help & Reference dialog for py-esol (EN / DE).

Provides searchable topic navigation covering § 302 SGB V validation levels,
EDIFACT/ESOL segment anatomy, VKZ correction workflows, .auf order records,
Muster 13 & anonymization tools, CLI automation, and domain references.
"""

from __future__ import annotations

import contextlib
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from typing import Any, Literal

from py_esol import i18n
from py_esol import theme as theme_manager
from py_esol.i18n import tr

BlockKind = Literal["h1", "h2", "p", "bullet", "code", "note"]


@dataclass(frozen=True)
class _HelpBlock:
    kind: BlockKind
    text: str


@dataclass(frozen=True)
class _HelpSection:
    topic_id: str
    title: str
    keywords: str
    blocks: tuple[_HelpBlock, ...]


def _get_help_sections() -> list[_HelpSection]:
    """Build localized help sections dynamically for the active language."""
    return [
        _HelpSection(
            topic_id="overview",
            title=tr("1. Overview & getting started"),
            keywords="overview start basics §302 sgv v exe data json shortcuts f1 f11 theme",
            blocks=(
                _HelpBlock("h1", tr("Overview & Getting Started")),
                _HelpBlock(
                    "p",
                    tr(
                        "py-esol validates, inspects, converts, and corrects electronic billing "
                        "files (ESOL) and companion order records (.auf) used for German statutory "
                        "health insurance billing under § 302 SGB V (Heilmittel / Allied Health "
                        "Remedies, Technical Annex 1 TP5 Version 21)."
                    ),
                ),
                _HelpBlock("h2", tr("Supported Interfaces")),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Desktop GUI: Launch py-esol.exe or run `uv run py-esol` for interactive "
                        "validation, visual prescription inspection, correction editing, and PDF "
                        "cover sheet export."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Command-Line Interface (CLI): Every core action works headlessly via "
                        "`py-esol <subcommand>` for batch scripts and CI automation."
                    ),
                ),
                _HelpBlock("h2", tr("Drop-In Table & Translation Updates")),
                _HelpBlock(
                    "p",
                    tr(
                        "When packaged as a standalone Windows EXE, py-esol looks for external "
                        "folders right next to py-esol.exe BEFORE using embedded copies:"
                    ),
                ),
                _HelpBlock(
                    "code",
                    tr(
                        "data/*.json       (codelisten, kostentraeger, heilmittelpreise, ...)\n"
                        "locale/de.json    (German UI and validation message catalog)\n"
                        "assets/*          (Muster 13 templates & calibrated field coordinates)"
                    ),
                ),
                _HelpBlock(
                    "note",
                    tr(
                        "You can update payer directories or price master descriptions without "
                        "rebuilding the executable by placing the updated JSON files in data/ "
                        "next to py-esol.exe."
                    ),
                ),
                _HelpBlock("h2", tr("Keyboard Shortcuts & Display Modes")),
                _HelpBlock(
                    "bullet",
                    tr("F1: Open this Help & Reference window from the main window."),
                ),
                _HelpBlock(
                    "bullet",
                    tr("F11: Toggle between Windowed mode and Full screen mode."),
                ),
                _HelpBlock(
                    "bullet",
                    tr("Escape: Exit Full screen mode (or close the active help/tour window)."),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Theme & Language: Switch Dark/Light mode or English/German anytime; "
                        "preferences persist in ~/.pyesol_config.json."
                    ),
                ),
            ),
        ),
        _HelpSection(
            topic_id="validation",
            title=tr("2. Validation levels & rule codes"),
            keywords="level 1 2 3 4 rules warnings strict fail-fast 30209 syntax schema",
            blocks=(
                _HelpBlock("h1", tr("Four-Level ESOL Validation Pipeline")),
                _HelpBlock(
                    "p",
                    tr(
                        "py-esol implements the structured four-level inspection defined by "
                        "GKV-Spitzenverband Technical Annex 1 (TP5 V21) and Annex 3 Code Lists."
                    ),
                ),
                _HelpBlock("h2", tr("Validation Levels Explained")),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Level 1 (Physical & Envelope Integrity — 1.1.*): Checks ISO-8859-1 byte "
                        "encoding (rejecting UTF-8 BOM/multi-byte artifacts), UN/EDIFACT segment "
                        "terminators ('), UNB/UNH/UNT/UNZ reference pairing, message counts, "
                        "mandatory syntax version 21, and single invoice kind per transmission."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Level 2 (Segment Grammar & Fields — 1.2.*): Checks allowed segments, "
                        "mandatory segment occurrence per SLGA/INV block (Rule 1.2.1.6), field "
                        "presence and surplus fields (1.2.2.8), data types N/AN, decimal comma "
                        "formatting, field lengths (including EVO.eVO-ID min 22 chars), and ? "
                        "escape sequences (1.2.3.1)."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Level 3 (Content & Cross-Message Semantics — 1.3.*): Validates individual "
                        "segment values against Annex 1 and Annex 3 rules (UNB, FKT, REC, INV, "
                        "URI, NAD, EHE, ZHE, DIA, SKZ, BES, GZF, GES, NAM, UNT) and reconciles "
                        "SLGA totals against SLLA prescriptions."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Level 4 (Advisory Checks — 1.4.*): Emits non-blocking operational "
                        "warnings such as duplicate identical EHE service items on the same day "
                        "(Rule 1.4.1)."
                    ),
                ),
                _HelpBlock("h2", tr("Fail-Fast Behavior & Strict Mode")),
                _HelpBlock(
                    "note",
                    tr(
                        "Per Annex 1 Section 6.2, any Level 1 or Level 2 syntax/grammar error "
                        "halts validation before Level 3 runs, preventing misleading cascade "
                        "errors on malformed structures."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Show warnings (-w): Displays Level 4 and advisory warnings (e.g., "
                        "deprecated field ZHE.Behandlungsbeginn, Rule 1.3.9.15) without failing."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr("--strict (CLI): Escalates all warnings to blocking errors (exit code 1)."),
                ),
            ),
        ),
        _HelpSection(
            topic_id="segments",
            title=tr("3. EDIFACT & ESOL segment reference"),
            keywords=(
                "unb unz unh unt slga slla fkt rec ges nam inv uri nad evo ehe zhe dia bes gzf skz"
            ),
            blocks=(
                _HelpBlock("h1", tr("ESOL / EDIFACT Segment Anatomy")),
                _HelpBlock(
                    "p",
                    tr(
                        "An ESOL interchange is enclosed by UNB ... UNZ and carries one or more "
                        "SLGA collective invoice summary messages followed by SLLA individual "
                        "prescription claim messages."
                    ),
                ),
                _HelpBlock("h2", tr("Envelope & SLGA Summary Message")),
                _HelpBlock(
                    "code",
                    tr(
                        "UNB / UNZ   Interchange header/trailer (sender IK, recipient IK, sector)\n"
                        "UNH / UNT   Message header/trailer (SLGA or SLLA, version 21, seg count)\n"
                        "FKT         Processing indicator (VKZ) and provider/payer/insurer IKs\n"
                        "REC         Invoice number (Rechnungsnummer), date, invoice type\n"
                        "UST / SKO   Optional VAT summary / discount segments (max 1 UST, 9 SKO)\n"
                        "GES         Grand (00) and status totals (11/31/51): net, gross, co-pay\n"
                        "NAM         Contact person name, telephone, and e-mail address"
                    ),
                ),
                _HelpBlock("h2", tr("SLLA Prescription Claim Block (INV)")),
                _HelpBlock(
                    "code",
                    tr(
                        "INV -> [URI] -> NAD -> [IMG] -> [EVO] -> EHE(1..n) [TXT, MWS] ->\n"
                        "ZHE -> DIA(1..n) -> [SKZ] -> BES | GZF"
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "INV: Insured member ID (KVNR), insured status, invoice type, and claim "
                        "reference number (Belegnummer)."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "URI: Back-reference to original invoice/claim, mandatory for follow-ups "
                        "and corrections (VKZ 02, 03, 04, 10)."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr("NAD: Patient name, birth date, and postal address (mandatory)."),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "EHE / ZHE / DIA: Service line items (code, tariff, qty, amount, date), "
                        "prescription metadata (BSNR, LANR, date, diagnosis group, co-payment "
                        "flag), and ICD-10 diagnoses."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "BES vs. GZF: Per-claim totals. BES is used for VKZ 01/02/04/10; GZF is "
                        "used exclusively for VKZ 03. Both are mutually exclusive."
                    ),
                ),
                _HelpBlock("h2", tr("Insured Status to GES Summary Mapping (Annex 3 § 8.1.6)")),
                _HelpBlock(
                    "p",
                    tr(
                        "Only the FIRST digit of the 5-digit insured status selects the GES "
                        "status group: 1 -> 11 (Members), 3 -> 31 (Dependents), 5 -> 51 "
                        "(Retirees). Status 00 always holds the grand total."
                    ),
                ),
            ),
        ),
        _HelpSection(
            topic_id="corrections",
            title=tr("4. Corrections & VKZ workflows"),
            keywords="vkz 01 02 03 04 10 quantity-diff copayment correction gzf 30209 blanko",
            blocks=(
                _HelpBlock("h1", tr("Processing Indicators (VKZ) & Corrections")),
                _HelpBlock(
                    "p",
                    tr(
                        "The processing indicator (Verarbeitungskennzeichen, VKZ) in FKT tells "
                        "the insurer whether a file is an original invoice or a subsequent "
                        "adjustment."
                    ),
                ),
                _HelpBlock("h2", tr("Supported VKZ Modes")),
                _HelpBlock(
                    "bullet",
                    tr("VKZ 01 — Regular initial billing (Normale Abrechnung)."),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "VKZ 02 — Follow-up claim (Nachforderung): Bills forgotten service "
                        "positions or missing 15-minute time intervals via --quantity-diff. "
                        "In quantity-diff mode, non-interval codes (per "
                        "data/zeitintervall_positionen.json) and the €10 flat co-payment fee are "
                        "automatically omitted per Annex 1 § 7.4.1."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "VKZ 03 — Co-payment reclaim (Zuzahlungsforderung): Reclaims unpaid "
                        "co-payments when a patient later proves exempt (indicator 1), fails to "
                        "pay despite notice (2), or transitions exempt->liable (5). Records with "
                        "indicator 0 or €0.00 co-payment are excluded."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr("VKZ 04 — Full corrective invoice (Korrekturrechnung)."),
                ),
                _HelpBlock(
                    "bullet",
                    tr("VKZ 10 — Blank prescription resumption (Wiederaufnahme Blankoverordnung)."),
                ),
                _HelpBlock(
                    "h2", tr("Critical VKZ 03 Accounting Rule (Rule 1.3.13.5 / Code 30209)")
                ),
                _HelpBlock(
                    "note",
                    tr(
                        "For VKZ 03, GES summary lines MUST report 0,00 as Gesamtbruttobetrag "
                        "(GES+<Status>+<CoPay>+0,00+<CoPay>) and BES is replaced by GZF. Sending "
                        "non-zero GES gross amounts causes payer rejection code 30209. EHE line "
                        "item amounts inside SLLA remain unchanged."
                    ),
                ),
                _HelpBlock("h2", tr("Interactive Editor Tips")),
                _HelpBlock(
                    "p",
                    tr(
                        "Double-click any claim in the Record Dashboard or click 'Correction / "
                        "co-payment' to select records, adjust quantities/prices, inspect "
                        "side-by-side EDIFACT diffs, and auto-validate the generated output file."
                    ),
                ),
            ),
        ),
        _HelpSection(
            topic_id="auf_cover",
            title=tr("5. Order files (.auf) & cover sheet PDFs"),
            keywords="auf order file delivery route ik kostentraeger begleitzettel cover sheet pdf",
            blocks=(
                _HelpBlock("h1", tr("Order Files (.auf) & Physical Cover Sheets")),
                _HelpBlock("h2", tr("Companion .auf Order Records")),
                _HelpBlock(
                    "p",
                    tr(
                        "Electronic transmissions under § 302 SGB V consist of the ESOL payload "
                        "file plus a fixed-length .auf order control file specifying sender IK, "
                        "receiving center IK, byte length, and logical transfer name."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Automatic verification: Whenever <file>.auf sits beside <file>, "
                        "Validate automatically checks header consistency and resolves the "
                        "payer delivery route from data/kostentraeger.json."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Generating .auf: Click 'Create .auf' (or run `py-esol generate-auf`) "
                        "after converting a file to ISO-8859-1 so byte lengths match exactly."
                    ),
                ),
                _HelpBlock("h2", tr("Cover Sheet PDF (Begleitzettel)")),
                _HelpBlock(
                    "p",
                    tr(
                        "Paper prescriptions (Muster 13) mailed to payer scanning centers require "
                        "a standardized cover sheet (Annex 4). Click 'Cover sheet PDF' to "
                        "pre-populate sender, payer address from data/kostentraeger.json, "
                        "invoice numbers, and claim counts from the active ESOL file, then export "
                        "a print-ready PDF."
                    ),
                ),
            ),
        ),
        _HelpSection(
            topic_id="workbench",
            title=tr("6. Workbench, Muster 13 & anonymization"),
            keywords=(
                "dashboard tree muster 13 preview pdf png anonymize ticket html report privacy"
            ),
            blocks=(
                _HelpBlock("h1", tr("Support Workbench & Privacy-Safe Sharing")),
                _HelpBlock("h2", tr("Dashboard, Tree & Visual Prescription Form")),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Record Dashboard: Summarizes claim count, gross total, co-payment sums, "
                        "and error highlights per claim."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Prescription Tree: Interactive EDIFACT tree resolving item numbers and "
                        "diagnoses into plain text using data/codelisten.json, "
                        "data/heilmittelpreise.json, data/heilmittelkatalog.json, and "
                        "data/diagnosegruppen.json."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Muster 13 Preview: Draws front and back of the prescription sheet on "
                        "form templates with zoom, column markers for validation errors, and "
                        "PNG/PDF export."
                    ),
                ),
                _HelpBlock("h2", tr("Anonymization Before Sharing")),
                _HelpBlock(
                    "p",
                    tr(
                        "Use the bottom toolbar buttons ('Copy support report', 'Export HTML "
                        "report', or 'Anonymous copy of the file') to sanitize sensitive data "
                        "before sending files externally."
                    ),
                ),
                _HelpBlock(
                    "code",
                    tr(
                        "Selectable field groups:\n"
                        "  versicherter  Patient names, birth day/month (year kept), KVNR, street\n"
                        "  arzt          Prescribing physician LANR\n"
                        "  praxis        Practice BSNR and contact person in NAM\n"
                        "  diagnosen     ICD-10 codes and free-text diagnoses in DIA/TXT\n"
                        "  belegnummer   Claim and invoice reference numbers (when fully external)"
                    ),
                ),
                _HelpBlock(
                    "note",
                    tr(
                        "Anonymous ESOL copies keep structure, counts, and financial totals "
                        "intact and remain valid for debugging, but must NEVER be submitted for "
                        "real billing."
                    ),
                ),
            ),
        ),
        _HelpSection(
            topic_id="cli",
            title=tr("7. CLI & automation reference"),
            keywords="cli command line validate check-auf convert merge-ehe anonymize batch lang",
            blocks=(
                _HelpBlock("h1", tr("Command-Line & Automation Reference")),
                _HelpBlock(
                    "p",
                    tr(
                        "Both `uv run py-esol` and the standalone `py-esol.exe` share the exact "
                        "same built-in subcommand dispatcher."
                    ),
                ),
                _HelpBlock("h2", tr("Subcommands")),
                _HelpBlock(
                    "code",
                    tr(
                        "py-esol                                 Launch desktop GUI\n"
                        "py-esol validate <file>                 Validate levels 1-4 "
                        "(--level N, --warnings, --strict, --format json)\n"
                        "py-esol check-auf <file|.auf>           Verify .auf header & IK route\n"
                        "py-esol generate-auf <file>             Generate companion .auf file\n"
                        "py-esol convert <paths...>              Transcode UTF-8 to ISO-8859-1\n"
                        "py-esol merge-ehe <files...>            Merge identical same-day EHEs\n"
                        "py-esol generate-correction <file>      Create VKZ 02/03/04/10 file\n"
                        "py-esol anonymize <file>                Create anonymized ESOL copy\n"
                        "py-esol batch-validate --dir <folder>   Recursively validate folder"
                    ),
                ),
                _HelpBlock("h2", tr("Language Selection Precedence & Exit Codes")),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Language precedence: 1. `--lang en|de` CLI flag, 2. `PYESOL_LANG` env "
                        "var, 3. Saved GUI setting in ~/.pyesol_config.json, 4. German default."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Exit codes (`validate`): `0` = valid, `1` = validation/parse error (or "
                        "warnings when `--strict` is active), `2` = file not found / CLI error."
                    ),
                ),
            ),
        ),
        _HelpSection(
            topic_id="references",
            title=tr("8. Glossary & official references"),
            keywords="glossary terms ik bsnr lanr kvnr slga slla ta1 annex 1 3 4 kbv sdhm docs",
            blocks=(
                _HelpBlock("h1", tr("Domain Glossary & Official Specifications")),
                _HelpBlock("h2", tr("Core § 302 SGB V Terms")),
                _HelpBlock(
                    "bullet",
                    tr(
                        "ESOL / AUF: Physical EDIFACT billing payload file and its companion "
                        "fixed-length transmission order record."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "IK (Institutionskennzeichen): 9-digit institution identifier for "
                        "providers, health insurers (Kostentraeger), and data centers."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "BSNR / LANR / KVNR: 9-digit practice site ID, 9-digit lifelong "
                        "physician ID, and 10-char insured member number."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "SLGA / SLLA: Collective invoice summary message (Sammelrechnung / "
                        "Summen) and individual prescription detail message (Leistungserbringer "
                        "Einzelabrechnung)."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Muster 13 / Begleitzettel: Standardized German prescription form for "
                        "allied health remedies and the printed cover sheet for paper submissions."
                    ),
                ),
                _HelpBlock("h2", tr("Official Specifications & Repository Documentation")),
                _HelpBlock(
                    "bullet",
                    tr(
                        "GKV-Spitzenverband: Technical Annex 1 TP5 Version 21 (EDIFACT format & "
                        "validation rules), Annex 3 Code Lists V21, Annex 4 Cover Sheet."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Master Data Sources: GKV remedy price master files (§ 125 / § 125a "
                        "SGB V) and KBV SDHM / SDHMA diagnosis & prescription need catalogs."
                    ),
                ),
                _HelpBlock(
                    "bullet",
                    tr(
                        "Repository Docs: README.md, README.de.md, docs/GLOSSARY.md, "
                        "docs/ARCHITECTURE.md, and docs/compliance-report-annex1-v21.md."
                    ),
                ),
            ),
        ),
    ]


class HelpDialog(tk.Toplevel):
    """Searchable bilingual Help & Reference dialog for py-esol."""

    def __init__(
        self,
        parent: tk.Misc,
        on_open_tutorial: Callable[[], None] | None = None,
        on_language_changed: Callable[[], None] | None = None,
        initial_topic_id: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.on_open_tutorial = on_open_tutorial
        self.on_language_changed = on_language_changed

        self.geometry("1000x700")
        self.minsize(780, 520)
        top = parent if isinstance(parent, tk.Wm) else parent.winfo_toplevel()
        if isinstance(top, tk.Wm):
            self.transient(top)

        self.is_fullscreen: bool = False
        self._saved_geometry: str = "1000x700"
        self.language_changed: bool = False
        self.active_topic_id: str = initial_topic_id or "overview"
        self._visible_sections: list[_HelpSection] = []
        self._suppress_search_trace: bool = False

        self.search_var = tk.StringVar(value="")

        self.bind("<F11>", lambda _e: self._toggle_fullscreen())
        self.bind("<Escape>", lambda _e: self._on_escape())
        self.protocol("WM_DELETE_WINDOW", self._close)

        self._build_ui()
        self._render_all()

    def _build_ui(self) -> None:
        theme_manager.apply_theme(self)

        outer = ttk.Frame(self, padding=12)
        outer.pack(fill="both", expand=True)

        # Header + toolbar
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 8))

        self.lbl_title = ttk.Label(header, text="", font=("Segoe UI", 13, "bold"))
        self.lbl_title.pack(side="left")

        right_ctrl = ttk.Frame(header)
        right_ctrl.pack(side="right")

        self.btn_tutorial = ttk.Button(right_ctrl, text="", command=self._launch_tutorial)
        self.btn_tutorial.pack(side="left", padx=(0, 6))

        self.btn_fullscreen = ttk.Button(right_ctrl, text="", command=self._toggle_fullscreen)
        self.btn_fullscreen.pack(side="left", padx=(0, 6))

        self.btn_lang = ttk.Button(right_ctrl, text="", command=self._toggle_language)
        self.btn_lang.pack(side="left")

        # Search row
        search_bar = ttk.Frame(outer)
        search_bar.pack(fill="x", pady=(0, 8))

        self.lbl_search = ttk.Label(search_bar, text="")
        self.lbl_search.pack(side="left", padx=(0, 6))

        self.search_entry = ttk.Entry(search_bar, textvariable=self.search_var)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_var.trace_add("write", self._on_search_change)

        self.btn_clear_search = ttk.Button(
            search_bar, text="×", width=3, command=self._clear_search
        )
        self.btn_clear_search.pack(side="left", padx=(4, 0))

        # Split pane: left topics listbox + right rich text viewer
        paned = ttk.PanedWindow(outer, orient="horizontal")
        paned.pack(fill="both", expand=True)

        self.nav_frame = ttk.LabelFrame(paned, text="", padding=6)
        paned.add(self.nav_frame, weight=1)

        self.topic_listbox = tk.Listbox(
            self.nav_frame,
            activestyle="none",
            exportselection=False,
            font=("Segoe UI", 10),
            width=32,
            borderwidth=0,
            highlightthickness=0,
        )
        self.topic_listbox.pack(fill="both", expand=True)
        self.topic_listbox.bind("<<ListboxSelect>>", self._on_topic_selected)

        self.viewer_frame = ttk.LabelFrame(paned, text="", padding=8)
        paned.add(self.viewer_frame, weight=3)

        self.content_text = ScrolledText(
            self.viewer_frame,
            wrap="word",
            font=("Segoe UI", 10),
            padx=12,
            pady=10,
            state="disabled",
            borderwidth=0,
            highlightthickness=0,
        )
        self.content_text.pack(fill="both", expand=True)

        # Bottom action bar
        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(8, 0))

        self.lbl_status = ttk.Label(footer, text="", font=("Segoe UI", 9))
        self.lbl_status.pack(side="left")

        self.btn_close = ttk.Button(footer, text="", style="Accent.TButton", command=self._close)
        self.btn_close.pack(side="right")

        self.btn_copy = ttk.Button(footer, text="", command=self._copy_current_section)
        self.btn_copy.pack(side="right", padx=(0, 8))

    def _toggle_fullscreen(self) -> None:
        """Toggle between fullscreen and windowed mode."""
        self.is_fullscreen = not self.is_fullscreen
        if self.is_fullscreen:
            self._saved_geometry = self.geometry()
            with contextlib.suppress(tk.TclError):
                self.attributes("-fullscreen", True)
        else:
            with contextlib.suppress(tk.TclError):
                self.attributes("-fullscreen", False)
            self.geometry(self._saved_geometry)
        self._update_fullscreen_label()

    def _update_fullscreen_label(self) -> None:
        if self.is_fullscreen:
            self.btn_fullscreen.config(text=tr("Window mode (F11)"))
        else:
            self.btn_fullscreen.config(text=tr("Full screen (F11)"))

    def _on_escape(self) -> None:
        if self.is_fullscreen:
            self._toggle_fullscreen()
        else:
            self._close()

    def _toggle_language(self) -> None:
        new_lang = "en" if i18n.get_language() == "de" else "de"
        i18n.set_language(new_lang, persist=True)
        self.language_changed = True
        self._render_all()

    def _clear_search(self) -> None:
        self.search_var.set("")
        self.search_entry.focus_set()

    def _on_search_change(self, *_args: object) -> None:
        if not self._suppress_search_trace:
            self._refresh_topic_list()

    def _configure_text_tags(self) -> None:
        colors = theme_manager.get_theme_colors()
        self.content_text.config(
            bg=colors["card_bg"],
            fg=colors["fg"],
            insertbackground=colors["fg"],
            selectbackground=colors["select_bg"],
            selectforeground=colors["select_fg"],
        )
        self.topic_listbox.config(
            bg=colors["tree_bg"],
            fg=colors["tree_fg"],
            selectbackground=colors["select_bg"],
            selectforeground=colors["select_fg"],
        )
        self.content_text.tag_configure(
            "h1",
            font=("Segoe UI", 14, "bold"),
            foreground=colors["log_header"],
            spacing1=2,
            spacing3=8,
        )
        self.content_text.tag_configure(
            "h2",
            font=("Segoe UI", 11, "bold"),
            foreground=colors["log_header"],
            spacing1=12,
            spacing3=4,
        )
        self.content_text.tag_configure(
            "p",
            font=("Segoe UI", 10),
            foreground=colors["fg"],
            spacing1=2,
            spacing3=6,
        )
        self.content_text.tag_configure(
            "bullet",
            font=("Segoe UI", 10),
            foreground=colors["fg"],
            lmargin1=14,
            lmargin2=28,
            spacing1=2,
            spacing3=4,
        )
        self.content_text.tag_configure(
            "code",
            font=("Consolas", 9),
            background=colors["entry_bg"],
            foreground=colors["fg"],
            lmargin1=14,
            lmargin2=14,
            rmargin=14,
            spacing1=6,
            spacing3=8,
        )
        self.content_text.tag_configure(
            "note",
            font=("Segoe UI", 10, "bold"),
            foreground=colors["log_ok"],
            lmargin1=12,
            lmargin2=12,
            spacing1=6,
            spacing3=8,
        )

    def _render_all(self) -> None:
        colors = theme_manager.get_theme_colors()
        self._configure_text_tags()

        self.title(tr("Help & Reference — py-esol"))
        self.lbl_title.config(
            text=tr("Help & Reference — py-esol"), foreground=colors["log_header"]
        )
        self.btn_tutorial.config(text=tr("Quick Tour"))
        other_lang = "en" if i18n.get_language() == "de" else "de"
        self.btn_lang.config(text=f"{other_lang.upper()}: {i18n.LANGUAGE_NAMES[other_lang]}")
        self._update_fullscreen_label()

        self.lbl_search.config(text=tr("Search topics:"))
        self.nav_frame.config(text=tr(" Contents "))
        self.viewer_frame.config(text=tr(" Documentation "))
        self.btn_copy.config(text=tr("Copy section"))
        self.btn_close.config(text=tr("Close"))
        self.lbl_status.config(foreground=colors["fg_subdued"])

        self._refresh_topic_list()

    def _refresh_topic_list(self) -> None:
        sections = _get_help_sections()
        query = self.search_var.get().strip().lower()

        if query:
            filtered = [
                sec
                for sec in sections
                if query in sec.title.lower()
                or query in sec.keywords.lower()
                or any(query in blk.text.lower() for blk in sec.blocks)
            ]
        else:
            filtered = sections

        self._visible_sections = filtered
        self.topic_listbox.delete(0, tk.END)
        for sec in filtered:
            self.topic_listbox.insert(tk.END, sec.title)

        self.lbl_status.config(
            text=tr("{shown} of {total} topics shown").format(
                shown=len(filtered), total=len(sections)
            )
        )

        if not filtered:
            self._render_empty_search(self.search_var.get().strip())
            return

        # Keep current active topic if still visible; otherwise select first match.
        target_idx = 0
        for idx, sec in enumerate(filtered):
            if sec.topic_id == self.active_topic_id:
                target_idx = idx
                break

        self.topic_listbox.selection_clear(0, tk.END)
        self.topic_listbox.selection_set(target_idx)
        self.topic_listbox.activate(target_idx)
        self.select_topic(filtered[target_idx].topic_id)

    def _on_topic_selected(self, _event: tk.Event[Any] | None = None) -> None:
        sel = self.topic_listbox.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._visible_sections):
            self._render_section(self._visible_sections[idx])

    def select_topic(self, topic_id: str) -> None:
        """Programmatically display a topic by its identifier."""
        for idx, sec in enumerate(self._visible_sections):
            if sec.topic_id == topic_id:
                self.active_topic_id = topic_id
                self.topic_listbox.selection_clear(0, tk.END)
                self.topic_listbox.selection_set(idx)
                self.topic_listbox.see(idx)
                self._render_section(sec)
                return

    def _render_section(self, section: _HelpSection) -> None:
        self.active_topic_id = section.topic_id
        self.viewer_frame.config(text=f" {section.title} ")
        self.content_text.config(state="normal")
        self.content_text.delete("1.0", tk.END)
        for block in section.blocks:
            prefix = "• " if block.kind == "bullet" else ""
            self.content_text.insert(tk.END, f"{prefix}{block.text}\n", block.kind)
        self.content_text.see("1.0")
        self.content_text.config(state="disabled")

    def _render_empty_search(self, query: str) -> None:
        self.viewer_frame.config(text=tr(" No matches "))
        self.content_text.config(state="normal")
        self.content_text.delete("1.0", tk.END)
        self.content_text.insert(
            tk.END,
            tr("No help topics match '{query}'. Clear the search box to see all sections.").format(
                query=query
            ),
            "p",
        )
        self.content_text.config(state="disabled")

    def _copy_current_section(self) -> None:
        text = self.content_text.get("1.0", tk.END).strip()
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.lbl_status.config(text=tr("Section copied to clipboard."))

    def _launch_tutorial(self) -> None:
        open_tutorial = self.on_open_tutorial
        self._close()
        if open_tutorial is not None:
            open_tutorial()

    def _close(self) -> None:
        callback = self.on_language_changed if self.language_changed else None
        self.destroy()
        if callback is not None:
            callback()
