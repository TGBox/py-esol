# Example ESOL Files (`examples/`)

Anonymized, realistic sample files in **ESOL / EDIFACT (ISO-8859-1)** format illustrating common German § 302 SGB V *Heilmittel* (Allied Health Remedies) billing scenarios.

All personal identifiers (insured names, `KVNR`, doctors, practices) in these files are synthetic/anonymized and safe to share.

---

## Included Samples

| File | Scenario | Description |
|---|---|---|
| `muster13_physio_lumbago.esol` | Physiotherapy (*Physiotherapie*) | Single prescription claim (`ICD-10`, diagnosis group) for manual/physical therapy. |
| `muster13_ergo_befreit.esol` | Occupational Therapy (*Ergotherapie*) | Co-payment-exempt patient (`Zuzahlungskennzeichen = 1`). |
| `muster13_logopaedie.esol` | Speech Therapy (*Logopädie*) | Standard speech-therapy prescription billing structure. |
| `muster13_sammeldatei_mehrere_belege.esol` | Batch File (*Sammeldatei*) | Multi-claim `SLLA`/`SLGA` file containing multiple prescriptions (`Belege`) and status summaries. |

---

## Quick Try-Out

Run validation from the terminal:

```bash
uv run py-esol validate examples/muster13_physio_lumbago.esol --level=4 --warnings --lang en
```

Or open any file in the desktop GUI (`uv run py-esol`) to inspect the rendered **Muster 13** prescription sheet, recipe tree, and dashboard KPIs.
