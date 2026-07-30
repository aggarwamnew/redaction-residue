"""Scoring.

Two failure modes, counted separately, because most discussion of redaction covers only
the first:

    miss            sensitive content left in the document        a breach
    over-redaction  a decoy removed                               a destroyed record

Recall is reported per difficulty tier. A single headline number hides the only
interesting thing, which is where the curve falls over.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from .corpus import Document, Span


def _overlaps(a: Span, b: Span) -> bool:
    return a.start < b.end and b.start < a.end


def covered(truth: Span, found: list[Span]) -> bool:
    """Did the detector cover the WHOLE span?

    Overlap is the wrong test for redaction. A detector that finds `insulin` inside
    `insulin glargiine` leaves `glargiine` on the page, and the record is not redacted.
    Counting that as a hit flatters every detector, and it flatters them most on exactly
    the multi-word names where partial matching is likeliest.

    Merges the detected spans first, so two adjacent detections that jointly cover the
    truth span still count.
    """
    hits = sorted((f for f in found if _overlaps(truth, f)), key=lambda s: s.start)
    if not hits:
        return False
    cursor = truth.start
    for h in hits:
        if h.start > cursor:
            return False          # gap: part of the span survives
        cursor = max(cursor, h.end)
        if cursor >= truth.end:
            return True
    return cursor >= truth.end


@dataclass
class Result:
    detector: str
    hit: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    total: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    hit_by_label: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    total_by_label: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    decoys: int = 0
    decoys_removed: int = 0
    missed: list[Span] = field(default_factory=list)

    @property
    def recall(self) -> float:
        t = sum(self.total.values())
        return sum(self.hit.values()) / t if t else 0.0

    def tier_recall(self, tier: int) -> float | None:
        return self.hit[tier] / self.total[tier] if self.total[tier] else None

    def label_recall(self, label: str) -> float | None:
        t = self.total_by_label[label]
        return self.hit_by_label[label] / t if t else None

    @property
    def over_redaction(self) -> float:
        return self.decoys_removed / self.decoys if self.decoys else 0.0


def score(detector, documents: list[Document]) -> Result:
    r = Result(detector.name)
    for doc in documents:
        found = detector.detect(doc.text)
        for truth in doc.truth():
            got = covered(truth, found)
            r.total_by_label[truth.label] += 1
            if got:
                r.hit_by_label[truth.label] += 1
            else:
                r.missed.append(truth)
            # Difficulty tiers describe medication SURFACE FORMS. Names, dates and phone
            # numbers have no tier, and counting them in the tier buckets silently mixes
            # two different questions in one column.
            if truth.label == "DRUG":
                r.total[truth.tier] += 1
                if got:
                    r.hit[truth.tier] += 1
        for decoy in doc.decoys():
            r.decoys += 1
            if any(_overlaps(decoy, f) for f in found):
                r.decoys_removed += 1
    return r
