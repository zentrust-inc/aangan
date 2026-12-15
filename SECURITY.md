# Security

Aangan holds clinic records. A security problem in it can expose patients, so please report one privately.

## How to report

- Use **Report a vulnerability** on this repository's **Security** tab (a private GitHub security advisory). Only the
  maintainers see it.
- If that button is not there, open an ordinary issue that says only "Security report: please give me a private
  way to send details". Put no details, files or proof in a public issue.
- Never send real patient data, a clinic's `register.db`, `clinic-key.json`, `google-token.json` or a recovery key.
  Use the made-up clinic from `tests/fixtures.py` or the live demo to show a problem.

You get a first reply within 7 days. We agree on a date to publish the details once a fix is released.

## Which versions

Security fixes go into the latest release only. Clinics update by unzipping the new release over the old one; the
data folder is never touched (see the README).

## What is in scope

- Sign-in, the four roles and what the server refuses (`register/accounts.py`, `_authorize` in
  `register/server.py`).
- Sync and the locked cloud copy: the clinic key, sealing, the phone copy and its outbox (`register/mirror.py`,
  `register/outbox.py`, `register/static/remote/`).
- Restore, backups and the papers folder (`register/restore.py`, `register/documents.py`).
- The public site and demo at clinic.abhilekh.org.

## Known limits, stated plainly

- `register.db` is a plain SQLite file on the clinic PC. It is protected by Windows disk encryption (BitLocker or
  Device encryption) and folder permissions, not by Aangan. A clinic without disk encryption has a gap.
- Anyone who has the clinic key or the printed recovery key can open the cloud copy. A lost key means the cloud copy
  cannot be opened; the register on the PC is untouched.
- The live demo runs in the visitor's browser with a made-up clinic. It holds no real data.
- Two-step sign-in (the owner's authenticator app) is optional until the owner turns it on. Its secret is kept in
  `register.db`, protected like the rest of the register; recovery codes are kept only as hashes. Someone at the PC
  who can run `reset-owner-pin` can also turn it off: that tool already resets the owner's PIN, and the step is
  audited.
- A plugin (`docs/plugin-api.md`) is a separate program the owner added. It can call only a short list of local
  paths, with one role that is never owner, and every call is audited. Its key is shown once and kept only as a hash;
  switching the plugin off stops the key. What a plugin does with what it read is outside Aangan: the owner adds only
  programs the clinic trusts. The local API answers only on 127.0.0.1, and a key sent with another site's `Origin`
  is refused.
