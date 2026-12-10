# Architecture Overview

`py-esol` is structured as a `src/`-layout Python package (`src/py_esol/`) with a strict separation between validation/transformation core logic, CLI dispatchers, desktop GUI components, and maintenance tools.

---

## 1. Package Layout

```text
src/py_esol/
├── app_entry.py        # Frozen PyInstaller entrypoint (frozen/GUI launcher)
├── __main__.py         # `python -m py_esol` entrypoint
├── paths.py            # Dual source-tree / frozen-EXE path resolution
├── i18n.py             # Translation lookup tr(), locale/de.json, German default
├── theme.py            # Light & dark Tkinter palette manager
├── parser/             # EDIFACT segment tokenizer (segment_tokenizer.py)
├── schema/             # Annex 1 TP5 V21 segment & field grammar (schema.py)
├── rules/              # 4-level validation rule hierarchy
│   ├── base.py         # ValidationRule base class
│   ├── level1/         # Encoding, terminators, envelope syntax, msg counts, invoice kinds
│   ├── level2/         # Segment order, field presence, types, lengths, decimals, escapes
│   ├── level3/         # Segment-specific semantic rules + cross_message_rule
│   └── level4/         # Advisory checks (e.g., identical EHE date/code items)
├── core/               # Pure domain services (no Tkinter / argparse dependencies)
├── cli/                # Unified command dispatcher + argparse subcommand handlers
├── gui/                # Tkinter UI frames, dialogs, Muster 13 renderer, dashboard
└── tools/              # Developer importers, calibration & translation checkers
```

---

## 2. Four-Level Validation Pipeline

Validation is orchestrated by `EsolValidator` (`src/py_esol/core/validator.py`) operating over a shared `ValidationContext` (`src/py_esol/core/context.py`) and accumulating `ValidationError` entries into `ValidationResult` (`src/py_esol/core/result.py`):

1. **Level 1 (Physical & Envelope Integrity)**
   - Checks raw byte encoding (`ISO-8859-1`, no UTF-8 BOM/multi-byte artifacts), UN/EDIFACT segment terminators (`'`), `UNB`/`UNH`/`UNT`/`UNZ` reference pairing, message counts, mandatory syntax/version identifier (`21` for Annex 1 TP5 V21), and homogeneous `REC` invoice kinds (`Einzelrechnung` vs. `Sammelrechnung`).
   - *Fail-fast semantics*: per Annex 1 section 6.2, Level 1 errors stop progression into higher levels because structural syntax guarantees do not hold.
2. **Level 2 (Grammar & Field Typing)**
   - Verifies segment ordering and mandatory occurrences inside `SLGA` and `SLLA`/`INV` blocks (`SegmentOrderRule`), mandatory vs. forbidden fields (`FieldPresenceRule`), character/numeric data types (`FieldTypeRule`), min/max lengths (`FieldLengthRule`), EDIFACT decimal comma syntax (`DecimalFormatRule`), and valid `?` escaping (`EscapeSequenceRule`).
   - Like Level 1, Level 2 errors prevent misleading downstream Level 3 semantic cascades when `max_level` reaches Level 3+.
3. **Level 3 (Content & Cross-Message Semantics)**
   - Runs dedicated per-segment rules (`unb`, `fkt`, `rec`, `inv`, `uri`, `nad`, `ehe`, `zhe`, `dia`, `skz`, `bes`, `gzf`, `ges`, `nam`, `unt`) against Annex 1 & Annex 3 code lists and business invariants.
   - `CrossMessageRule` reconciles `SLGA` summary blocks against their associated `SLLA` individual prescription records (IK consistency, totals by insured-status summary line, record uniqueness).
4. **Level 4 (Warnings / Operational Hints)**
   - Runs advisory rules (`UniqueEheDateServiceRule`) reported when `--warnings` (or `--strict`) is enabled.

---

## 3. Core Services (`src/py_esol/core/`)

Core modules contain no UI code and are shared by CLI commands, GUI workflows, and automated tests:

- **Correction & Reclaim Engine (`correction.py`)**: Parses `UNB`..`UNZ` trees, clones selected `INV` blocks, recalculates `BES`/`GES` totals, applies `VKZ 02` (follow-up / `quantity-diff` time intervals from `data/zeitintervall_positionen.json`), `VKZ 03` (co-payment claim keeping original exemption flags `1`/`5` and zeroing `GES` gross per Rule 1.3.13.5), `VKZ 04` (corrective invoice), and `VKZ 10` (blank prescription resumption).
- **Order Files (`order_record.py`, `auf_generator.py`)**: Reads/validates fixed-width `.auf` order headers (logical filenames, encrypted/unencrypted sizes, IK transfer route lookup against `data/kostentraeger.json`) and generates `.auf` companions.
- **EHE Merging (`ehe_merger.py`) & Encoding (`encoding_converter.py`)**: Deduplicates same-day identical `EHE` lines into combined quantities (`merge-ehe`) and safely transcodes UTF-8 drafts into ISO-8859-1.
- **Cover Sheet PDF (`cover_sheet.py`)**: Generates § 302-compliant physical prescription cover sheets (*Begleitzettel*, German form output) using `reportlab`.
- **Anonymization & Support (`anonymizer.py`, `support.py`)**: Applies deterministic pseudonyms per field group (`arzt`, `belegnummer`, `diagnosen`, `praxis`, `versicherter`) across both ESOL segments and validation error strings, exporting clipboard ticket summaries, self-contained HTML reports, and valid shareable ESOL copies.

---

## 4. CLI Dispatcher & GUI Process Isolation

The GUI executes batch operations (validate, convert, `.auf` generation, `merge-ehe`, correction generation) in background threads calling `build_subcommand_argv()` (`src/py_esol/cli/dispatcher.py`) via `subprocess.Popen`:

- **When running from source**: invokes `[sys.executable, "-m", "py_esol", <subcommand>, ...]`.
- **When frozen via PyInstaller**: `sys.executable` is `py-esol.exe` itself. `app_entry.py` hands `sys.argv` to `dispatcher.main()`, which inspects `sys.argv[1]` (e.g. `validate`, `check-auf`, `generate-correction`, or legacy `validate.py`-style script names) and executes the embedded CLI handler instead of spawning a second GUI window.
- Child processes receive `PYTHONIOENCODING=utf-8` and `PYESOL_LANG=<active GUI language>` so live log output matches the active UI language and preserves `€` / German umlauts on Windows runners.

---

## 5. Internationalization & Resource Resolution

- **Language Precedence (`src/py_esol/i18n.py`)**:
  1. Explicit `--lang en|de` CLI argument or interactive `EN` / `DE` switcher in the GUI
  2. `PYESOL_LANG` environment variable (pinned to `"en"` during `pytest`)
  3. Saved config setting
  4. German (`"de"`) as the default when nothing is configured
- **Resource Precedence (`src/py_esol/paths.py`)**:
  When resolving `data/<name>.json`, `locale/de.json`, or `assets/<name>`, `paths.py` checks:
  1. The directory next to `py-esol.exe` when frozen (allowing live drop-in updates without rebuilding the binary),
  2. PyInstaller's `sys._MEIPASS` extraction directory when frozen,
  3. The installed package directory (`py_esol/data`, `py_esol/locale`, `py_esol/assets`) for a regular wheel install,
  4. The repository root (`PROJECT_ROOT`) when running from source or from an editable install.

`tests/test_spec_bundle.py` enforces via AST inspection that every runtime table and asset referenced in code is included in `py-esol.spec`, while dev-only calibration images stay excluded.
