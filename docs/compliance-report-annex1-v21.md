# Compliance Audit Report: Technical Annex 1 (TP5 V21) & Annex 3 (§ 302 SGB V)

> **Historical Note:** This report documents the systematic compliance audits conducted against the GKV-Spitzenverband *Technische Anlage 1* and *Anlage 3* (Version 21). Module names in the text preserve the layout at the time of the audit, with updated `src/py_esol/` package paths noted where modules moved during the codebase overhaul (e.g., `core/correction.py`, `core/context.py`, `core/validator.py`, `core/code_lists.py`, `core/prescription.py`, `tests/test_annex1_compliance.py`, `tests/test_annex3_keys.py`).

---

# Part 1: Compliance Audit Against Technical Annex 1 (TP5 V21)

Basis: *Technische Anlage 1 zu den Richtlinien nach § 302 SGB V*, GKV-Spitzenverband, Version 21, dated 2025-02-17, effective 2025-10-01, 176 pages (`Anlage_1_TP5_V21_20250217.pdf`).

Audit date: 2026-09-08.

---

## 1. Methodology and Coverage

The annex was not compared by reading alone. Its segment tables were extracted into structured data and compared field by field against `schema/schema.py` (now `src/py_esol/schema/schema.py`). The reason is reliability: with 57 segments of up to 18 fields each, a human reviewer reliably misses something, a table column does not.

The extraction scripts (`parse_anlage.py`, `diff_schema.py`) still live outside the repository (see Section 6), so the comparison can be repeated when Version 22 is published.

| Annex Chapter | Content | Check |
|---|---|---|
| 5.1 | General rules, control characters, length counting | Read manually, paragraphs (1)–(11) |
| 5.2 / 5.3 | File structure and presentation, invoice kinds 1–3 | Read manually |
| 5.4 | File layout `UNB`/`UNH`/`UNT`/`UNZ` | Compared automatically |
| 5.5.2 | `SLGA` (`FKT`, `REC`, `UST`, `SKO`, `GES`, `NAM`) | Compared automatically |
| 5.5.3.1 | `SLLA` base segments (`FKT`, `REC`, `INV`, `URI`, `NAD`, `IMG`, `EVO`) | Compared automatically |
| 5.5.3.3 | `SLLA` sector `B` *Heilmittel* (`EHE`, `TXT`, `MWS`, `ZHE`, `DIA`, `SKZ`, `BES`, `GZF`) | Compared automatically |
| 6 | Error procedure, validation levels 1–4 | Read manually |
| 7 | Correction procedure, `VKZ` 02/03/04/10 | Read manually |
| 5.5.3.2, 5.5.3.4 – 5.5.3.13 | Service sectors `A`, `C`–`S` | **Not completed**, see Section 5 |

---

## 2. Result of the Field Descriptions

**25 segments, 0 deviations.**

For every field the audit compared the number of digits, decimal places, field type (`AN`/`N`), and field kind (mandatory `M` / conditional `K`). Across `UNB`, `UNH`, `UNT`, `UNZ`, `FKT`, `REC`, `UST`, `SKO`, `GES`, `NAM`, `INV`, `URI`, `NAD`, `IMG`, `EVO`, `EHE`, `TXT`, `MWS`, `ZHE`, `DIA`, `SKZ`, `BES`, and `GZF`, the schema matches the annex in every single field, including the composite fields (`EHE.Leistungserbringergruppe`, `REC.Rechnungsnummer`, `UNH.Nachrichtenkennung`, `UNB.Datum/Uhrzeit`) and the deprecated field `ZHE.Behandlungsbeginn`.

The field descriptions are therefore the most reliable part of the program. All findings concern the validation rules, not the schema.

`tests/test_annex1_compliance.py` (originally `tests/test_anlage1_konformitaet.py`) transcribes the annex tables for `ZHE`, `BES`, and `GZF` and pins the comparison so it cannot regress unnoticed.

The tests run on `tests/fixtures/valid_esol_smoke` and change exactly one spot per test. The first version used `testdata/in/ESOL0001`, which worked locally but not in CI: `testdata/` contains real billing files and is not part of the repository. Where that directory exists, an additional cross-check per test file confirms that none of the tightened rules fires on real data; in CI it is skipped.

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

The 62 automated differences in sectors `A` and `C`–`S` were **not verified manually**, unlike chapters 5.4, 5.5.2, 5.5.3.1, and 5.5.3.3, so some of them may be artifacts of the table extraction. They are therefore not reported as findings. Annex 3 key values were only checked as references in Part 1 and are audited in Part 2.

---

## 6. Changed Files (Part 1)

Paths in parentheses are the current locations after the `src/py_esol/` migration.

| File | Change |
|---|---|
| `validation_context.py` (`core/context.py`) | Parameter order of `create_validation_error`, the core of the fix |
| `rules/level2/segment_order_rule.py` | New rule 1.2.1.6 (segment occurrence) |
| `rules/level2/field_presence_rule.py` | New rule 1.2.2.8 (surplus fields) |
| `rules/level2/field_length_rule.py` | Minimum length check |
| `rules/level3/gzf_content_rule.py` | 1.3.12.3 only fires for co-payment indicator `"0"` |
| `schema/schema.py` | `minLen: 22` for `EVO.eVO-ID` |
| `tools/generate_correction.py` (`core/correction.py`) | Indicator `"1"` no longer excludes records; `"1"`/`"5"` are preserved |
| `tests/test_anlage1_konformitaet.py` (`tests/test_annex1_compliance.py`) | **New**, 18 tests against the annex |
| `tests/test_vk02_correction.py` | Tests for indicator `"1"` updated; two incomplete templates completed |
| `tests/test_generate_correction.py` | One indicator test updated |

