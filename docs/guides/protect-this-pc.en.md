# Protect this PC: the clinic checklist

Print this page. Tick each line when it is done, and write the date. Do all of part A before the first real patient.
Do part C every month.

Nepali: [यो कम्प्युटर सुरक्षित राख्ने](protect-this-pc.ne.md)

Clinic: ______________________ PC: ______________________ Done by: ______________________

Why: the register (`register.db`) is a plain file on this PC. Aangan's sign-in stops casual use of the app. It does
not lock the file. Windows disk encryption and folder permissions protect the file. Without them, anyone who takes
the PC or its disk can read every record.

## A. Before the first real patient

**1. Disk encryption**

- [ ] **Windows 11:** Settings → Privacy & security → **Device encryption** (or **BitLocker drive encryption**) → On.
  **Windows 10:** Settings → Update & Security → **Device encryption** → On.
  **Windows Pro, Enterprise or Education:** Control Panel → System and Security → **BitLocker Drive Encryption** →
  **Turn on BitLocker** for the C: drive.
- [ ] Check: open Command Prompt as administrator and run `manage-bde -status C:`. It says **Protection On**.
- [ ] The BitLocker recovery key is printed and kept at home, not in the clinic.
- [ ] If this PC has Windows Home and no Device encryption: write here that **this clinic has a gap**, and plan a
  PC or an upgrade that has it. ______________________

**2. Who can use the PC**

- [ ] Each Windows account on this PC has a password.
- [ ] The screen locks by itself after a few minutes (Settings → Accounts → Sign-in options, and Power & sleep).
- [ ] Everyone knows **Windows key + L** locks the PC when they step away.
- [ ] Everyone has their own Aangan account and PIN. Nobody shares a PIN.
- [ ] The owner has turned on two-step sign-in (Account → **Set up two-step sign-in**).

**3. The data folder (`data_dir`, by default `C:\Aangan\Register`)**

- [ ] The data folder is **not** inside OneDrive, Dropbox, Google Drive or iCloud.
- [ ] Only the clinic's Windows account (plus Administrators and SYSTEM) can open it. Either:
  - right-click the folder → **Properties** → **Security** → **Advanced** → **Disable inheritance** →
    **Convert inherited permissions** → remove **Users** and **Authenticated Users** → **OK**; or
  - in Command Prompt, signed in as the clinic's Windows account:
    `icacls "C:\Aangan\Register" /inheritance:r /grant:r "%USERNAME%:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F"`
- [ ] Check: `icacls "C:\Aangan\Register"` lists only the clinic's account, SYSTEM and Administrators.

**4. Where the key files live**

These files are in the data folder. They stay on this PC. They are **never** put in Google Drive, OneDrive, Dropbox,
e-mail, WhatsApp, a chat, a GitHub issue, or any AI.

| File | What it is |
|---|---|
| `register.db` | The register: every patient and visit |
| `documents\` | Photos and PDFs of papers |
| `backups\` | Daily plain copies of the register and papers |
| `clinic-key.json` | The clinic key that locks the Sync copy |
| `google-token.json` | Aangan's access to the clinic's Google Drive |
| `google-client.json` | The clinic's Google sign-in file |
| `mirror-manifest*.json` | Aangan's record of what Sync has sent |
| `aangan.log` | Aangan's messages, for support |

`config.ini` is in the app folder. It holds settings, not keys, but it stays on this PC too.

- [ ] The **recovery key** (Sync → **Show and print the recovery key**) is printed and kept **at home**.
- [ ] The **two-step recovery codes** are printed and kept at home.
- [ ] Nobody has a photo of either on a phone.

**5. Backups on an encrypted USB drive**

- [ ] A USB drive is encrypted: right-click it in File Explorer → **Turn on BitLocker** (needs Windows Pro,
  Enterprise or Education; Windows Home can open such a drive but not make one), or a USB drive with its own
  hardware encryption and PIN.
- [ ] `backup_dir` in `config.ini` points to a folder on it, for example `E:\AanganBackup`. Not a cloud folder.
- [ ] The **Sync** page shows "Extra backup copy: each day to …" with that folder.
- [ ] The USB drive is plugged in while Aangan is open, with the same drive letter each day.
- [ ] A second encrypted USB drive is kept at home, and the two are swapped each week.

The copy on the USB is **not locked by Aangan**. It is the plain register, so the clinic can restore from it without
any key. The drive's own encryption is its only lock.

**6. Sync (if used)**

- [ ] Sync goes to the clinic's own Google account (or the clinic's own folder), not a person's private account.
- [ ] The Pilot drill report was read by the owner.

## B. Every day

- [ ] Aangan was open during the day, so the daily backup ran.
- [ ] Before closing: **Sync now** (if Sync is used).
- [ ] The PC is locked or shut down when the clinic closes.

## C. Every month

- [ ] The **Sync** page shows a recent **Last good local backup** and **Last good cloud copy**.
- [ ] Restore drill done, as in the [setup guide, part 10](setup-guide.en.md#10-the-restore-drill), on a spare PC
  or a separate Windows account. The drill folder was deleted afterwards.
- [ ] Accounts of people who left are disabled (Account → their account → **Disable account** → **Save account**).
- [ ] The audit trail (Account → **Audit trail**) was looked through by the owner.

| Month | Restore drill: date, from USB or cloud, result | Signed |
|---|---|---|
| | | |
| | | |
| | | |

## D. Who to call

Support: [support name / WhatsApp / email] ______________________

What to send, and what never to send: [when something goes wrong](when-something-goes-wrong.en.md).
