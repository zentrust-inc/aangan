# Aangan v1.2.5

An update keeps your data folder; Aangan copies the register (`register.db.before-v1.2.5`) before it starts.

New in this release, so the clinic PC has what the phone site (clinic.abhilekh.org) already has:

- **Send a paper to the patient's Abhilekh.** On the patient's page, under **Papers**, click **Send to the patient's
  Abhilekh**, then **Make the QR**. The patient scans it with their phone and finds the paper under **Waiting for
  you**; it joins their record only if they choose **Add to my papers**. The paper is locked with a new key that is
  only in the QR, and Abhilekh keeps it for 24 hours at most. Nothing in the clinic record changes.
- **Check in with Abhilekh at the desk.** Next to the search box, click **QR**, then **Make the QR**. The patient
  scans it, picks the papers to show and confirms on their own phone. Their name appears on the desk screen, and on
  the patient's page the Abhilekh share is already filled in for a doctor or owner to open. The QR runs out after
  10 minutes; the share lasts 15 minutes.
- **Correct an imported patient's details.** For a patient whose record came from an earlier register,
  **Correct details** on their page opens the name, phones, address and other details as they were imported. Choose
  why, write the reason and save. The owner's correction is made at once; a doctor's or staff member's waits for the
  owner. The old values stay in the record, and the imported files are never changed.
- **Many dated photos of a patient.** Under **Photos**, click **+ Add photo**: **Choose files**, **Webcam** or
  **Photo from phone** on the PC. Each photo keeps its own date, the newest shows at the top, and **Remove** hides a
  photo with a reason. Staff may add photos.
- Four new help pages, in Nepali and English, show each of these.

The two Abhilekh steps need internet only at the moment someone clicks **Make the QR**; the rest of Aangan works
offline as before. On phones and in the demo these two buttons stay hidden, because they need the clinic PC.

This changes only the clinic PC. Phones and notebooks need nothing new.

# Aangan v1.2.4

An update keeps your data folder; Aangan copies the register (`register.db.before-v1.2.4`) before it starts.

New in this release: **printout layouts**, so a patient's visits can be printed from Aangan in place of the Excel sheet.

- **One page for all of a patient's visits.** Tables of numbers across the visit dates, graphs, and the clinic's
  own text. Numbers imported from Excel and numbers saved in Aangan sit side by side, by date.
- **The clinic writes its own layout.** In **Forms**, under Printout layouts, click **New layout**. Each row can show a
  recorded number or one worked out by a formula, such as {weight} / ({height} / 100) ^ 2, with an Ideal column, a
  limit printed in bold and a note. A graph can shade the clinic's ideal band. Each save is a new version, and the
  earlier versions are kept.
- **The page says the clinic wrote it.** The ideal text, the shaded bands, the bold limits and the notes are the
  clinic's own words, and the printout says so. Aangan ships no clinic's own layout.
- **Print from the patient page.** Each layout has its own **Print** button there; **Print or save as PDF** prints it.
- Two new help pages, in Nepali and English, show how to make a layout and how to print one.

This changes only the clinic PC. Phones and notebooks need nothing new.

# Aangan v1.2.3

An update keeps your data folder; Aangan copies the register (`register.db.before-v1.2.3`) before it starts.

Fixed in this release:

- **A new visit counts for a patient from the Excel register.** A visit added in Aangan (on the PC or from a phone)
  for a patient carried over from Excel now shows in the patient's header (the number of visits and the dates), its
  vitals appear as a new column in **Values by visit** beside the Excel visits, and search finds what was typed.
  The patient's name, phones, History note and Excel visits stay exactly as the import wrote them.
- **Visits already added are counted once at start.** The first time v1.2.3 starts, it brings the count up to date
  for any visits added to Excel patients while v1.2.2 or earlier was in use.

This changes only the clinic PC. Phones and notebooks need nothing new; they show the new visits after the next Sync.

# Aangan v1.2.2

An update keeps your data folder; Aangan copies the register (`register.db.before-v1.2.2`) before it starts.

**Phones and notebooks scan once.** The device code on the clinic PC (**Sync** → **Show the device code**) now also
carries the clinic's own Google Drive pass. Scan it, set a PIN, and the device gets the records from the clinic's
Google Drive by itself: nobody signs in to Google on the phone, and only the clinic's own Google sign-in is used, so
any clinic can use Aangan with its own Google account, Gmail included.

- **Update the clinic PC first.** The phone site already expects the new code; a PC still on v1.2.1 shows the old
  code, and a phone can't get the records with it.
- **Each phone or notebook set up before this scans the new code once:** **Lock** → **Scan a new code**.
- **A lost phone or notebook:** see "When something goes wrong" for how to end its pass.
- **An editing code added after the last Sync** now gets the newer copy instead of staying read-only.

Also fixed in this release, so the phone and notebook copy (clinic.abhilekh.org) works as the clinic PC does:

