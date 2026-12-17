# Aangan (आँगन)

The clinic's side of a pair of apps. **Abhilekh (अभिलेख)** is the patient's record on their phone;
**Aangan** is the courtyard where the clinic sits with the patient and looks at their whole story together.

Aangan is a patient register for a clinic or a solo doctor, with one search box and one page per patient.
It runs on the clinic PC and works fully offline. Anyone may download it from this repository and run it.

Aangan is the same for every clinic. A clinic's own way of working is made of settings and data, made in Aangan's
own screens: its name, its clinic-number prefix, its forms, its Google account. It is never a change to the code.

**No patient data ever goes into this repository.**
The repository holds code and made-up test patients only; a test fails if any spreadsheet, PDF, image or
database file is committed, or if one clinic's name or account appears in the code.

**How-to guides for clinics** (setup, daily use for doctors and for staff, a checklist to protect the PC, and a
one-page sheet for when something goes wrong), in English and Nepali: [docs/guides](docs/guides/README.md).

## Start (Windows)

1. Download the versioned Windows ZIP from [GitHub Releases](https://github.com/zentrust-inc/aangan/releases) and unzip it onto the clinic PC. `Get-FileHash` in PowerShell can check the ZIP against the accompanying SHA-256 file.
2. Double-click **Start Aangan.bat**. The first start sets up the Python packages, copies
   `config.example.ini` to `config.ini`, and opens Aangan in your browser at `http://127.0.0.1:8765/`
   (only this PC can open it).
3. Open `config.ini` and set:
   - `clinic_name`: shown in the title of Aangan's window.
   - `clinic_prefix`: put before every clinic number, e.g. `C-` gives C-00001. Choose it before the first
     patient; numbers already given never change.
   - `data_dir`: where the register (one file), the papers and the daily backups are kept.
     The default is `C:\Aangan\Register`.
   - Optional: `drug_index` (a newer copy of the DDA Nepal registered-drug list, a `.zip`; Aangan ships with the
     25 November 2026 list in `register/dictionary/nepal_drugs.csv` and uses it when this is blank),
     `backup_dir` (a second backup folder, e.g. a USB drive; never a cloud folder), `google_account`
     (for Sync, below) and `facility_code` (the clinic's code in the ministry's Health Facility Registry, shown on
     printed pages and in the Reports CSV).
4. Close Aangan and start it again, so it reads the new settings.

**Update**: Close Aangan, then unzip the new version over the app folder. To use a new folder, copy your existing `config.ini` into it and keep the same `data_dir`. Release ZIPs carry the app and the example settings. On first opening an existing register with a new version, Aangan keeps a `register.db.before-vX.Y.Z` snapshot in the data folder. The installed version appears in About and Sync.

**Uninstall**: Close Aangan and delete the app folder and its shortcuts. Keep the separate data folder to retain the register, papers and backups.

**The Aangan icon** (once: double-click **Make desktop shortcut.bat**): puts the tree icon on the desktop and in the
Start menu, with the keys Ctrl + Alt + A. It opens Aangan in its own window, starting it if needed, with no black
window; closing that window stops Aangan a few seconds later (a Sync still running is finished first). Nothing starts
with Windows.

**Aangan's messages** go to `aangan.log` in the register folder (`data_dir`), however Aangan was started: from
**Start Aangan.bat** they also show in its black window; from the Aangan icon the log is the only place. The file is
cut at 5 MB and the last 5 cut files are kept (`aangan.log.1` to `aangan.log.5`). It holds no patient details: no
names, numbers or what was typed. An error is written as its kind and where in Aangan's code it happened. When asking
for help, this file is what to send.

While Aangan is open it copies `register.db` once a day into `backups` inside the register folder (the last 30 are
kept), with the papers, and also into `backup_dir` if you set one.

The copy in `backup_dir` is not locked: it is the plain register file and the paper photos, so the clinic can restore
from it without the clinic key. It is meant for a USB disk kept at the clinic. Aangan does not use a `backup_dir` that
is a cloud-synced folder or inside one (a folder named OneDrive, OneDrive - …, Dropbox, Google Drive, My Drive or
iCloudDrive, at any level of the path), or that is the folder chosen for Sync → **Use folder** or inside it. It
writes nothing there, notes why in its messages (`aangan.log`), and the Sync page says so. The locked copy for the
cloud goes through Sync. The Sync page shows where the extra copy goes, next to the dates of the last backups.

## Entering patients and visits

- **+** (next to the search box) opens the New patient form. Short lists are tap buttons; dates can be typed in AD
  or BS.
- **Address**: Province → District → Municipality → Ward dropdowns (all 753 local levels, English and Nepali, from
  [local-states-nepal](https://github.com/sagautam5/local-states-nepal), MIT), or type a few letters in
  *Find place*. Tole suggestions come from the clinic's own records.
- **Medicines** (Bahmni-style drug orders): the medicine (a short common list of generic names, then generic +
  strength + form, then every registered brand from the DDA list that ships with Aangan), dose pattern like `1-0-1-0-0`, unit,
  how often, with food, route, what for, start, how long, stop + reason. One-tap favourites are learnt from the
  clinic's own use. A follow-up carries over *Medicines now*; change what changed, press **Stop** for what stopped.
  Allergies are recorded as the patient tells them.
- **Lab reports**: **+ Lab report (type in)** on a patient's page, with the lab's name as printed.
- **Papers**: *+ Add document* on a patient's page takes photos or PDFs (several pages = one paper), from this PC
  or from a phone on the clinic Wi-Fi (*Photo from phone*). Photos are cut out, straightened and whitened; check
  each page. *Replace* keeps the old copy; *Remove* hides with a reason. Files are kept in `documents` inside the
  register folder and copied with the backups.
- **Print** on a visit opens it as one page to print or save as PDF, for the patient to take home: the clinic's
  name, the patient's name and clinic number, then the answers in the order the visit's form asked them, in English
  and Nepali. Questions left blank are left off. Nothing is added: no ranges, flags or words about what a value means.
- **Reports** (doctors and the owner): the patients seen between two dates, counted by BS month (or BS year, for a long
  period): patients seen, new patients, visits and typed lab reports, and saves per form. Add up to three conditions on
  any answer (for example *latest HbA1c is at least 8*, *Other health problem is Type 2 diabetes*) to list those
  patients, each with a link to their page; a condition looks at the whole record up to the end date, and a number
  uses its latest reading. *Show readings of* adds one number's readings in the period for each listed patient.
  Counts and answers as recorded: no averages, ranges or flags. The owner can download the list as a CSV file (it
  has mobile numbers, and the download goes in the audit trail). The CSV shows codes saved with the matching
  answers and with the first and latest readings. The report is in the address, so a bookmark opens
  it again. Reports are counted on the clinic PC, not on the phone.
- **+ New visit** opens the follow-up form (vitals, main complaint, allergies, medicines and assessment open; the
  rest one tap away). **Edit** keeps the old value under *Corrections*; nothing is ever deleted.
- Every patient gets a permanent clinic number (the clinic's prefix and five digits), shown and searchable.

## The patient page and search

- **Search**: name, any part of a phone number, clinic number, address, referred by, accompanied by, profession,
  family history, medicines (also by generic name and class), allergies, diagnoses, main complaint, visit notes,
  papers and lab tests. Every word must match; spelling variants (Shrestha/Shresta) and Nepali letters
  (कालीमाटी → Kalimati) match too. The tabs (All, Patient, Diagnosis, Medication, Symptoms, Lab test, Notes)
  narrow the results.
- **Patient page**: details, **Story so far** (one row per long-term condition: known since, first medicine and
  when it started, what changed, taking now; made from what was typed, and *Correct* saves only what changed),
  medication history, visits, values by visit (blank stays blank; no colours or labels), papers and corrections.

## Medicine information

Open **Medicine information** under a drug name during a visit or in the patient's medication history. The optional panel shows an unchanged introduction from NHS Medicines A to Z for a matched medicine. It works offline and the source link opens the full NHS article when internet is available. Medicines without a matching article can still be recorded normally.

The expanded bundle was checked against the 25 November 2026 DDA export. One NHS article can cover multiple brands with the same verified ingredients. When the NHS article has a narrower formulation scope, Aangan requires a matching recorded form.

Information from the NHS website is licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Section 3 of the [NHS terms and conditions](https://www.nhs.uk/our-policies/terms-and-conditions/) covers reuse. Each excerpt links to its source and shows the copy date. To refresh the bundle in `register/static/nhs-medicines.json`, check the current reuse terms and exclusions, verify the medicine match, and copy complete introductory paragraphs verbatim. Update the copy date after reviewing the entire bundle. App updates carry the refreshed text to offline clinics.

## Open an Abhilekh share

On the clinic PC, sign in as a doctor or owner and open the patient's clinic record. Under **Open an Abhilekh share**, scan the patient's QR, choose a QR image, or paste the share link. Opening a share needs internet. The patient picks what to share and can stop the 15-minute share at any time.

The Aangan preview is read-only and links to the watermarked originals in Abhilekh. If the patient allows a copy, the clinician can confirm saving the selected text and printed results to the clinic record. The saved entry shows the source, clinician and time. Original photos stay in Abhilekh.

## Clinic accounts and forms

Set up the owner account when you first open the clinic PC app. An existing installation with a superadmin
PIN asks for it when creating the owner. Use your name in the header to manage clinic accounts, run a local
backup, or see the audit trail. The owner can reset users’ PINs, change roles, and disable access. Each account
can carry a **Council registration number** (for example NMC 12345); a note signed from that account keeps the
number with the name, and a later change of the number never rewrites a note already signed. To reset a
forgotten owner PIN from the clinic PC, run `python -m register reset-owner-pin --user <username>`; the command
prompts for the new PIN. Named accounts belong to the local clinic database.

Open **Forms** as the owner. Start with the usual forms or with the New patient form. Create a form, copy a
published form, or import an `aangan.form.v1` file. Add bilingual sections and questions, reorder them, and
preview the draft at phone or PC width. Question types include text, number, date, single choice, yes/no,
checklist, labels, and calculated numbers. Visibility rules reference earlier fields. You can also add repeating
sections.

- **Add from the library** shows the forms bundled with the app. Review the author, licence and
  description before opening a form as a draft. The library works offline and updates with Aangan.
- Import **Symptoms by body region** from the library and publish it to use it on visits. Choose a
  region and tick the symptoms the patient reports. The checklist keeps selections as you move
  between regions. Owners can also group the choices in a checklist they add to another form.
  [Symptom sources](forms/symptom-sources.md)

- **Save draft** keeps work in the clinic database. **Publish** puts the version in use for new visits.
  **Put back** republishes an earlier version. A visit made with a published form keeps the form it used.
- Form files contain definitions only. Export an in-progress form from the editor, or reuse an imported
  question with the same meaning. Use **Sharing details** to set the author, licence and description before export.
  The default for the form definition is CC BY 4.0. Standard codes carry their own terms.
- Set or clear a question’s LOINC code, and a choice’s optional ICD-11 and ICD-10 codes, in **Question settings**.
  NP Core FHIR needs the ICD-11 code for a health problem to count as NP Core.
  ICD-10 fields start blank. The codes travel with exported forms and stay with the version used to record a visit.
- Staff register patients and record vitals or lab reports. Doctors and owners can edit and sign clinical
  notes. An edit to a signed visit requires a new signature. When named accounts are active, changes from the
  remote viewer wait for a signed-in clinician to review and apply them on the clinic PC.

## Sync: the locked copy in the clinic's Google Drive (phone app and off-site backup)

The register stays on this PC. **Sync** (top of the page) sends a locked copy to a folder "Aangan mirror" in the
clinic's own Google Drive: every patient's page (the index the phone app reads), the whole register (the off-site
backup; Google keeps earlier versions for 30 days) and each page of each paper once. Every file is locked with
AES-256-GCM before it leaves the PC; file names are random. Aangan asks Google only for `drive.file`, so it sees its
own files and nothing else in the Drive.

Set up once:
1. In Google Cloud, make a project for the clinic with the Drive API on and a *Desktop app* OAuth client (scope
   `drive.file`). Save its JSON as `google-client.json` in the register folder. Never in Drive, e-mail or any AI.
2. Set `google_account` in `config.ini` to the clinic's Google account (optional: it only fills in the sign-in page).
3. Sync → **Connect Google Drive**, and sign in with that account.
4. Sync → **Show and print the recovery key**; keep the paper at home. The clinic key itself is `clinic-key.json`
   in the register folder and never leaves the PC except to the phones you add.

Choose **Preview Sync** to see how many papers and photos can be reused, need an upload, or are missing.
Then click **Sync now** before shutting down. The first sync can take a while. Later runs reuse matching
encrypted files, even if the register folder moved. An unchanged copy does not need another upload.
If a file is missing or the upload stops, Sync keeps the previous complete index and backup.

Aangan recognizes older Excel registers automatically. It shows the original history, photos,
earlier papers, and Criteria for Health Restoration on the clinic PC and includes them in the
encrypted copy on the next successful Sync. Keep the original photo and paper folders available
to the clinic PC. Clinics can set their own `criteria_heading` in `config.ini`.

**Working away**: on the clinic PC, open **Sync → Show the device code**, choose a clinic account, and click **Sync now**
to publish that account's access. Open `clinic.abhilekh.org/remote/` on the other device and scan the device code.
The code carries the clinic key and the clinic's own Google Drive pass (its Desktop sign-in and the PC's lasting
`drive.file` access), so the device fetches the locked copy and sends its locked notes without any Google sign-in, and
no Google project but the clinic's own is involved. The pass stays on the device locked with the clinic key and the
device's PIN. The copy opens with this device's PIN. Notes reach the register when the owner clicks Sync. A recovery
key alone opens a read-only copy from a synced folder or a direct link.

**OneDrive or Dropbox**: in Sync, enter the full path to a folder the cloud provider's desktop app keeps in sync,
then choose **Use folder**. Sync writes an encrypted `Aangan mirror` subfolder there. On the other computer, use Chrome or Edge
to choose that folder. A direct HTTPS download link to `index.aan` that the browser can fetch also opens a read-only copy.
Use the synced folder for papers and sending changes. Keep the device code and recovery key on the clinic's devices.

**A copy that stays in Nepal**: the same **Use folder** works with any folder the clinic controls: a Nepali cloud
provider's synced folder, a network drive in the clinic, or an external disk. Nepal's EMR directive (2081, §39(3))
asks government health facilities to keep data on government servers or on servers inside Nepal; a folder kept by
such a provider meets that while Google Drive does not. The files are locked with the clinic key wherever they go.

Google Drive is the default. Tests cover a simulated Google Drive, a local folder, and a browser-accessible direct link.
Live OneDrive and Dropbox accounts have yet to be tested.

## Two-step sign-in for the owner

Under **Account**, the owner can turn on two-step sign-in with any authenticator app (it works offline). Sensitive
actions then ask for a 6-digit code: accounts and PINs, restoring, the Sync key and destination, the recovery key,
corrections and whole-register downloads. Keep the 8 recovery codes safe. If the phone and the codes are both lost,
the local owner recovery on the clinic PC (`python -m register reset-owner-pin --user <owner>`) resets the PIN and turns two-step
sign-in off. Nepal's EMR directive 2081, §46(10) asks for two-factor sign-in for sensitive matters.

## Correcting a saved visit

A saved visit is changed or removed only with a reason: a mistake when it was entered, or the patient's own details
changed (with the evidence they showed). The owner's own correction is made at once. Anyone else's waits for the
owner, and the visit stays as it was until the owner clicks **Approve correction** (or **Decline**, with a reason).
The old values always stay in the record. This follows Nepal's EMR directive 2081, §35.

## Nepal's national FHIR format (NP Core)

Aangan always includes an export to NP Core FHIR (`np.core#1.0.0`, FHIR R4), the format the Ministry of Health and
Food Safety published for exchanging health records. A doctor or the owner clicks **Download as FHIR** on a patient's
page for one Bundle; the owner downloads the whole register from **Sync** as NDJSON files in a zip. Both are logged in
the audit trail.

Export only: Aangan's register stays the master and nothing is sent anywhere. A resource claims an NP Core profile
only when it meets it. `report.json` in the zip counts the rest and says why, for example health problems (NP Core
requires ICD-11; Aangan doesn't guess codes) and visits when `facility_code` is not set in `config.ini`.

## The live demo (clinic.abhilekh.org)

`clinic.abhilekh.org` opens a live demo: a sign-in page with one account per role (owner, doctor, staff, read-only),
then Aangan's real screens with a made-up clinic stamped SAMPLE · नमूना. It is the real program: Aangan's own Python
(`register/`) runs inside the visitor's browser with [Pyodide](https://pyodide.org), and `register/demo.py` makes the
made-up clinic and answers the screens with the clinic PC's own request handler. Everything is kept only in that
browser; **Start over** brings the made-up clinic back. In the demo the roles only show what each may do; real
accounts on the clinic PC come in the accounts phase.

The pieces: `register/static/demo/` (sign-in page, accounts, the page's bridge, the worker that runs Python) and
`register/static/sw.js` (sends the demo screens' requests to that page). The deploy (`npx wrangler deploy`) first
runs `npm ci && node tools/demo_build.mjs`, which copies Pyodide from npm and this commit's Python into
`register/static/demo/build/` (never committed). To try it on this PC: `npm install && npm run build`, serve
`register/static` on `http://localhost`, and open `/demo/`.

## Development

```
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q tests
```
The tests type a small made-up clinic in through Aangan's own saving code. The browser tests need Chromium and
Playwright; they are skipped when Chromium is not installed.

## Licence

This material contains content from LOINC ([http://loinc.org](https://loinc.org/)). LOINC is copyright ©
Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is
available at no cost under the license at [http://loinc.org/license](https://loinc.org/license).
LOINC® is a registered United States trademark of Regenstrief Institute, Inc.

See [sources and terms for standard codes](codes/README.md#sources-and-terms).

Copyright © 2026 Zen Healthcare.

Aangan is free software under the GNU Affero General Public License, version 3 (see `LICENSE`).
Anyone may run, study, change and share it; anyone who offers a changed version to others over a network
must offer them its source code too.

Aangan records and shows what the clinic enters. It gives no medical advice and makes no diagnosis.
It comes with no warranty (sections 15 and 16 of the licence); each clinic is responsible for its own records.

### Restore a backup

> **Restore before Sync.** On a new or reinstalled PC for a clinic that already has a cloud copy, restore first and
> Sync afterwards. Aangan enforces this: while this install has no clinic key and the clinic's cloud folder already
> exists, Sync, Preview Sync, the recovery-key page and the device code all refuse, with the message *"This
> installation has no clinic key. Restore the existing clinic first. Sync is disabled to protect your cloud
> backup."* A Sync from such an install would make a new key, and the printed recovery key could no longer open
> the copy. After a cloud restore, this PC holds the original key again and Sync continues where it left off.

Sign in as the owner on the clinic PC. Open **Sync → Backup copies → Restore a backup**.
On a fresh install, set up a temporary owner account first. After restoring, sign in with
an owner account from the restored register.

- **Local backup.** Enter the full path to the dated register file in the backup folder.
  Keep the folder's accompanying `documents` directory beside that file.
- **Encrypted cloud copy.** Connect the same clinic Google account with its Google desktop
  sign-in file, then enter the printed recovery key. Sync once from the old PC with this
  release to prepare the cloud copy for restore.

Aangan saves the current database as `register.db.before-restore-…` in the data folder
and retains its paper files. Each successful restore appears in the owner audit log.

### Run the sample pilot drill on Windows

Double-click **Pilot drill.bat** from the extracted app folder. Windows needs Python 3.10 or
newer, Chrome or Edge, internet access for setup and Google Drive, and a Google Desktop OAuth
client JSON file. Have paper and a pen ready. Copy the key when the drill shows it, enter
the path to the client file, and choose the clinic's Google account in the browser. Return
to the drill window and type the key from paper when asked. The app folder needs write
access for the report.

The drill installs its dependencies in a temporary Python environment. It makes two temporary
registers, uses SAMPLE records and sends the encrypted copy to a newly created **Aangan pilot
drill** Drive folder. It also checks the B2d folder transport in a temporary local folder, and
runs the restore a fresh install really does, on a folder copy: Sync makes a clinic key, a fresh
install refuses to Sync until it restores, the restore writes the key and the Sync record, the
restored key matches the printed one, and the next Sync sends only what changed. That step never
touches Drive, and its temporary keys are deleted with the drill's files. The normal clinic
settings, register and Drive mirror stay outside the drill.

**Aangan pilot drill report.txt** appears beside the launcher. It shows the counts, results,
timings and cleanup status. Share only that report file. If Drive cleanup fails, review the
failure before rerunning. The owner reviews the sample drill result before approving real
patient entry.
