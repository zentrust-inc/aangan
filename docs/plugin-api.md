# Aangan plugin API (R5a)

A **plugin** is a separate program on the clinic PC: billing, pharmacy stock, a lab link, decision support. It is not
part of Aangan and has its own licence. It talks to Aangan only through this local API, the same one the Aangan page
uses, so every rule the page obeys applies to the plugin too. This keeps Aangan's AGPL core clean: a plugin links
nothing from Aangan, it only sends HTTP requests to it.

Directive 2081: §47 (interoperability) and Annex 3 item 4 (an EMR can be extended).

## How a plugin gets in

1. The clinic **owner** opens **Account → Plugins**, types the plugin's name, what it is for, and gives it **one
   role**: doctor, staff or read-only. A plugin is never the owner.
2. Aangan shows the plugin's key **once**. The owner pastes it into the plugin's own settings. Aangan keeps only a
   hash of the key, so a lost key can't be shown again: switch that plugin off and add it again.
3. The owner can **switch a plugin off** at any time. Its key stops working at once.

Accounts must be set up (an owner account). An install without accounts has no plugins.

If two-step sign-in is on, adding or switching off a plugin asks the owner for an authenticator code (§46(10)).

## Calling Aangan

- Address: `http://127.0.0.1:8765` (the port in the clinic's `config.ini`). Aangan answers only on this PC's
  loopback address; any other `Host` is refused.
- Every request sends the key: `Authorization: Bearer aangan_plugin_…`
- Send no `Origin` header (a program doesn't). A request with a key **and** a foreign `Origin` is refused, so a web
  page elsewhere can't use a key.
- `POST` bodies are JSON (`Content-Type: application/json`).

## What a plugin may call

Only these paths. Anything else answers `403` and is written to the audit log as `plugin.refused`.

- `GET /api/search`: Find patients, as the search box does (`?q=` text, optional `&cat=`)
- `GET /api/patient/\d+`: One patient's record, as the patient page shows it
- `GET /api/fhir/patient/\d+`: One patient as an NP Core FHIR R4 Bundle. Doctor role only.
- `GET /api/(forms|concepts|status)`: The clinic's forms, what their answers mean, and the register's state
- `GET /api/form/[A-Za-z0-9_.-]+`: One form, with its questions
- `GET /api/drugs`: Search the DDA registered medicine list (`?q=`)
- `POST /api/encounter(/\d+(/void)?)?`: Save a new visit; correct or remove a saved one (needs a `correction` with a kind and a reason)

## The role still decides

- The plugin can do exactly what a person with its role can do on those paths, and no more. A staff plugin can't
  download FHIR; a read-only plugin can't save; a plugin may fill only the forms its role may fill.
- A visit a plugin saves is entered as **"Plugin: <name>"**.
- A plugin's change or removal of a saved visit **waits for the owner's approval**, like any non-owner's (§35).
  The visit stays as it was until then.
- Owner screens (accounts, Sync, backup, restore, corrections, the whole-register downloads, plugins) are always
  closed to plugins.

## Everything is in the audit log

Every call is written to the clinic's audit log under the plugin's name: `plugin.read` and `plugin.write` with the
path, `plugin.refused` for a path off the list, plus the usual entries (for example `fhir.patient.downloaded`). The
owner sees them on **Account → Activity**. The Plugins list shows when each plugin last called.

## What Aangan does not do here

Aangan sends nothing anywhere through this API: plugins come to it, on this PC. What a plugin then does with what it
read is up to that program. Add only programs the clinic trusts.

Not in R5a, each a stop-and-ask for the maintainer first:
- a FHIR gateway that sends NP Core resources to a server (§47), the second half of R5;
- any plugin that handles money.

## Example (Python, standard library only)

```python
import json, urllib.request

KEY = "aangan_plugin_…"  # from Account → Plugins, shown once
def aangan(path, body=None):
    req = urllib.request.Request("http://127.0.0.1:8765" + path,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())

found = aangan("/api/search?q=SAMPLE")
```