- **Search finds the same patients on a phone as on the PC.** A search by lab test, or by part of a phone number
  (with or without spaces or dashes), now gives the same list on both.
- **The phone suggests medicine names** from the clinic's medicine list as you type, as the PC does.
- **The phone warns when a National ID number is already used** by another patient, in the PC's words.
- **The phone shows the same clinic status** as the PC.
- **The phone checks a visit with the PC's own rules before keeping it.** A weight that is not a number or looks
  like a typing mistake, a National ID number with the wrong number of digits, an impossible date, a form the clinic
  does not have, or a change to a saved visit without a reason is now refused at once, in the same words as on the
  PC, while the patient is still there. Before, the phone kept these and the PC held them at Sync, often days later.
  If the phone has not finished getting ready to check, it keeps the visit as before and the PC checks it at Sync.

Still made only on the clinic PC, as before: forms, accounts, Sync, removing a visit, approving corrections, sharing,
restoring and plugins.

# Aangan v1.2.1

An update keeps your data folder; Aangan copies the register (`register.db.before-v1.2.1`) before it starts.

Fixed in this release:

- **Photos and papers open fitted to the screen.** A patient photo or a page of a paper used to open at full size,
  so only a corner of it showed. It now opens whole, fitted to the screen. **+** and **−** zoom in and out (a click or
  a double tap on the picture does too, and two fingers on a phone), and **Fit** shows the whole picture again.
- **Each photo can be seen large.** When a patient has more than one photo, or a paper has more than one page,
  **◀** and **▶** (or the arrow keys, or a swipe on a phone) move from one to the next, each one large, with a count
  such as 2 / 3. On the PC, the patient's other photos show as small pictures under the main one.
- **A new help page, "Look at photos and papers"**, in Nepali and English, and a short note in the how-to guides for
  the owner and doctors and for the front desk. The Nepali text awaits native review.

# Aangan v1.2.0

Made for Nepal's Integrated EMR Operation and Management Directives, 2081. An update keeps your data folder; Aangan
copies the register (`register.db.before-v1.2.0`) before it upgrades its format. Version 1.1.0 was not published on
its own: coming from v1.0.0, everything listed under v1.1.0 below is in this release too.

New in this release:

- **HMIS for government health facilities.** Reports › HMIS monthly sheet now asks which form your facility sends:
  HMIS 9.3 (health posts, primary health care centres, urban health centres, community health units), HMIS 9.4
  (government hospitals) or HMIS 9.5 (private and non-government facilities). All three follow the 2082/83 edition of
  the forms, each with its own list of diseases, and the sheet remembers your choice on this PC.
- **Emergency visits counted apart.** Section 18a (common emergency diseases) and, on HMIS 9.4 and 9.5, Emergency
  Services by age group and sex. In Forms › Form settings › HMIS register, the owner marks the form used for the
  emergency service; its visits count there and no longer as outpatient visits. Visits saved earlier keep the
  setting their form had then.
- **The emergency service register (HMIS 8.3)** is in the form library: one visit is one line of the register,
  column by column, with the register's own code lists, already marked as the emergency form. Name, national ID,
  age, sex and address come from the patient's record.
- **Two corrections to the HMIS 9.5 disease list.** Row 054 (reproductive tract infection, female) is ICD-11
  GA0Z, as printed, and row 043 is for female patients only. A health problem coded GA0Z now finds its row.
- **Aangan's messages are kept in a file, however Aangan starts.** `aangan.log` in the data folder now gets
  Aangan's messages whether it was opened with the Aangan icon or with **Start Aangan.bat** (which still shows them in
  its black window too). The log holds no patient details. It is cut at 5 MB, and the last 5 cut files are kept.
- **How-to guides for clinics.** Setting up the clinic PC, daily use for the owner and doctors, daily use for the
  front desk, a checklist to protect the PC, and one page for when something goes wrong, in English and Nepali. They
  are on GitHub in `docs/guides`, not in the ZIP; print them for the clinic. The Nepali text awaits native review.
- **The extra backup copy stays at the clinic.** The extra daily copy (`backup_dir` in config.ini) is not locked,
  so Aangan no longer writes it into a folder that a cloud app syncs (OneDrive, Dropbox, Google Drive, iCloud) or
  into the Sync folder. The Sync page says where the extra copy goes. The locked copy for the cloud goes through
  Sync, to Google Drive or to a folder you choose, for example one kept inside Nepal.

# Aangan v1.1.0

Made for Nepal's Integrated EMR Operation and Management Directives, 2081. An update keeps your data folder; Aangan
copies the register (`register.db.before-v1.1.0`) before it upgrades its format.

New in this release:

- **Self-evaluation for registration.** For the registration file the directive asks for (Annex 2), Aangan makes
  its own self-evaluation from its tests: each clause, what Aangan does, what is still open, and whether every
  proving test passed. Developers run `python tools/compliance_report.py --docx <file>`; each build keeps a copy.
