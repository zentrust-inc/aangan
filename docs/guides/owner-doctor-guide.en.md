# Aangan for the owner and doctors

Daily use of Aangan, the clinic register. For the clinic owner and the doctors. Staff have a shorter guide:
[front desk and clinic staff](front-desk-guide.en.md).

Nepali: [मालिक र चिकित्सकका लागि](owner-doctor-guide.ne.md)

Aangan records and shows what the clinic enters. It adds no interpretation, ranges, flags or advice. Every screen
has a **Help · मद्दत** panel, and **All help · सबै मद्दत** lists the help pages for your role.

Names in the examples are made up (SAMPLE).

## Who can do what

| Role | Can do |
|---|---|
| **Owner** | Everything: accounts, Forms, Sync, restore, approving corrections, the CSV and whole-register downloads |
| **Doctor** | Clinical notes, signing notes, Reports, the HMIS sheet, a patient's FHIR file |
| **Staff** | Registering patients, vitals, typed lab reports, papers; other forms only if the owner allows |
| **Read-only** | Looking only |

The clinic PC enforces this. A button a role may not use is hidden, and the PC refuses the action anyway.

## Every day

1. Open Aangan with the tree icon (or **Start Aangan.bat**). Sign in with your **Username** and **PIN**.
2. Work with patients (below).
3. Owner, before closing: click **Sync** at the top, then **Sync now** (if Sync is set up). Wait until it finishes.
4. Close Aangan. If you leave the PC during the day, click your name (top right) → **Sign out**, or press
   **Windows key + L**.

The daily backup runs by itself while Aangan is open. **Text size** (top of the screen) makes the letters larger
on this PC.

## Find a patient

1. Type in the big search box: name, any part of the phone number, clinic number, National ID number, place,
   medicine, diagnosis, anything recorded. Nepali letters and spelling variants match too.
2. The tabs (All, Patient, Diagnosis, Medication, Symptoms, Lab test, Notes) narrow the list.
3. Click the right name. The patient's page opens.

Always search before registering, so nobody is registered twice.

## Register a new patient

1. Search first. If there is no match, click the green **+** next to the search box.
2. The **New patient · first visit** form opens. **Full name** (नाम / थर) is required. Fill in what you know:
   sex, date of birth, mobile number, **National ID number (NIN)**, address. Dates can be typed in AD or BS.
3. Leave blank what you don't know. Nothing else is required.
4. If the NIN is already on another patient, Aangan says so at once and links to that patient. Check before saving.
5. Click **Save**. The patient's page opens with the new **Clinic number**. Give it to the patient.

Example: SAMPLE Sita Namuna, clinic number C-00042.

## A visit

1. On the patient's page, click the button for the visit, for example **+ Follow-up visit**, **+ Vitals only** or
   another form the owner published.
2. Check **Visit date**. The buttons **English · नेपाली · Both** choose the language of the form.
3. Fill in what was asked and found. A follow-up opens vitals, complaint, allergies, medicines and assessment; the
   rest is one tap away.
4. **Medicines:** type a few letters; the list has generic names and every DDA-registered brand. A follow-up carries
   over what the patient takes now: change what changed, click **Stop** for what stopped (with the reason).
   **Medicine information** under a medicine's name shows an unchanged introduction from the NHS website, where one
   is bundled.
5. Click **Save**. The visit appears under **Visits** on the patient's page.

**Sign the note (doctors and owner):** on the visit, click **Sign note** and confirm. The note keeps your name and
your **Council registration number**. An edit to a signed visit needs a new signature.

**Lab reports:** **+ Lab report (type in)**. Set **Report date** to the date printed on the report, type the lab's
name, and type each result with its unit as printed.

**Papers (photos or PDFs):** under **Papers**, **+ Add document**. Choose the kind and the date written on it, then
**Choose files**, or **Photo from phone** to take photos with any phone on the clinic Wi-Fi. Check each page, then
**Save paper**. **Replace** keeps the old copy; **Remove** hides it with a reason.

