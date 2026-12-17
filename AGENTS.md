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

**Maintainer:** the project maintainer reviews and merges every pull request and does not do manual steps. If
something truly needs the maintainer (a sign-in, a decision), ask for exactly that one thing.

## 2. Rules that never bend

1. **Record and show, never advise.** Show values, units and answers exactly as recorded. Never add:
   - interpretation or words about what a value means
   - normal ranges, or high/low flags
   - alarms, scores, averages, or suggestions

   The one exception is a warning range the owner set on a question. It shows at entry only and is never printed.
   The second exception is a printout layout written by the owner (`register/layouts.py`): its ideal text, ideal
   bands on graphs, bold limits and notes are the owner's own words and are printed, on a page that says the clinic
   wrote them. Aangan adds nothing to a clinic's layouts, and never ships one clinic's own layout. Any layout Aangan
   ships is a sample, marked as one, for each clinic to change into its own (the maintainer's decision, 17 Dec 2026).
   Reports show counts and recorded values only, until the maintainer decides otherwise.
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
  Never push to `main`. The maintainer merges.
- **Plan the PR as the specialist.** Make the design decisions yourself and state them in the PR. Stop and ask only
  where section 6 says a decision is the maintainer's.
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
- **Help stays in step with the screens.** A PR that renames a button, moves a link or changes the steps of a task
  updates the matching page in `register/static/help/` in the same PR. Follow that folder's `README.md`: Nepali
  first, at most 5 steps, the exact button words in bold, no advice. `tests/test_help_pages.py` fails when a bold
  button name is no longer on any screen. A new task a clinic does gets a new help page.
- **New static files:**
  - add a `<script>` tag in `register/static/index.html`
  - add the file to the cache list in `register/static/sw.js`
  - new Python files in `register/` are picked up by the demo build automatically
- **Writing for the maintainer** (PR bodies, messages): plain English, short sentences, no jargon. Lead with what the
  clinic gets. Then add:
  - **Checked:** tests and what you saw in the browser
  - **Not checked:** always including "a real Windows PC"
  - **Next:** one recommended step, not a menu
- **The status log:** The maintainer keeps a status log in a private Google Doc. Codex cannot
  reach it, so end every PR body with a section **"Status log entry"**: a dated paragraph covering what changed,
  where it lives, and what is next. It is copied into the log later. The PRD ("PRD – Abhilekh for clinics and
  doctors (Aangan) v1.3") is kept with the log. Put PRD changes in the same section, as text to paste.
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

## 5. State on 12 Dec 2026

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
| Part D (v1.0 operationally proven) | #36 | Approved 10 Dec 2026 (section 6D). |
| D0a restore before Sync | #51 | Merged 12 Dec 2026. `mirror.needs_restore`; the key pages make no key over an existing clinic copy. |
| D0b v1.0 and safety documents | `d0b-v1-docs` | ARCHITECTURE.md, SECURITY.md, CONTRIBUTING.md, Dependabot, release notes. The maintainer pushes the `v1.0.0` tag after merge. |
| C4 help (12 Dec 2026) | #47, #48 | Merged and live. Help pages in `register/static/help/`, the Help page at `#help`, panels on every screen. Nepali awaits native review. |
| Medicine list (12 Dec 2026) | #49 | Merged. The whole DDA Nepal list ships in `register/dictionary/nepal_drugs.csv` (refresh with `tools/make_nepal_drugs.py`). Its redistribution licence is still unverified. |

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
  SMS account), and the SMS provider's details. Use as few SMS as possible.

### B10. Medicine information panel

- Optional, and only from a source with clear terms (not UpToDate; DrugBank's terms are to be checked).
- Show the source's own text with its name. Not advice.
- **Stop and ask** which source before building.

### B12. Encrypted database on disk

- Protects `register.db` from someone with access to the PC.
- **Stop and ask** about key handling and recovery (the clinic must never lose its register).

### B2. Working away from the clinic (decided 10 Dec 2026; replaces the earlier "web interface")

**Decision (maintainer, 10 Dec 2026):**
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
   - **Decision (maintainer, 10 Dec 2026):** no automatic Sync. Sync runs only when someone clicks it. Do not add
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
   - Treat parity for supported clinical work as a release requirement. A synced record must show the
     same recorded information as the clinic PC, including imported history, criteria, photos, and papers
     when available in the copy. Tests must exercise changes to shared views or supported clinical actions
     on the clinic PC and on an enrolled device, including the same role restrictions and an explicit
     waiting state for edits that have yet to reach the clinic register.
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

### B11. Decision support: a plugin, outside the core (decided 14 Dec 2026)

Replaces "do not build". Nepal's Integrated EMR Operation and Management Directives, 2081 (Annex 3, item 4) asks an
EMR to offer a way to add decision support, so Aangan offers one, as a plugin (section 6R, R7):
- Built from Nepal's own Standard Treatment Protocols (Basic Health Services Package 2078 and Emergency Health Service
  Package 2078), through CDS Hooks. Each prompt shows its protocol source; the doctor decides.
- Doctors only. Off by default; only the owner switches it on.
- Never printed on the patient's visit page, never in reports or the CSV, never sent to Abhilekh.
- The core keeps rule 1: record and show, never advise. `tests/test_advice_words.py` keeps scanning the core.

B12 (encrypted database on disk) stays skipped (10 Dec 2026): BitLocker and folder permissions protect the data (D5).

Billing, pharmacy stock, insurance, telemedicine, lab and images: not in the core; offered as plugins (section 6R).

## 6C. Part C: ready for a real clinic (added 10 Dec 2026, after Part B)

**Finish Part B first:**
- PRs #22 (B2a) and #23 (B2b) wait for the maintainer's merge.
- Then build B2c and B2d.
- B8 (SMS) and B12 stay as section 6 says. Don't start them. B11 is now a plugin, built in section 6R order.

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
  clinic PC" until the maintainer tries one.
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
  native speakers can review them in one sitting.

**Built:** the task pages, the screen panel texts and the first-day guide all live in `register/static/help/` (rules
for writers in that folder's `README.md`). `static/screen-help.js` only shows them: the Help panel on each screen, the
Help page at `#help` (C4b) and the first-day guide. Native review of the Nepali is still open.

### C4b. The Help page, built from the help files (built 12 Dec 2026, PR `c4b-help-page`)

**Why:** the people using Aangan are laypeople. When they are stuck, they look at the screen they are on. They do not
open a wiki. So the help lives inside the app, works offline, and has **one home**: the files in
`register/static/help/`. No help text is copied into a wiki, a Drive document or the JavaScript.

**Build:**
- **Help page** at `#help`. Reach it from a link "All help · सबै मद्दत" in every screen's Help panel, and from the
  account menu.
- **Read the files:** `help/index.json` lists the pages, in the `aangan.help.v1` format. Fetch each `.md` file. It
  must work with no internet, so:
  - add `/help/index.json` and every page to `SHELL_FILES` in `register/static/sw.js`
  - check that `tools/demo_build.mjs` copies the folder, so the demo has the same help
- **Show the page safely:** write a tiny renderer for only what the pages use: `##` headings, numbered and dotted
  lists (one level of nesting), `**bold**` and paragraphs. Escape everything else as plain text. No HTML passes
  through. No markdown library.
- **Nepali first.** Follow the language setting on the form screen (English / नेपाली / Both) if it is remembered;
  otherwise show both, Nepali on top.
- **By role:** list only the pages whose `roles` include the signed-in person's role, ordered by `order`. Read-only
  sees "Find a patient" only. This is a convenience, not a lock: help is not clinic data. The server needs no change.
- **Search box** at the top filters the pages by title and text, in both languages.
- **Under a page with `nepali_review: pending`,** show "Nepali text awaits native review" in small grey text.
- **Print:** each page has a "Print or save as PDF" button, like the first-day guide.
- **Help panel on each screen:**
  - Move the two-line texts out of `SCREEN_HELP` into `help/screens.json` (same keys, `ne` and `en`), so this
    folder is the only home.
  - Show Nepali first.
  - Under the two lines, link to every page whose `screens` include this screen.
- Keep the first-day guide. Link to it from the top of the Help page.

**Tests:**
- `tests/test_help_pages.py` already checks the files. Keep it passing.
- Add a browser test:
  - staff sees the staff pages and not "Add an account"
  - the owner sees all pages
  - search narrows the list
  - the patient page's Help panel links to "Add a paper", and that link opens it
  - a page shows its numbered steps
- Check at PC width and at phone width (390 px), and in the demo as `owner`/`demo` and `staff`/`demo`.

**Not in C4b:** videos, screenshots in the pages (later, and only of the made-up clinic, stamped SAMPLE), and any
online wiki.

### C5. Rules check and licences

- **Advice-word test:** a test scans every screen string, printed page, report and CSV for advice words (normal, high,
  low, abnormal, risk, should, recommend, control, average and the Nepali equivalents) and fails if one appears.
  Owner-written form text is not scanned.
- **About screen:**
  - AGPL-3.0 with the copyright holder as written in the README (decided 9 Dec 2026)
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
- **Then stop.** Real patient data goes into Aangan only when the maintainer says so, at the first pilot clinic only.
- **Rebuilding Four Pillars** in the builder is the pilot clinic's own work. It never ships. Codex doesn't build it
  unless asked, and if asked, it is exported to a file outside the repository.

## 6D. Part D: Aangan v1.0, operationally proven (approved 10 Dec 2026)

**Stabilize. Prove. Then expand.** This is completion and reliability work, not a redesign. Success is measured by
whether a clinic can depend on Aangan when the developer is unavailable, not by how much code is rewritten. The full
roadmap ("Aangan v1.0 Operationally Proven – final roadmap, 10 Dec 2026") is kept with the maintainer's private
documents. This section is the part Codex needs.

**Maintainer decisions (10 Dec 2026). Don't reopen them:**

| Question | Decision |
|---|---|
| Release authority | The maintainer reviews and merges every PR and release; a named backup maintainer acts when the maintainer is unavailable. Agents never merge. |
| Independent assurance | The written threat model is done now, in the repo, at no cost. A paid outside review and penetration test come after the pilot, with a scope and a price for the maintainer's yes. Never spend money. |
| B12 encryption | Stays skipped. Data at rest is protected by BitLocker and NTFS permissions (D5). |

**Protected invariants. Never break them:**
1. `saving.apply` is the only write path.
2. `READ_API` is the read definition.
3. Historical records are never destructively overwritten.
4. Projections stay rebuildable.
5. Original documents are preserved.
6. Phone changes go through the outbox.
7. The cloud copy never becomes the master database.
8. No clinical interpretation or advice.

**Order:** D0 to D6. One PR per item where an item is large. Each PR body ends with "Status log entry", as section 3
says.

### D0. Unblock. The restore-before-sync guard comes first.

**Why:** on a fresh install, `mirror.sync` calls `load_key(data_dir)`, which silently makes a new clinic key. Then
`drive.folder(ROOT_NAME)` finds the clinic's existing cloud folder, and the register is uploaded into it under the new
key. The printed recovery key may then no longer open the cloud copy. The clinic loses its off-site backup.

**D0a (its own PR, before anything else in Part D):**
- `mirror.sync` refuses to run when the install has no `clinic-key.json` and no manifest, but a matching Aangan folder
  already exists in the connected Drive. The check runs **before** `load_key` could make a key.
- Message: "This installation has no clinic key. Restore the existing clinic first. Sync is disabled to protect your
  cloud backup."
- Tests: the refusal; a successful restore followed by an incremental Sync; the original recovery key still opening
  the cloud copy after that Sync. Use the fake Drive.
- README: restore-before-sync, stated prominently in the restore section.
- A hard, tested rule, not a warning.

**D0b, then:**
- Tag and publish the v1.0 release.
- Clean up stale branches. List them in the PR; the maintainer deletes them, or approves deletion.
- Add `ARCHITECTURE.md` (the eight invariants), `SECURITY.md`, `CONTRIBUTING.md` (with the release authority above)
  and Dependabot configuration.

### D1. See

- Structured logging with rotation in every launch mode. Today `register/__main__.py` opens `aangan.log` only when
  `sys.stdout` is None, so `Start Aangan.bat` writes no log to disk.
- Log access, sign-in, backup, sync and restore events. Logs live in `data_dir` and are clinical data: access limits,
  rotation, retention, and how backups treat them.
- A Content Security Policy that fits a local app.
- Extract only the backup, sync and admin route groups from `do_POST`. No wider split yet.
- Server-side tests that every route refuses the wrong role (Staff and Read-only can't reach owner or doctor actions).
- Document and deprecate the legacy superadmin PIN path in `formdefs.py`. It's a migration path, not a second
  sign-in system; the four roles become the only way in.

### D2. Survive

- **Backup execution:** move the daily backup out of the global request lock. Keep SQLite snapshots consistent and
  coordinate with writes and restores.
- **Backup destinations:** one destination policy for manual and scheduled backups. Report internal and external
  status separately. Never show an external backup as current unless it completed. Show external failures.
- **Real documents:** realistic photographs and PDFs, made up and stamped SAMPLE, not just metadata. Test backup,
  restore and Sync with real files. Add an opt-in real-storage integration test alongside the hermetic CI tests.
- **First Sync:** publish a duration target. Show progress and time remaining. Keep checkpointing and resume. Define
  what happens to an interrupted upload. If large archives should be seeded separately, propose it with numbers
  from D3. Don't build it unasked.
- Sync stays manual (B2b). Add no timers or background runs.

### D3. Prove

- **Keep the CI drill small.** The 20 patients / 41 encounters / 1 paper drill (`tools/pilot_drill.py`,
  `tests/test_pilot_drill.py`, `Pilot drill.bat --fake-drive`) stays the fast smoke test. Don't enlarge it.
- **Add acceptance options** `--patients` and `--papers` for a scaled run: at least 500 made-up patients and 2,000
  actual paper files.
- **Use the real restore path.** Today the drill restores with `isolated_root`, so `register/restore.py` never writes
  `clinic-key.json` or `mirror-manifest.json` (see the `isolated_root is None` check). The acceptance run must
  restore the way a fresh install does.
- **Write the acceptance procedure** into the README or `docs/`, for a tester who is not the developer. They use a spare PC or a fresh Windows user account, never the PC with a real register. The steps:
  1. Install from the release zip using only the README.
  2. Make the scaled clinic.
  3. Run the first Sync and record how long it takes.
  4. Keep the recovery key.
  5. Wipe the register.
  6. Confirm Sync refuses on the fresh install.
  7. Restore from the cloud.
  8. Check that the key and manifest files exist, and that the key matches the printed one.
  9. Compare every patient, visit, account, form version and paper with the original.
  10. Sync again and confirm it is incremental.
  11. Attach the report, and sign off by name.
- Codex builds the tooling and the procedure. The run itself is done by the tester.

### D4. Assure

- Write `docs/threat-model.md` covering:
  - the plaintext `register.db`
  - the shared Google OAuth client ID
  - the clinic key on disk
  - sign-in and role boundaries
  - Sync and recovery
  - the public deployment at clinic.abhilekh.org
- Name the files an outside reviewer should start with: `mirror.py`, `accounts.py`, `formdefs.py`, `snap.py`,
  `static/remote/lock.js`, and the sign-in paths in `server.py`.
- The outside review and the penetration test are not Codex's work. They wait for the maintainer (see the
  maintainer decisions above).

### D5. Protect

Write a short clinic guide covering:
- **Disk encryption.** BitLocker needs Windows Pro, Enterprise or Education. On Windows Home, use Device encryption
  where the hardware supports it; otherwise say plainly that this clinic has a gap.
- **NTFS permissions** on the data folder.
- **The key files:** protect `clinic-key.json` and `google-token.json`.
- **Encrypted external backup drives.**
- **A tested recovery procedure.**

Add code only where the app can help, for example by checking and reporting the data folder's permissions. B12 stays
skipped.

### D6. Improve, only after D0–D5 pass

- `AppContext`
- the wider `server.py` split
- frontend module boundaries
- streaming uploads where justified
- faster materialization behind the existing interfaces

Never rewrite the record model for speed: `entries.materialize` is a cost behind a protected seam.

### Also in Part D

- **No-advice wording, in About and the README:** "Aangan adds no clinical interpretation or medical advice. It records
  and presents clinical information, including content authored by clinics and information supplied by patients or
  third parties." The source of each item must be distinguishable in printed reports, the report CSV and the phone's
  `index.aan`.
- **PRD change to paste** (in the D0a PR's "Status log entry"): section 8.8's honest-limit line becomes "A login stops
  casual access to the app. The database file is protected by disk encryption and folder permissions on the clinic PC
  (Part D5). B12 stays skipped."
- **Out of scope:**
  - B8, B11 and B12
  - any framework, router or ORM
  - a wholesale `server.py` split before the D1 route extraction
  - an outside penetration test before the threat model
  - replacing the real demo with a mock
  - rewriting the record model
  - claiming CVE status without an actual check
  - automatic Sync
  - hosting clinic data on our side

## 6R. Part R: the 2081 directive, robust first (decided 14 Dec 2026)

**Rule:** build a robust system first; the paperwork comes out of it. Every directive clause Aangan meets gets an
automated test, and the registration answers are generated from the test results. The full mapping of the directive's
19 modules (§22(2)) is in the maintainer's PRD v1.4, Part C.

**Decisions (maintainer, 14 Dec 2026). Don't reopen them:**

| Question | Decision |
|---|---|
| FHIR | Changed 14 Dec 2026: NP Core FHIR (np.core#1.0.0, R4) is an **export always included** (`register/fhir.py`): one patient as a Bundle, the whole register as NDJSON in a zip. It doubles as the full-record export. Aangan's own record model stays FHIR-free and stays the master. A resource claims an NP Core profile only when it meets it; the report says why the others don't. A FHIR server/gateway that sends data out is still R5, and still a stop-and-ask. |
| Decision support | Built, as a plugin (section 6, B11). |
| Billing, pharmacy, store, insurance (openIMIS), telemedicine, lab (OpenELIS), images (Orthanc) | Plugins, never in the core. A plugin is a separate program that talks to Aangan only through the plugin API (R5), so the AGPL core stays clean. |
| Backups inside Nepal | Add an in-Nepal backup target. Government facilities must keep data on government servers or servers inside Nepal (directive §39(3)). Google Drive stays available to clinics that choose it. |
| Second factor | Authenticator-app codes (TOTP) for the owner's actions (§46(10)). Works offline, no SMS. |
| Governance | `GOVERNANCE.md`, `SUPPORT.md`, `IMPLEMENTERS.md`. Commits are signed off (DCO). |

**Order, after Part D:** one PR each.
1. **R1 · Nothing is lost.** v1.0.0 published; an in-Nepal backup target; the restore drill on every release.
2. **R2 · Identity.** A Unique Identity Number and its QR for every patient; a Health ID field and the fallback IDs
   the directive lists (§18: insurance, national ID, citizenship, voter, licence, senior-citizen card); who pays each
   visit (self, insurance, SSF, other).
3. **R3 · Codes.** ICD-10 entered by the owner (B7 rules stand); DDA drug codes; facility and staff codes (§22(3)).
   Added 14 Dec 2026 (maintainer): owners may also enter **ICD-11** codes beside each choice (`icd11`, same rules as
   `icd10`, never mapped from it). NP Core requires ICD-11 on Condition, so only an ICD-11 code earns that claim.
4. **R4 · Integrity.** A correction needs a reason and the owner's approval (§35); TOTP for owner actions; the
   printed summary checked against Public Health Service Regulations 2077, Schedule 6.
   - **R4a (built 14 Dec 2026, `register/corrections.py`):** §35 read from the scan: a record may not be amended,
     except the patient's own details (on application, with evidence) or an entry mistake, permitted by the head of
     the institution on the recommendation of the person concerned. Every edit or removal of a saved visit goes
     through `saving.apply` → `corrections.request` with a kind and a reason. The owner's own is made at once;
     anyone else's waits (the visit unchanged) until the owner approves on the visit; declining needs a reason.
     A single-user install (no accounts) applies it at once and keeps the reason. Schema 3.
   - **R4b (built 15 Dec 2026, `register/twofactor.py`):** §46(10) says "use Two Factor Authentication for
     sensitive matters". The owner sets up an authenticator app (TOTP, RFC 6238, offline) on Account, with 8
     one-time recovery codes. Once on, `twofactor.sensitive()` actions (accounts, restore, Sync key and destination,
     recovery key and device enrolment, corrections, whole-register FHIR and CSV downloads) need a code; a good code
     lasts 15 minutes for that sign-in. Not set up: nothing is blocked, the Account screen says §46(10) asks for it.
     The local owner recovery on the PC turns it off. Schema 4.
   - **R4c (built 15 Dec 2026):** Schedule 6 of the Public Health Service Regulations 2077 (Rule 8) is the
     **discharge summary** for an admitted patient, not an outpatient visit page. It ships as a library form,
     `forms/library/discharge_summary.aangan.form.v1.json` (no code, as R8 says for usual forms), every field in the
     schedule's order; `tools/make_discharge_summary.py` writes it. The printed page adds the patient's age,
     address and phone and two signature lines when a visit uses it (section `s_ds_stay`).
5. **R5 · Plugin API.** One documented local API with the same roles and audit; every plugin uses it. Then a FHIR
   gateway on it that sends NP Core resources to a server (§47). The export (`register/fhir.py`) already writes them.
   - **R5a (built 15 Dec 2026, `register/plugins.py`, `docs/plugin-api.md`):** the owner adds a plugin under Account
     with a name and one role (doctor, staff, read-only; never owner) and gets its key once (only a hash is kept). The
     plugin sends `Authorization: Bearer <key>` to the same local API; `_authorize` takes the key instead of a
     session, refuses any path off `plugins.ALLOWED` (audited `plugin.refused`), then applies the role checks as for a
     person. Saves go through `saving.apply`, so form permissions and §35 corrections apply (a plugin's correction
     waits for the owner). Every call is audited (`plugin.read`/`plugin.write`). POST with a key needs no Origin, but
     a key with a foreign Origin is refused. Adding or switching off a plugin is a two-step action. Schema 5.
   - **R5b (not started, stop and ask):** the FHIR gateway that sends NP Core resources to a server. It changes what
     leaves the clinic PC.
6. **R6 · Compliance as tests.** One test per directive clause Aangan meets, tagged with the clause; a tool makes the
   registration answers (Annex 2 and 3) from the results. Started 14 Dec 2026: tag every new test with
   `@pytest.mark.directive("<clause>")` (registered in `pytest.ini`), in the same PR as the feature.
   - **R6 (built 15 Dec 2026):** `compliance/directive_2081.json` is the clause register: each clause, what it asks,
     its status (met, partly, plugin, clinic, gap, source missing), how Aangan meets it, what is still open, and the
     directive tags of the tests that prove it. `tools/compliance_report.py` runs exactly the tagged tests and writes
     the self-evaluation (Markdown, and Word with `--docx`), marking each clause from that run; CI
     (`compliance.yml`) keeps both files from every run. `tests/test_compliance_register.py` fails when a clause
     marked met or partly has no proving test, or a test tags a clause the register does not list. A new feature
     that meets a clause: tag its test and add the tag to that clause's `proof` in the same PR.
7. **R7 · Decision-support plugin** (section 6, B11).
8. **R8 · Reporting and forms.** HMIS export; usual forms for emergency, referral, discharge, births and deaths,
   minor procedures (builder only, no code).
   - **R8a (built 15 Dec 2026, `register/hmis.py`):** Reports › **HMIS monthly sheet** (doctors, owner) gives one BS
     month's counts arranged as HMIS 9.5 (Non-Public Health Facility Monthly Reporting Form, revised 2078/79) asks:
     outpatients (new patients and all visits) by the HMIS age groups and sex, and new outpatient morbidity by ICD-11
     code and sex (section 18). Codes are only the ones the owner set on answers, read from each visit's own form
     version; health problems without an ICD-11 code are listed apart, never guessed. Counts only; printable; nothing
     is sent. Sending to HMIS/DHIS2 is a stop-and-ask (what leaves the PC).
   - **R8c (built 15 Dec 2026):** section 18's 295 printed rows (SN 001–293; the form prints 164 and 165 twice) are in
     `register/dictionary/hmis95_section18.csv`, read page by page from the official form (copy in Kakani-3 › Abhilekh).
     The sheet shows each code's form row; where several rows share a code, all of them, and the clinic chooses.
     Codes match exactly: a more specific code (5A11) is never moved to a broader row (5A14). Four printed codes are
     kept as printed: "029" and "DZD5" are not ICD-11 codes (their rows match nothing); "DB10." and "DC11." lose the
     stray full stop. The two lines under section 18 (Total New / Old OPD Visits) come from the outpatient counts.
   - **R8d (built 15 Dec 2026):** "new" follows the HMIS Recording and Reporting Guideline 2082 (DoHS IHIMS, 4th
     edition, Magh 2082; copy in Kakani-3 › ZenHealth APPS): registration numbers start again each fiscal year, so a
     **New Client** is the first visit in this clinic since Shrawan 1, and a disease is a new case the first time that
     patient has its ICD-11 code in the fiscal year. The outpatient table uses the form's page-1 age groups (0-9,
     10-14, 15-19, 20-59, 60-69, ≥70), as HMIS 9.4/9.5 print them. Still to confirm when available: the HMIS
     Compendium of Indicator Definitions 2083, and the 2082 "minor revision" of the HMIS tools (the 2078/79 HMIS 9.5
     section 18 list is the latest copy found; the 2082 guideline does not reprint it).
   - **R8b (built 15 Dec 2026, `tools/make_referral_forms.py`):** the referral slip (Annex 2) and the feedback
     referral slip (Annex 3) of the Patient Referral National Directive 2081 (बिरामी प्रेषण राष्ट्रिय निर्देशिका २०८१,
     Department of Health Services, Curative Service Division) ship as library forms, every field in the slip's order,
     read from the official PDF (DoHS posts the same file under 2081 and 2082; its cover says २०८१; a copy is in
     Kakani-3 › Abhilekh). The printed page adds the patient's age, address and phone and the slip's signature and
     stamp lines (`OFFICIAL_PRINT` in index.html, by section `s_rf_slip` / `s_rb_slip`).
   - **R8e (built 15 Dec 2026):** the sheet serves government facilities too. The clinic picks its form: HMIS 9.3
     (basic health facilities: health posts, PHCCs, urban health centres, community health units), 9.4 (public
     hospitals) or 9.5 (private and non-government); `hmis.FORMS`, `hmis.month(..., form=)`, `?form=` on the route.
     All three are the **2082/83 edition**, from the revised HMIS tools 2082/83 that Lumbini Province's Health
     Directorate publishes for DoHS (honawal.lumbini.gov.np; the national sites post only the 2078/79 edition, at
     edcd.gov.np). Copies of both editions are in Kakani-3 › Abhilekh. `tools/read_hmis_form.py <folder>` writes
     `register/dictionary/hmis9{3,4,5}_section18{,a}.csv` from the PDFs: section 18 by text position and cell shading,
     section 18a from rows read off the page images (`READ_18A`, `FORM_18A`; its text layer drops and merges rows)
     and checked against the text. 9.3 and 9.4 share one section 18 list; it differs from 9.5 in rows 178, 186, 217
     (PA9Z Drowning) and 221 (ND56 Cut Injuries). 18a: 9.5 prints 100 rows; 9.3 and 9.4 leave out 34, 69 and 100 and
     print JA60.0 without a number. Reading the PDFs' text also corrected two R8c misreadings in the 9.5 list:
     row 054 is **GA0Z** (not GA02) and row 043 is female-only.
     **HMIS register:** a form-level setting (`service`: "" outpatient, "emergency" for the emergency service register
     HMIS 8.3), saved with each form version (`dict_versions` data), set in Forms › Form settings › HMIS register.
     A visit's register is the one on the version it was saved with (`hmis.services`), so a later change never moves
     an earlier visit. Emergency visits are counted under Emergency Services (page 1 of 9.4 and 9.5) and section 18a,
     outpatient visits under Hospital Services and section 18, each register's "new" kept apart; this is how the HMIS
     guideline 2082 fills them. Exports leave `service` out when it is empty, so earlier form files stay valid.
     Not counted: 9.3's "referred in" column (Aangan does not record where a patient came from); inpatient tables
     of 9.4 (no admission/discharge registers yet).
   - **R8f (planned, not built): an HMIS file DHIS2 can import.** `docs/dhis2-export-plan.md`. A data value set
     written to the clinic PC for a person to upload; nothing sent. **Parked (maintainer, 15 Dec 2026): no contact with
     government officials, IHIMS included, until the product is ready.** It needs the HMIS data set metadata (UIDs);
     don't request it, and don't build the file without it (no guessed UIDs). Sending straight to DHIS2 is a
     stop-and-ask, like R5b.
   - **R8g (built 15 Dec 2026, `tools/make_emergency_register.py`):** the emergency service register (HMIS 8.3, DoHS,
     revised 2078/79, printed 2082/83; copy in Kakani-3 › Abhilekh) ships as a library form,
     `forms/library/emergency_service_register.aangan.form.v1.json`, already marked `service: "emergency"`. One visit
     is one register line; columns 1, 2, 4, 6 and 7-15 are the patient's register details and are not asked again.
     The other columns are questions in the register's order with its own code lists (caste/ethnicity, outcome, cost
     exemption). Column 23 (ICD code) is the shared health-problem question `condition`, in a repeating section, so
     the codes the owner sets once count in section 18a; nothing is pre-coded.
   - **Still to do in R8, each needs the official source first (don't invent fields):** births and deaths, minor
     procedures.

**Stop and ask** before: any plugin that handles money; any change to what leaves the clinic PC.

## 7. Open questions for the maintainer (don't decide these yourself)

- May Reports also show averages or medians?
- Must Four Pillars also be removed from the public repo's history?
- May the owner ever give a doctor form-editing rights? (Today: no.)
- Native review of the Nepali labels.
