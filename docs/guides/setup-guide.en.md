# Setting up Aangan at a clinic

For the person who installs Aangan on the clinic PC: the clinic's IT person, a certified implementer, or the owner.
Do the parts in order. Each part is short. Tick each one in the [protect this PC checklist](protect-this-pc.en.md)
as you go.

Nepali: [सेटअप गाइड](setup-guide.ne.md)

What you need:

- A Windows 10 or 11 PC, with Chrome or Edge.
- Internet for the first start only. After that Aangan works with no internet.
- Paper and a pen. Some keys are written on paper and kept at home.
- An encrypted USB drive for backups (part 7).
- For Sync to Google Drive: the clinic's own Google account (not a person's private account).

## 1. Install Python

Aangan is a Python program. Windows does not come with Python.

1. Open python.org on the clinic PC and download Python for Windows (3.10 or newer; 3.12 is what Aangan is tested
   with).
2. Run the installer. Tick **Add python.exe to PATH**. Click **Install Now**.
3. When it says the setup was successful, close it.

## 2. Install Aangan

1. Open the Aangan releases page on GitHub: https://github.com/zentrust-inc/aangan/releases
2. Download `Aangan-vX.Y.Z-Windows.zip` (the newest version) and the `.sha256` file next to it.
3. Optional check: in PowerShell, run `Get-FileHash .\Aangan-vX.Y.Z-Windows.zip`. The long number must match the one
   in the `.sha256` file.
4. Right-click the zip, choose **Extract All**, and put the folder somewhere fixed, for example `C:\Aangan\App`.
   This is the **app folder**. The register is kept in a different folder, the **data folder** (part 3).
5. In the app folder, double-click **Start Aangan.bat**.
6. The first time, a black window says "First start: setting up Python packages..." and needs internet for a few
   minutes. Then Aangan opens in the browser at `http://127.0.0.1:8765/`.

Only this PC can open that address. Nothing is open to the network.

Keep the black window open while Aangan is used. Closing it stops Aangan.

## 3. Set the clinic's settings (config.ini)

The first start makes `config.ini` in the app folder.

1. Close the black window (this stops Aangan).
2. Open `config.ini` in Notepad.
3. Set these lines:
   - `clinic_name =` the clinic's name. It shows in the window title.
   - `clinic_prefix =` letters put before every clinic number. `C-` gives C-00001. Choose it before the first
     patient. Numbers already given never change.
   - `data_dir =` the data folder: the register, the papers and the daily backups. The default is
     `C:\Aangan\Register`. Keep it outside any OneDrive, Dropbox or Google Drive folder.
   - `facility_code =` (optional) the clinic's code in the Health Facility Registry. It prints on visit pages and
     in the Reports CSV.
   - `backup_dir =` (optional) a second backup folder on an encrypted USB drive, for example `E:\AanganBackup`.
     Never a cloud folder. See part 7.
   - `google_account =` (optional) the clinic's Google account for Sync. It only fills in the Google sign-in page.
4. Save the file. Double-click **Start Aangan.bat** again.

`config.ini` stays on this PC. Never commit it, e-mail it or put it in a cloud folder.

## 4. The Aangan icon on the desktop

1. Start Aangan once with **Start Aangan.bat** (part 2), so its Python is set up.
2. Double-click **Make desktop shortcut.bat** in the app folder. It needs internet the first time.
3. The tree icon appears on the desktop and in the Start menu. **Ctrl + Alt + A** also opens Aangan.
4. The icon opens Aangan in its own window, with no black window. Closing that window stops Aangan a few seconds
   later. A Sync that is running is finished first.
5. Optional: right-click the open Aangan window on the taskbar and pin it.

Nothing starts with Windows. Each morning, open Aangan with the icon (or **Start Aangan.bat**).

## 5. The owner account and two-step sign-in

1. Open Aangan. The screen says **Set up the clinic owner**.
2. Type the owner's **Full name**, a short **Username**, a **New PIN (6 to 12 digits)** and **Repeat PIN**.
3. Click **Create owner account**. The owner can now add accounts for doctors, staff and read-only users
   (see the [owner and doctor guide](owner-doctor-guide.en.md)).
4. Put an authenticator app on the owner's phone (Google Authenticator, Microsoft Authenticator or similar).
5. In Aangan, click **Account** (top right), then **Set up two-step sign-in**. Scan the QR with the app, type the
   6 digits it shows in **Code from the app**, and click **Turn on**.
6. Aangan shows 8 recovery codes once. Click **Print recovery codes**, or write them on paper. Keep the paper at home.