**Look at a photo or a paper:** click it. It opens whole, fitted to the screen. **+** or a click zooms in (on a
phone, tap twice or spread two fingers), and **Fit** shows it whole again. When there are more photos, or more pages,
**▶** and **◀** (or the arrow keys, or a swipe on a phone) go to the next one. **← Back** closes it.

**Print:** on a visit, click **Print**, then **Print or save as PDF**. The page carries the clinic's name, the
patient's name and clinic number (also as a QR code), and the answers as recorded, in English and Nepali. Questions
left blank are left off. Codes are not printed.

**Story so far (अहिलेसम्मको यात्रा):** one row per long-term condition: known since, first medicine, what changed,
taking now. **+ Add condition** adds one; **Correct** saves only what changed.

**Open an Abhilekh share (doctors and owner):** the patient shows a QR from their Abhilekh app. On their page, under
**Open an Abhilekh share**, click **Scan QR**, **Choose QR image**, or paste the link and **Open link**. This needs
internet. The share is read-only and marked "Shared by the patient · from Abhilekh". To keep a copy, the patient must
allow it; then click **Save shared text to this record**.

## Correct a saved visit (with the owner's approval)

A saved visit is changed only with a reason, and with the owner's permission (EMR directive 2081, §35). The old
values always stay in the record.

1. On the visit, click **Edit** and make the change.
2. Under **Why is this saved visit changed?**, choose **A mistake when it was entered** or
   **The patient's own details changed**. For the second, type the **Evidence the patient showed**.
3. Type the **Reason** and click **Save**.
4. The owner's own correction is made at once. Anyone else's waits: the visit shows
   **Correction waiting for the owner** and stays as it was.
5. **Owner:** waiting corrections are listed on **Account** under **Corrections waiting for you**. Open the visit and
   click **Approve correction**, or **Decline** with a reason the person will see.

To remove a visit saved by mistake: **Remove** on the visit, with the reason. It is hidden, never deleted, and also
waits for the owner unless the owner did it.

## Discharge summary (Schedule 6)

For an admitted patient who goes home. It follows Schedule 6 of the Public Health Service Regulations 2077.

1. **Owner, once:** **Forms** → **Add from the library** → Discharge summary (Schedule 6) → **Import as draft** →
   **Publish**.
2. **Doctor:** on the patient's page, click **+ Discharge summary (Schedule 6)**, fill it in and **Save**.
3. Click **Print** on the visit, then **Print or save as PDF**. Age, address and phone print from the register.
   The doctor and the consultant sign on the printed lines.

The **Referral slip** and **Feedback referral slip** (Patient Referral National Directive 2081, Annexes 2 and 3) work
the same way.

## Emergency register (HMIS 8.3)

1. **Owner, once:** **Forms** → **Add from the library** → Emergency service register (HMIS 8.3) → **Import as draft**
   → **Publish**. It is already marked as the emergency form (**Form settings** → **HMIS register** →
   **Emergency service (HMIS 8.3)**).
2. Each emergency patient is one visit with this form: one line of the register. Name, NIN, age, sex and address
   come from the patient's record.
3. For ICD codes, the owner sets ICD-11 codes on the health-problem choices in **Question settings**. Aangan adds no
   codes by itself.

Visits saved with this form count as emergency visits in the HMIS sheet. Visits saved earlier keep the setting
their form had then.

## Reports and the HMIS monthly sheet (doctors and owner)

**Reports:**

1. Click **Reports** at the top.
2. Under **Patients seen**, set **From** and **To**, or click **Last 12 months**, **This year (BS)** or **All time**.
3. Optional: **+ Add a condition** (up to three), for example a lab value at least a number, or a health problem.
   **Show readings of** adds one number's readings for each listed patient.
