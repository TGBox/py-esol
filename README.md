# py-esol — § 302 SGB V ESOL Validator & Billing Support Toolkit

*Deutschsprachige Dokumentation: [README.de.md](README.de.md)*

`py-esol` is a validator, correction generator, and support workstation for **ESOL** EDIFACT billing files used in German statutory health insurance billing for allied health services (*Heilmittel*, Annex 1 / Technical Specification TP5 Version 21 pursuant to § 302 SGB V).

If you are unfamiliar with German healthcare billing terms (`ESOL`, `AUF`, `VKZ`, `IK`, `SLGA`/`SLLA`, `Muster 13`, etc.), start with [docs/GLOSSARY.md](docs/GLOSSARY.md).

---

## Key Features

- **4-Level ESOL Validation Pipeline** (Annex 1 TP5 V21):
  - **Level 1 (File & Syntax)**: ISO-8859-1 encoding check, EDIFACT separators/terminators (`'`, `+`, `:`, `?`), `UNB`/`UNH`/`UNT`/`UNZ` envelope integrity, segment counts, message version (`SLLA`/`SLGA` 21), and single-invoice-kind checks.
  - **Level 2 (Segment Grammar)**: Segment sequence & required segments per block, field presence & surplus fields, field lengths (including `EVO.eVO-ID` min length 22), data types (`N`/`AN`), decimal comma formatting, and `?` escape sequences.
  - **Level 3 (Content & Cross-Segment Semantics)**: Field content and Annex 3 key validation across all payload & header segments (`UNB`, `FKT`, `REC`, `INV`, `URI`, `NAD`, `EHE`, `ZHE`, `DIA`, `BES`, `GZF`, `SKZ`, `GES`, `NAM`, `UNT`) plus cross-message reconciliation between `SLLA` prescriptions and `SLGA` totals.
  - **Level 4 (Operational Best Practices / Warnings)**: Duplicate `EHE` service/date detection for optional merging.
- **Order Record (`.auf`) Validation & Generation**:
  - Parses and validates companion `.auf` delivery control records (`check-auf`), including payer IK routing (`data/kostentraeger.json`), byte/segment counts, and logical filename checks, or generates a matching `.auf` (`generate-auf`).
- **Correction & Co-Payment Invoice Generation**:
  - Generates compliant follow-up claims (`VKZ 02` including 15-minute time-interval `quantity-diff` mode), co-payment reclaims (`VKZ 03`), full corrective invoices (`VKZ 04`), and blank prescription resumptions (`VKZ 10`) — via CLI or an interactive tabular GUI editor (`VKZCorrectionEditorDialog`).
- **EHE Merging & Encoding Conversion**:
  - Merges identical `EHE` positions on the same treatment date (`merge-ehe`) and converts UTF-8 drafts into ISO-8859-1 (`convert`).
