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

| Phase | Pull requests | State |
|---|---|---|
| Public demo | #1, #4 | #1 closed without merge. #4 merged and live. |
| A0–A6 | #2, #3, #5, #6, #7 | Merged. Named accounts, usual forms and the form builder. |
| A7 | #8 | Merged. Family history, habits and diabetes symptoms templates. |
| B1 | #9 | Merged. Printed visit page. |
| B2 | #20–#23, #25–#26 | Hosting decision and Azure removal reached main (#21–#22). Manual Sync, remote roles and folder sync merged into the stacked branches (#23, #25, #26). They are complete for review purposes and still need integration into main. |
| B3 | #10 | Merged. Form access by role. |
| B4 | #11 | Merged. Reports and owner CSV. |
| B5 | #16 | Merged. Offline form library. |
| B6 | #17 | Merged. Symptom picker. |
| B7 | #13–#14 | Merged. Optional codes and LOINC defaults, with no bundled ICD-10 mappings. |
| Cleanup | #15 | Merged. Older repeating answers remain visible. |
| B8 | — | Deferred. |
| B9 | #18 | Merged in Aangan. Abhilekh PR #72 merged. Production handoff needs verification. |
| B10 | #19 | Merged and checked live. Offline NHS medicine reference. |
| B11, B12 | — | Skipped. |
| Part C specification | #24 | Merged. C0–C6 may proceed. C7 requires the owner's decision. |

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
2. **B2b: Sync stays manual.**
   - **Decision (Dr. Shrestha, 10 Dec 2026):** no automatic Sync. Sync runs only when someone clicks it. Do not add
     timers, background runs, or Sync on start or close.
   - Make it easy to see when a Sync is due: the Sync link shows the time of the last good copy, as today. If notes
     from away are waiting in the cloud, it says so after the next Sync.
   - Change nothing else in Sync unless a test shows a fault.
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

## 6C. Part C: ready for a real clinic (added 10 Dec 2026, after Part B)

**Finish Part B first:**
- PRs #22 (B2a) and #23 (B2b) wait for Dr. Shrestha's merge.
- Then build B2c and B2d.
- B8 (SMS), B11 and B12 stay as section 6 says. Don't start them.

**C0. PRD v1.4 (docs only, do this first).** Codex can't reach the Drive PRD, so:
- Open a docs-only PR that updates section 5 of this file to the true state: every phase, with its PR number and
  whether it is merged.
