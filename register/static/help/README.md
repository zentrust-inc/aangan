# Help pages: the one home for Aangan's help text

These files are the help that people see inside Aangan. The app reads them from this folder, on the clinic PC and in
the demo, with no internet. There is no second copy anywhere else: no wiki, no Drive document. If the help is wrong,
fix it here.

This README is for people who write the help. The app does not show it.

## Who reads the help

Receptionists, staff and doctors in a Nepali clinic. Many are not used to computers. They read the help while they
are stuck in the middle of a task, often with a patient waiting.

## One file per task

Each page is one task a person does, for example "Register a new patient". It is not a description of a screen or a
feature. File name: the task in English, lower case, with hyphens (`add-paper.md`). List every page in `index.json`.

Each file starts with this header:

```
---
id: add-paper                       # same as the file name, without .md
title_ne: कागजात (फोटो) थप्ने          # the title in Nepali
title_en: Add a paper (photo or scan)
roles: owner, doctor, staff         # who sees this page: owner, doctor, staff, read-only
screens: p                          # screens whose Help panel links here (see SCREEN_HELP in screen-help.js)
order: 5                            # position in the Help list
nepali_review: pending              # pending until a native speaker has read the Nepali; then: done
---
```

Then two sections, in this order: `## नेपाली`, then `## English`. Both say the same thing.

## Writing rules

1. **Nepali first, English second.** Plain spoken Nepali, not office Nepali.
2. **At most 5 numbered steps.** If a task needs more, it is two tasks.
3. **Use the exact words on the button**, in bold, as the screen prints them: **+ Add document**, **Save paper**.
   On screen the buttons are in English, so the Nepali steps keep the English button name in bold.
4. **One short line before the steps** says why someone would do this task.
5. **No jargon:** no EMR, form schema, sync conflict, database or server. Say "the register", "a locked copy".
6. **No medical advice, ever.** Never say what a value means, or whether it is good or bad. Never use words like
   normal, high, low, risk, should or recommend, or their Nepali forms. `tests/test_help_pages.py` checks this.
7. **Screenshots**, if added later, show only the made-up clinic from `tests/fixtures.py`, stamped `SAMPLE · नमूना`.
8. **When a screen changes, its help changes in the same pull request.** A renamed button, a moved link or a new
   step means the matching page here is updated too. A test checks that every bold button name in these pages still
   appears in the app's screens.

## Nepali review

Every page starts with `nepali_review: pending`. A native speaker reads all pending pages in one sitting, fixes the
Nepali, and sets the line to `done`. The app shows "Nepali text awaits native review" under a page until then.
