# Master Data Sources (`sources/`)

This directory holds raw statutory reference files from GKV-Spitzenverband, KBV, and UV/BG insurers used to build the JSON lookup tables in `data/` via the importer tools under `src/py_esol/tools/`.

**Important:** Lookup filenames inside `data/*.json` are preserved in German because `py-esol.exe` supports drop-in overrides next to the executable at runtime.

---

## Directory Contents & Importer Mapping

| Source File(s) | Target Table in `data/` | Importer Command | Notes |
|---|---|---|---|
| `ktr_parsed.json`, `ktr_heilfuersorge.json`, `gkvliste.txt`, `bgliste.txt` | `data/kostentraeger.json` | `uv run python -m py_esol.tools.import_payers` | Priority order: `ktr_parsed` > `ktr_heilfuersorge` > `gkvliste` > `bgliste`. Phone/fax numbers are intentionally omitted to avoid stale contact info. |
| `blanko_leistungen_ergo_20250801.xml` (plus HMP XMLs when updated) | `data/heilmittelpreise.json` | `uv run python -m py_esol.tools.import_hmp <xml...>` | Pass the primary HMP XML first and supplementary XMLs after; first file wins. List prices are intentionally excluded. |
| `codes.csv`, `codesgroups.csv`, `heilmittelpreise.csv`, `bgleistungen.csv`, `bgleistungen_alt.csv`, `heilmittelleistungen_heilpraktiker.csv` | `data/heilmittelkatalog.json` | `uv run python -m py_esol.tools.import_remedy_catalog` | Fallback descriptions for spa/bath items, BG/UV, and naturopath schedules. (`heilmittelleistungen_physio.csv` is omitted because its `code` matches descriptions rather than 5-digit item numbers.) Prices are discarded. |
| `sdhm_*.xml`, `sdhma_*.xml` | `data/diagnosegruppen.json`, `data/verordnungsbedarf.json` | `uv run python -m py_esol.tools.import_kbv_master_data` | Uses the newest `sdhm*`/`sdhma*` XML files automatically and repairs UTF-8 bytes mislabeled as ISO-8859-15 in the XML prolog. |

Three additional JSON tables in `data/` are maintained directly without external source imports:

- `data/codelisten.json` — Highest-priority manual overrides and Annex 3 key descriptions.
- `data/zeitintervall_positionen.json` — 15-minute time-interval item codes used by `VKZ 02` `--quantity-diff` mode.
