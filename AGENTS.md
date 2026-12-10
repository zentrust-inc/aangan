# AGENTS.md: how to keep building Aangan (handover from Claude to Codex, 10 Dec 2026)

You are taking over the build of **Aangan**, now called **Abhilekh for clinics and doctors**. Build each next part as
if you had built everything so far. This file holds the rules, the way of working, where things are, and the next
parts in order, with enough detail to start. Read it all before the first change.

## 1. What Aangan is

- **A clinic register** for a clinic or a solo doctor in Nepal. It runs **fully offline** on the clinic PC: Python,
  SQLite and a browser page at `http://127.0.0.1:8765/`, started by `Start Aangan.bat`.
- **The pair:** Abhilekh (a separate repo, `zentrust-inc/abhilekh`) is the patient's record on their phone. Aangan is
  the clinic's side.
- **Open source** under AGPL-3.0. Anyone may run it from this repo.
- **Live demo:** `clinic.abhilekh.org`. Cloudflare builds it from `main` (`wrangler.jsonc`, `tools/demo_build.mjs`).
  The demo runs this repo's own Python in the visitor's browser (Pyodide). Its made-up clinic is in
  `register/demo.py`; its four role accounts are in `register/static/demo/accounts.js`.
- **The phone copy:** `clinic.abhilekh.org` also serves a read-and-queue copy for the clinic's phones, made from a
  locked Sync to Google Drive (`register/mirror.py`, `register/static/sw.js`, `register/static/remote/`).

**Owner:** Dr. Mritunjaya Shrestha. He reviews and merges every pull request. He does not do manual steps. If
something truly needs him (a sign-in, a decision), ask for exactly that one thing.

## 2. Rules that never bend

1. **Record and show, never advise.** Show values, units and answers exactly as recorded. Never add:
   - interpretation or words about what a value means
   - normal ranges, or high/low flags
   - alarms, scores, averages, or suggestions

   The one exception is a warning range the owner set on a question. It shows at entry only and is never printed.
   Reports show counts and recorded values only, until Dr. Shrestha decides otherwise.
2. **No real patient data in the repository**: no names, photos or results. Tests and the demo use made-up people
   only, and every made-up paper is stamped `SAMPLE · नमूना`. `tests/test_repo.py` fails if a spreadsheet, PDF, image
   or database file is committed, or if a clinic's name appears in the code.
3. **Old visits are untouchable.** Editing a form never rewrites or hides what an earlier visit saved. Each visit
   keeps its own form version (`encounters.form_schema`).
4. **Nothing is deleted, only voided or retired.** A void keeps who, when and why. The audit trail is
   `clinic_audit`, written with `accounts.audit`.
5. **Offline first.** The clinic PC never needs the internet to work. Nothing is sent anywhere except the clinic's
   own locked Sync to its own Google Drive.
6. **Nepal first:**
   - English and Nepali labels side by side
   - Bikram Sambat dates (`register/bs.py`; on screen `fmtBS`, `toBS`, `toAD`)
   - the DDA medicine list
   - Nepali places (`places.csv`)
7. **Roles:**

   | Role | Can do |
   |---|---|
   | Owner | Everything, including Forms, accounts, Sync and the CSV download |
   | Doctor | Clinical writing, signing notes, Reports |
   | Staff | Registering patients, vitals, lab reports and papers; other forms only if the owner allows (B3) |
   | Read-only | Reading only |

   The server has the last word: `_authorize` in `register/server.py`, and `accounts.may_fill`/`can_save`. The
   screens only hide what the server refuses. The demo mirrors the same rules in `DEMO_REFUSE`.
8. **The owner decides what forms ask.** Clinic-specific content never ships. Only the usual Bahmni-style forms ship
   (`register/dictionary/forms.csv` and `templates/`).
9. **Never commit secrets.** That includes `google-client.json`, keys and `config.ini`.

## 3. Way of working

- **One phase = one branch = one pull request.** Name the branch after the phase, for example `b7-concept-codes`.
  Never push to `main`. Dr. Shrestha merges.
- **Plan the PR as the specialist.** Make the design decisions yourself and state them in the PR. Stop and ask only
  where section 6 says a decision is his.
