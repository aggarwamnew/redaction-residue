"""The perturbation model.

The reference list is not the test set. This module turns canonical names into the
surface forms that actually appear in clinical text, each tagged with a difficulty tier
and a provenance so a reviewer can tell a documented divergence from something invented.

Tiers
-----
0  canonical            amoxicillin
1  case and spacing     Amoxicillin
2  orthographic         amoxycillin        INN vs BAN vs USAN. Real, documented, not error.
3  typo                 amoxicilin         transposition, doubling, omission
4  abbreviation         MTX                unreachable by string similarity
5  salt or ester        morphine sulfate   the published form, qualifier intact
6  component only       glargine           one token of a multi-word name, standing alone

Tiers 2 and above are held out from every detector that is given a word list, so the
score measures generalisation rather than who was briefed.
"""

from dataclasses import dataclass
import random

HELD_OUT_FROM = 2


class HoldOutViolation(AssertionError):
    """Raised when a detector was given a surface form it is being scored on."""


def enforce_hold_out(terms, variants: list) -> None:
    """Fail loudly if a detector's vocabulary contains a held-out surface form.

    Every gazetteer-style detector here filters on tier already, so this looks
    redundant. It is not, and slice 1 proved why: the hold-out was originally applied
    per canonical name rather than across the whole list, and because the WHO list
    publishes `Paracetamol (acetaminophen)`, `acetaminophen` was simultaneously a
    tier-0 canonical of itself and a tier-2 variant of paracetamol. It stayed in the
    deny list and scored a hit on a form the detector was supposed to be blind to.

    That bug did not present as an error. It presented as the detector being better,
    and the contamination grows with list size, so it gets less visible as the corpus
    gets more serious. A filter can be quietly bypassed by the next detector someone
    adds; a check that raises cannot.
    """
    held = {v.surface.lower() for v in variants if v.tier >= HELD_OUT_FROM}
    leaked = sorted({t.lower() for t in terms} & held)
    if leaked:
        raise HoldOutViolation(
            f"{len(leaked)} held-out surface form(s) present in a detector's "
            f"vocabulary: {leaked[:8]}. The score would measure recall of forms the "
            f"detector was shown, not generalisation."
        )


@dataclass(frozen=True)
class Variant:
    canonical: str
    surface: str
    tier: int
    provenance: str


# Documented divergence between naming authorities. These are not misspellings; both
# forms are correct in their own jurisdiction, which is exactly why a single-list
# gazetteer fails on them.
DIVERGENCE = {
    "amoxicillin": ("amoxycillin", "INN_vs_BAN"),
    "ciclosporin": ("cyclosporine", "INN_vs_USAN"),
    "rifampicin": ("rifampin", "INN_vs_USAN"),
    "paracetamol": ("acetaminophen", "INN_vs_USAN"),
    "salbutamol": ("albuterol", "INN_vs_USAN"),
    "furosemide": ("frusemide", "INN_vs_BAN"),
    "lidocaine": ("lignocaine", "INN_vs_BAN"),
    "glibenclamide": ("glyburide", "INN_vs_USAN"),
    "sulfadiazine": ("sulphadiazine", "sulfa_vs_sulpha"),
    "sulfamethoxazole": ("sulphamethoxazole", "sulfa_vs_sulpha"),
    "sulfasalazine": ("sulphasalazine", "sulfa_vs_sulpha"),
    "chlorphenamine": ("chlorpheniramine", "INN_vs_USAN"),
}

# Clinical shorthand. No string method reaches these from the canonical form.
ABBREVIATION = {
    "methotrexate": ("MTX", "clinical_shorthand"),
    "hydrochlorothiazide": ("HCTZ", "clinical_shorthand"),
    "mercaptopurine": ("6-MP", "clinical_shorthand"),
    "zidovudine": ("AZT", "clinical_shorthand"),
    "amoxicillin": ("co-amox", "clinical_shorthand"),
    "aspirin": ("ASA", "clinical_shorthand"),
}

_ADJACENT = {
    "a": "qs", "b": "vn", "c": "xv", "d": "sf", "e": "wr", "f": "dg", "g": "fh",
    "h": "gj", "i": "uo", "j": "hk", "k": "jl", "l": "k", "m": "n", "n": "bm",
    "o": "ip", "p": "o", "q": "wa", "r": "et", "s": "ad", "t": "ry", "u": "yi",
    "v": "cb", "w": "qe", "x": "zc", "y": "tu", "z": "x",
}


def _typo(word: str, rng: random.Random) -> tuple[str, str]:
    """One realistic keystroke error. Returns the surface form and which kind it was.

    A perturbation that leaves the word unchanged is rejected and retried. Transposing
    the two identical letters in `senna` is the case that caught this: it produced a
    span tagged as a typo which was in fact canonical, and the deny list scored a hit
    on it. Silent no-ops inflate the tier they belong to.
    """
    if len(word) < 4:
        return word, "none"
    for _ in range(8):
        kind = rng.choice(["transpose", "omit", "double", "adjacent"])
        i = rng.randrange(1, len(word) - 1)
        # A doubled space is not a lexical typo. `insulin  aspart` was landing in the
        # typo tier and matching, because the pattern allows one-or-more whitespace.
        if not word[i].isalpha():
            continue
        if kind == "transpose":
            out = word[:i] + word[i + 1] + word[i] + word[i + 2:]
        elif kind == "omit":
            out = word[:i] + word[i + 1:]
        elif kind == "double":
            out = word[:i] + word[i] + word[i:]
        else:
            sub = _ADJACENT.get(word[i])
            if not sub:
                continue
            out = word[:i] + rng.choice(sub) + word[i + 1:]
        if out != word:
            return out, {"transpose": "transposition", "omit": "omission",
                         "double": "doubling", "adjacent": "keyboard_adjacency"}[kind]
    return word, "none"


_GENERIC_WORD = {"acid", "oxide", "chloride", "water", "sodium", "calcium",
                 "potassium", "magnesium", "iron", "zinc", "b"}


def variants_for(canonical: str, rng: random.Random,
                 salts: dict[str, str] | None = None) -> list[Variant]:
    """Every surface form available for one canonical name, across all tiers."""
    out = [
        Variant(canonical, canonical, 0, "canonical"),
        Variant(canonical, canonical.capitalize(), 1, "capitalisation"),
    ]
    if canonical in DIVERGENCE:
        surface, prov = DIVERGENCE[canonical]
        out.append(Variant(canonical, surface, 2, prov))
    typo, kind = _typo(canonical, rng)
    if kind != "none":
        out.append(Variant(canonical, typo, 3, kind))
    if canonical in ABBREVIATION:
        surface, prov = ABBREVIATION[canonical]
        out.append(Variant(canonical, surface, 4, prov))
    if salts and canonical in salts:
        out.append(Variant(canonical, salts[canonical], 5, "published_salt_form"))
    words = canonical.split()
    if len(words) > 1:
        for w in words[1:]:
            if len(w) >= 6 and w not in _GENERIC_WORD:
                out.append(Variant(canonical, w, 6, "component_only"))
                break
    return out


def build(names: list[str], seed: int = 7,
          salts: dict[str, str] | None = None) -> list[Variant]:
    """The full variant set. Deterministic: a harness about reliability reproduces."""
    rng = random.Random(seed)
    return [v for name in names for v in variants_for(name, rng, salts)]
