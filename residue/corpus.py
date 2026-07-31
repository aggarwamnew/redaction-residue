"""Document generation with ground truth as a by-product of construction.

The single design decision the whole harness rests on: documents are assembled from
tagged segments, so offsets accumulate as text is appended and nothing is ever labelled
after the fact. The answer key cannot drift from the document because it is produced by
the same loop that produces the document.

Layouts live in `templates.py`. The name pools moved there with them, because keeping a
second copy here is exactly the shape of bug this project has already hit twice: a
constant duplicated across two modules, then drifting, then quietly changing a score.
"""

from dataclasses import dataclass, field
import random

from .variants import Variant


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
    template: str = ""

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

    def document(self, template: str = "") -> Document:
        return Document("".join(self._parts), self._spans, template)


def build(variants: list[Variant], n: int = 40, seed: int = 11,
          templates: list | None = None, decoys: int = 0) -> list[Document]:
    """Deterministic corpus, stratified across difficulty tiers.

    Naive sampling from the variant pool is dominated by the tiers that every drug has
    (canonical, capitalisation, typo) and almost never reaches orthographic divergence
    or clinical abbreviation, because only a minority of names have those. A tier
    measured at n=1 is not measured. So each note draws one variant from each of three
    tiers, rotating, which gives every tier comparable support.

    `decoys` adds word-shaped distractors per document. It defaults to zero so the
    slice-1 corpus is untouched; slice 4 raises it to measure what an approximate matcher
    destroys, which a phone-shaped decoy cannot show.

    `templates` defaults to the single slice-1 layout, and with one template the modulo
    is a no-op, so the random sequence and therefore the published slice-1 figures are
    unchanged. Passing more than one rotates them.
    """
    # Deferred: templates.py imports Emitter and Document from this module.
    from .templates import ALL
    templates = templates or ALL[:1]

    rng = random.Random(seed)
    by_tier: dict[int, list[Variant]] = {}
    for v in variants:
        by_tier.setdefault(v.tier, []).append(v)
    tiers = sorted(by_tier)

    docs = []
    for i in range(n):
        chosen = [tiers[(i * 3 + k) % len(tiers)] for k in range(3)]
        picked = [rng.choice(by_tier[t]) for t in chosen]
        template = templates[i % len(templates)]
        doc = template(picked, rng, decoys)
        docs.append(Document(doc.text, doc.spans, template.__name__))
    return docs
