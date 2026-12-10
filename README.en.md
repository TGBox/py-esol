# py-esol — ESOL Billing & Validation Toolkit (§ 302 SGB V)

🇩🇪 [Deutsch](README.md) | 🇬🇧 **English**

`py-esol` is a Python framework and desktop tool for **validating, converting and generating ESOL billing files** (electronic data exchange for "other service providers", *Sonstige Leistungserbringer*) according to **§ 302 SGB V and Technical Annex 1** (*Technische Anlage 1*).

It supports service providers in the therapeutic remedies sector (physiotherapy, occupational therapy, speech therapy, podiatry, nutritional therapy) as well as software developers in checking and creating EDIFACT billing files.

> German billing terms are kept as abbreviations where they appear in the files or the specification — e.g. *VKZ* (processing code, *Verarbeitungskennzeichen*), *IK* (institution code), *Muster 13* (the remedy prescription form).

---

## 🌟 Key features

* **🔍 4-level validation engine**:
  * **Level 1 (structure & envelope)**: EDIFACT envelopes (`UNB`, `UNH`, `UNT`, `UNZ`), character set (ISO-8859-1), segment terminator (`'`) and element separators (`+`, `:`).
  * **Level 2 (syntax & segment order)**: order checks for messages (`SLGA`, `SLLA`) and `INV` blocks.
  * **Level 3 (content & semantics)**: IK check digits (modulo 10), date formats, comma decimals, diagnosis codes (`DIA`), comparison of `GES` totals with the individual `BES` totals.
  * **Level 4 (collective group rules)**: remedy-specific rules for collective groups 1 to 6 (physio, occupational therapy, speech therapy, podiatry, etc.).
* **💰 Correction & supplementary claim generator (VKZ 02, 03, 04, 10)**:
  * **VKZ 02 (supplementary claim)**: subsequent billing of items, quantity or price differences that were missing from the initial invoice (Annex 1, 7.4.1). Mode **quantity difference per appointment**: claims the missing number of time intervals per appointment — only items from `data/zeitintervall_positionen.json`, without one-off items and without charging the €10 co-payment again. Before saving, the editor warns about records that would be taken over unchanged.
  * **VKZ 03 (co-payment claim, § 43c SGB V)**: generates co-payment claims when patients refuse or fail to pay (`GZF` segment).
  * **VKZ 04 (corrective invoice)**: recalculation/correction of records that were deducted.
  * **VKZ 10 (resumption of blank prescription, § 125a SGB V)**: billing after an interruption for blank prescriptions.
  * **Interactive record selection**: pick individual records via a checkbox dialog in the GUI, with automatic recalculation of all `GES` totals.
* **📄 Order file generator (`.auf`)**:
  * Automatically creates the EDIFACT companion files (`50000001...`) for the physical data transfer.
* **📮 Order record and routing check**:
  * Shows the fields of an `.auf` file in plain text and checks length, file name, file size, sender/recipient (including swapped ones) and the recipient against the data receiving office according to the payer file (*Kostenträgerdatei*).
  * Tells you which receiving office and e-mail address the file has to be sent to.
* **🔄 UTF-8 ➔ ISO-8859-1 converter**:
  * Batch conversion of wrongly encoded files into the required ISO-8859-1 EDIFACT standard.
* **🖥️ Graphical user interface (Tkinter GUI)**:
  * Modern desktop interface, usable without any command-line knowledge — in German or English.

---

## 🌐 Language

The whole interface — GUI, validation messages, reports and command-line output — is available in **German and English**. German is the default.

* **GUI**: the button next to *Light/Dark Mode* switches the language (it always shows the *other* language, e.g. `🌐 English`). The choice is stored in `~/.pyesol_config.json` and takes effect after a restart; the app offers to restart right away. Tools started from the GUI run in the same language.
* **Command line**: every tool accepts `--lang de|en`, e.g. `python validate.py ESOL0001 --lang en`. Without `--lang`, the GUI setting applies.
* **Environment variable**: `PYESOL_LANG=en` overrides the stored setting (handy for scripts and CI).