- **National ID number (NIN).** New patient asks for the National ID number first: the 10 digits on the National
  Identity Card, typed with or without spaces or dashes, in English or Nepali digits. Search finds the patient by it.
  If the number is already on another patient, Aangan says so at once and asks before saving.
- **IDs and who pays.** New patient also asks for the Health ID, or another ID when there is none (health insurance
  card, citizenship, voter ID, driving licence, senior citizen card), and who pays for the visit (self, health
  insurance, Social Security Fund, other). Follow-up asks who pays. Search finds a patient by either number. None of
  it is required.
- **Two-step sign-in for the owner.** Nepal's EMR directive (§46(10)) asks for two-factor sign-in for sensitive
  matters. Under Account, the owner can set up an authenticator app on their phone (no internet or SMS needed) and
  gets 8 one-time recovery codes. After that, changing accounts, restoring, the Sync key, corrections and
  whole-register downloads ask for a code; one code lasts 15 minutes.
- **Corrections need a reason and the owner's permission.** Nepal's EMR directive (§35) says a saved record is
  not amended, except to change the patient's own details (with evidence) or to fix a mistake, with the permission
  of the head of the health institution. Editing or removing a saved visit now asks why. The owner's own correction
  is made at once. Anyone else's waits, with the visit unchanged, until the owner approves it on the visit or under
  Account. The old values always stay in the record, and the visit shows who asked, why, and who decided.
- **Discharge summary (Schedule 6).** A new form in the library follows the discharge summary of the Public Health
  Service Regulations 2077, Schedule 6, field by field. When printed, it carries the patient's age, address and
  phone from the register, and lines for the doctor's and the consultant's signatures.
- **ICD-11 codes.** Beside each health-problem choice, the owner can now enter an ICD-11 code as well as ICD-10
  (Forms › Question settings › Answer codes). Nepal's NP Core FHIR needs ICD-11 on health problems. Aangan never
  converts one into the other.
- **Nepal's national FHIR format.** A doctor can download a patient's record as NP Core FHIR (the ministry's
  np.core 1.0.0) from the patient page; the owner can download the whole register from Sync. Any system that reads
  NP Core can take it in, so the clinic can take its record anywhere. A file says plainly which parts can't yet meet
  NP Core and why (for example, NP Core needs ICD-11 codes on health problems).
- **The clinic number as a QR.** The printed visit page carries the clinic number as a QR code. A QR scanner at the
  front desk types it into Search.
- **Council registration numbers.** Each account can carry one (for example NMC 12345). A note signed from that
  account keeps the number with the name.
- **Facility code.** Set `facility_code` in `config.ini` to the clinic's Health Facility Registry code; it appears on
  printed pages and in the Reports CSV.
- **Medicine codes.** Medicines from the list carry their WHO ATC code in the record, ready for exchange later. The
  printed page shows no codes.
- **Referral slips.** The referral slip and the feedback referral slip of the Patient Referral National Directive
  2081 (Department of Health Services, Annexes 2 and 3) are in the form library, every field in the same order. When
  printed, they carry the patient's age, address and phone from the register and lines for the signatures and stamp.
- **HMIS monthly sheet.** Under Reports, a doctor or the owner picks a Nepali month and gets the counts the HMIS
  monthly report (HMIS 9.5) asks for: New Clients Served and Total Clients Served by the form's age groups and sex,
  and new health problems by ICD-11 code and sex. As the HMIS guideline 2082 says, "new" starts again each fiscal
  year (from Shrawan 1). Copy them into the monthly report, on paper or online; Aangan sends nothing.
  Health problems without an ICD-11 code are listed apart, so the owner can add codes in Forms.
  Each ICD-11 code shows its row on the form (serial number and name, from the form itself), with the two total
  lines under section 18.
- **Plugins.** Other programs on the clinic PC (billing, pharmacy stock, a lab link) can now work with Aangan through
  its local plugin API. The owner adds each one under Account › Plugins and gives it one role (doctor, staff or
  read-only, never owner). It can read and save only what that role can, every call it makes is in the audit trail,
  and the owner can switch it off at any time. Aangan sends nothing anywhere through it. For developers:
  `docs/plugin-api.md`.

# Aangan v1.0.0

This is the first versioned Windows package. It includes the clinic register, the form builder, printed visits, reports, Sync with a locked cloud copy, and the offline medicine reference. Check About or Sync to see the installed version.

New in this release:

- **Help inside the app.** Every screen has Help · मद्दत, and the Help page lists the tasks for your role in Nepali and English, with steps you can print.
- **The whole Nepal medicine list.** The medicine box finds every brand and generic registered with the Department of Drug Administration (21,050 products, copied on 25 November 2026), with no setting needed.
- **Restore before Sync.** On a new or reinstalled PC for a clinic that already has a cloud copy, Aangan asks you to restore first. It will not make a new clinic key over your existing cloud backup.

An update keeps the existing data folder. Aangan takes a copy of the register before advancing its database format. See the README for installation, updating and removing the app.
