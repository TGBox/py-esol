# § 302 SGB V & ESOL Domain Glossary

This glossary translates and explains the official German statutory healthcare billing acronyms preserved in `py-esol` so non-German-speaking engineers and contributors can navigate the codebase quickly.

---

## Legal & Process Terms

| Term | Full German Expansion | English Meaning |
|---|---|---|
| **SGB V** | *Sozialgesetzbuch Fünftes Buch* | German Social Code, Book V (governs statutory health insurance). |
| **§ 302 SGB V** | *Paragraph 302 SGB V* | Statutory mandate requiring non-physician providers (*Sonstige Leistungserbringer*, e.g. physiotherapists, occupational therapists, speech therapists) to bill electronically. |
| **Anlage 1 / TP5** | *Technische Anlage 1, Teilprüfung 5* | GKV-Spitzenverband Technical Specification Annex 1 (Version 21 in this repo) defining EDIFACT structure and Test Part 5 validation rules. |
| **Anlage 3** | *Schlüsselverzeichnisse (Anlage 3)* | Official code lists referenced by Annex 1 fields (invoice kinds, co-payment flags, remedy codes, approval types, etc.). |
| **ESOL** | *Elektronische Abrechnung Sonstige Leistungserbringer* | Physical EDIFACT payload filename prefix (e.g. `ESOL0325`) containing billing messages. |
| **AUF** | *Auftragsdatei (`.auf`)* | Fixed-length companion transmission control file accompanying an ESOL payload (sender/recipient IK, byte lengths, logical filename). |
| **TA1** | *Technische Anlage 1* | Short reference to Technical Annex 1; sometimes appears in older naming alongside `V21`. |
| **Muster 13** | *Verordnungsvordruck Muster 13* | Standardized German paper/digital prescription form for remedies (*Heilmittelverordnung* — physical, occupational, speech therapy, podiatry, nutrition). |
| **Begleitzettel** | *Urbeleg-Begleitzettel* | Physical cover sheet (generated as PDF) sent together with paper prescriptions to the insurer's scanning/receiving center. |
| **Beleg / Belegnummer** | *Abrechnungsbeleg / Belegnummer* | An individual prescription claim (`INV` block) and its unique receipt/claim reference number within a billing run. |

---

## Billing Identifiers & Classification Codes

| Term | Expansion | English Meaning |
|---|---|---|
| **IK** | *Institutionskennzeichen* | 9-digit institution identifier assigned to every healthcare provider, payer/insurer (*Kostenträger*), and data receiving center (*Datenannahmestelle*). |
| **BSNR** | *Betriebsstättennummer* | 9-digit identifier of the prescribing medical practice site. |
| **LANR** | *Lebenslange Arztnummer* | 9-digit lifelong physician identifier of the prescribing doctor. |
| **KVNR** | *Krankenversichertennummer* | Standardized 10-character alphanumeric health insurance member ID (e.g. `A123456789`). |
| **VKZ / VK** | *Verarbeitungskennzeichen* | Processing indicator in `FKT`: `01` normal invoice, `02` follow-up claim (*Nachforderung*), `03` co-payment reclaim (*Zuzahlungsforderung*), `04` corrective invoice (*Korrekturrechnung*), `10` blank prescription resumption (*Wiederaufnahme Blankoverordnung*). |
| **Leistungsbereich** | *Leistungsbereich / Sammelgruppenschlüssel* | Service sector code in `UNB` (e.g. `B` = *Heilmittel* / Allied Health Remedies). |
| **Sammelrechnung / Einzelrechnung** | *Rechnungsart (REC)* | Batch collective invoice covering multiple prescriptions vs. single-prescription invoice. |
| **Zuzahlungskennzeichen** | *Schlüssel Zuzahlung (ZHE)* | Co-payment status flag (`0` none, `1` exempt, `2` unpaid despite request, `3` co-payment required, `4` required→exempt, `5` exempt→required). |
| **Tarifkennzeichen** | *Tarifbereich + Sondertarif* | 5-digit rate code on `EHE` positions (`AA` region/payer group + `SSS` special rate agreement, e.g. `26501` or `26` + `00501`). |
| **Heilmittel** | *Heilmittelkatalog / GKV-HMP* | Remedies prescribed on Muster 13 (physiotherapy, ergotherapy, logopedics, podiatry, nutritional therapy) priced under § 125 / § 125a SGB V. |
| **Diagnosegruppe / ICD-10** | *Indikationsschlüssel / ICD-10-GM* | Clinical remedy indication key (e.g. `WS2`, `EX1`, `SB1`) and primary ICD-10 diagnosis code (`DIA` segment). |
| **Blankoverordnung** | *Blankoverordnung (§ 125a SGB V)* | Extended therapist-directed prescription model with specialized 15-minute time-interval items and `VKZ 10` resumption support. |

---

## EDIFACT Segment Structure (`SLGA` & `SLLA`)

An ESOL transmission wraps messages inside a `UNB`..`UNZ` interchange envelope containing one or more **SLGA** summary messages followed by **SLLA** detailed prescription messages:

| Segment | Message | Meaning |
|---|---|---|
| `UNB` / `UNZ` | Envelope | Interchange header & trailer (sender IK, recipient IK, service sector `Leistungsbereich`, control reference). |
| `UNH` / `UNT` | Any message | EDIFACT message header (`SLGA` or `SLLA`, version `21`) and message trailer with segment count. |
| `FKT` | `SLGA` / `SLLA` | Function & processing indicator (`VKZ`), invoice/insurer/provider IKs. |
| `REC` | `SLGA` / `SLLA` | Invoice number (*Rechnungsnummer*), invoice date, invoice type (*Rechnungsart*). |
| `UST` / `SKO` | `SLGA` | VAT summary (*Umsatzsteuer*) and discounts (*Skonto*), if applicable. |
| `GES` | `SLGA` | Grand & status-grouped totals (`00` overall, `11` members, `31` dependents, `51` retirees): invoice net, gross, co-payment. |
| `NAM` | `SLGA` | Sender contact name, phone, and e-mail address. |
| `INV` | `SLLA` block | Starts one prescription claim (`Beleg`): insured ID, insured status, invoice kind, `Belegnummer`, special receipt flag (`Beleginformation`). |
| `URI` | `SLLA` block | Original invoice/claim back-reference required for `VKZ` `02`, `03`, `04`, and `10`. |
| `NAD` | `SLLA` block | Patient name, date of birth, and postal address. |
| `IMG` / `EVO` | `SLLA` block | Image attachment metadata (`IMG`) or e-prescription reference (`EVO` with 22–256 char `eVO-ID`). |
| `EHE` | `SLLA` block | Individual billed service item (*Einzelposition Heilmittel*): tariff code, item code, quantity, unit gross, service date, co-payment. |
| `TXT` / `MWS` | `SLLA` block | Free-text note and VAT line attached to an `EHE` item. |
| `ZHE` | `SLLA` block | Prescription header details: `BSNR`, `LANR`, prescription date, co-payment code, diagnosis group, therapy frequency, accident/BVG flags. |
| `DIA` | `SLLA` block | Diagnosis details (`ICD-10` code + descriptive text). |
| `SKZ` | `SLLA` block | Payer pre-approval (*Kostenzusage / Genehmigung*) metadata. |
| `BES` | `SLLA` block | Per-claim financial totals (used for `VKZ 01`/`02`/`04`/`10`; mutually exclusive with `GZF`). |
| `GZF` | `SLLA` block | Per-claim co-payment reclaim summary (used exclusively for `VKZ 03`). |