The following stays German on purpose, because it is data and not interface text: item descriptions from the remedy catalogues, plain texts from `data/codelisten.json` and the other lookup tables, the Muster 13 form image and the cover sheet PDF (*Begleitzettel*), which goes to German health insurers. Nothing is ever translated *inside* an ESOL or `.auf` file.

**How translations work**: the German text in the code is the key — `tr("Datei öffnen")` returns the German text unchanged or, in English mode, the entry from `locale/en.json`. Texts with placeholders are translated first and formatted afterwards: `tr("{n} Datei(en) geprüft").format(n=count)`. A missing entry simply shows the German text. Like the tables in `data/`, `locale/en.json` is looked up **next to the EXE first**, so a corrected translation can be shipped without a rebuild.

When adding new texts, wrap them in `tr()` and add the English entry to `locale/en.json`. This lists what is missing:

```bash
python tools/pruefe_uebersetzungen.py
```

The test `tests/test_i18n.py` fails as long as an entry is missing or a placeholder differs between German and English.

---

## 🚀 Installation

### Prerequisites

* Python **3.10+**

### Clone the repository & install dependencies

```bash
git clone https://github.com/user/py-esol.git
cd py-esol

# Create a virtual environment (optional, but recommended)
python -m venv .venv
.venv\Scripts\activate  # Windows
# source .venv/bin/activate  # Linux/macOS

# Install development & test dependencies
pip install -e .
```

---

## 💻 Usage

### 1. Graphical user interface (GUI)

Start the desktop application:

```bash
python main.py
```

Or use the precompiled binary `dist/pyesol.exe`.

**GUI functions** (button labels as shown in the English interface):

* **File selection**: select a single file, several files or a folder.
* **`▶ Validate`**: runs the 4-level check and shows detailed error messages. If the `.auf` file is next to the payload file, the order record and delivery route are checked as well. You may also select the `.auf` file directly.
* **`🔄 UTF-8 ➔ ISO`**: converts the selected files to ISO-8859-1.
* **`📄 Create .auf`**: creates matching `.auf` order files.
* **`🧩 Merge EHE items`**: merges identical services on the same day (error 1.4.1) via the quantity. The original stays unchanged; the copy goes to the output folder or the subfolder `bereinigt` and is re-validated right away.
* **`🛠️ Correction / co-payment`**: opens the interactive configurator for record selection and VKZ generation (02, 03, 04, 10).

---

### 2. Command line (CLI)

