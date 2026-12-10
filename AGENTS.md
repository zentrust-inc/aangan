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

### B2. Web interface: Aangan online (decided 10 Dec 2026; build now)

**Decision (Dr. Shrestha, 10 Dec 2026):** build B2. A clinic or solo doctor that does not want to install anything
signs up in a browser and uses the same Aangan, with the same screens, roles, forms and reports, hosted on Azure. The
clinic PC version stays exactly as it is.

**What PR #20 already did and what changes:** PR #20 packaged the static files and the encrypted phone copy for Azure
(`deploy/azure/`). That serves clinics that *have* a clinic PC. B2 adds the part for clinics that have *no* clinic PC:
the register itself runs on the server. Keep PR #20's container for the phone copy and the demo, and add a second
container (or a second process in the same image) for the hosted register.

#### Decisions already made (do not reopen)

1. **Where it runs:** Azure App Service, Linux, region **Central India**.
   - **Staging:** web app `aangan-staging` on an **F1 (free)** plan in resource group `rg-aangan-staging`, in the same
     subscription as Abhilekh (`abhilekh-share-sample`). If the name is taken, use `aangan-staging-zt`.
   - **Production:** later, at `aangan.abhilekh.org`, after Dr. Shrestha says yes. It will cost money (B1 plan or
     higher), so stop and show the monthly cost first.
2. **Where the data lives:** one SQLite file per clinic, on the App Service's persistent storage:
   - the register at `/home/data/clinics/<clinic_id>/register.db`
   - papers next to it in `docs/`

   Clinics never share a database file. This keeps every clinic fully separate and reuses all of today's code unchanged
   (`make_handler(con, ...)` per clinic).
3. **One process, one instance.** Never scale out (SQLite). One lock per clinic. On `/home` (a network share), open
   each database with `PRAGMA journal_mode=DELETE` and `PRAGMA locking_mode=EXCLUSIVE`, never WAL.
4. **Backups,** because Dr. Shrestha prefers Google Drive to Azure for copies:
   - **Each clinic:** the owner keeps using **Sync** to the clinic's own Google Drive (`register/mirror.py`, locked
     with the clinic's recovery key, as on the PC).
   - **Nightly server snapshot:** every clinic's database, locked with that clinic's own mirror key, goes to the Google
     shared drive **"Aangan web backups"**, keeping 30 days.
   - **Download my register:** the owner can download the whole register (the SQLite file plus papers, as a zip) at
     any time. It is audited.
5. **Same URLs as the PC.** The screens call `/api/...` with absolute paths, so do **not** put clinics under a path
   prefix.
   - Sign-in asks for **Clinic code**, username and PIN.
   - The server issues two cookies: `aangan_clinic` (the clinic code) and `aangan_session`. Set both `Secure`,
     `HttpOnly`, `SameSite=Strict`, `Path=/`.
   - A small dispatcher (new `register/web.py`) reads `aangan_clinic`, picks that clinic's handler, and passes the
     request through. Static files are served the same way for everyone.
6. **Signing up a clinic:**
   - The page `/start` asks for clinic name, owner's full name, username, PIN (twice), and the owner's email.
   - The server checks the email with a 6-digit code sent through Google, as Abhilekh already does on zentrust.world.
     Then it creates the clinic code (short, readable, unique, e.g. `balaju-7k3`), the clinic's database and the
     owner account (`accounts.bootstrap`), and shows the recovery key once. Recovery works as on the PC.
   - The first time the owner opens the Forms screen, they get the usual-forms-or-blank choice (A0).
   - Protect `/start` with Cloudflare Turnstile (free) and a per-IP limit (5 sign-ups a day).
7. **What is off on the web, and why:**
   - Excel import: there's no clinic PC file to import.
   - The phone set-up screen at `/remote/`: the web version already works on a phone.
   - The `.bat` files.
   - Everything else stays: forms and builder, roles (B3), printed visit page (B1), reports (B4), codes (B7),
     library (B5), symptom picker (B6), Abhilekh sharing (B9), SMS (B8) and the medicine panel (B10).
8. **Real clinics only on production.** Staging holds made-up clinics and SAMPLE data only. Make a seed command that
   creates one made-up clinic (code `demo-staging`) from `tests/fixtures.py`.
9. **No legal debate in the code or docs.** Dr. Shrestha decided this. Don't add sign-off gates. Do put a short plain
   terms note on `/start`:
   - The clinic owns its data and can download or delete it at any time.
   - Deleting takes it off the server at once, and off the snapshots within 30 days.

#### Security (each item needs a test)

- **Clinic separation.** A session from clinic A can never read or write clinic B, even with a forged
  `aangan_clinic` cookie: the session token is checked inside clinic B's own database and fails. Test it on every
  `/api` route family.
