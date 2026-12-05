# Aangan (आँगन)

The clinic's side of a pair of apps. **Abhilekh (अभिलेख)** is the patient's record on their phone;
**Aangan** is the courtyard where the clinic sits with the patient and looks at their whole life together.

Aangan is a patient register with one universal search box. It runs on the clinic PC and works fully offline.
It reads the clinic's patient workbooks (.xls/.xlsx), patient photos and lab
report PDFs, and shows everything recorded about a patient on one page.

**No patient data ever goes into this repository.**
The repo holds code and made-up test patients only; a test fails if any
spreadsheet, PDF, image or database file is committed.

## Start (Windows)

1. Download or clone this folder (github.com/zentrust-inc/aangan) onto the clinic PC.
2. Double-click **Start Aangan.bat**.
   - The first start sets up the Python packages and imports both folders.
   - Later starts ask whether to re-read the folders, then open Aangan
     in your browser at `http://127.0.0.1:8765/` (only this PC can open it).
3. Folders are set in `config.ini` (created from `config.example.ini`):
   patients `F:\Mero Kagaz\Health Data Patients`, labs `F:\Mero Kagaz\Blood Reports`,
   register data `F:\Mero Kagaz\Register`.

The import report is saved as `import-report.txt` in the register data folder.
While the register is open it copies `register.db` once a day into
`backups` inside that folder (the last 30 are kept), and also into
`backup_dir` if you set one in `config.ini`.

## Changing the forms (superadmin)

Tap **Forms** at the top of the page. The first time, set a superadmin PIN
(6 to 12 digits); after that the PIN opens the Forms screen for 30 minutes.
There you can make new forms, add, remove and reorder sections, add questions
(text, long text, number, choice, date), and change the English and Nepali
wording and the answer choices.

- Every save is a new version in `register.db`; earlier versions can be put back.
  `forms.csv` and `concepts.csv` are never written, so updating the app keeps your changes.
- Nothing is deleted: a question you take off is retired, so old visits still show
  it, and a choice you take off still counts on the visits that used it.
- Forgot the PIN? In this folder run `python -m register reset-pin`, then set a new one.

## What it does (v1)

- **Universal search**: name, any part of a phone number, address, referred by,
  accompanied by, profession, family history, every line of the History note,
  every other text cell, text box and comment in the workbook, and the text of
  linked lab PDFs. Every word must match; spelling variants
  (Shrestha/Shresta) and Nepali letters (कालीमाटी → Kalimati) match too.
- **Patient page**: photo, details, lab values by visit (blank stays blank, no
  colours or labels), History note, linked lab PDFs, source files.
- **Importer**: reads all four workbook layouts by row label; merges files with
  the same name + phone; anything uncertain (possible duplicates, unlinked
  photos or PDFs) goes on a review list instead of being guessed.
- **Photos inside workbooks** (`register/embedded_photos.py`): the photo pasted
  on the Health Data sheet (.xls blip store or .xlsx media) is shown first and
  cut out of the workbook when the page asks for it (no copies). A picture in
  the workbooks of 3+ patients is treated as part of the template. Tap the photo
  for full size.
- **Visit years**: visit columns are filled left to right; when they are out of
  order because Excel added the wrong year to a typed "23-Sep", as few years as
  possible are changed to put them in order (noted under Sources).
- **Signs and situations, yearly check** (dictionary v0.5): the 66 signs are
  61 now; five pairs were merged (the second of each keeps its wording on old
  visits but is off the form, `replaced_by` in concepts.csv). The yearly check
  adds 10 Yes / Sometimes / No questions (3 before the yearly sentence, 5 life
  strain, 2 supports). Every sign and question has one of seven dimensions (environmental skipped);
  a visit shows them grouped by dimension.
