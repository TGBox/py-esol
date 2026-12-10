# Compliance Audit Report: Technical Annex 1 (TP5 V21) & Annex 3 (§ 302 SGB V)

> **Historical Note:** This report documents the systematic compliance audits conducted against the GKV-Spitzenverband *Technische Anlage 1* and *Anlage 3* (Version 21). Module names in the text preserve the layout at the time of the audit, with updated `src/py_esol/` package paths noted where modules moved during the codebase overhaul (e.g., `core/correction.py`, `core/context.py`, `core/validator.py`, `core/code_lists.py`, `core/prescription.py`, `tests/test_annex1_compliance.py`, `tests/test_annex3_keys.py`).

---

# Part 1: Compliance Audit Against Technical Annex 1 (TP5 V21)

Basis: *Technische Anlage 1 zu den Richtlinien des GKV-Spitzenverbandes nach § 302 SGB V* (effective 01.10.2025, Version 21).

Additional automated cross-checks ensure that none of the tightened rules trigger false positives on valid real-world datasets (skipped in CI where private datasets are excluded).

---

## 3. Resolved Findings

### 3.1 Validation Levels 1 and 2 Were Largely Ineffective

**Most severe finding.** `ValidationContext.create_validation_error` accepted `severity` as its fourth positional parameter:

```python
create_validation_error(level, code, message, severity="error", segment=None, segment_index=None)
```

All 43 call sites in `rules/level1/` and `rules/level2/` passed the **segment tag** positionally as the fourth argument. As a result, `severity` contained `"UNB"`, `"FKT"`, or `"REC"`, while `ValidationResult.get_errors()` filters for `severity == "error"`. Findings were instantiated and silently discarded.

Second consequence, even more severe: `has_level_errors()` (`has_stufe_errors()` at the time) observed zero Level 1/2 errors and allowed validation to proceed into Level 3, even though Annex 1 Section 6.2 requires rejecting the entire file when syntax rules are violated.

The following rules were ineffective:

| Level | Affected Rules |
|---|---|
| 1 | 1.1.3, 1.1.4, 1.1.5, 1.1.6, 1.1.7, 1.1.8, 1.1.9, 1.1.10, 1.1.11, 1.1.12, 1.1.13 |
| 2 | 1.2.1.1, 1.2.1.2, 1.2.1.3, 1.2.1.4, 1.2.1.5, 1.2.2.3, 1.2.2.5, 1.2.2.6, 1.2.2.7, 1.2.2.9 |

Only 1.1.1 (encoding), 1.1.2 (segment terminator), parts of 1.1.5, and 1.2.3.1 (escape character) actually fired—precisely the call sites that passed only three positional arguments.

Verification examples on mutated valid files:

| Controlled Mutation on a Valid ESOL File | Before | After |
|---|---|---|
| Remove `FKT` segment | 0 errors | 1.2.1.1, 1.2.1.2, 1.2.1.3 |
| Remove `REC` segment | 0 errors | 1.2.1.1, 1.2.1.2, 1.2.1.3 |
| Letter inside a numeric field | 0 errors | 1.2.2.5 |
| 11-digit amount in `BES` (`..10,2`) | 0 errors | 1.2.2.6 |
| Two invoice kinds in one file (Section 5.2 para. 5) | 0 errors | 1.1.11 |
| Two processing indicators (`VKZ`) in one file (Section 7.3) | 0 errors | 1.2.1.5 |

**Resolved** in `core/context.py` (originally `validation_context.py`): `severity` was moved to the end of the signature so all 43 call sites populate `segment` properly; non-default severities are passed by keyword.

**Impact on real-world baseline files:** None. All 53 baseline files reported the exact same 7 `1.2.3.1` errors (`ESOL0167`, `ESOL0305`, `ESOL0325`) with zero false positives.

---

### 3.2 Co-Payment Indicator `"1"` Was Misinterpreted

An earlier assumption treated co-payment indicator `"1"` (*zuzahlungsbefreit* / co-payment exempt) as excluding co-payment reclaim files (`VKZ 03`). **This was incorrect.** Section 7.4.2.2 of Technical Annex 1 explicitly lists this case as a valid co-payment reclaim scenario when the insured person did not pay co-payments because an exemption threshold was reached, yet the new invoice must keep key 8.1.3 set to `'1'` while no longer deducting the co-payment from the invoice amount.

Annex 1 assigns an explicit indicator to each scenario:

