# Changelog

All notable changes to `py-esol` are documented in this file.

## [1.5.0] - 2026-12-18 (Cover Sheet Practice Storage & Payer Auto-Fill)

### Added

- Cover sheet dialog: practice details (full name, street, postal code & city, phone, e-mail, window line) are stored per invoicing party IK in `~/.pyesol_config.json` when a PDF is created and filled in automatically the next time a file of that practice is loaded. A hint below the sender fields shows whether saved details were used.
- Cover sheet dialog: insurer name and, if listed in `data/kostentraeger.json`, the address of the payer's paper receiving office are suggested when no recipient has been saved for the payer yet.

### Fixed

- Cover sheet dialog: payer IK now comes from `FKT` instead of the `UNB` recipient (the data receiving office); invoice number and date are read from `REC`, practice name and e-mail from `NAM`.
- Cover sheet dialog: sender and recipient of the previously created sheet are no longer pre-filled for a different practice or payer.

## [1.4.0] - 2026-12-14 (Position Duplication & Language-Switch Fix)

### Added

- Correction editor: `📋 Duplicate item` (`Ctrl+D`) copies the selected service items within the record. A single item opens the edit dialog pre-filled with the copy; several items are copied unchanged, each directly below its original.

### Fixed

- Correction editor: editing or adding a service item no longer drops its billing code, so the generated segment keeps it instead of falling back to `26`.
- Standalone Windows EXE: switching the GUI language multiple times no longer crashes with `_tkinter.TclError` (`init.tcl` not found), because the restarted process resets the PyInstaller environment and extracts a fresh `_MEI*` directory.

## [1.3.0] - 2026-12-10 (Interactive Tutorial & Help Reference)

### Added

- Bilingual first-run Quick Tour (`▶ Tour` button) that walks through the main workflow in 7 steps; it can be turned off in the dialog or with `PYESOL_SKIP_TUTORIAL=1`.
- Searchable Help & Reference dialog (`F1` / `? Help (F1)`) covering validation levels, segments, VKZ corrections, .auf and cover sheets, the workbench, the CLI, and a glossary.
- Double-clicking a record in the record dashboard opens the correction editor for it.

### Fixed

- Corrected statements in the tutorial and help (anonymization field groups, SLGA/SLLA glossary, UNH version upgrade, level 1 description, German button name).

## [1.2.0] - 2026-12-10 (Internationalization & Codebase Modernization)

### Changed

- Migrated project layout to modern `src/py_esol/` package structure (`core/`, `parser/`, `schema/`, `rules/level1..4/`, `cli/`, `gui/`, `tools/`) using `hatchling` and `[project.scripts]` (`py-esol`, `py-esol-validate`, `py-esol-batch`).
- Inverted internationalization (`i18n.py`): English source strings in `tr(...)` backed by `locale/de.json`, with CLI/GUI `--lang` override. German stays the default language when nothing is configured (`--lang`, `PYESOL_LANG`, or the GUI setting).
- Translated module names, classes, public APIs (`level` / `get_by_level` / `SingleInvoiceKindRule`), CLI options (`--level`, `--records`, `--quantity-diff`, `--copayment-indicator`, `--groups`, `--all`, `--no-companion`), comments, Google-style docstrings, and test files into English while preserving official German § 302 SGB V / EDIFACT terms.
- Migrated filesystem access across `src/py_esol/` from `os.path` / `os.walk` to `pathlib.Path`.
- Configured `ruff` (`check` + `format`) and strict-leaning `mypy` (`disallow_untyped_defs`, `no_implicit_optional`) checks across `src/` and enforced them in `.github/workflows/ci.yml`.
- Updated `py-esol.spec` (`src/py_esol/app_entry.py`, `pathex=['src']`), replaced `.github/workflows/tests.yml` with `.github/workflows/ci.yml` (including EN and DE EXE smoke tests), and replaced `hole-exe.cmd` with `scripts/download-exe.cmd`.
- Replaced ad-hoc German documentation files with structured English documentation (`README.md`, `README.de.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `docs/ARCHITECTURE.md`, `docs/GLOSSARY.md`, `docs/compliance-report-annex1-v21.md`, `docs/roadmap.md`, `sources/README.md`, `examples/README.md`).
- Translated the remaining German code identifiers (~320 variable, function, method, attribute, and constant names) and `tr()` format placeholders to English. String keys of the parsed record model and `data/*.json` stay German on purpose (see `CONTRIBUTING.md`).
- `validate --format json` now uses `level` / `levelN`; the previous `stufe` / `stufeN` keys are still emitted as deprecated aliases.
- The wheel now ships `data/`, `locale/`, and `assets/`, so a regular (non-editable) install finds its lookup tables and translations.
- Added `.gitattributes` so ESOL fixtures and examples keep CRLF line endings on macOS and Linux too.
- Restored the audit methodology, changed-file tables, and open items in `docs/compliance-report-annex1-v21.md`, and the former `todo.txt` backlog in `docs/roadmap.md`.

### Deprecated

- German CLI option names from v1.1.0 (`--stufe`, `--belege`, `--mengendifferenz`, `--zuzahlungskennzeichen`, `--gruppen`, `--alle`, `--ohne-begleitdatei`) are accepted as aliases of the English options and print a deprecation note on stderr. They and the JSON `stufe` keys will be removed in the next major release.

### Fixed

- Added `--unused` verification mode to `python -m py_esol.tools.check_translations` and removed orphaned catalog entries.
- Fixed latent `NameError`/`ImportError` paths exposed by Mypy analysis in `gui/cover_sheet_dialog.py` and `gui/muster13_preview.py`.

## [1.1.0]

### Added

- Bilingual English/German GUI and CLI localization (`--lang en|de`, `PYESOL_LANG`, and in-app language switch).
- Automated Windows standalone PyInstaller EXE build and GitHub Release attachment in CI.

### Fixed Language

- `uv.lock` synchronization for Python 3.14 / PyInstaller / reportlab / Pillow dependencies.

## Earlier Milestones (Pre-1.1.0)

- **Annex 1 TP5 V21 & Annex 3 Compliance Audit**: Fixed positional `severity` argument across 43 Level 1/2 calls, added `1.2.1.6` mandatory segment checks, `1.2.2.8` surplus-field detection, `EVO.eVO-ID` minimum length (`22`), `SKZ` segment validation (`1.3.14.*`), `1.3.13.7` insured-status `GES` reconciliation, `1.3.13.5` zero gross on `VKZ 03`, and single-digit `ContentHelper` summary-status mapping.
- **Order Files (`.auf`) & Cover Sheet PDF**: Added `.auf` inspection (`check-auf`), generation (`generate-auf`), payer IK lookup (`data/kostentraeger.json`), and *Begleitzettel* PDF generation dialog.
- **VKZ Correction & EHE Tools**: Added `VKZ 02` (including 15-minute `quantity-diff` mode), `VKZ 03` (keeping indicator `1`/`5`), `VKZ 04`, `VKZ 10`, interactive correction editor, and same-day identical `EHE` merging (`merge-ehe`).
- **Support Workbench & Anonymizer**: Added visual Muster 13 front/back renderer, recipe tree, KPI dashboard, ticket summary / HTML report export, and privacy-safe pseudonymization across files and validation logs.
