# Shared codes for Abhilekh and Aangan

One list of codes that both apps read, so a word never needs translating between them.

- **Abhilekh** (the patient's record) keeps every paper exactly as written. It uses these codes only for what the patient tells (for example the medicines they take) and, when a person confirms a match, to group the same test from different labs. It never changes what a paper says.
- **Aangan** (the clinic's record) saves the codes assigned to the form version used for a visit.

## Files

| File | What it holds |
|---|---|
| `../register/dictionary/concepts.csv` | The question IDs, labels, types, units, and answer choices. The tables below supply standard codes. |
| `labs.csv` | The lab tests: code, names in English and Nepali, the unit the Register stores, LOINC, and the names labs print. |
| `vitals.csv` | LOINC for the installed vital questions, including separate codes for systolic and diastolic pressure. Waist is circumference at the navel measured with a tape. |
| `conditions.csv` | Aangan’s health-problem answer labels and their WHO ICD-10 codes. A blank means there is no bundled mapping for that answer. |
| `exchange/zentrust.exchange.v1.schema.json` | The message format the two apps pass to each other. Built on `abhilekh.export.v1`. |
| `examples/` | Invented SAMPLE messages. No real person. |
| `tools/check.py` | Checks the lists and validates the examples against the schema. |

## Rules

- A code, once published, is never reused for another meaning. A replaced code points to its successor (`replaced_by`).
- The receiving app keeps every message exactly as it came, then maps it. Nothing is overwritten.
- No interpretation: no ranges, flags or advice live here.
- Abhilekh reads these files from this repository at a pinned version tag.

## Status

The lab defaults are the shared codes already in `labs.csv`. The lab mappings and Nepali names there are a first draft and need review.
The clinic owner can set or clear a code in Question settings. Earlier visits retain the codes they were saved with.

    python codes/tools/check.py

## Sources and terms

- **LOINC.** The lab and vital identifiers are from the [Regenstrief Institute LOINC catalogue](https://loinc.org/).
  The [LOINC license](https://loinc.org/license) allows product use with its attribution notice. See the root README and About Aangan for the notice.
- **ICD-10 (2019) © World Health Organization.** The mappings use identifiers checked in the
  [WHO ICD-10 browser](https://icd.who.int/browse10/2019/en) and Aangan’s own answer labels. They do not include the WHO
  catalogue or descriptions. [WHO’s permissions page](https://www.who.int/about/policies/publishing/copyright) distinguishes
  its general reproduction terms from the CC BY-ND 3.0 IGO terms for classifications on the ICD-11 platform.
  Confirm with WHO that this ICD-10 mapping may be redistributed.
- **CIEL.** [OpenMRS documents a subscription through Open Concept Lab](https://openmrs.atlassian.net/wiki/spaces/docs/pages/25470028/Getting+and+Using+the+CIEL+Concept+Dictionary) and mappings to third-party terminologies.
  The documentation does not establish permission to redistribute those mappings in Aangan. This release contains no CIEL data.
  SNOMED remains empty pending licence clarity for Nepal.