- **Desktop GUI & Visual Prescription Workbench**:
  - Tkinter desktop app supporting **Windowed** and **Fullscreen** modes (`F11` to toggle, `Escape` to exit).
  - Interactive **First-Run Quick Tour** (automatically shown on first startup and reopenable via **Tour**) plus a searchable **Help & Reference** manual (`F1`) in both English and German.
  - Visualizes **Muster 13** prescription sheets (front & back rendered on form templates with error highlights), an interactive recipe/segment tree, record KPI dashboard, and PDF **Begleitzettel** cover sheet generation (`reportlab`).
  - **English and German UI (`en` / `de`)**: German by default (the tool's end users are German billing support staff); switch on the fly in the GUI (`EN` / `DE`, remembered in `~/.pyesol_config.json`) or via `--lang en|de` / `PYESOL_LANG`.
- **Privacy-Safe Anonymization**:
  - Pseudonymizes insured names/IDs, doctors, practice IDs, diagnoses, and record numbers in clipboard ticket summaries, HTML check reports, and shareable ESOL copies (`anonymize` CLI + GUI workflow).

---

## Quick Start

### Option 1: Standalone Windows Executable (End-Users)

No Python installation or IDE is required:

1. Download the latest `py-esol.exe` artifact from GitHub Actions using the helper script (requires GitHub CLI `gh` authenticated via `gh auth login`):

   ```cmd
   scripts\download-exe.cmd
   ```

   Or download `py-esol.exe` directly from the repository's **Releases** or **Actions** artifacts.
2. Double-click `py-esol.exe` to launch the desktop GUI, or invoke it from the terminal for CLI commands (e.g. `py-esol.exe validate <file> --lang en`).

> **Note:** On first launch on Windows, SmartScreen may warn on unsigned executables (`More info` → `Run anyway`).
> **Runtime lookup priority:** `data/*.json`, `locale/de.json`, and `assets/*` placed next to `py-esol.exe` take precedence over the bundled copies, so lookup tables can be updated without rebuilding the EXE.

### Option 2: Run from Source (Developers)

Requires **Python >= 3.11** and [`uv`](https://docs.astral.sh/uv/). CI runs on the Python version pinned in `.python-version` (3.14).

> **English UI for developers:** the default language is German. Set `PYESOL_LANG=en` once in your shell profile (or click `EN` in the GUI) to get English output everywhere.

```bash
# Clone and install all runtime + development dependencies
git clone <repository-url>
cd py-esol
uv sync --locked

# Launch the GUI
uv run py-esol

# Validate an example ESOL file in English (level 1-4 + warnings)
uv run py-esol validate examples/muster13_physio_lumbago.esol --level=4 --warnings --lang en
```

Or run directly via the Python module entrypoint:

```bash
uv run python -m py_esol
```

---

## CLI Usage

The `py-esol` command acts as a unified dispatcher (identical inside source runs and the frozen Windows EXE). Dedicated console scripts `py-esol-validate` and `py-esol-batch` are also installed.

| Subcommand | Description | Example |
| --- | --- | --- |
| *(none)* | Launch the Tkinter desktop GUI | `uv run py-esol` |
| `validate` | Validate an ESOL file (levels 1–4, text or JSON output) | `uv run py-esol validate file.esol --level=4 --warnings --lang en` |
| `check-auf` | Inspect & verify companion `.auf` order record and delivery route | `uv run py-esol check-auf file.esol` |
| `generate-auf` | Generate a matching `.auf` order file | `uv run py-esol generate-auf file.esol --out-dir out/` |
| `convert` | Convert UTF-8 files/folders to ISO-8859-1 | `uv run py-esol convert draft.esol --out-dir out/` |
| `merge-ehe` | Merge identical `EHE` lines on the same date into quantity | `uv run py-esol merge-ehe file.esol` |
| `generate-correction` | Generate `VKZ` `02`, `03`, `04`, or `10` correction/reclaim files | `uv run py-esol generate-correction file.esol --type=02 --quantity-diff 1` |
| `anonymize` | Write an anonymized ESOL copy (+ optional `.anonym.txt` log) | `uv run py-esol anonymize file.esol --all` |
| `batch-validate` | Recursively validate all extensionless ESOL files in a directory | `uv run py-esol batch-validate --dir data_batch` |

Append `--help` to any subcommand (for example `uv run py-esol validate --help`) to inspect all flags. Pass `--lang en` or `--lang de` (or set `PYESOL_LANG=en|de`) to override the default language (German).

**Backward compatibility:** the German option names of v1.1.0 (`--stufe`, `--belege`, `--mengendifferenz`, `--zuzahlungskennzeichen`, `--gruppen`, `--alle`, `--ohne-begleitdatei`) are still accepted as deprecated aliases, and `validate --format json` still emits the legacy `stufe` / `stufeN` keys next to `level` / `levelN`.

---

## Project Structure

```text
py-esol/
├── src/py_esol/
│   ├── app_entry.py          # PyInstaller frozen entrypoint
│   ├── i18n.py               # English-first tr() + locale/de.json, German default
│   ├── paths.py              # Source vs. PyInstaller resource resolution
│   ├── theme.py              # Light/dark UI theming
│   ├── parser/               # EDIFACT segment tokenizer
│   ├── schema/               # Segment/field grammar registry (V21)
│   ├── rules/level1..level4/ # Modular Annex 1 TP5 validation rules
│   ├── core/                 # Validator, correction, order records, cover sheet PDF, anonymizer, support reports
│   ├── cli/                  # Unified dispatcher + CLI subcommand handlers
│   ├── gui/                  # Tkinter main window, Muster 13 preview, recipe tree, dialogs
│   └── tools/                # Master data importers & translation/calibration utilities
├── locale/de.json            # German UI/validation translation catalog
├── data/                     # Pre-built JSON lookup tables (GKV/KBV/IK/codes)
├── assets/                   # Muster 13 form templates, calibrated coordinates, app icon
├── examples/                 # Anonymized example ESOL files for quick testing
├── sources/                  # Raw GKV/KBV/UV source data for rebuilding data/*.json
├── docs/                     # Architecture, domain glossary, compliance report, roadmap
├── scripts/                  # Helper scripts (download-exe.cmd)
├── tests/                    # Automated test suite (400+ tests)
├── py-esol.spec              # PyInstaller standalone build definition
└── pyproject.toml            # Project metadata, dependencies, Ruff & Mypy configuration
```

---

## Development & Quality Checks

Run all checks via `uv` before committing changes:

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
uv run python -m py_esol.tools.check_translations --unused
uv run pytest -v
```

Build the standalone Windows EXE locally:

```bash
uv run pyinstaller py-esol.spec --noconfirm --clean
```

---

## Further Documentation

- [README.de.md](README.de.md) — German overview for German-speaking users
- [docs/GLOSSARY.md](docs/GLOSSARY.md) — Guide to § 302 SGB V, EDIFACT, and German healthcare billing terms
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System design, 4-level pipeline, i18n, and packaging details
- [docs/compliance-report-annex1-v21.md](docs/compliance-report-annex1-v21.md) — Detailed audit against Annex 1 & Annex 3 (Version 21)
- [docs/roadmap.md](docs/roadmap.md) — Open technical items and planned improvements
- [CHANGELOG.md](CHANGELOG.md) — Release and revision history
- [CONTRIBUTING.md](CONTRIBUTING.md) — Contributor workflow, coding conventions, and i18n rules
- [examples/README.md](examples/README.md) & [sources/README.md](sources/README.md) — Sample ESOL files and master-data import sources
