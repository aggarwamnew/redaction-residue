"""Scoring in document mode.

Slice 1 asked whether a detector reported a span. This asks whether the text is still in
the file, which is a harder and more honest question, and the two can disagree: a box
that is one point short of covering a word leaves the word on the page while looking like
a correct detection in any span-level report.

**The metric is deliberately not IoU.** Intersection-over-union is the standard object
detection measure and it is wrong here for two reasons. It penalises a detector for
covering more than the truth region, but covering more is over-redaction, which this
project scores separately and against decoys rather than against truth boxes. And a high
IoU is compatible with leaving a character visible, which is the entire failure being
measured. So the test is the one that matters: redact with the detector's boxes, extract
the text back out, and see what survived.

Reuses `score.Result`, so document mode and text mode print through the same reporting
path and the two tables can be read against each other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .boxes import locate
from .corpus import Document
from .render import _fitz, render
from .score import Result

Rect = tuple[float, float, float, float]
Boxes = list[tuple[int, Rect]]


class Arm(Protocol):
    """Anything that can propose regions to remove from a rendered document."""
    name: str

    def boxes(self, doc: Document, pdf: str) -> Boxes:
        ...


@dataclass
class TextArm:
    """A slice-1 detector, placed onto the page.

    This is the adapter that makes the whole layering claim real: a detector written
    against character offsets, knowing nothing about pages, runs unchanged in document
    mode. Nothing in the deny-list layer changed to get here.
    """
    detector: object
    name: str = ""

    def __post_init__(self) -> None:
        self.name = self.name or getattr(self.detector, "name", "text")

    def boxes(self, doc: Document, pdf: str) -> Boxes:
        loc = locate(pdf, doc, spans=self.detector.detect(doc.text))
        return [(b.page, r) for b in loc.boxed for r in b.rects]


@dataclass
class BoxArm:
    """A source that already speaks rectangles, such as a document API.

    `fn` takes the PDF bytes and returns `(page, rect)` pairs. Kept as a plain callable
    so the vendor client is not imported here: this module has to work on a machine with
    no credentials, and an import of something that reads the environment at construction
    time would break that.
    """
    fn: object
    name: str = "boxes"

    def boxes(self, doc: Document, pdf: str) -> Boxes:
        with open(pdf, "rb") as fh:
            return self.fn(fh.read())


@dataclass
class Composite:
    """Union of several arms. The gap-layer arrangement."""
    name: str
    parts: list

    def boxes(self, doc: Document, pdf: str) -> Boxes:
        return [b for p in self.parts for b in p.boxes(doc, pdf)]


def _apply(pdf_in: str, pdf_out: str, boxes: Boxes) -> None:
    fitz = _fitz()
    d = fitz.open(pdf_in)
    for page, r in boxes:
        if 0 <= page < d.page_count:
            d[page].add_redact_annot(fitz.Rect(*r), fill=(0, 0, 0))
    for p in d:
        p.apply_redactions(images=0)
    d.save(pdf_out, garbage=3, deflate=True, no_new_id=True)
    d.close()


def _surviving(pdf: str) -> list[tuple[int, Rect]]:
    """Every word still extractable from the finished file, with its position."""
    fitz = _fitz()
    d = fitz.open(pdf)
    out = [(pno, (w[0], w[1], w[2], w[3]))
           for pno in range(d.page_count)
           for w in d[pno].get_text("words")]
    d.close()
    return out


def _hits(region: tuple[int, Rect], words: list[tuple[int, Rect]]) -> bool:
    """Is any text still present inside this region?

    Geometric rather than string-matching, and the difference is not cosmetic. Asking
    whether the full span text still appears in the document treats a PARTIAL redaction
    as a success: cover `Maeve` and leave `Fitzgerald`, and the contiguous string
    `MaeveFitzgerald` is gone while half the name is still on the page.

    There happen to be no partial detections in the current corpus, so the two tests
    agree today and the slice-1 cross-check passes either way. That will not hold once a
    fuzzy backend lands, because approximate matching is exactly what produces
    boxes that cover most of a name. Fixing it before it can flatter anything.
    """
    page, r = region
    for wp, w in words:
        if wp != page:
            continue
        if r[0] < w[2] and w[0] < r[2] and r[1] < w[3] and w[1] < r[3]:
            return True
    return False


def score_documents(arm: Arm, docs: list[Document], workdir: str) -> Result:
    """Render, redact with this arm, and count what a reader can still recover.

    A span counts as handled only if its text is absent from the finished file. A decoy
    counts as over-redacted if its text is absent, since a correct pipeline leaves decoys
    alone. Both failure modes are measured by the same instrument, which is the reason to
    trust the comparison between them.
    """
    r = Result(arm.name)
    for i, doc in enumerate(docs):
        pdf_in = f"{workdir}/{i:04d}.pdf"
        pdf_out = f"{workdir}/{i:04d}.red.pdf"
        render(doc, pdf_in)
        _apply(pdf_in, pdf_out, arm.boxes(doc, pdf_in))
        words = _surviving(pdf_out)

        # Truth regions come from the ORIGINAL file. The redacted one no longer has the
        # text to locate them by, which is the point.
        # Span is a frozen dataclass, so it keys directly. Two spans in one document
        # cannot share a start and end, so there is no collision to worry about.
        truth_boxes = {
            b.span: [(b.page, r) for r in b.rects]
            for b in locate(pdf_in, doc).boxed
        }

        for truth in doc.truth():
            regions = truth_boxes.get(truth, [])
            # An unlocatable span counts as still present. Scoring it as removed would
            # reward a failure of the answer key.
            gone = bool(regions) and not any(_hits(x, words) for x in regions)
            r.total_by_label[truth.label] += 1
            if gone:
                r.hit_by_label[truth.label] += 1
            else:
                r.missed.append(truth)
            if truth.label == "DRUG":
                r.total[truth.tier] += 1
                if gone:
                    r.hit[truth.tier] += 1

        for decoy in doc.decoys():
            regions = truth_boxes.get(decoy, [])
            r.decoys += 1
            # A decoy should still be there. Nothing left in its region means a correct
            # record was destroyed, which is the second failure mode.
            if regions and not any(_hits(x, words) for x in regions):
                r.decoys_removed += 1
    return r
