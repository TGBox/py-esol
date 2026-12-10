# py-esol — ESOL Abrechnungs- & Validierungs-Toolkit (§ 302 SGB V)

🇩🇪 **Deutsch** | 🇬🇧 [English](README.en.md)

`py-esol` ist ein mächtiges Python-Framework und Desktop-Tool zur **Validierung, Konvertierung und Generierung von ESOL-Abrechnungsdateien** (Elektronische Datenübertragung Sonstiger Leistungserbringer) gemäß **§ 302 SGB V und Technische Anlage 1**.

Es unterstützt Leistungserbringer im Heilmittelbereich (Physiotherapie, Ergotherapie, Logopädie, Podologie, Ernährungsberatung) sowie Softwareentwickler bei der Prüfung und Erstellung von EDIFACT-Abrechnungen.

---

## 🌟 Hauptfunktionen

* **🔍 4-Stufige Validierungs-Engine**:
  * **Stufe 1 (Struktur & Hülle)**: EDIFACT-Umschläge (`UNB`, `UNH`, `UNT`, `UNZ`), Zeichensatz (ISO-8859-1), Segment-Trennzeichen (`'`) und Element-Trennzeichen (`+`, `:`).
  * **Stufe 2 (Syntax & Segmentfolge)**: Reihenfolgeprüfungen für Nachrichten (`SLGA`, `SLLA`) und `INV`-Blöcke.
  * **Stufe 3 (Inhalt & Semantik)**: IK-Prüfziffern (Modulo 10), Datumsformate, Komma-Dezimalwerte, Diagnose-Codes (`DIA`), Abgleich von `GES`-Summen mit `BES`-Einzelsummen.
  * **Stufe 4 (Sammelgruppen-Regeln)**: Heilmittelspezifische Regeln für die Sammelgruppen 1 bis 6 (Physio, Ergo, Logo, Podologie, etc.).
* **💰 Korrektur- & Nachforderungs-Generator (VKZ 02, 03, 04, 10)**:
  * **VKZ 02 (Nachforderung)**: Nachträgliche Abrechnung von Positionen, Mengen- oder Preisdifferenzen, die in der Erstrechnung fehlten (Anlage 1, 7.4.1). Modus **Mengendifferenz je Termin**: fordert je Termin die fehlende Zahl an Zeitintervallen nach — nur Positionen aus `data/zeitintervall_positionen.json`, ohne einmalige Positionen und ohne erneute 10-€-Zuzahlung. Vor dem Speichern warnt der Editor vor Belegen, die unverändert übernommen würden.
  * **VKZ 03 (Zuzahlungsforderung § 43c SGB V)**: Generierung von Zuzahlungsforderungen bei Verweigerung/Nichtzahlung durch Patienten (`GZF`-Segment).
  * **VKZ 04 (Korrekturrechnung)**: Neuberechnung/Korrektur abgesetzter Rechnungsbelege.
  * **VKZ 10 (Wiederaufnahme Blankoverordnung § 125a SGB V)**: Abrechnung nach Unterbrechung bei Blankoverordnungen.
  * **Interaktive Belegauswahl**: Gezielte Auswahl einzelner Belege per Checkbox-Dialog in der GUI mit automatischer Neuberechnung aller `GES`-Gesamtsummen.
* **📄 Auftragsdatei-Generator (`.auf`)**:
  * Automatische Erstellung von EDIFACT-Begleitdateien (`50000001...`) für die physikalische Datenübertragung.
* **📮 Auftragssatz- und Routing-Check**:
  * Zeigt die Felder einer `.auf`-Datei im Klartext und prüft Länge, Dateiname, Dateigröße, Absender/Empfänger (auch vertauscht) und den Empfänger gegen die Datenannahmestelle laut Kostenträgerdatei.
  * Gibt aus, an welche Annahmestelle und Mailadresse die Datei gehen müsste.
