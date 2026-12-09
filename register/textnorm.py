"""Text normalisation for forgiving search.

Two ideas make the search tolerant of spelling variants:

* ``translit`` turns Devanagari into rough Roman letters, so a query typed
  in Nepali can find a name stored in English letters and the reverse.
* ``skeleton`` folds a Roman word to its consonant skeleton, so
  Shrestha / Shresta / Sresta all become ``srst`` and Tuladhar / Tuladar
  become ``tldr``.

Both are deterministic and small; they do not need any dictionary.
"""
from __future__ import annotations

import re
import unicodedata

# --- Devanagari -> Roman ----------------------------------------------------

_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ii", "उ": "u", "ऊ": "uu", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "अं": "am", "अः": "ah",
}
_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ii", "ु": "u", "ू": "uu", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
}
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "w", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "क्ष": "ksh", "त्र": "tr", "ज्ञ": "gy",
}
_SIGNS = {"ं": "n", "ँ": "n", "ः": "h", "़": ""}
_VIRAMA = "्"
_DIGITS = {chr(0x0966 + i): str(i) for i in range(10)}
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def has_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI.search(text or ""))


def translit(text: str) -> str:
    """Roughly romanise Devanagari text; other characters pass through."""
    if not text or not has_devanagari(text):
        return text or ""
    out: list[str] = []
    chars = list(text)
    i = 0
    while i < len(chars):
        ch = chars[i]
        if ch in _CONSONANTS:
            out.append(_CONSONANTS[ch])
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt == _VIRAMA:
                i += 2
                continue
            if nxt in _MATRAS:
                out.append(_MATRAS[nxt])
                i += 2
                continue
            # inherent vowel, dropped at the end of a word (schwa deletion)
            end_of_word = not nxt or not _DEVANAGARI.match(nxt) or nxt in " \t\n"
            if not end_of_word:
                out.append("a")
            i += 1
            continue
        if ch in _VOWELS:
            out.append(_VOWELS[ch])
        elif ch in _MATRAS:
            out.append(_MATRAS[ch])
        elif ch in _SIGNS:
            out.append(_SIGNS[ch])
        elif ch in _DIGITS:
            out.append(_DIGITS[ch])
        elif ch == _VIRAMA:
            pass
        else:
            out.append(ch)
        i += 1
    return "".join(out)


# --- Roman folding -----------------------------------------------------------

_DIGRAPHS = [
    ("chh", "c"), ("sh", "s"), ("ch", "c"), ("th", "t"), ("dh", "d"),
    ("bh", "b"), ("ph", "f"), ("kh", "k"), ("gh", "g"), ("jh", "j"),
    ("ck", "k"), ("q", "k"), ("z", "j"), ("x", "ks"), ("w", "b"), ("v", "b"),
]


def ascii_fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def tokens(text: str) -> list[str]:
    """Lower-case word tokens (letters/digits), Devanagari kept as is."""
    return re.findall(r"[\wऀ-ॿ]+", (text or "").lower())


def skeleton(word: str) -> str:
    """Consonant skeleton of one word. Digits are kept unchanged."""
    w = ascii_fold(translit(word))
    if not w:
        return ""
    if w.isdigit():
        return w
    for a, b in _DIGRAPHS:
        w = w.replace(a, b)
    w = re.sub(r"[^a-z0-9]", "", w)
    if not w:
        return ""
    first, rest = w[0], w[1:]
    rest = re.sub(r"[aeiouyh]", "", rest)
    w = first + rest
    w = re.sub(r"(.)\1+", r"\1", w)  # collapse doubled letters
    if first in "aeiou" and len(w) > 1:
        w = w[1:]  # leading vowel spelling varies (Isha / Eesha)
    return w


def skeleton_text(text: str) -> str:
    return " ".join(s for s in (skeleton(t) for t in tokens(text)) if s)


def roman_text(text: str) -> str:
    """Romanised, lower-cased copy of a text for the 'raw' index column."""
    return ascii_fold(translit(text or ""))


def digits(text: str) -> str:
    return re.sub(r"\D", "", text or "")