- **Cookies and forms.** HTTPS only, with HSTS. Every POST is checked for the same Origin. Sessions end after 30
  minutes idle (already in `accounts`).
- **Sign-in limits.** Per-user lockout (exists), plus a per-IP limit on sign-in and recovery: 20 tries per 10 minutes.
- **Uploads.** At most 15 MB per paper. Only the types the PC already accepts. Stored under the clinic's own
  folder, and names never come from the user.
- **Logs.** No patient names in server logs. Log the clinic code, route and status only.
- **Deleting a clinic.** The owner chooses Delete clinic, enters their PIN, and types the clinic code. The database
  and papers are removed at once and the snapshots age out within 30 days. It is written to a server-level audit
  file (clinic code and time only).
- **Secrets.** Only Azure App Service settings hold them: `GOOGLE_CLIENT_JSON`, `TURNSTILE_SECRET`,
  `BACKUP_DRIVE_ID`. Never in the repo.

#### Deploying

- **Container:** `deploy/azure/web.Dockerfile` (Python 3.12-slim, runs `python -m register.web --port $PORT`).
  `/healthz` is served by the app.
- **Workflow:** `.github/workflows/staging.yml` runs on manual dispatch and on push to branch `staging`. It builds
  the image, pushes it to GitHub Container Registry (`ghcr.io/zentrust-inc/aangan-web`), and deploys with
  `azure/login` using **OIDC** (a federated credential, so no password is stored) and `azure/webapps-deploy`.
- **App settings:** `WEBSITES_ENABLE_APP_SERVICE_STORAGE=true`, `WEBSITES_PORT=8000`, `AANGAN_DATA=/home/data`.

#### One-time Azure setup

Dr. Shrestha authorizes **one** browser sign-in to Azure Portal for exactly these steps. Do nothing else in the
account, and sign out after.

1. Create resource group `rg-aangan-staging` in Central India.
2. Create a Linux App Service plan `asp-aangan-staging`, tier **F1 Free**. If F1 isn't offered for Linux containers
   in the region, **stop and ask**. Never pick a paid tier without his yes.
3. Create web app `aangan-staging` (container, from ghcr.io), with the app settings above.
4. Create an app registration `aangan-github-deploy`. Give it a federated credential for repo
   `zentrust-inc/aangan`, branch `staging`, and the role **Website Contributor on `aangan-staging` only** (not on the
   subscription).
5. Put `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and `AZURE_SUBSCRIPTION_ID` in the repo's GitHub Actions secrets. These
   are IDs, not passwords.
6. Write down what you created, with names and IDs, in the PR body.

Google side (for the email code and backups): reuse Abhilekh's Google set-up. If a new OAuth client or a service
account for the "Aangan web backups" shared drive is needed, ask Dr. Shrestha for that one click.

#### How to split the work (one PR each)

1. **B2a: dispatcher, clinic sign-up and sign-in, per-clinic databases.** Includes the clinic-separation tests and
   runs locally only (`python -m register.web`).
2. **B2b: the container, workflow and staging deploy, with a made-up clinic.** Includes the Azure setup above. Check
   it live at `aangan-staging.azurewebsites.net` as all four roles.
3. **B2c: backups, Download my register, Delete clinic, Turnstile and limits.**
4. **B2d: production.** Stop and ask first. Show the plan tier and monthly cost, then the `aangan.abhilekh.org` DNS
   record in Cloudflare (CNAME to the App Service, with Azure's managed certificate). Wait for his yes before
   anything that costs money.

#### Done when

- On staging, a new made-up clinic signs up, and its owner sets up forms, adds a doctor and staff, records visits,
  prints a visit page, runs a report, syncs to Drive and downloads the register.
- A second made-up clinic sees none of it.
- All tests pass three runs in a row, including new tests for the dispatcher and separation.
- The PC version is unchanged: its tests pass, and `Start Aangan.bat` works as before.

#### Not checked until production

- Speed with many clinics on one small plan.
- A real phone on a slow Nepali mobile connection. Test it on staging with network throttling as a stand-in.

### B11. Decision support. Do not build.

This is a separate product decision. It would change Aangan from recording to suggesting.

B12 (encrypted database on disk) was skipped by decision on 10 Dec 2026.

Not planned: billing, pharmacy stock, insurance, telemedicine.

## 7. Open questions for Dr. Shrestha (don't decide these yourself)

- May Reports also show averages or medians?
- Must Four Pillars also be removed from the public repo's history?
- May the owner ever give a doctor form-editing rights? (Today: no.)
- Native review of the Nepali labels.