After this, changing accounts, restoring, the Sync key, corrections, plugins and whole-register downloads ask for a
code from the app. One code lasts 15 minutes. It needs no internet and no SMS.

If the owner forgets the PIN, or loses the phone and the recovery codes: see
[when something goes wrong](when-something-goes-wrong.en.md).

## 6. Choose the forms

1. Click **Forms** at the top. It asks **How do you want to start?**
2. Most clinics click **Use these** (Start with the usual forms): New patient, Follow-up visit and Vitals only,
   ready to use. **Start blank** keeps only a New patient form with name and phone.
3. More forms are in **Add from the library**: Discharge summary (Schedule 6), Referral slip, Feedback referral slip,
   Emergency service register (HMIS 8.3), Family history, Habits checklist, Diabetes symptoms checklist and Symptoms by
   body region. Click **Import as draft**, check it, then click **Publish**.

## 7. Protect the PC and the backups

Do every item of the [protect this PC checklist](protect-this-pc.en.md) before the first real patient. In short:

1. Turn on **Device encryption** or **BitLocker** for the C: drive. Print its recovery key and keep it at home.
2. Limit the data folder to the clinic's Windows account.
3. Use an **encrypted** USB drive for `backup_dir`. Never a cloud folder.

How backups work:

- While Aangan is open, it copies the register once a day into `backups` inside the data folder, with the papers.
  The last 30 are kept.
- If `backup_dir` is set, the same copy also goes there. This copy is **not locked**: it is the plain register and the
  paper photos, so the clinic can restore from it without any key. That is why the USB drive must be encrypted.
- Aangan refuses a `backup_dir` that is a cloud folder (OneDrive, Dropbox, Google Drive, My Drive, iCloudDrive) or
  the Sync folder. It writes nothing there, and the **Sync** page says so.
- The owner can also click **Account** → **Back up now** at any time.
- The **Sync** page shows **Last good local backup** and **Last good cloud copy**.

## 8. Practise with made-up patients: the Pilot drill

Before real patients, run the drill once. It uses SAMPLE records and temporary folders only. It does not touch
the clinic's register.

You need: internet, Chrome or Edge, paper and a pen, and a Google Desktop sign-in file (part 9, steps 1 to 8).

1. Double-click **Pilot drill.bat** in the app folder.
2. When the drill shows a key, copy it onto paper.
3. Type the path to the Google sign-in file when asked. Sign in with the clinic's Google account in the browser.
4. Go back to the drill window. Type the key from the paper when asked.
5. When it finishes, **Aangan pilot drill report.txt** is in the app folder. Share only that file.

The drill makes a folder **Aangan pilot drill** in Google Drive, checks Sync, wipes and restores, and checks that the
restored key matches the paper. The owner reads the report before real patients are entered.

## 9. Sync: a locked copy in the clinic's own Google Drive

Sync is optional. It sends a locked copy of the register to the clinic's own Google Drive: the off-site backup, and
the copy that phones and notebooks away from the clinic can open. Every file is locked (AES-256-GCM) on this PC
before it leaves. Aangan asks Google only for its own files (`drive.file`); it sees nothing else in the Drive.
Sync runs only when someone clicks **Sync now**.

**Make the clinic's own Google sign-in file (once).** Do this signed in as the clinic's Google account.
Google renames its menus often; look for the same words.

1. Open https://console.cloud.google.com and make a new project, for example "Aangan sync".
2. Open **APIs & Services** → **Library**. Find **Google Drive API** and click **Enable**.
3. Open the **OAuth consent screen** (in newer screens: **Google Auth Platform**). Choose **External** (or **Internal**
   for a Google Workspace account). Give an app name, for example "Aangan", and the clinic's e-mail.
4. Under scopes (or **Data access**), add `https://www.googleapis.com/auth/drive.file`. Add nothing else.
5. Add the clinic's Google account as a test user. Then **Publish app** (set it to **In production**). An app left
   in **Testing** can stop working after 7 days and ask to connect again, and then every phone needs a new code.
6. Open **Credentials** (or **Clients**) → **Create credentials** → **OAuth client ID**.
7. Application type: **Desktop app**. Give it a name. Click **Create**.
8. Click **Download JSON**.
9. Rename the file to `google-client.json` and put it in the **data folder** (for example `C:\Aangan\Register`).
   Only on this PC: never in Google Drive, e-mail, a chat or any AI.

**Connect and print the recovery key.** Sign in to Aangan as the owner.

