# Technical Roadmap & Open Items

Open compliance items and engineering enhancements tracked for future milestones.

---

## Annex 1 / Annex 3 Validation Gaps

1. **Strict segment sequence inside `INV` blocks**
   - *Context:* Annex 1 Sections 5.1, 5.5.3.3, and 7.3 specify a fixed order (`INV -> [URI] -> NAD -> [IMG] -> [EVO] -> EHE(1-n) [TXT, MWS] -> ZHE -> DIA(1-n) -> [SKZ] -> BES | GZF`). Currently only allowed segments and cardinalities are enforced, not relative ordering.
   - *Plan:* Implement a state-machine sequence rule per service sector and update any synthetic fixtures that rely on out-of-order `ZHE`/`EHE` segments.
2. **Service-sector-scoped processing indicator (`VKZ`) checks**
   - *Context:* Section 7.1 restricts `VKZ 10` (blank prescription resumption) to physiotherapy within *Heilmittel*, indicated by optional field `ZHE.Heilmittel-Bereich = 1`.
   - *Decision needed:* Emit a warning vs. enforce only when `ZHE.Heilmittel-Bereich` is populated.
3. **Sector-scoped `SchemaRegistry` definitions for `BES`, `DIA`, `SKZ`**
   - *Context:* Currently a single segment definition covers all sectors (tailored to sector `B` *Heilmittel*). Non-`B` sectors (such as 1-field `BES` in sector `S`) are validated permissively.
   - *Plan:* Extend `SchemaRegistry` context keys with `service_sector` alongside `SLGA`/`SLLA`.
4. **Optional code tables & response inspection**
   - Therapy frequency (`ZHE` field 17) plain-text meanings (`1`–`9`), once confirmed against practice guidelines.
   - Country codes from *Anlage 8 zum Gemeinsamen Rundschreiben DEÜV*.
   - Payer feedback code list (Annex 3 Section 8.1.9 *Schlüssel Prüfvermerk*: `01`–`05`) for inspecting insurer rejection/reduction notices.

---

## Tooling & Packaging Enhancements

- **Annex parsing utilities**: Consider organizing external Annex 1 / Annex 3 table-diffing scripts under `src/py_esol/tools/` to streamline annual Version 22+ transitions.
- **EXE Code Signing**: Add Authenticode code signing to `.github/workflows/ci.yml` once a certificate is provisioned so Windows SmartScreen warnings no longer appear on first launch.
- **Additional UI Languages**: Leverage `locale/<lang>.json` if additional translations beyond English and German are requested.

---

## Backlog Carried Over from the Former `todo.txt`

The German `todo.txt` was removed during the overhaul. Its completed items (recipe tree, support-friendly error texts, record dashboard, Muster 13 preview, ticket summary, standalone EXE, editable correction preview, GKV price master import, ISO-8859-1 fix, EHE merging, TA version 20 corrections, time-interval quantity diff) are summarized in [CHANGELOG.md](../CHANGELOG.md). The items below were still open.

### Feature Ideas

- **IK and check-digit validation**: verify institution identifiers (`IK`) of payers and providers with the modulo-10 check digit; format and check-digit validation for insured numbers (`KVNR`) and practice/physician numbers (`BSNR`/`LANR`).
- **Arithmetic consistency checks (Level 4)**: automatic reconciliation Σ(`EHE`) + Σ(`ZHE`) − Σ(`GZF`) = `GES`; plausibility of tax rates and cent rounding for split items.
- **Correction tooling**: automatic generation of cancellation messages for faulty original invoices before a new invoice is created; a diff viewer in the GUI that compares the original and the corrected file side by side.
- **Export and reporting**: structured validation reports as PDF or CSV (HTML exists) with line number, segment offset, and error code.
- **Watcher / hot-folder mode**: validate incoming ESOL files automatically.

### Recommended Test Cases and Edge Cases

- **Special characters and escaping**: escaped separators right before the segment terminator (`?+'`, `??'`); repeated/nested escaping in free-text fields (`BES`, `NAM`); line breaks (CR, LF, CRLF) inside segments or free text.
- **Encoding edge cases**: characters outside ISO-8859-1 (emojis, `€`, typographic quotes); encoding declared in the `UNB` header that differs from the actual byte stream.
- **Business inconsistencies**: `GZF` co-payment present although the exemption indicator is set (and vice versa); missing or malformed `URI` reference for correction or supplementary invoice kinds; date logic violations (prescription date after treatment date in `EHE`, treatment date after invoice date in `INV`).
- **Structural stress tests**: a file with 0 invoices (`UNH`/`UNT` envelope only), exactly 1 invoice, and files with several thousand `EHE` segments; a file truncated in the middle of a segment, which must produce a clean error instead of an unhandled exception.

### Open Follow-ups from Completed Milestones

- **Code lists**: fill in remaining plain texts in `data/codelisten.json` (therapy frequency, any missing item descriptions per billing code); these are not part of the GKV price master file but of Technical Annex 1 and the remedy guideline.
- **Record dashboard**: optionally add prescription date and diagnosis group as columns and filters.
- **Standalone EXE**: code-signing certificate (see above); show the build version (commit SHA) in the window title so support knows which build a colleague is running.
- **Correction editor**: optionally update the `UNT`/`UNZ` counters automatically after manual edits (deliberately not done yet so the error stays visible); syntax highlighting of segment tags in the preview.
- **Source data**: the GKV price master XML (`HMP_Stand_*.xml`) is not in the repository; check it into `sources/` if traceability of imports is required.