- **Medicine checks**: strengths in the DDA list that cannot be right are fixed
  or left out when the list is loaded (`dictionary.check_strengths`): a lost
  decimal point (glimepiride "10 mg" where most makers list 1 mg) is divided by
  ten, a strength above the largest tablet made is left out, and a
  combination's single DDA number is not shown; the DDA value stays in the
  note. In History notes, a dated line such as "No medications" or
  "discontinued all medications" stops every medicine written above it ("no
  sugar medication" only the diabetes ones). A name written before a strength
  that is not on the clinic list ("Amlong 5 mg") is looked up in the DDA list
  (brand or generic, class from the ATC code); names on neither list are shown
  as "name not found".
- **Criteria for health restoration** (`register/criteria.py`): the sheet's
  right-hand table worked out for every visit with the sheet's formulas and its
  Ideal column; VAI uses the published formula and eGFR CKD-EPI 2021.
- **Story so far** (`register/story.py`): top of the patient page, one row per
  long-term condition (diabetes, blood pressure, thyroid, cholesterol, blood
  thinner, plus any typed): known since, first medicine and when it started,
  what changed, taking now. Old patients: read from the lines written before
  the first dated line of the History note ("Sitamet SR - BD - 24 yr" → about
  first visit minus 24 years, shown with the line) and "Duration of T2D".
  History lines dated without a year ("26 June") get the year carried on from
  the last full date or the first visit. *Correct* saves only what was changed
  (form "story"; not counted as a visit); typed values win.
- **Lab PDF values** (`register/lab_reader.py`): values printed in linked lab
  PDFs (both common report layouts) fill the gaps in the values table at the
  sample-collected date, underlined and linked to their PDF. A value Excel
  already has for that test within 3 days wins; the PDF value is only compared,
  and big differences go on the review list. A value whose unit does not fit
  the test is left unread rather than guessed. The lab's printed flag is not
  shown.
- Source files are only read, never changed.

## Entering patients and visits

- **+** (next to the search box) opens the first-visit form, built from the
  Zen Wellbeing Assessment. Tap a sign: mild → moderate → strong → off.
  Short lists are tap buttons; dates can be typed in AD or BS.
- **Address**: Province → District → Municipality → Ward dropdowns (all 753
  local levels, English and Nepali, from
  [local-states-nepal](https://github.com/sagautam5/local-states-nepal), MIT),
  or type a few letters in *Find place*. Tole suggestions come from the
  clinic's own records.
- **Medicines** (Bahmni-style drug orders): medicine (clinic list, then
  generic + strength + form, then brands from the DDA register), dose pattern
  like `1-0-1-0-0`, unit, how often, with food, route, what for, start, how
  long, stop + reason. One-tap favourites are learnt from use. A follow-up
  carries over *Medicines now*; change what changed, press **Stop** for what
  stopped. Allergies are recorded as the patient tells them.
- **Old patients**: every medicine named in the Excel History note is put in
  the same categories (generic, class, intent, ATC) with its dose, date and
  stopped/reduced wording, under *Medicines over time*.
- **Papers**: *+ Add document* on a patient page takes photos or PDFs (several
  pages = one paper). *Replace* keeps the old copy; *Remove* hides with a
  reason. Files are kept in `documents` inside the register data folder and
  copied with the backups.
- On a patient page, **+ New visit** opens the follow-up form (only vitals,
  signs, allergies and medicines open; the rest one tap away). **Edit** keeps
  the old value under *Corrections*; nothing is ever deleted.
- Every patient gets a permanent clinic number (Z-00001…), shown and searchable.
- Search tabs (All, Patient, Diagnosis, Medication, Symptoms, Lab test, Notes)
  narrow results using the concept dictionary in `register/dictionary/`.
- Entries and papers live in the register data folder and survive re-reading
  the Excel folders.

## Development

```
pip install -r requirements.txt pytest reportlab
python -m pytest -q tests
```
Tests build a made-up clinic (all four layouts, text boxes, comments, photos,
PDFs). With LibreOffice installed they also run against `.xls` files.