- **Tests:**
  - Setup: `pip install -r requirements.txt -r requirements-dev.txt` and `pip install playwright`. Browser tests use
    a system Chrome or Chromium (`tests/test_webapp.py` skips if there is none).
  - Run: `python -m pytest -q`. All must pass, **three runs in a row**.
  - Add tests for every phase: unit tests, plus one browser test that walks the new screen as the right role.
    Baseline on 10 Dec 2026: 105 tests on branch `b4-reports`.
- **Check in a real browser** before opening the PR:
  - Use Playwright on a made-up clinic (`tests/fixtures.py`, `seed_clinic`), with accounts switched on
    (`make_handler(..., require_accounts=True)`).
  - Look at screenshots at PC width and at phone width (390 px).
  - Check the demo too: `npm ci && node tools/demo_build.mjs`, serve `register/static`, open `/demo/`, and sign in
    as `doctor`/`demo` or `owner`/`demo`.
- **After a merge,** check the Cloudflare build: clinic.abhilekh.org must serve the new files. A one-off 404 just
  after a deploy has been seen before; try again.
- **New static files:**
  - add a `<script>` tag in `register/static/index.html`
  - add the file to the cache list in `register/static/sw.js`
  - new Python files in `register/` are picked up by the demo build automatically
- **Writing for Dr. Shrestha** (PR bodies, messages): plain English, short sentences, no jargon. Lead with what the
  clinic gets. Then add:
  - **Checked:** tests and what you saw in the browser
  - **Not checked:** always including "a real Windows PC"
  - **Next:** one recommended step, not a menu