- Put the full text of **"PRD v1.4"** in the PR body, written in the style of v1.3. That means: what each Part B item
  does, what was checked, and what was not checked. It replaces sections 10, 11 and 15 of v1.3. Note: B7 ships no
  ICD-10 table (PR #14), B2 is the encrypted cloud copy with no Azure, Sync is manual, and B11 and B12 were skipped.
- It gets pasted into Drive later.

**Order:** C1 to C7, one PR each. Each PR body ends with "Status log entry". The same rules, tests and browser checks
apply as for every phase.

### C1. Install and update on Windows

The clinic must be able to install, update and uninstall without help, and without ever losing its register.

- **Releases:** versioned releases on GitHub (tags `v1.0.0` and up). Each has a zip with `Start Aangan.bat` and the
  app, plus a SHA-256 checksum.
- **The app's own version:** Aangan shows its version in About and on the Sync screen. There is no online update
  check: the PC stays offline. The release notes say what changed in plain words.
- **Updating:** unzip the new version over the old one, or into a new folder pointed at the same data folder.
  `register.db`, `docs/` and `config.ini` are never touched by an update. Before opening the database, Aangan takes
  an automatic copy (`register.db.before-vX.Y.Z`).
- **Database migrations:** every schema change has a numbered migration. A test opens a database made by every
  earlier tagged version (keep small made-up fixtures in `tests/old_versions/`), migrates it, and checks that every
  visit, version and audit line is still there.
- **Windows CI:** add a GitHub Actions job on `windows-latest` that runs the whole test suite and starts the app
  from `Start Aangan.bat` to the sign-in page. It is the first real Windows check. The PR keeps "Not checked: a real
  clinic PC" until Dr. Shrestha tries one.
- **Uninstalling:** a short note in the README. Delete the app folder and the data folder stays; delete the data
  folder only on purpose.

### C2. Backup and restore drill

A backup is only real if it restores.

- **Restore screen (owner only, on the PC):**
  - restore from a local backup file, or
  - restore from the clinic's encrypted cloud copy with the recovery key, onto a fresh install.

  The current register is first kept as a copy. Every restore is audited.
- **Test:** make a made-up clinic, Sync it, wipe it, restore it on a fresh install from (a) the file and (b) the
  cloud copy with a fake Drive. Every patient, visit, version, paper, account and form must be identical.
- **Sync screen:** show the date of the last good local backup and the last good cloud copy, in plain words, with
  no warning colours.

### C3. Speed at clinic size

- **Data:** add `tools/make_big_clinic.py`, which makes a made-up clinic with 20,000 patients, 200,000 visits and
  30,000 paper records (metadata only), all stamped SAMPLE.
- **Targets on the CI machine:**

  | Action | Target |
  |---|---|
  | Search | under 300 ms |
  | Patient page | under 1 s |
  | A Report with three conditions | under 3 s |
  | Printed visit page | under 1 s |
  | A Sync after one new visit | under 2 minutes |
  | Opening the app | under 10 s |

- **Fix what misses**, with indexes or less work per request. Never by dropping data from a screen.
- **Write down the timings** in the PR. Keep a slow test, marked so it runs only in CI.

### C4. Help inside the app

- **Help panel:** each screen gets a short Help panel, in English with Nepali, covering what it is for and how to do
  the common task. No medical advice, ever.
- **First day guide:** a printable one-page guide, "Your first day with Aangan", covering:
  - install
  - owner account and recovery key
  - usual forms or blank
  - adding staff
  - first patient
  - print
  - Sync
- **Native Nepali review:** mark every Nepali string that has had no native review, and list them in the PR, so
  Dr. Shrestha's team can review them in one sitting.

### C5. Rules check and licences

- **Advice-word test:** a test scans every screen string, printed page, report and CSV for advice words (normal, high,
  low, abnormal, risk, should, recommend, control, average and the Nepali equivalents) and fails if one appears.
  Owner-written form text is not scanned.
- **About screen:**
  - AGPL-3.0 with the copyright holder **Zen Healthcare** (decided 9 Dec 2026)
  - the no-advice and no-warranty note
  - a list of third-party parts and data with their licences and notices: LOINC, the NHS medicine text, jsQR,
    Pyodide, the DDA list and its source
- **No real data check:** `tests/test_repo.py` still passes. No real clinic names, patients or keys anywhere.

### C6. Low-end PCs and ease of use

- **Target computer:** Windows 10, 4 GB RAM, Chrome or Edge.
- **Every screen works with the keyboard alone.**
- **A text-size setting** with three sizes, remembered per PC.
- **Clear focus outlines.**
- **Contrast:** the colour contrast passes WCAG AA.
- **Test:** check the main screens at the large text size and at 1366×768.

### C7. Pilot readiness. Stop here and ask.

- **Checklist:** prepare a one-page checklist for the first real clinic:
  - install
  - accounts
  - forms
  - Sync and its key kept safe
  - restore drill done
  - who to call on WhatsApp
- **Then stop.** Real patient data goes into Aangan only when Dr. Shrestha says so, at Zen Healthcare first.
- **Rebuilding Four Pillars** in the builder is Zen Healthcare's own work. It never ships. Codex doesn't build it
  unless asked, and if asked, it is exported to a file outside the repository.

## 7. Open questions for Dr. Shrestha (don't decide these yourself)

- May Reports also show averages or medians?
- Must Four Pillars also be removed from the public repo's history?
- May the owner ever give a doctor form-editing rights? (Today: no.)
- Native review of the Nepali labels.
