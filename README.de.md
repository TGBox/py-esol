# py-esol — ESOL-Validator & Support-Werkzeugkasten (§ 302 SGB V)

*English documentation: [README.md](README.md)*

`py-esol` ist ein Prüf-, Korrektur- und Support-Werkzeug für **ESOL**-Abrechnungsdateien im Datenträgeraustausch für Heilmittel nach **§ 302 SGB V** (Technische Anlage 1, Teilprüfung 5, Version 21).

---

## Funktionsumfang

- **4-stufige ESOL-Prüfung (Anlage 1 TP5 V21 & Anlage 3)**:
  - **Stufe 1 (Datei & Syntax)**: ISO-8859-1-Kodierung, EDIFACT-Trennzeichen (`'`, `+`, `:`, `?`), `UNB`/`UNH`/`UNT`/`UNZ`-Rahmen, Nachrichtenzähler, Version 21 und einheitliche Rechnungsart.
  - **Stufe 2 (Segment-Grammatik)**: Segmentreihenfolge, Muss-Segmente, Feldpräsenz & überzählige Felder, Feldlängen (inkl. `EVO.eVO-ID` min. 22 Zeichen), Datentypen, Dezimalkomma und `?`-Maskierungen.
  - **Stufe 3 (Inhalt & Nachrichtenabgleich)**: Inhalts- und Schlüsselprüfungen für alle Segmente (`UNB`, `FKT`, `REC`, `INV`, `URI`, `NAD`, `EHE`, `ZHE`, `DIA`, `BES`, `GZF`, `SKZ`, `GES`, `NAM`, `UNT`) sowie Abgleich zwischen `SLLA`-Einzelverordnungen und `SLGA`-Summen.
  - **Stufe 4 (Hinweise / Warnungen)**: Erkennung doppelter `EHE`-Leistungen am selben Behandlungstag.
- **Auftragsdateien (`.auf`) prüfen & erzeugen**:
  - Validierung von Begleitdateien (`check-auf`) inkl. Datenannahmestelle über `data/kostentraeger.json` sowie Erzeugung neuer `.auf`-Dateien (`generate-auf`).
- **Korrektur- & Zuzahlungsdateien erzeugen**:
  - Nachforderungen (`VKZ 02`, inkl. 15-Minuten-Zeitintervall-Modus `--quantity-diff`), Zuzahlungsforderungen (`VKZ 03`), Korrekturrechnungen (`VKZ 04`) und Wiederaufnahme Blankoverordnung (`VKZ 10`) per CLI oder interaktivem Korrektur-Editor.
- **Bereinigung & Zeichensatzkonvertierung**:
  - Zusammenführen identischer `EHE`-Positionen pro Tag (`merge-ehe`) und Umwandlung von UTF-8 nach ISO-8859-1 (`convert`).
- **Grafische Oberfläche (Tkinter)**:
  - Unterstützt **Fenstermodus** und **Vollbildmodus** (`F11` umschalten, `Escape` beenden).
  - Interaktive **Kurzeinführung (Tutorial)** beim ersten Start (jederzeit über **Tour** erneut aufrufbar) sowie ein durchsuchbares **Hilfe- & Referenzmenü (`F1`)** auf Deutsch und Englisch.
  - Visuelles **Muster-13-Verordnungsblatt** (Vorder- und Rückseite mit Fehlermarkierungen), Verordnungsbaum, Beleg-KPI-Dashboard, **Begleitzettel**-PDF-Erzeugung (`reportlab`) und eingebaute Sprachumschaltung (**DE / EN**).
- **Datenschutzgerechte Anonymisierung**:
  - Pseudonymisierung von Versicherten-, Arzt-, Praxis-, Diagnose- und Belegdaten in Ticket-Kurzberichten, HTML-Prüfberichten und kopierten ESOL-Dateien.

---

## Schnellstart

### Als fertige Windows-EXE (Endanwender)

Es ist keine Python-Installation erforderlich:

1. Laden Sie die aktuelle `py-esol.exe` über das Hilfsskript aus GitHub Actions herunter (benötigt GitHub CLI `gh`):

   ```cmd
   scripts\download-exe.cmd
   ```

   Oder laden Sie die Datei direkt über **Releases** / **Actions** im Repository herunter.
2. Starten Sie `py-esol.exe` per Doppelklick für die GUI oder über die Eingabeaufforderung im CLI-Modus:

   ```cmd
   py-esol.exe validate mein_fall.esol --level=4 --warnings --lang de
   ```

> **Hinweis zu Drop-in-Updates:** Dateien in `data/*.json`, `locale/de.json` oder `assets/*`, die neben der `py-esol.exe` liegen, haben Vorrang vor den eingebetteten Versionen. Stammdaten lassen sich so ohne Neu-Build aktualisieren.

### Aus dem Quellcode (Entwickler)

Benötigt **Python >= 3.11** und [`uv`](https://docs.astral.sh/uv/):

```bash
uv sync --locked
uv run py-esol
```

CLI-Beispiele auf Deutsch:

```bash
uv run py-esol validate examples/muster13_physio_lumbago.esol --level=4 --warnings --lang de
uv run py-esol check-auf meine_datei.esol --lang de
uv run py-esol generate-correction meine_datei.esol --type=02 --lang de
```

Alle Unterbefehle und Parameter sind mit `--help` abrufbar (z. B. `uv run py-esol validate --help`). Standardsprache ist Deutsch; `--lang en|de`, die Umgebungsvariable `PYESOL_LANG` oder der Sprachschalter in der GUI überschreiben dies. Die deutschen Optionsnamen aus v1.1.0 (z. B. `--stufe`, `--belege`, `--alle`) funktionieren weiterhin als veraltete Aliase.

---

## Qualitätsprüfungen & EXE-Build

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
uv run python -m py_esol.tools.check_translations --unused
uv run pytest -v
uv run pyinstaller py-esol.spec --noconfirm --clean
```

---

## Weiterführende Dokumentation

- [README.md](README.md) — Englische Hauptdokumentation
- [docs/GLOSSARY.md](docs/GLOSSARY.md) — Begriffsverzeichnis zu § 302 SGB V & EDIFACT
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Architektur, Paketstruktur & Prüfpipeline
- [docs/compliance-report-annex1-v21.md](docs/compliance-report-annex1-v21.md) — Prüfbericht zum Abgleich mit Anlage 1 & Anlage 3 V21
- [docs/roadmap.md](docs/roadmap.md) — Offene Punkte & geplante Erweiterungen
- [CHANGELOG.md](CHANGELOG.md) — Änderungshistorie
- [CONTRIBUTING.md](CONTRIBUTING.md) — Entwicklerleitfaden & i18n-Konventionen