4. Click **Show**. Counts by BS month, and the list of patients, each linked to their page.
5. Owner only: **Download as CSV**. It has mobile numbers and is written in the audit trail. Keep it on this PC.

**HMIS monthly sheet (HMIS मासिक विवरण):**

1. In **Reports**, under **HMIS monthly sheet**, choose the **HMIS form** (9.3 health post or PHCC, 9.4 government
   hospital, 9.5 private or non-government), the **Nepali year** and the **Nepali month**.
2. Click **Make the HMIS sheet**.
3. Copy the counts into the monthly report, row by row. New health problems are listed by ICD-11 code with the form's
   row. Problems with no ICD-11 code are listed apart: the owner can add codes in Forms.
4. **Print the sheet** if you want it on paper.

Aangan sends nothing to HMIS or DHIS2. A person copies the numbers.

## NP Core FHIR (Nepal's national exchange format)

- **One patient (doctors and owner):** on the patient's page, **Download as FHIR**.
- **The whole register (owner):** **Sync** → **The whole register in Nepal's FHIR format** →
  **Download the register as FHIR**. `report.json` in the zip says which parts can't meet NP Core and why.

Both downloads hold patient records and are written in the audit trail. Keep them as safely as the register. Aangan
sends nothing anywhere.

## Accounts and roles (owner)

1. Click your name (top right). Under **Clinic users**, open **Add an account**.
2. Type a **Username** (short, for example sita), **Full name**, choose the **Role**, and for doctors the
   **Council registration number** (for example NMC 12345).
3. Set a **PIN (6 to 12 digits)**. Tell it only to that person. Click **Create account**.
4. **Reset a PIN:** type it in **New PIN (only to reset it)** on their row, then **Save account**.
5. **Someone leaves:** tick **Disable account**, then **Save account**. Accounts are never deleted; their past work
   keeps their name.

On the same screen: **Two-step sign-in**, **Plugins**, **Backup** → **Back up now**, and the **Audit trail**
(who did what and when).

## Forms (owner)

1. Click **Forms**. Each form shows its version and who can fill it in.
2. **Add from the library** lists forms that ship with Aangan, with author and licence. **Import as draft** opens one.
3. In a form, change sections and questions, then **Preview** at phone or PC width.
4. **Save draft** keeps your work. **Publish** puts the version in use for new visits. **Put back** republishes an
   earlier version.
5. **Who can fill in this form**: tick Doctors and/or Staff.

A visit always keeps the form version it was saved with. Changing a form never changes an earlier visit.

## Working away from the clinic (owner sets up)

1. On the clinic PC: **Sync** → **Show the device code**. Choose the person's clinic account and click
   **Make device code**. Click **Sync now**.
2. On the phone or notebook: open clinic.abhilekh.org/remote/ and scan the code. Set the device's PIN. The device
   then gets the records from the clinic's Google Drive by itself: the code carries the clinic's own Google Drive
   pass, so nobody signs in to Google on the device. For a read-only device, make the code with **Read-only (no
   clinic account)**.
   If Aangan is already set up on that device, open it, tap **Lock** → **Scan a new code** and scan the code.
   A device set up before this change scans a new code once in the same way.
   If the device says **Editing code kept**, click **Sync now** on the clinic PC, then tap **Get the latest sync**.
   On an iPhone, the home-screen app and Safari keep separate copies: scan in the home-screen app.
3. The code is the clinic key and the Google Drive pass together: show it only to the clinic's own devices. If a
   device is lost, see [when something goes wrong](when-something-goes-wrong.en.md).
4. The device reads the locked copy from the last Sync. Visits recorded there show "Waiting for the clinic PC" and
   reach the register when the owner clicks **Sync now** on the clinic PC.

Away from the clinic nobody can change forms, accounts or Sync, or delete anything.

## When something goes wrong

See the one-page sheet: [when something goes wrong](when-something-goes-wrong.en.md). Keep it beside the PC.
