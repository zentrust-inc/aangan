"""Four Pillars of Well-being (decided 5 Dec 2026): the patient's own reflection, in place of the 61 signs.

This clinic's own form (owner's decision, 5 Dec 2026: clinic forms live in Aangan, not in Abhilekh). The
starting text is dictionary/four_pillars.json (bank final v1); the superadmin changes the wording and the
follow-up lists in the Forms screen, saved as versions (formdefs.save_bank). For each question the clinic form
keeps three items: fp_<ID> (1 to 5, or "Not applicable" for C2, I1, I2), fp_<ID>_follow (the choices picked from the
list that the score opens, in English, joined by " | ") and fp_<ID>_other (their own words for "Something else").
After each pillar, fp_note_<pillar> keeps a note in their own words.

Reflection only: nothing here scores, totals, compares pillars or interprets an answer.
"""
from __future__ import annotations

import functools
import json
import os

HERE = os.path.dirname(__file__)
SEP = " | "


@functools.lru_cache(maxsize=1)
def base_bank() -> dict:
    with open(os.path.join(HERE, "dictionary", "four_pillars.json"), encoding="utf-8") as f:
        return json.load(f)


def bank() -> dict:
    """The bank in use: the latest version saved in the Forms screen, else the file."""
    from . import dictionary as dic

    o = dic.overlay().get("bank", {}).get("four_pillars")
    return {k: v for k, v in o.items() if k != "_version"} if o else base_bank()


def band_of(score: int) -> str | None:
    for k, b in bank()["bands"].items():
        if score in b["scores"]:
            return k
    return None


def check(values: dict[str, object]) -> list[str]:
    """values: concept id -> clean value (row 0 only). Returns error messages; [] when the answers hold together."""
    errors = []
    always = {a["en"]: a for a in bank()["always"]}
    for q in bank()["questions"]:
        qid = q["id"]
        score, follow, other = values.get(f"fp_{qid}"), values.get(f"fp_{qid}_follow"), values.get(f"fp_{qid}_other")
        label = f"{qid} {q['title']['en']}"
        if score in (None, "", "Not applicable"):
            if follow or other:
                errors.append(f"{label}: choose 1 to 5 first; the list opens after the number")
            continue
        if not follow:
            if other:
                errors.append(f"{label}: own words go with “Something else”")
            continue
        band = q["bands"][band_of(int(score))]
        picks = [p.strip() for p in str(follow).split(SEP) if p.strip()]
        by_en = {c["en"]: c for c in band["choices"]}
        old = band.get("choices_old") or []  # a choice reworded or taken off still counts on the visits that used it
        unknown = [p for p in picks if p not in by_en and p not in always and p not in old]
        if unknown:
            errors.append(f"{label}: “{unknown[0]}” is not on the list for {score}")
            continue
        alone = [p for p in picks if (by_en.get(p) or always.get(p) or {}).get("exclusive")]
        if alone and len(picks) > 1:
            errors.append(f"{label}: “{alone[0]}” stands alone")
            continue
        limit = 3 if band["select"] == "up_to_3" else 1
        if not alone and len(picks) > limit:
            errors.append(f"{label}: choose {'one' if limit == 1 else 'up to three'}")
            continue
        if other and "Something else" not in picks:
            errors.append(f"{label}: own words go with “Something else”")
    return errors
