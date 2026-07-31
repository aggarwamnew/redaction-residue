"""Approximate matching, and the reason it is not free.

The exact deny list closes the tiers it was handed and reaches zero on everything else.
Two of the tiers it misses are, in principle, reachable by string similarity:
orthographic divergence (`amoxicillin` / `amoxycillin`) and typos (`amoxicilin`). Clinical
abbreviations are not, and no amount of edit distance will connect `MTX` to
`methotrexate`, which is why that tier stays in the residual band for slice 5.

**The point of this module is not that fuzzy matching catches more. It obviously does.
The point is what it costs**, and the cost is over-redaction: every threshold that
recovers another misspelling also starts eating words that were never medication. Slice 4
exists to make that trade explicit rather than arguable, so the threshold is a parameter
and the curve is the output.

Two independent mechanisms, because they fail differently:

    edit distance   catches keystroke errors and single-letter divergences
    phonetic        catches `sulfa` / `sulpha` and `ph` / `f`, which are several edits
                    apart but sound identical

Deliberately dependency-free. Adding a fuzzy-matching library would import a large
transitive tree into a project whose zero-dependency string arms are a stated property.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..corpus import Span
from ..variants import HELD_OUT_FROM, Variant, enforce_hold_out

_WORD = re.compile(r"[A-Za-z][A-Za-z\-]{3,}")

# Words that are common English and would otherwise match a drug name at distance 1 or 2.
# Without this the over-redaction rate is dominated by ordinary prose rather than by the
# interesting near-misses, which hides the effect being measured.
_STOP = {
    "patient", "history", "review", "presented", "current", "therapy", "reports",
    "medication", "contact", "policy", "result", "value", "range", "regards",
    "attends", "further", "appointment", "required", "internal", "reference",
    "quoted", "correspondence", "consultation", "thank", "seeing", "born", "which",
    "tolerating", "well", "comprises", "outpatients", "concurrent", "report",
    "biochemistry", "sodium", "creatinine", "weekly", "accession", "ward",
}


def soundex(word: str) -> str:
    """Classic Soundex. Cheap, and it collapses exactly the confusions that matter here.

    `sulfadiazine` and `sulphadiazine` are two edits apart but share a code, which is the
    case a pure edit-distance threshold has to be loosened dangerously far to reach.
    """
    word = word.upper()
    if not word:
        return ""
    codes = {**dict.fromkeys("BFPV", "1"), **dict.fromkeys("CGJKQSXZ", "2"),
             **dict.fromkeys("DT", "3"), "L": "4",
             **dict.fromkeys("MN", "5"), "R": "6"}
    out = word[0]
    prev = codes.get(word[0], "")
    for ch in word[1:]:
        c = codes.get(ch, "")
        if c and c != prev:
            out += c
        if ch not in "HW":
            prev = c
        if len(out) == 4:
            break
    return (out + "000")[:4]


def within(a: str, b: str, k: int) -> bool:
    """Is the edit distance between a and b at most k?

    Full Levenshtein with an early exit when a whole row exceeds the budget.

    ⚠️ This was originally a banded implementation, and it was wrong in a way that took a
    control case to find. Cells outside the diagonal band were left at 0 rather than at
    infinity, so the following row read a zero as a real distance and produced an absurdly
    small result. Every word matched every term: `florist` and `plumber` came back as
    medication, and because the matcher was saturated, distance 1 and distance 2 returned
    identical scores. It read as a fuzzy layer that recovered a great deal.

    The correct band needs sentinel values on both edges of every row. It is a small fix
    and it is worth having, but the honest version is cheap enough here: at these word
    lengths the full matrix is a few hundred operations, and correctness that can be
    read off the page is worth more than a constant factor in a harness whose subject is
    measurement error.
    """
    la, lb = len(a), len(b)
    if abs(la - lb) > k:
        return False
    if k <= 0:
        return a == b
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        for j in range(1, lb + 1):
            cur[j] = min(prev[j] + 1,
                         cur[j - 1] + 1,
                         prev[j - 1] + (a[i - 1] != b[j - 1]))
        if min(cur) > k:
            return False
        prev = cur
    return prev[lb] <= k


@dataclass
class FuzzyDrugs:
    """Deny list plus approximate matching, with the aggressiveness exposed.

    `distance` is the edit budget. `phonetic` toggles the Soundex channel. Both are
    parameters rather than constants because the whole contribution of slice 4 is the
    curve they trace, and a tuned constant buried in a class would be the finding hidden
    inside the implementation.

    Held-out tiers are filtered exactly as the exact deny list filters them, so this is
    still measuring generalisation and not recall of things it was shown.
    """
    variants: list[Variant]
    distance: int = 1
    phonetic: bool = True
    name: str = ""
    terms: set = field(default_factory=set, repr=False)
    _by_soundex: dict = field(default_factory=dict, repr=False)
    _by_len: dict = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.name = self.name or f"fuzzy d={self.distance}{'+ph' if self.phonetic else ''}"
        held = {v.surface.lower() for v in self.variants if v.tier >= HELD_OUT_FROM}
        given = {v.surface.lower() for v in self.variants if v.tier < HELD_OUT_FROM}
        # Single tokens only: approximate matching of multi-word phrases is a different
        # problem, and the exact layer already covers those.
        self.terms = {t for t in (given - held) if " " not in t and len(t) > 4}
        enforce_hold_out(self.terms, self.variants)
        for t in self.terms:
            self._by_len.setdefault(len(t), []).append(t)
            if self.phonetic:
                self._by_soundex.setdefault(soundex(t), []).append(t)

    def _matches(self, word: str) -> bool:
        if word in self.terms:
            return True
        for L in range(len(word) - self.distance, len(word) + self.distance + 1):
            for cand in self._by_len.get(L, ()):
                if within(word, cand, self.distance):
                    return True
        if self.phonetic:
            for cand in self._by_soundex.get(soundex(word), ()):
                # Soundex alone is far too loose: four characters collapse a large
                # slice of the language. Requiring a shared prefix and a comparable
                # length keeps it to the confusions it is meant for.
                if abs(len(cand) - len(word)) <= 3 and cand[:3] == word[:3]:
                    return True
        return False

    def detect(self, text: str) -> list[Span]:
        out = []
        for m in _WORD.finditer(text):
            w = m.group(0).lower()
            if w in _STOP:
                continue
            if self._matches(w):
                out.append(Span(m.start(), m.end(), "DRUG"))
        return out