All commands accept `--lang de|en` (see [Language](#-language)).

#### A. Validate a single file

```bash
python validate.py path/to/ESOL_FILE --stufe=4 --warnings
```

Options:

* `--stufe=1..4`: choose the check level (default: 4).
* `--warnings`: also show warnings.

#### B. Batch validation of a whole folder

```bash
python batch_validate.py path/to/directory --stufe=4 --report=validation_report.txt
```

#### C. Generate a correction / co-payment file

```bash
# VK 03 (co-payment claim, § 43c SGB V)
python tools/generate_correction.py path/to/ESOL_FILE -t 03

# VK 02 (supplementary claim) with filtered records
python tools/generate_correction.py path/to/ESOL_FILE -t 02 --belege A123456789 A987654321

# VK 02 (supplementary claim) with one missing unit per appointment
python tools/generate_correction.py path/to/ESOL_FILE -t 02 --mengendifferenz 1

# VK 10 (resumption of blank prescription, § 125a SGB V)
python tools/generate_correction.py path/to/ESOL_FILE -t 10
```

#### D. Create an order file (.auf)

```bash
python tools/generate_auf.py path/to/ESOL_FILE
```

#### D2. Check the order record (.auf) and show the delivery route

```bash
python tools/pruefe_auftragssatz.py path/to/ESOL_FILE   # or path/to/ESOL_FILE.auf
```

#### E. Convert UTF-8 to ISO-8859-1

```bash
python tools/convert_utf8_to_iso.py path/to/ESOL_FILE
```

---

## 📚 Master data and plain texts

So that the prescription form and the prescription tree show plain text instead of bare codes, the program reads six tables from `data/` at runtime:

| File | Content | Generated by |
| --- | --- | --- |
| `codelisten.json` | maintained by hand, **always takes precedence** | by hand |
| `heilmittelpreise.json` | item descriptions according to § 125 / § 125a | `tools/import_hmp.py` |
| `heilmittelkatalog.json` | X codes, spa/bath services, BG/UV, alternative practitioners | `tools/import_heilmittelkatalog.py` |
| `kostentraeger.json` | IK → insurer name, address, data receiving office | `tools/import_kostentraeger.py` |
| `diagnosegruppen.json` | the 44 diagnosis groups of the KBV | `tools/import_kbv_stammdaten.py` |
| `verordnungsbedarf.json` | ICD → Annex 2 / Annex 3 | `tools/import_kbv_stammdaten.py` |

The source files of the payer and KBV directories are in `quellen/`. A new version is imported like this:

```bash
# Put the source file into quellen/, then run the matching importer
python tools/import_kostentraeger.py
python tools/import_kbv_stammdaten.py
python tools/import_heilmittelkatalog.py
python tools/import_hmp.py quellen/HMP_Stand_01.07.2026.xml
```

In the running program, the button **Reload code lists** in the prescription form is then enough; the status line below it shows the size and version of each source.

**Two ground rules** that apply to all importers:

1. **Nothing is guessed.** If no source contains a plain text for a code, the display shows `no plain text available` — an invented text read out by someone on the hotline would be worse than none.
2. **No prices.** The price columns of the source files are read and discarded. The remuneration agreements are what counts for billing; a list price next to a billed amount would inevitably be read as a target/actual comparison.

The built EXE ships all six tables, but at runtime they are looked up **next to the EXE first** under `data/`. A new version can thus be distributed without a rebuild: put the file next to it, reload.

---

## 🧪 Running the tests

The project has a comprehensive `pytest` test suite:

```bash
python -m pytest
```

Output:

```bash
============================= 200 passed in 1.4s ==============================
```

The workflow `.github/workflows/tests.yml` runs the same suite on `windows-latest` on every push and additionally builds the EXE on a push to `main`.

---

## 📁 Project structure

```txt
py-esol/
├── esol_validator.py             # Main class EsolValidator
├── validate.py                   # CLI validator for single files
├── batch_validate.py             # CLI batch validator for folders
├── main.py                       # Main window of the Tkinter GUI
├── i18n.py                       # Language switch German / English (tr())
├── locale/
│   └── en.json                   # English texts (key = German text)
├── gui_correction_dialog.py      # Interactive correction & record selection dialog
├── pyesol.spec                   # PyInstaller build specification
├── parser/
│   ├── segment_tokenizer.py      # EDIFACT segment tokenizer
│   └── edifact_parser.py         # EDIFACT parser for message structures
├── rules/                        # Modular validation rules
│   ├── level1/                   # Structure & encoding
│   ├── level2/                   # Syntax & segment order
│   ├── level3/                   # Semantics, IK check digits, GES totals
│   └── level4/                   # Collective groups 1-6 (physio, OT, speech, podiatry)
├── tools/
│   ├── convert_utf8_to_iso.py    # UTF-8 -> ISO-8859-1 converter
│   ├── generate_auf.py           # Generation of .auf order files
│   ├── pruefe_auftragssatz.py    # Check of .auf files and delivery route
│   ├── pruefe_uebersetzungen.py  # Lists texts missing from locale/en.json
│   └── generate_correction.py    # Generator for VKZ 02, 03, 04, 10
└── tests/                        # Pytest test suite
```

---

## 📜 License & specification

Implemented according to **Technical Annex 1 to the agreement on data exchange with other service providers (§ 302 SGB V)** (*Technische Anlage 1 zur Vereinbarung über den Datenaustausch mit Leistungserbringern sonstiger Leistungserbringer*).