- **The status log:** Dr. Shrestha's status log is a Google Doc in Drive (Kakani-3 › ZenHealth APPS). Codex cannot
  reach it, so end every PR body with a section **"Status log entry"**: a dated paragraph covering what changed,
  where it lives, and what is next. It is copied into the Drive log later. The PRD ("PRD – Abhilekh for clinics and
  doctors (Aangan) v1.3") is in the same folder. Put PRD changes in the same section, as text to paste.
- **Commits** end with a `Co-Authored-By` line for the agent that wrote them.

## 4. Where things are

| Path | What |
|---|---|
| `register/db.py` | Schema. `encounters` and `entries` are the record. `patients`, `observations` and `search` are made from them by `entries.materialize`. |
| `register/entries.py` | Saving visits, voiding, signing, reading back, medicine timeline |
| `register/dictionary/` | `concepts.csv`, `forms.csv`, `medicines.csv`, `places.csv`, `calendar_bs.csv`, `templates/` (usual forms) |
| `register/builder.py`, `formdefs.py`, `static/form-builder.js` | The form builder (A1–A7): types, show-if, draft/publish, calculate and formula (`formula.py`), repeats, export/import (`aangan.form.v1`) |
| `register/accounts.py`, `static/clinic-accounts.js` | Accounts, roles, sessions, audit |
| `register/server.py` | Every route (`do_GET`, `do_POST`, `_authorize`). `READ_API` is what the phone copy gets at Sync. |
| `register/reports.py`, `static/reports.js` | B4 Reports |
| `static/visit-page.js` | B1 printed visit page |
| `register/demo.py`, `static/demo/` | The live demo |
| `register/mirror.py`, `outbox.py`, `static/sw.js`, `static/remote/` | Sync and the phone copy |
| `codes/` | Codes shared with Abhilekh: `labs.csv` with LOINC, the exchange format `zentrust.exchange.v1` |
| `tests/` | `fixtures.py` (made-up clinic); `test_webapp.py` (browser); one test file per area |

## 5. State on 10 Dec 2026

- **Part A (form builder, accounts, usual forms):** A0–A7 done and merged.
- **B1** (printed visit page): merged and live.
- **B3** (who fills each form): merged (PR #10).
- **B4** (Reports): PR #11, waiting for review. If changes are asked, make them on branch `b4-reports`. Once it is
  merged, check the live build.

## 6. The next parts, in order

### B7. Concept codes (do this next)

**Goal:** questions and answers carry standard codes, so the clinic's data stays portable. This is not FHIR work.
Codes are never shown as advice.

**Codes:**
- **LOINC** for lab and vital questions.
- **ICD-10** is optional for health-problem answers (the `condition` answers list). The owner enters the codes.
- **CIEL** only where its terms allow (check them, and say what you found).
- **SNOMED: none.** Leave its column empty. The licence is unclear for Nepal.

**Build:**
- **One source per code.** Lab LOINC codes already live in `codes/labs.csv`, which Abhilekh shares. Read them from
  there instead of copying them into `concepts.csv`.
  - Add vitals (weight, height, waist, BP, pulse, SpO2, temperature, respiratory rate) to that file, or to a sibling
    file `codes/vitals.csv`.
  - Leave ICD-10 defaults blank. WHO requires a separate written agreement for mappings to other terminologies.
    The licence notes are in `codes/README.md`.
  - Ask before adding any code you are not sure of; never guess one.
- **In the form builder:** the owner can see each question's code, and set or clear it, in Question settings (an
  optional "Code (LOINC)" field) and on each answer of a choice question (optional "ICD-10"). A code is saved with
  the form version like any other change, travels with export/import (`aangan.form.v1`), and is audited.
- **Check the format:** LOINC is `\d{1,7}-\d`; ICD-10 is a letter, two digits, then an optional `.` and up to two
  more characters. Refuse anything else in plain words.
- **Reports CSV:** add a code column next to each condition and the measure.
- **The printed visit page shows no codes.** It is for the patient.
- **Tests:**
  - every lab/vital in the usual forms has a LOINC
  - all installed ICD-10 fields start blank, and a clinic owner can enter a code
  - formats are valid
  - codes survive export and import
  - an old visit keeps its codes after an edit
  - a browser test where the owner sets a code
- **Licence notes:**
  - LOINC needs its copyright notice in the README and the app's About text.
  - ICD-10 is WHO's. Keep the terms for mappings in `codes/README.md`.

### Cleanup PR (small, can be done any time)

- Remove the remaining clinic-specific items that no shipped form uses: the 61 signs (the Wheel), the yearly check,
  self-ratings, the food diary, the printed status sheet, and the "Reliable" lab default.
- Old visits must still display any answers they hold. Answers are never deleted.
- Remove the Excel import paths that only fed them.

### B5. Form library

- Clinics share forms. Each form file (`aangan.form.v1`, from Export) carries its author, licence (default CC BY 4.0)
  and a short description.
- Ship a `forms/library/` folder in this repo. Start it with the usual forms plus Family history, Habits checklist and
  Diabetes symptoms checklist.
- Add a Forms screen panel "Add from the library". It lists the files bundled with the app and imports one as a draft
  (import already exists in A6).
- No network fetch on the clinic PC. A newer library arrives with an app update.
- Show author and licence before import.

### B6. Symptom picker by body region

- A faster way to record symptoms: pick a body region, then tick symptoms. They are saved as a checklist answer on the
  visit.
- **Stop and ask** for the sourced symptom list per region before building the lists. Don't invent one. You can build
  the picker, with a placeholder list clearly stamped SAMPLE, while waiting.

### B9. Abhilekh sharing

- A patient shows a time-limited QR from Abhilekh, and Aangan opens what they shared, read-only, marked "Shared by
  the patient · from Abhilekh".
- The format is `codes/exchange` (`zentrust.exchange.v1`).
- The patient controls every share. Aangan never stores more than the patient shared. It asks the doctor before
  saving any of it into the clinic record, and records it as "told by / shared by the patient".
- Needs the Abhilekh side. Read `zentrust-inc/abhilekh` first, and keep both sides on the same format version.

### B8. SMS reminders

- Follow-up reminders.
- **Stop and ask:** the clinic PC is offline, so sending needs a decision on how (the phone copy, or the clinic's own
  SMS account), and Dr. Shrestha's Akash SMS details. Use as few SMS as possible.

### B10. Medicine information panel

- Optional, and only from a source with clear terms (not UpToDate; DrugBank's terms are to be checked).
- Show the source's own text with its name. Not advice.
- **Stop and ask** which source before building.

### B12. Encrypted database on disk

- Protects `register.db` from someone with access to the PC.
- **Stop and ask** about key handling and recovery (the clinic must never lose its register).

### B2. Working away from the clinic (decided 10 Dec 2026; replaces the earlier "web interface")

**Decision (Dr. Shrestha, 10 Dec 2026):**
- Aangan is always **downloaded and run on the clinic PC**. Everything a clinic or solo doctor customizes (forms,
  accounts, records, papers) stays on that PC.
- **Cloudflare** serves the demo and the app's own files at clinic.abhilekh.org, free.
- **No Azure. Never host clinic data on our side.**
- **Working remotely is optional**, through the clinic's **own encrypted cloud copy**. Today that is Sync to the
  clinic's Google Drive, locked with the clinic key, opened in a browser with that key. A clinic that doesn't need it
  never turns it on.

**Most of this is already built** (`register/mirror.py`, `register/outbox.py`, `register/static/remote/`):
- **Sync** sends a locked copy to the clinic's Drive.
- **A browser away from the clinic** enrols with the clinic key (QR), reads the copy, and leaves locked notes in the
  outbox.
- **The clinic PC applies those notes** at the next Sync, and asks the doctor about any clash.

B2 now means closing the gaps below. Build them as one PR each, in this order.

1. **B2a: remove Azure.** Delete `deploy/azure/` (PR #20) and any mention of Azure hosting from the README and docs.
   Cloudflare (`wrangler.jsonc`) stays the only hosting.
2. **B2b: automatic Sync while the PC is on.**
   - **Setting:** the owner sets it in Sync: Off (the default), every 15 minutes, or every hour. It also runs when
     Aangan starts and when it closes.
   - **Quiet:** it runs in the background and never blocks the screen. If the internet is down, it tries again
     later, and Sync shows the time of the last good copy.
   - **Remote notes are taken in on each run.** Clashes still wait for the doctor, as today.
   - **Test** with a fake Drive, as the existing mirror tests do.
3. **B2c: the remote copy on any computer, not just a phone.**
   - The page at clinic.abhilekh.org/remote/ must work well on a laptop or desktop browser: wide layout, the same
     screens as the PC where the copy allows.
   - Every screen shows **"Copy from the clinic PC, [time]"** and, for notes not yet taken in, **"Waiting for the
     clinic PC"**.
   - **What remote may do,** decided now:

     | Role | May |
     |---|---|
     | Staff and doctors | Search, read, print a visit page, and record visits on the forms their role may fill (B3) |
     | Doctors | Also sign notes |
     | Everyone remotely | Not: edit forms, manage accounts, run Sync, or delete |

     Reports may run on the copy for doctors and the owner (read-only, the same counts as B4).
   - Test in a desktop-width browser and at phone width.
4. **B2d: other clouds.** Some clinics use OneDrive or Dropbox instead of Google Drive.
   - Add a "folder" option to Sync: the PC writes the same locked files into any folder the owner picks, for example
     a OneDrive or Dropbox folder that their own app syncs.
   - The remote page opens such a copy by a shared link, or by choosing the folder in Chrome or Edge on a laptop.
   - **Google Drive stays the default and the one we test fully.** Write down which clouds were tested.

**Rules for all of B2:**
- **Nothing leaves the PC unlocked.**
- **The clinic key never leaves the clinic's own devices.** No copy goes to us, to Cloudflare or to any server.
- **No server of ours ever stores clinic data.**
- **A lost key means the cloud copy can't be opened**, but the PC register is untouched. Say this plainly on the Sync
  screen.

### B11. Decision support. Do not build.

This is a separate product decision. It would change Aangan from recording to suggesting.

B12 (encrypted database on disk) was skipped by decision on 10 Dec 2026.

Not planned: billing, pharmacy stock, insurance, telemedicine.

## 7. Open questions for Dr. Shrestha (don't decide these yourself)

- May Reports also show averages or medians?
- Must Four Pillars also be removed from the public repo's history?
- May the owner ever give a doctor form-editing rights? (Today: no.)
- Native review of the Nepali labels.
