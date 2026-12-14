# How Aangan is governed

Aangan is run the way Linux is run: the code is free and belongs to everyone who uses it, and the money is made
around it, never from the code.

## Two layers

| Layer | What it is | Who pays |
|---|---|---|
| **The commons** | This repository: the Aangan core under AGPL-3.0, its tests, help pages and documents | Nobody. Free to run, study, change and share. |
| **Services** | Support agreements, registration packs, moving old registers, certification of implementers, plugin setup | The clinic or municipality that wants them. See `SUPPORT.md`. |

A service never adds a feature that only paying clinics get. Anything a service needs that belongs in the core goes
into this repository for everyone.

## Roles

- **The maintainer** has the last word on what is merged and released, like the Linux maintainer. A backup
  maintainer, named in the maintainers' own records, acts when the maintainer is unavailable.
- **Reviewers** may approve pull requests in an area they know. They do not merge.
- **Contributors** send pull requests. Anyone may.
- **Certified implementers** install and support Aangan for clinics (see `SUPPORT.md`). Certification gives no merge
  rights.

Files, commits and pull requests name roles, never people.

## How decisions are made

1. A change is proposed as a pull request, or as an issue when it needs discussion first.
2. The maintainer decides, and writes the reason in the pull request.
3. A decision that changes one of the eight invariants in `ARCHITECTURE.md` is written into that file in the same
   pull request.

## Who owns the code

Copyright is held by the contributors; the notice in the README names the copyright holder for the code it wrote. Every contribution is
licensed under AGPL-3.0 by signing off each commit (the Developer Certificate of Origin, see `CONTRIBUTING.md`).
There is no contributor licence agreement, so no one, including the copyright holder, can take the code private.

When other organisations contribute regularly, the copyright of the commons and the trademarks may move to a neutral
non-profit foundation. That step is decided by the maintainer and recorded here.

## Names and marks

The code is free; the names are not. "Aangan", "Abhilekh" and "Aangan Certified" are the marks of the copyright holder named in the README.
Anyone may run, change and share the code. A changed version that is offered to others must carry a different name,
so a clinic always knows whether it runs Aangan as released here. "Aangan Certified" may only be used by implementers
listed in `IMPLEMENTERS.md`.

## Release tracks

- **`main`** moves fast: each release adds what is ready.
- **Long-term support (LTS):** each major version (`1.x`, `2.x`) gets security and data-safety fixes for at least
  two years after the next major version is released. Two years matches the renewal cycle for registered systems in
  Nepal's Integrated EMR Operation and Management Directives, 2081 (§13), so a clinic never has to change major
  version between two registrations. Support agreements are written on an LTS version.