1. Click **Sync** at the top. Step 1 says google-client.json is in the register folder.
2. Click **Connect Google Drive**. A Google tab opens. Sign in with the clinic's account and allow it. If Google says
   it hasn't verified the app, check that the app name is the one you gave in Google Cloud, then continue. When the tab
   says Google Drive is connected, close it and go back to Aangan.
3. Click **Show and print the recovery key**. Print it, or copy it onto paper.
4. Keep that paper **at home, away from the clinic**. Do not photograph it, e-mail it, save it in Drive or give it to
   any AI. Whoever has this key and the Google account can read the records.
5. Click **Preview Sync** to see what will be sent. Then click **Sync now**. The first Sync can take a long time. Leave
   Aangan open until it finishes.

Each evening, before closing, click **Sync now**. The Sync link at the top shows when the last good copy was made.

**Restore before Sync.** On a new or reinstalled PC for a clinic that already has a cloud copy, restore first
(part 10) and Sync afterwards. Aangan enforces this. Until the restore, Sync, Preview Sync, the recovery key page and
the device code all refuse with: "This installation has no clinic key. Restore the existing clinic first. Sync is
disabled to protect your cloud backup."

### Or: Sync to a folder (OneDrive, Dropbox, or a folder kept in Nepal)

1. On the **Sync** page, under **Sync destination**, type the full path to a folder that a cloud app keeps in sync
   (OneDrive, Dropbox, a Nepali provider), a network drive in the clinic, or an external disk.
2. Click **Use folder**. Sync writes a locked `Aangan mirror` folder there.
3. Print the recovery key as above, then click **Sync now**.

To go back to Google Drive, click **Use Google Drive**. Google Drive is the one tested fully; live OneDrive and Dropbox
accounts are not tested yet. Nepal's EMR directive (2081, §39(3)) asks government facilities to keep data on servers
inside Nepal: use a folder from such a provider.

## 10. The restore drill

A backup counts only if it restores. Practise once before go-live, and then once a month.

Do the drill on a **spare PC**, or in a **separate Windows user account**, never in the clinic's working register.
The drill copy holds real patient records: the spare PC must be encrypted too, and the drill folder is deleted after.

**From the USB backup (no key needed):**

1. On the spare PC, install Python and Aangan (parts 1 and 2), with a new `data_dir`, for example
   `C:\AanganDrill\Register`.
2. Start Aangan. Make a temporary owner account (part 5, steps 1 to 3).
3. Click **Sync** → **Backup copies** → **Restore a backup**.
4. **Restore from**: **Local backup file**. In **Full backup file path**, type the path of the newest
   `register-YYYY-MM-DD.db` on the USB. Its `documents` folder must be beside it.
5. Tick **Replace this PC’s register with the selected backup** and click **Restore register**. Sign in with an
   account from the clinic's register. Check that yesterday's patients and papers are there.

**From the cloud copy (needs the recovery key):** as above, but first put `google-client.json` in the drill data
folder and click **Connect Google Drive** with the clinic's account. Then choose **Encrypted Google Drive copy** and
type the **Printed recovery key**. On the drill PC, **never click Sync now**: the clinic PC is the only one that Syncs.

**After the drill:** close Aangan, and delete the drill data folder (it holds patient records and, after a cloud
restore, the clinic key). Write the date and the result on the checklist.

Every restore first keeps the current register as `register.db.before-restore-…` and is written in the audit trail.

## 11. Updating to a new version

1. Read the release notes on the releases page.
2. Click **Sync now**, then close Aangan (close its window, or the black window).
3. Download the new zip and check it (part 2, steps 2 and 3).
4. Extract it **over** the old app folder, replacing the files. Or extract it into a new folder and copy your
   `config.ini` into it, with the same `data_dir`.
5. Start Aangan. Before it opens the register with a new version, it keeps a copy, `register.db.before-vX.Y.Z`, in the
   data folder. The version shows in **About Aangan** (bottom of every screen) and on the **Sync** page.

An update never touches the data folder or `config.ini`. There is no automatic update and no online check.

**Uninstall:** close Aangan, then delete the app folder and the shortcuts. The data folder stays. Delete the data
folder only on purpose: it is the clinic's register.

## 12. Before the first real patient

- [ ] Every item of the [protect this PC checklist](protect-this-pc.en.md) is done.
- [ ] Accounts made for every person, each with their own PIN.
- [ ] Forms chosen and checked.
- [ ] Sync set up (or decided against), and the recovery key on paper at home.
- [ ] Pilot drill report read by the owner, and one restore drill done.
- [ ] The support contact written on the [when something goes wrong](when-something-goes-wrong.en.md) sheet and
  stuck beside the PC.
