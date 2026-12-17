# When something goes wrong

Print this page and keep it beside the clinic PC.

Nepali: [केही बिग्रियो भने](when-something-goes-wrong.ne.md)

**Support:** [support name / WhatsApp / email] ______________________

**First:** nothing in the register is deleted by an error. Saved visits stay saved. Stay calm, write down what you
were doing, and follow the line below that fits.

## Quick answers

| What you see | What to do |
|---|---|
| The browser says it can't reach `127.0.0.1:8765` | Aangan is not running. Double-click the Aangan icon, or **Start Aangan.bat**. |
| A black window says "Aangan could not start. Check the error above and make sure Python is installed." | Take a photo of the black window (no patient on screen) and send it to support. |
| "Sign in to Aangan" appears in the middle of work | The sign-in ended. Sign in again. A visit not yet saved must be typed again. |
| "Too many attempts. Try again in five minutes or ask the owner to reset your PIN." | Wait five minutes, or ask the owner to set a new PIN. |
| A staff member forgot their PIN | The owner: **Account** → that person → **New PIN (only to reset it)** → **Save account**. |
| The owner forgot the PIN, or lost the phone and the two-step recovery codes | On the clinic PC, in the app folder, open Command Prompt and run `.venv\Scripts\python.exe -m register reset-owner-pin --user <owner's username>`. Type the new PIN twice. This also turns two-step sign-in off; set it up again. |
| "Type the code from your authenticator app to continue." | Type the 6 digits from the owner's authenticator app. No phone: use one of the printed recovery codes. |
| A correction "waits for the owner" | That is how it works: the owner approves it on the visit (**Approve correction** or **Decline**). |
| The **Sync** page shows an error | Click **Sync now** once more when the internet works. The previous good copy is kept. If it still fails, send the message's words to support. |
| Sync asks to connect Google Drive again | Click **Connect Google Drive** and sign in with the clinic's account. Then each phone or notebook scans a new code: on the clinic PC **Sync** → **Show the device code**; on the device **Lock** → **Scan a new code**. |
| A phone or notebook says "This device has no pass to the clinic's Google Drive yet" or "…no longer works" | On the clinic PC: **Sync** → **Show the device code**. On the device: **Lock** → **Scan a new code**, and scan it. |
| "This installation has no clinic key. Restore the existing clinic first…" | Do not Sync. Restore first: **Sync** → **Backup copies** → **Restore a backup** (setup guide, part 10). |
| The **Sync** page says the extra backup folder was not used | `backup_dir` points to a cloud folder or the Sync folder. Point it to the encrypted USB drive. |
| The USB drive was not plugged in | Plug it in with the same drive letter. The next daily backup goes there. |
| A phone or notebook with Aangan is lost or stolen | Its records stay locked with its PIN; after 10 wrong PINs the key is removed from it. It also holds the pass to the clinic's Google Drive copy. To end that pass: sign in to the clinic's Google account at `myaccount.google.com/connections`, open the clinic's own Aangan app there and remove its access (Google renames its menus often; look for the same words). Then on the clinic PC: **Sync** → **Connect Google Drive** again, and every other device scans a new code (**Lock** → **Scan a new code**). If the lost device had an editing code, the owner ticks **Disable account** for that clinic account and makes a new one for the person. |
| The PC is broken, lost or stolen | Tell the owner at once. On a new PC: install Aangan, then restore **before** any Sync (setup guide, part 10). If the PC was stolen, change the clinic Google account's password and tell support. |

## Where Aangan's messages are

- **aangan.log** is in the data folder (`data_dir` in `config.ini`, by default `C:\Aangan\Register\aangan.log`).
  Older files are next to it (`aangan.log.1` and on), if any.
- In Aangan 1.0.0, `aangan.log` is written only when Aangan was opened with the Aangan icon. If Aangan
  was started with **Start Aangan.bat**, the messages are in its black window: take a photo of that window.
- The version is in **About Aangan** at the bottom of every screen, and on the **Sync** page.

## What to send to support

1. What you were doing, in your own words, and the time it happened.
2. The words of the message on screen, typed out or in a photo **with no patient on screen**.
3. `aangan.log`. Open it in Notepad first. If any line has a patient's name, number or other details, delete that
   line before sending.
4. The Aangan version and the Windows version (Settings → System → About).

## Never send

- `register.db`, anything from `backups\` or `documents\`, or any copy of the register.
- `clinic-key.json`, `google-token.json`, `google-client.json`, the recovery key, the two-step recovery codes, or
  any PIN.
- A screenshot or photo that shows a patient's name, number, visit or paper.
- A spreadsheet, CSV or FHIR file downloaded from Aangan.

Support never needs patient records to help. If someone asks for them, say no and tell the owner.

A security problem (someone may have seen records they should not): tell the owner, then report it privately as
`SECURITY.md` in the Aangan repository says. Never in a public issue.