| Section | Scenario | Indicator |
|---|---|---|
| 7.4.2.1 | Insured is co-payment-liable and refuses payment | **2** |
| 7.4.2.2 | Exemption due to reaching the burden cap (*Belastungsgrenze*) | **1** |
| 7.4.2.3 | Transition exempt → liable across year boundary | **5** |
| 7.4.2.4 | Payer reduced invoice, insured refuses co-payment | **2** |

Three places were fixed:

- `rules/level3/gzf_content_rule.py` — Rule 1.3.12.3 now flags a `GZF` reclaim only alongside `"0"` (no statutory co-payment, meaning nothing was ever deducted to reclaim).
- Correction generation (`core/correction.py`, originally `tools/generate_correction.py`), excluded-record filtering — no longer excludes indicator `"1"` records from `VKZ 03` generation (previously lost legitimate claims). Only `"0"` and €0.00 claims are excluded.
- Co-payment flat calculation — no longer zeroes out the flat amount for indicator `"1"`.

When generating `VKZ 03`, original `"1"` or `"5"` indicators are preserved instead of unconditionally overwriting with `"2"`; otherwise `"2"` is applied (including `"4"`, which Section 7.4.2 does not cover).

---

### 3.3 Missing Mandatory Segments Were Not Reported

Previously only segment ordering of present segments was checked, not segment presence/cardinality. Files missing `NAD`, `ZHE`, or `NAM` inside `SLGA` passed without error despite being mandatory segments.

**Resolved** as Rule 1.2.1.6 in `rules/level2/segment_order_rule.py`, verifying against Annex 1 segment composition:

- Per `INV` block: `NAD` and (in service sector `B`) `ZHE` are mandatory; `INV`, `URI`, `NAD`, `IMG`, `EVO`, `ZHE`, `SKZ`, `BES`, and `GZF` may appear at most once.
- Per `SLGA` message: `FKT` 1x, `REC` 1x, `UST` <= 1, `SKO` <= 9, `GES` 2–9, `NAM` 1x.
- `BES` and `GZF` are mutually exclusive (`BES` for `VKZ 01`/`02`/`04`/`10`; `GZF` for `VKZ 03`).

The table covers service sectors `A`, `B`, `C`, `F`, `G`–`N`, `Q`, `R`, and `S`; base segments apply to `D`, `E`, `O`, and `P`.

---

### 3.4 Surplus Fields Were Not Reported

A segment containing extra fields—such as a stray `+` or a field carried over from another service sector—was silently ignored. Section 6.2 requires validating field occurrences.

**Resolved** as Rule 1.2.2.8 in `rules/level2/field_presence_rule.py`. (None of the 140 `ZHE` segments in real-world baseline files showed extra fields, though correction templates could trigger this.)

---

### 3.5 `EVO.eVO-ID` Lacked Minimum Length Validation

Annex 1 specifies length **22..256** for `EVO.eVO-ID`—the sole minimum-length field in the specification ("at minimum the 22-character eID from the e-prescription"). The schema previously stored only `maxLen`, letting short strings pass.

**Resolved:** Added `minLen` to `schema/schema.py` for `EVO.eVO-ID` and enforced it in `rules/level2/field_length_rule.py` (Rule 1.2.2.6).

---

## 4. Open / Decision Items Tracked from Part 1

### 4.1 Gross Amount (`GES`) for `VKZ 03` — Restored (2026-10-05): Rule 1.3.13.5 Enforced Again

In a prior iteration (2026-09-22), Rule 1.3.13.5 (`GES` total gross = `0,00` for `VKZ 03`) had been relaxed, leaving gross amounts populated. **A statutory payer (`IK 104212505`) rejected the resulting file** with error code `30209`: *"Gesamtbruttobetrag muss 0,00 sein bei FKT-Verarbeitungskennzeichen 03"* (`GES` segments 5 and 6, field position 4:1).

Implemented on 2026-10-05:

- Correction `GES` generation (`core/correction.py`) always emits `GES+<Status>+<CoPay>+0,00+<CoPay>` for `VKZ 03` with no override flag.
- `GES` status summary lines are emitted for `VKZ 03` only when they carry co-payments.
- Rule `1.3.13.5` is active again in `rules/level3/ges_content_rule.py` and explicitly cites payer error code `30209`.
- Individual `EHE` line item amounts remain unchanged under `VKZ 03`; only the `GES` summary gross field is zeroed.

### 4.2 Segment Ordering Within `INV` Blocks Is Not Strictly Enforced

Annex 1 Sections 5.1, 5.5.3.3, and 7.3 mandate a fixed sequence within each `INV` block:

```text
INV -> [URI] -> NAD -> [IMG] -> [EVO] -> EHE(1-n) [per EHE: TXT, MWS] -> ZHE -> DIA(1-n) -> [SKZ] -> BES | GZF
```

Currently, allowed segments and cardinalities are validated, but relative sequence inside `INV` (for example `ZHE` appearing before `EHE`) is not rejected (and an existing test fixture relies on this). Candidate for a finite-state validator per service sector; see [docs/roadmap.md](roadmap.md).

### 4.3 Service-Sector-Specific Processing Indicators (`VKZ`, Section 7.1)

| Service Sector | Effective From | Allowed `VKZ` |
|---|---|---|
| Remedies (*Heilmittel*) | 2020-07-01 | `02`, `03`, `04` |
| Remedies (Physiotherapy) | 2025-10-01 | `02`, `03`, `04`, **`10`** |
| Midwifery (*Hebammen*) | 2025-10-01 | `02`, `04` |

Currently `fkt_content_rule.py` validates against the global list `VALID_VK` (`01`–`10`) without checking service sector restrictions, because the physiotherapy marker sits in optional field `ZHE.Heilmittel-Bereich` (`1`) and rejecting empty fields could block valid files. Left open in [docs/roadmap.md](roadmap.md).

### 4.4 Per-Sector Schema Definitions for `BES`, `DIA`, and `SKZ`

`SchemaRegistry` currently uses one definition per segment, whereas Annex 1 customizes `BES`, `DIA`, and `SKZ` per service sector (for instance `BES` in sector `S` has 1 field rather than 5). Sector `B` (Remedies) matches accurately; non-`B` sectors are simply permissive rather than causing false rejections. Could be addressed via sector-scoped schema contexts.

### 4.5 Deprecated Field `ZHE.Behandlungsbeginn`

Covered in Part 2 § 2.5 via Warning Rule **1.3.9.15**.

---

## 5. Out-of-Scope Areas in Part 1

- **Service sectors `A` and `C`–`S`** (Sections 5.5.3.2 and 5.5.3.4–5.5.3.13): Automated diffing showed 62 differences largely caused by single `BES` schema sharing (§ 4.4 above); manual review focused on sectors `5.4`, `5.5.2`, `5.5.3.1`, and `5.5.3.3` (*Heilmittel* / `B`).
- **Annex 4** (*Begleitzettel*) and **Appendix 1 to Annex 1** (logical filenames).
- **Level 4** (Section 6.4): Annex 1 defines no cross-insurer mandatory Level 4 rules.
- **Chapters 1–4**: Transport & encryption layer outside EDIFACT payload inspection.

---

# Part 2: Compliance Audit Against Annex 3 (Code Lists)

Basis: *Schlüsselverzeichnisse — Anlage 3 zu den Richtlinien nach § 302 SGB V*, GKV-Spitzenverband, Version 21 (dated 2025-09-19, effective 2025-10-01, 58 pages).

## 1. Coverage Matrix

| Section | Key | Usage | Outcome |
|---|---|---|---|
| 8.1.2 | Accident / Other | `ZHE.Unfallkennzeichen` | List accurate; added rule check |
| 8.1.2.1 | BVG / SER | `ZHE.Kennzeichen BVG/Sonstiges/SER` | List accurate; added rule check |
| 8.1.3 | Co-payment | `ZHE.Zuzahlungskennzeichen` | List accurate; tightened overly broad rule |
| 8.1.4 | Invoice Type | `REC.Rechnungsart` | Validated OK |
| 8.1.5.1 | Billing Code | `EHE.Abrechnungscode` | Expanded list; added check vs. 8.1.14 |
| 8.1.5.2 | Tariff Indicator | `EHE.Tarifkennzeichen` | Expanded list; added tariff area validation |
| 8.1.6 | Summary Status | `GES.Status` | **Fixed broken mapping rule** |
| 8.1.7 | Processing Indicator | `FKT.Verarbeitungskennzeichen` | Validated OK |
| 8.1.11 | Prescription Special Features | `ZHE` | **Fixed wrong list** & added check |
| 8.1.12 | Remedy Prescription Kind | `ZHE` | **Fixed wrong list & rule** |
| 8.1.14 | Collective Group Key | `UNB.Leistungsbereich` | OK; now enforces `EHE` code compatibility |
| 8.1.17 | Approval Type | `SKZ` | Populated empty list & added check |
| 8.1.18 | Receipt Information | `INV.Beleginformation` | List accurate; tightened overly broad rule |
| 8.2.1 | Remedy Item Number | `EHE` | Tightened to exact 5-digit check |
| 8.5 | Country Codes | `NAD` | Points to external DEÜV Annex 8 document |
| 8.6 | Quantity Units | *(other sectors)* | Populated list |

