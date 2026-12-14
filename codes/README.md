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
- **ICD-10.** The optional fields start blank. The [WHO ICD-10 (2019) manual, PDF page 2](https://icd.who.int/browse10/Content/statichtml/ICD10Volume2_en_2019.pdf#page=2)
  says that mappings between ICD-10 and other terminologies require a separate written agreement from WHO.
- **ICD-11.** Optional too, and blank as shipped. Nepal's NP Core FHIR guide (np.core 1.0.0) requires an ICD-11 code on
  every health problem, so owners may enter one beside each choice. ICD-11 is © WHO under
  [CC BY-ND 3.0 IGO](https://creativecommons.org/licenses/by-nd/3.0/igo/); the
  [ICD-11 reference guide](https://icdcdn.who.int/icd11referenceguide/en/refguide.pdf) says mappings between ICD-11
  and other classifications need a separate written agreement from WHO. So Aangan never turns an ICD-10 code into an
  ICD-11 code: each is typed by the owner.
- **CIEL.** [OpenMRS documents a subscription through Open Concept Lab](https://openmrs.atlassian.net/wiki/spaces/docs/pages/25470028/Getting+and+Using+the+CIEL+Concept+Dictionary) and mappings to third-party terminologies.
  The documentation does not establish permission to redistribute those mappings in Aangan. This release contains no CIEL data.
  SNOMED remains empty pending licence clarity for Nepal.
