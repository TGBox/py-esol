# Contributing to `py-esol`

Thank you for contributing to `py-esol`! This guide covers environment setup, coding standards, internationalization rules, and how to extend the validator safely.

---

## Development Setup

`py-esol` targets **Python >= 3.11** and manages dependencies with [`uv`](https://docs.astral.sh/uv/).

```bash
git clone <repository-url>
cd py-esol
uv sync --locked
```

Whenever dependencies in `pyproject.toml` change, regenerate `uv.lock`:

```bash
uv lock
```

---

## Code & Style Standards

All code under `src/py_esol/` and `tests/` must satisfy strict linting, formatting, and static type checking:

- **Linter & Formatter**: `ruff` (line length `100`, target Python `3.11`, rules `E`, `W`, `F`, `I`, `UP`, `B`, `SIM`).
- **Type Checking**: `mypy` across `src/` with strict-leaning settings (`check_untyped_defs`, `disallow_untyped_defs`, `no_implicit_optional`, `warn_unused_ignores`, `warn_redundant_casts`); not the full `--strict` preset.
- **Filesystem Paths**: Always use `pathlib.Path` rather than `os.path` or `os.walk`.
- **Language & Docstrings**: Write identifiers, comments, CLI options, and Google-style docstrings in English. Keep official German § 302 SGB V / EDIFACT domain acronyms intact (see [docs/GLOSSARY.md](docs/GLOSSARY.md)).
- **German data keys (intentional)**: The parsed record dictionaries (e.g. `record["belegnr"]`, `record["zuzahlungskennzeichen"]`), `data/*.json` keys, order-record field keys, and anonymizer group names (`arzt`, `versicherter`, ...) mirror the German specification and source data and are part of file/CLI formats. Code identifiers are English; these string keys stay German. See the glossary for their meaning.
- **Line endings**: `.gitattributes` keeps ESOL files (`*.esol`, `tests/fixtures/valid_esol_smoke`) at CRLF on every OS. New extensionless ESOL fixtures need an entry there too.
- **Data & Assets Compatibility**: Do **not** rename `data/*.json` or `assets/*` filenames without updating `py-esol.spec` and `tests/test_spec_bundle.py`. Drop-in overrides next to `py-esol.exe` rely on these filenames.

---

## Internationalization (i18n) Rules

`py-esol` uses **English-first source strings** in `tr("...")`, paired with a German translation catalog at `locale/de.json`:

1. Pass a literal string to `tr("...")` with named `{placeholder}` format arguments chained via `.format(...)`:
   ```python
   tr("Record {rec_nr}: expected {expected}, found {actual}.").format(
       rec_nr=rec_nr, expected=expected, actual=actual
   )
   ```
2. If a `tr(...)` string exceeds 100 characters, **always wrap it with implicit adjacent string concatenation inside parentheses** — never use `+`, because `check_translations` extracts `ast.Constant` nodes directly:
   ```python
   # Correct: single ast.Constant in Python AST
   msg = tr(
       "First part of the message "
       "second part of the message."
   )

   # Wrong: ast.BinOp — will NOT be extracted by check_translations!
   msg = tr("First part " + "second part.")
   ```
3. Add the corresponding German string to `locale/de.json` and run:
   ```bash
   uv run python -m py_esol.tools.check_translations --unused
   ```
   Every run must report **0 missing**, **0 placeholder mismatches**, and **0 unused entries**.
4. Tests pin `PYESOL_LANG=en` via an `autouse` fixture in `tests/conftest.py` so assertions remain locale-independent.
5. The GUI opens a Quick Tour on first start and stores `tutorial_completed` in `~/.pyesol_config.json`. Set `PYESOL_SKIP_TUTORIAL=1` to suppress it during development; the test suite sets it in `tests/conftest.py`.

---

## Adding or Updating a Validation Rule

1. Choose the appropriate level package under `src/py_esol/rules/`:
   - `level1/` — File encoding, envelope syntax, message count, invoice kind homogeneity.
   - `level2/` — Segment sequence, mandatory/optional segment occurrence, field presence/length/type/decimals.
   - `level3/` — Segment content & Annex 3 code-list rules (`<seg>_content_rule.py`) or `cross_message_rule.py`.
   - `level4/` — Non-blocking advisory checks/warnings.
2. Subclass `ValidationRule` from `py_esol.rules.base` and implement `validate(self, context: ValidationContext) -> list[ValidationError]`.
3. Register the rule in `src/py_esol/core/validator.py` inside the corresponding `register_default_levelN_rules()` method.
4. Add unit tests under `tests/` (and compliance cases under `tests/test_annex1_compliance.py` / `tests/test_annex3_keys.py` when relevant).
5. Run the full verification gate below before committing.

---

## Refreshing Master Data Tables (`data/*.json`)

Raw source files live under `sources/`. Rebuild lookup tables with the importer CLI modules:

```bash
uv run python -m py_esol.tools.import_payers
uv run python -m py_esol.tools.import_hmp
uv run python -m py_esol.tools.import_remedy_catalog
uv run python -m py_esol.tools.import_kbv_master_data
```

See [sources/README.md](sources/README.md) for priority rules and intentional omissions (such as list prices and stale phone numbers).

---

## Required Verification Gate

Before opening a pull request or tagging a release, every check below must pass with zero errors:

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
uv run python -m py_esol.tools.check_translations --unused
uv run pytest -v
```
