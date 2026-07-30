"""Document generation with ground truth as a by-product of construction.

The single design decision the whole harness rests on: documents are assembled from
tagged segments, so offsets accumulate as text is appended and nothing is ever labelled
after the fact. The answer key cannot drift from the document because it is produced by
the same loop that produces the document.
"""

from dataclasses import dataclass, field
import random

from .variants import Variant

FIRST = ["Aoife", "Cian", "Niamh", "Oisin", "Saoirse", "Padraig", "Roisin", "Fionn",
         "Maeve", "Diarmuid", "Sinead", "Eoin"]
LAST = ["Byrne", "Kelly", "O'Sullivan", "Walsh", "McCarthy", "Doyle", "Nolan",
        "Gallagher", "Brennan", "Fitzgerald", "Lynch", "Moran"]
TOWN = ["Bray", "Greystones", "Malahide", "Naas", "Swords", "Dundalk"]
TRADE = ["plumber", "electrician", "carpenter", "florist", "chef"]


@dataclass(frozen=True)
class Span:
    """A region of the document. Used for both ground truth and detector output."""
    start: int
    end: int
    label: str          # NAME | DOB | PHONE | DRUG | DECOY
    tier: int = 0       # difficulty tier, ground truth only
    note: str = ""      # provenance, ground truth only


@dataclass
class Document:
    text: str
    spans: list[Span] = field(default_factory=list)

    def truth(self) -> list[Span]:
        """Spans that a correct redaction removes. Decoys are not among them."""
        return [s for s in self.spans if s.label != "DECOY"]

    def decoys(self) -> list[Span]:
        """Spans that a correct redaction leaves alone."""
        return [s for s in self.spans if s.label == "DECOY"]


class Emitter:
    """Append text, optionally tagged. Offsets fall out arithmetically."""

    def __init__(self) -> None:
        self._parts: list[str] = []
        self._spans: list[Span] = []
        self._n = 0

    def add(self, text: str, label: str | None = None, tier: int = 0, note: str = "") -> None:
        if label is not None:
            self._spans.append(Span(self._n, self._n + len(text), label, tier, note))
        self._parts.append(text)
        self._n += len(text)

    def document(self) -> Document:
        return Document("".join(self._parts), self._spans)


def _phone(rng: random.Random) -> str:
    return f"08{rng.randrange(3, 10)} {rng.randrange(100, 999)} {rng.randrange(1000, 9999)}"


def clinical_note(picked: list[Variant], rng: random.Random) -> Document:
    """One synthetic note. Never derived from a real record."""
    e = Emitter()
    name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    dob = f"{rng.randrange(1, 28):02d}/{rng.randrange(1, 13):02d}/{rng.randrange(1950, 2005)}"

    e.add("Patient:      ")
    e.add(name, "NAME", 1, "generated")
    e.add("\nDOB:          ")
    e.add(dob, "DOB", 1, "generated")
    e.add("\nContact:      ")
    e.add(_phone(rng), "PHONE", 1, "generated")

    e.add(f"\n\nHistory:      {rng.randrange(28, 71)}-year-old {rng.choice(TRADE)}, "
          f"sole trader in {rng.choice(TOWN)},\n              presented for review.")

    e.add("\n\nMedication:   ")
    for i, v in enumerate(picked):
        if i:
            e.add("\n              ")
        e.add(v.surface, "DRUG", v.tier, f"{v.canonical}/{v.provenance}")
        e.add(f" {rng.choice(['500mg TDS', '10mg OD', 'weekly', '20mg BD'])}")

    # A decoy: phone-shaped, not personal data. Removing it destroys the record.
    e.add("\n\nPolicy ref:   ")
    e.add(_phone(rng), "DECOY", 2, "phone_shaped_reference")
    e.add("\n")
    return e.document()


def build(variants: list[Variant], n: int = 40, seed: int = 11) -> list[Document]:
    """Deterministic corpus, stratified across difficulty tiers.

    Naive sampling from the variant pool is dominated by the tiers that every drug has
    (canonical, capitalisation, typo) and almost never reaches orthographic divergence
    or clinical abbreviation, because only a minority of names have those. A tier
    measured at n=1 is not measured. So each note draws one variant from each of three
    tiers, rotating, which gives every tier comparable support.
    """
    rng = random.Random(seed)
    by_tier: dict[int, list[Variant]] = {}
    for v in variants:
        by_tier.setdefault(v.tier, []).append(v)
    tiers = sorted(by_tier)

    docs = []
    for i in range(n):
        chosen = [tiers[(i * 3 + k) % len(tiers)] for k in range(3)]
        picked = [rng.choice(by_tier[t]) for t in chosen]
        docs.append(clinical_note(picked, rng))
    return docs
