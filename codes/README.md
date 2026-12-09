# Shared codes for Abhilekh and Aangan

One list of codes that both apps read, so a word never needs translating between them.

- **Abhilekh** (the patient's record) keeps every paper exactly as written. It uses these codes only for what the patient tells (for example the medicines they take) and, when a person confirms a match, to group the same test from different labs. It never changes what a paper says.
- **Aangan** (the clinic's record) uses the codes for everything it stores.

## Files

| File | What it holds |
|---|---|
| `../register/dictionary/concepts.csv` | Every concept: id, class, ring, data type, unit, English and Nepali names, answers, SNOMED/LOINC where known. Edited directly (or in the Forms screen, which keeps its own versions). Kept in one place only. |
| `labs.csv` | The lab tests: code, names in English and Nepali, the unit the Register stores, LOINC, and the names labs print. |
| `exchange/zentrust.exchange.v1.schema.json` | The message format the two apps pass to each other. Built on `abhilekh.export.v1`. |
| `examples/` | Invented SAMPLE messages. No real person. |
| `tools/check.py` | Checks the lists and validates the examples against the schema. |

## Rules

- A code, once published, is never reused for another meaning. A replaced code points to its successor (`replaced_by`).
- The receiving app keeps every message exactly as it came, then maps it. Nothing is overwritten.
- No interpretation: no ranges, flags or advice live here.
- Abhilekh reads these files from this repository at a pinned version tag.

## Status

Draft v0.1. LOINC codes and Nepali names in `labs.csv` are a first draft and need a review.

    python codes/tools/check.py
