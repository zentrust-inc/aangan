# Aangan architecture: the eight rules the code never breaks

Aangan is a clinic register that runs offline on the clinic PC: Python, SQLite and a browser page at
`http://127.0.0.1:8765/`. A clinic must be able to depend on it when no developer is around. These eight invariants
are what make that possible. A change that breaks one of them is not merged, however useful it looks.

| # | Invariant | Where it lives | What protects it |
|---|---|---|---|
| 1 | **`saving.apply` is the only write path** for clinical records. Every screen, the phone outbox and imports go through it. | `register/saving.py` | Review; `tests/test_entries.py` |
| 2 | **`READ_API` is the read definition.** What the clinic PC shows and what the phone copy receives at Sync come from the same list of reads. | `register/server.py` (`READ_API`) | `tests/test_mirror.py`, the parity tests in `tests/test_webapp.py` |
| 3 | **Historical records are never destructively overwritten.** A visit keeps its own form version (`encounters.form_schema`). A change is a new entry; a mistake is voided with who, when and why. | `register/entries.py`, `register/db.py` | `tests/test_entries.py`, `tests/test_formdefs.py` |
| 4 | **Projections stay rebuildable.** `patients`, `observations` and `search` are made from `encounters` and `entries` by `entries.materialize`, and can be made again at any time. | `register/entries.py` | `tests/test_entries.py` |
| 5 | **Original documents are preserved.** Paper photos and PDFs are stored by their SHA-256 and never changed. Restore keeps both registers' papers. | `register/documents.py`, `register/restore.py` | `tests/test_restore.py` |
| 6 | **Phone changes go through the outbox.** A device away from the clinic leaves locked notes; only the clinic PC applies them, at Sync, and asks about any clash. | `register/outbox.py` | `tests/test_outbox.py` |
| 7 | **The cloud copy never becomes the master database.** The register lives on the clinic PC. The cloud holds a locked copy for phones and off-site backup. A fresh install restores before it syncs (D0a). | `register/mirror.py` (`needs_restore`) | `tests/test_mirror.py`, `tests/test_restore_before_sync.py` |
| 8 | **No clinical interpretation or advice.** Aangan shows what was recorded: value, unit, answer. No ranges, flags, scores, alarms or suggestions. | every screen, report and printout | `tests/test_advice_words.py`, `tests/test_help_pages.py` |

## The shape of the app

- `register/` is the whole app: `db.py` (schema), `saving.py` and `entries.py` (the record), `server.py` (every
  route), `accounts.py` (four roles; the server has the last word in `_authorize`), `mirror.py` and `outbox.py`
  (Sync and the phone copy), `restore.py`, `reports.py`, `dictionary/` (forms, medicines, places, calendar).
- `register/static/` is the browser page, the help files (`help/`), the phone copy (`remote/`) and the live demo
  (`demo/`). The demo runs the same Python in the visitor's browser (Pyodide); its clinic is made up.
- Nothing is sent anywhere except the clinic's own locked Sync, to its own Google Drive or a folder it chooses.
  The clinic key stays on the clinic's own devices.

## Where to start reading

For a security review: `register/mirror.py`, `register/accounts.py`, `register/formdefs.py`, `register/snap.py`,
`register/static/remote/lock.js`, and the sign-in paths in `register/server.py`.

For the rules of work (branches, tests, help, the status log): `AGENTS.md` and `CONTRIBUTING.md`.
