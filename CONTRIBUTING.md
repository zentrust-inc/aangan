# Contributing to Aangan

Aangan is open source under AGPL-3.0. Clinics depend on it, so every change goes through the same steps.

## Who decides

- **Release authority.** The maintainer reviews and merges every pull request and publishes every release. A backup
  maintainer, named in the maintainers' own records, acts when the maintainer is unavailable. Agents and other
  contributors never merge, tag or publish.
- **Spending.** No change may spend money or start a paid service without the maintainer's written yes.
- **No names.** Files, commits and pull requests name roles ("the maintainer", "a tester who is not the developer"),
  never people.

## Sign-off (Developer Certificate of Origin)

Every commit carries a sign-off line, added with `git commit -s`:

    Signed-off-by: your-github-name <your-email>

By signing off you state that you wrote the change, or have the right to send it, under AGPL-3.0, as the Developer
Certificate of Origin 1.1 (https://developercertificate.org) says. Your GitHub identity is enough; no real name is
needed. A check on every pull request refuses commits without a sign-off. Dependabot's updates are exempt.

How the project is run, and who may say "Aangan Certified": `GOVERNANCE.md`. Help and paid services: `SUPPORT.md`.

## How a change is made

1. **One change, one branch, one pull request.** Never push to `main`.
2. **Keep the eight invariants** in `ARCHITECTURE.md`. A pull request that touches one says how it stays true.
3. **No real patient data** anywhere in the repository: tests and the demo use made-up people, and every made-up
   paper is stamped `SAMPLE · नमूना`. `tests/test_repo.py` checks this.
4. **No advice.** Show what was recorded, nothing about what it means. `tests/test_advice_words.py` checks this.
5. **Help stays in step.** A change to a screen's buttons or steps updates its page in `register/static/help/`
   (rules in that folder's `README.md`).
6. **Tests.** `pip install -r requirements.txt -r requirements-dev.txt playwright`, then `python -m pytest -q`. All
   must pass, three runs in a row. Add a test for every change, and a browser test for a new screen.
7. **Look at it.** Check a new screen in a browser at PC width and at phone width (390 px), and in the demo.
8. **Write the pull request in plain words:** what the clinic gets, **Checked**, **Not checked** (always including
   "a real Windows PC" until one is used), **Next** (one step), and a dated **Status log entry**.

## Releases

1. `register/version.py` holds the version. `RELEASE-NOTES.md` says in plain words what changed.
2. The maintainer publishes it: **Actions → Windows → Run workflow**, on `main`, with the version (for example
   `1.0.0`). Every Windows test and the pilot drill must pass; then the workflow tags `main` as `vX.Y.Z` and
   publishes `Aangan-vX.Y.Z-Windows.zip` with its SHA-256 checksum. Pushing the tag by hand does the same.
   If a Windows browser test times out, use **Re-run failed jobs**: nothing is published until all pass.
3. A database change ships with a numbered migration and a test that opens a register made by every earlier
   release. Aangan copies the register (`register.db.before-vX.Y.Z`) before it migrates.

## Old branches

**Actions → Delete merged branches → Run workflow** lists the branches whose pull requests were all merged and that
have no later commits. Run it again with `delete` typed in the box to delete them. It never touches `main`, open
pull requests, pull requests closed without merging, or branches with newer commits.

## Security problems

Report them privately: see `SECURITY.md`.