* **🔄 UTF-8 ➔ ISO-8859-1 Konverter**:
  * Stapelkonvertierung fehlerhaft kodierter Dateien in den geforderten ISO-8859-1 EDIFACT-Standard.
* **🖥️ Grafische Benutzeroberfläche (Tkinter GUI)**:
  * Moderne Desktop-Oberfläche zur einfachen Bedienung ohne Kommandozeilenkenntnisse — auf Deutsch oder Englisch.

---

## 🌐 Sprache / Language

Die gesamte Oberfläche — GUI, Prüfmeldungen, Berichte und Kommandozeilen-Ausgaben — gibt es auf **Deutsch und Englisch**. Standard ist Deutsch.

* **GUI**: Der Button neben *Light/Dark Mode* wechselt die Sprache (er zeigt immer die *andere* Sprache, z. B. `🌐 English`). Die Wahl wird in `~/.pyesol_config.json` gespeichert und gilt nach einem Neustart; das Programm bietet den Neustart direkt an. Aus der GUI gestartete Werkzeuge laufen in derselben Sprache.
* **Kommandozeile**: Alle Werkzeuge kennen `--lang de|en`, z. B. `python validate.py ESOL0001 --lang en`. Ohne `--lang` gilt die Einstellung der GUI.
* **Umgebungsvariable**: `PYESOL_LANG=en` übersteuert die gespeicherte Einstellung (praktisch für Skripte und CI).

Bewusst deutsch bleiben Daten, keine Oberflächentexte: Positionsbezeichnungen aus den Heilmittelkatalogen, Klartexte aus `data/codelisten.json` und den übrigen Nachschlagetabellen, das Muster-13-Formular und der Begleitzettel (PDF), der an deutsche Kassen geht. In ESOL- und `.auf`-Dateien wird nie etwas übersetzt.

**So funktioniert die Übersetzung**: Der deutsche Text im Code ist der Schlüssel — `tr("Datei öffnen")` liefert den deutschen Text unverändert bzw. im englischen Modus den Eintrag aus `locale/en.json`. Texte mit Platzhaltern werden erst übersetzt und dann formatiert: `tr("{n} Datei(en) geprüft").format(n=anzahl)`. Fehlt ein Eintrag, erscheint der deutsche Text. Wie die Tabellen in `data/` wird `locale/en.json` **zuerst neben der EXE** gesucht — eine korrigierte Übersetzung lässt sich ohne Neu-Build verteilen.

Neue Texte mit `tr()` umschließen und den englischen Eintrag in `locale/en.json` ergänzen. Was fehlt, zeigt:

```bash
python tools/pruefe_uebersetzungen.py
```

Der Test `tests/test_i18n.py` schlägt fehl, solange ein Eintrag fehlt oder ein Platzhalter im Deutschen und Englischen voneinander abweicht.

---

## 🚀 Installation

### Voraussetzungen

* Python **3.10+**

### Repository klonen & Abhängigkeiten installieren

```bash
git clone https://github.com/user/py-esol.git
cd py-esol

# Virtuelle Umgebung erstellen (optional, aber empfohlen)
python -m venv .venv
.venv\Scripts\activate  # Windows
# source .venv/bin/activate  # Linux/macOS

# Entwicklungs- & Test-Abhängigkeiten installieren
pip install -e .
```

---

## 💻 Benutzung

### 1. Grafische Benutzeroberfläche (GUI)

Starten der Desktop-Anwendung:

```bash
python main.py
```

Oder Verwenden der vorkompilierten Binärdatei `dist/pyesol.exe`.

**Funktionen in der GUI**:

* **Dateiauswahl**: Einzelne Datei, mehrere Dateien oder Ordner auswählen.
* **`▶ Validieren`**: Führt die 4-stufige Prüfung durch und gibt detaillierte Fehlermeldungen aus. Liegt die `.auf`-Datei neben der Nutzdatendatei, werden Auftragssatz und Versandweg gleich mitgeprüft. Es darf auch direkt die `.auf`-Datei gewählt werden.
* **`🔄 UTF-8 ➔ ISO`**: Konvertiert ausgewählte Dateien zu ISO-8859-1.
* **`📄 .auf erstellen`**: Erstellt passende `.auf`-Auftragsdateien.
* **`🧩 EHE zusammenfassen`**: Fasst gleiche Leistungen am gleichen Tag (Fehler 1.4.1) über die Anzahl zusammen. Das Original bleibt unverändert; die Kopie landet im Ausgabeordner bzw. im Unterordner `bereinigt` und wird gleich nachvalidiert.
* **`🛠️ Korrektur / Zuzahlung`**: Öffnet den interaktiven Konfigurator zur Belegauswahl und VKZ-Generierung (02, 03, 04, 10).

---

### 2. Kommandozeile (CLI)

Alle Befehle kennen `--lang de|en` (siehe [Sprache](#-sprache--language)).

#### A. Einzeldatei validieren

```bash
python validate.py path/to/ESOL_FILE --stufe=4 --warnings
```

Options:

* `--stufe=1..4`: Prüfstufe wählen (Standard: 4).
* `--warnings`: Zeigt auch Warnungen an.

#### B. Batch-Validierung eines ganzen Ordners

```bash
python batch_validate.py path/to/directory --stufe=4 --report=validation_report.txt
```

#### C. Korrektur- / Zuzahlungsdatei generieren

```bash
# VK 03 (Zuzahlungsforderung § 43c SGB V)
python tools/generate_correction.py path/to/ESOL_FILE -t 03

# VK 02 (Nachforderung) mit gefilterten Belegen
python tools/generate_correction.py path/to/ESOL_FILE -t 02 --belege A123456789 A987654321

# VK 02 (Nachforderung) mit einer fehlenden Einheit je Termin
python tools/generate_correction.py path/to/ESOL_FILE -t 02 --mengendifferenz 1

# VK 10 (Wiederaufnahme Blankoverordnung § 125a SGB V)
python tools/generate_correction.py path/to/ESOL_FILE -t 10
```

#### D. Auftragsdatei (.auf) erstellen

```bash
python tools/generate_auf.py path/to/ESOL_FILE
```

#### D2. Auftragssatz (.auf) prüfen und Versandweg anzeigen

```bash
python tools/pruefe_auftragssatz.py path/to/ESOL_FILE   # oder path/to/ESOL_FILE.auf
```

#### E. UTF-8 zu ISO-8859-1 konvertieren

```bash
python tools/convert_utf8_to_iso.py path/to/ESOL_FILE
```

---

## 📚 Stammdaten und Klartexte

Damit im Verordnungsblatt und im Rezept-Baum Klartext statt nur Codes steht,
liest das Programm zur Laufzeit sechs Tabellen aus `data/`:

| Datei | Inhalt | Erzeugt von |
| --- | --- | --- |
| `codelisten.json` | eigene Pflege, **hat immer Vorrang** | von Hand |
| `heilmittelpreise.json` | Positionsbezeichnungen nach § 125 / § 125a | `tools/import_hmp.py` |
| `heilmittelkatalog.json` | X-Codes, Kurort/Bäder, BG/UV, Heilpraktiker | `tools/import_heilmittelkatalog.py` |
| `kostentraeger.json` | IK → Kassenname, Anschrift, Datenannahmestelle | `tools/import_kostentraeger.py` |
| `diagnosegruppen.json` | die 44 Diagnosegruppen der KBV | `tools/import_kbv_stammdaten.py` |
| `verordnungsbedarf.json` | ICD → Anlage 2 / Anlage 3 | `tools/import_kbv_stammdaten.py` |

Die Quelldateien der Kostenträger- und KBV-Verzeichnisse liegen in `quellen/`.
Ein neuer Stand wird so eingespielt:

```bash
# Quelldatei nach quellen/ legen, dann den passenden Importer aufrufen
python tools/import_kostentraeger.py
python tools/import_kbv_stammdaten.py
python tools/import_heilmittelkatalog.py
python tools/import_hmp.py quellen/HMP_Stand_01.07.2026.xml
```

Im laufenden Programm genügt danach der Button **Codelisten neu laden** im
Verordnungsblatt; die Statuszeile darunter nennt Umfang und Stand jeder Quelle.

**Zwei Grundregeln**, die für alle Importer gelten:

1. **Nichts wird geraten.** Ist zu einem Code in keiner Quelle ein Klartext
   hinterlegt, zeigt die Anzeige `kein Klartext hinterlegt` — ein erfundener
   Text, den jemand in der Hotline vorliest, wäre schlimmer als keiner.
2. **Keine Preise.** Die Preisspalten der Quelldateien werden eingelesen und
   verworfen. Maßgeblich für die Abrechnung sind die
   Vergütungsvereinbarungen; ein Listenpreis neben einem abgerechneten Betrag
   würde zwangsläufig als Soll-Ist-Vergleich gelesen.

In der gebauten EXE werden alle sechs Tabellen mitgeliefert, zur Laufzeit aber
**zuerst neben der EXE** unter `data/` gesucht. Ein neuer Stand lässt sich
damit ohne Neu-Build verteilen: Datei daneben legen, neu laden.

---

## 🧪 Tests ausführen

Das Projekt verfügt über ein umfassendes `pytest`-Testpaket:

```bash
python -m pytest
```

Output:

```bash
============================= 200 passed in 1.4s ==============================
```

Der Workflow `.github/workflows/tests.yml` führt dieselbe Suite bei jedem Push
auf `windows-latest` aus und baut bei einem Push auf `main` zusätzlich die EXE.

---

## 📁 Projektstruktur

```txt
py-esol/
├── esol_validator.py             # Hauptklasse EsolValidator
├── validate.py                   # CLI-Validator für Einzeldateien
├── batch_validate.py             # CLI-Batch-Validator für Ordner
├── main.py                        # Hauptfenster der Tkinter GUI
├── i18n.py                       # Sprachumschaltung Deutsch / Englisch (tr())
├── locale/
│   └── en.json                   # Englische Texte (Schlüssel = deutscher Text)
├── gui_correction_dialog.py      # Interaktiver Korrektur- & Belegauswahl-Dialog
├── pyesol.spec                   # PyInstaller Build-Spezifikation
├── parser/
│   ├── segment_tokenizer.py      # EDIFACT Segment-Tokenizer
│   └── edifact_parser.py         # EDIFACT Parser für Nachrichtenstrukturen
├── rules/                        # Modulare Validierungsregeln
│   ├── level1/                   # Struktur & Encoding
│   ├── level2/                   # Syntax & Segmentfolge
│   ├── level3/                   # Semantik, IK-Prüfziffern, GES-Summen
│   └── level4/                   # Sammelgruppen 1-6 (Physio, Ergo, Logo, Podologie)
├── tools/
│   ├── convert_utf8_to_iso.py    # UTF-8 -> ISO-8859-1 Konverter
│   ├── generate_auf.py           # Generierung von .auf Auftragsdateien
│   ├── pruefe_auftragssatz.py    # Prüfung von .auf-Dateien und Versandweg
│   ├── pruefe_uebersetzungen.py  # Listet Texte, die in locale/en.json fehlen
│   └── generate_correction.py    # Generator für VKZ 02, 03, 04, 10
└── tests/                        # Pytest Test-Suite (44 Tests)
```

---

## 📜 Lizenz & Spezifikation

Implementiert gemäß **Technische Anlage 1 zur Vereinbarung über den Datenaustausch mit Leistungserbringern sonstiger Leistungserbringer (§ 302 SGB V)**.