Sections 8.1.10, 8.1.13, 8.1.15, 8.1.16, 8.1.19, 8.2.2–8.2.14, 8.3, and 8.4 apply to other sectors (medical aids, midwifery, intensive care); 8.1.1 and 8.1.8 are deprecated.

---

## 2. Key Findings & Fixes in Part 2

### 2.1 Four Rules Accepted Invalid Code Values

| Field | Key | Permitted by Annex 3 | Previously Accepted |
|---|---|---|---|
| `ZHE.Zuzahlungskennzeichen` | 8.1.3 | `0`–`5` | `0`–`9` |
| `ZHE.Kennzeichen Verordnungsart` | 8.1.12 (+`99` Annex 1) | `01`–`05`, `10`, `11`, `99` | `01`–`20`, `99` |
| `INV.Beleginformation` | 8.1.18 | `0`, `1`, `2` | `0`–`9` |
| `EHE.Abrechnungscode` / Item No. | 8.2.1 | Exactly 5 digits | Up to 5 digits |

All four now validate strictly against Annex 3 key sets.

### 2.2 Insured Summary Status Derivation Used Two Digits Instead of One

Per Annex 3 Section 8.1.6, only the **first** digit of the insured status selects the `GES` summary status (`1` → `11` members, `3` → `31` dependents, `5` → `51` retirees); digits 2–5 are ignored.

Both `ges_content_rule.py` and `core/correction.py` previously used two digits (`10`, `30`, `50`), causing status-level validation comparisons to silently miss and causing generated correction files with mixed member/dependent/retiree statuses to collapse amounts under the wrong `GES` row.

**Resolved:** Centralized derivation in `ContentHelper.summary_status()` (`ContentHelper.summenstatus()` at the time) and added **Rule 1.3.13.7** to reconcile every `GES` status row against matching `SLLA` claims and flag missing status rows.

### 2.3 Corrected Mislabeled Code Lists

- **Prescription Special Features (8.1.11):** Replaced incorrect `0..3` with official `1, 2, 3, 4, 7, 8, 9` (capturing `4 = Entlassmanagement`).
- **Prescription Kind (8.1.12):** Replaced `01..20, 99` with official `01..05, 10, 11` (removing nonexistent `06..09` and `12..20`).

### 2.4 Completed Lookup Tables & Special Tariff Resolution

Expanded `data/codelisten.json` across `verordnungsart`, `verordnungsbesonderheiten`, `genehmigungsart`, `abrechnungscode` (64 codes), `tarifbereich` (62 assigned codes), `heilmittelbereich` (5 texts), and `mengeneinheiten` (14 codes). Implemented `special_tariff_area()` (`sondertarif_bereich()` in `core/code_lists.py`) to resolve ranges in digits 3–5 of `EHE.Tarifkennzeichen` (so `"501"` resolves cleanly while allowing `data/codelisten.json` overrides).

### 2.5 Four Previously Missing Validations Added

- **1.3.9.12 – 1.3.9.14**: `ZHE` prescription special features (8.1.11), accident indicator (8.1.2), and BVG/SER indicator (8.1.2.1).
- **1.3.9.15 (Warning)**: Deprecated `ZHE.Behandlungsbeginn` populated.
- **1.3.8.7**: `EHE.Abrechnungscode` must match `UNB.Leistungsbereich` per 8.1.14 (`21`–`29`, `71`–`74` for sector `B`).
- **1.3.8.8**: Assigned tariff area check on digits 1–2 of `EHE.Tarifkennzeichen` (flagging unassigned ranges `26`–`49` / `76`–`89`).
- **1.3.13.8**: `GES.Status` key validation per 8.1.6.
- **1.3.14.1 – 1.3.14.4**: Full `SKZ` approval segment content checks (`rules/level3/skz_content_rule.py`) including `B2` sector alignment.

---

## 3. Open Items from Part 2

Carried forward to [docs/roadmap.md](roadmap.md):

1. Plain-text lookup for `ZHE` therapy frequency (`1`–`9`), left unlabelled in Annex 3.
2. External country codes (Annex 8 to DEÜV).
3. Service-sector `VKZ` filtering (`10` physiotherapy vs. empty `ZHE.Heilmittel-Bereich` handling).
4. Optional support-hotline payer-response inspection using Annex 3 Section 8.1.9 (*Schlüssel Prüfvermerk*: `01`–`05`).
