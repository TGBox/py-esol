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