Test run at the time: **318 passed, 0 failed** (6 skipped).

Recommendation: move the annex extraction scripts into the repository (for example under `src/py_esol/tools/annex1/`). With them, the next version change of the Technical Annex is a matter of minutes instead of a day.

---

# Part 2: Compliance Audit Against Annex 3 (Code Lists)

Basis: *Schlüsselverzeichnisse — Anlage 3 zu den Richtlinien nach § 302 SGB V*, GKV-Spitzenverband, Version 21 (dated 2025-09-19, effective 2025-10-01, 58 pages).

Annex 1 refers to Annex 3 for every key value, so Part 1 could only record those references, not check them. Part 2 closes that gap.

## 1. Methodology and Coverage Matrix

First, the fields of the segments processed by `py-esol` that refer to a section of Annex 3 were extracted automatically from Annex 1. Exactly those sections were then read and compared with the code lists and the validation rules.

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

Not covered because they apply to other sectors: 8.1.10 (medical aids), 8.1.13 (co-payment kind, medical aids), 8.1.15 (place of use, medical aids), 8.1.16 (child's date of birth, midwifery), 8.1.19 (substitute employee number, intensive care), 8.2.2–8.2.14, 8.3, and 8.4. Also not covered: 8.1.1 (insured status on the health insurance card, unused since 2014-10-01) and 8.1.8 (dropped as of TA 3 Version 16).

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
- **1.3.14.1 – 1.3.14.4**: Full `SKZ` approval segment content checks (`rules/level3/skz_content_rule.py`): approval indicator, approval date, and approval kind against 8.1.17, including the check that its first character matches the service sector. For *Heilmittel* only **`B2`** is assigned; `B1` is listed as unassigned. None of the 53 real-world files contains an `SKZ` segment, so the rule only fires once a cost approval is transmitted.

---

## 3. Open Items from Part 2

Carried forward to [docs/roadmap.md](roadmap.md):

1. **Therapy frequency (`ZHE`, field 17).** Annex 3 has no key for it. Annex 1 only says how the value is formed: for a frequency range the highest value (`"1-3"` → `3`), and `"0"` for podiatry, nutritional therapy, or prescriptions without a frequency. What `1` to `9` mean in plain text is not defined there, so the list stays empty and the UI shows "no plain text stored" until the meaning is confirmed.
2. **Country codes (8.5).** The annex refers to *Anlage 8 zum Gemeinsamen Rundschreiben DEÜV* on gkv-datenaustausch.de, which is where the country files come from.
3. **Processing indicators per service sector (Part 1, § 4.3).** Annex 3 Section 8.1.7 explicitly refers back: "The applicability of the key values (except '01') follows from the table in Annex 1, Section 7.1." Observation: in all 140 `ZHE` segments of the real-world files, the field `Heilmittel-Bereich` contains `"1"` (physiotherapy). `VKZ 10` is therefore valid for those files, and a check is feasible once the behavior for an empty field is agreed.
4. **Audit remark key (8.1.9, *Schlüssel Prüfvermerk*).** Applies to the payer's response to the provider (`01` paid, `02` rejected, `03` corrected, `04` reduced, `05` under review), not to the billing file. As a code list it would help the support hotline when reading payer responses.

## 4. Changed Files (Part 2)

| File | Change |
|---|---|
| `data/codelisten.json` | Seven lists filled or corrected, sources documented per list |
| `codelisten.py` (`core/code_lists.py`) | `special_tariff_area()` (then `sondertarif_bereich()`): ranges of digits 3–5 per 8.1.5.2 |
| `verordnung.py` (`core/prescription.py`) | Special tariff text now derived from these ranges |
| `rules/level3/content_helper.py` | `summary_status()` (then `summenstatus()`) per 8.1.6 |
| `rules/level3/zhe_content_rule.py` | Co-payment `0`–`5`, prescription kind against 8.1.12, three new checks, warning for `Behandlungsbeginn` |
| `rules/level3/ehe_content_rule.py` | Item number exactly 5 digits, billing code against 8.1.14, tariff area against 8.1.5.2 |
| `rules/level3/inv_content_rule.py` | Receipt information `0`–`2` |
| `rules/level3/ges_content_rule.py` | Summary status per 8.1.6, reconciliation per status row (1.3.13.7), key check (1.3.13.8) |
| `rules/level3/skz_content_rule.py` | **New**, content checks for the `SKZ` segment |
| `esol_validator.py` (`core/validator.py`) | `SKZ` rule registered |
| `tools/generate_correction.py` (`core/correction.py`) | Summary status derived from the insured status instead of the original's `GES` rows |
| `tests/test_anlage3_schluessel.py` (`tests/test_annex3_keys.py`) | **New**, 19 tests against the code lists |
| `tests/anlage_basis.py` (`tests/annex_base.py`) | **New**, shared helpers of both audit test modules |
| `tests/test_verordnung.py` (`tests/test_prescription.py`) | Tests adapted to the filled lists |

Test run at the time: **318 passed, 0 failed** (6 skipped). All 53 files in `testdata/in/` still reported exactly the same 7 errors as before the audit (1.2.3.1 in `ESOL0167`, `ESOL0305`, `ESOL0325`), so none of the new checks produced a false positive on real data.
