"""Composed redaction: detect, place, remove, then check what is left.

Slice 1 measured. This does something, and the difference is the point of the project:
the output is a PDF, and the question asked of it is not "did the detector report the
span" but "is the text still in the file".

Those are not the same question, and the gap between them is where redaction actually
fails in production. Drawing a black rectangle over a word is the classic
newspaper-grade mistake: the glyphs stay in the content stream, every copy-paste and
every text extractor recovers them, and the document looks redacted to a human reviewer.
`apply_redactions` removes the content. `residue()` then re-reads the output file and
reports what a reader could still recover, which is the only check that means anything.

The layering is deliberate. A detector never learns about pages or rectangles; it
returns character offsets, as in slice 1. `boxes.locate` converts. That is what lets the
deny-list layer built for text mode drop into a document pipeline unchanged, which was
the design constraint stated in `detectors/__init__.py` from the start.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .boxes import BoxedSpan, locate
from .corpus import Document, Span
from .render import _fitz, render


@dataclass
class Outcome:
    detector: str
    pdf_in: str
    pdf_out: str
    placed: list[BoxedSpan] = field(default_factory=list)
    unplaced: list[Span] = field(default_factory=list)
    survived: list[tuple[str, str]] = field(default_factory=list)   # (label, text)

    @property
    def clean(self) -> bool:
        """True when nothing a correct redaction should remove is still recoverable."""
        return not self.survived


def redact(doc: Document, detector, pdf_in: str, pdf_out: str) -> Outcome:
    """Run one detector over the document and physically remove what it found."""
    fitz = _fitz()
    out = Outcome(detector.name, pdf_in, pdf_out)

    found = detector.detect(doc.text)
    loc = locate(pdf_in, doc, spans=found)
    out.placed, out.unplaced = loc.boxed, loc.unresolved

    pdf = fitz.open(pdf_in)
    for b in out.placed:
        page = pdf[b.page]
        for r in b.rects:
            page.add_redact_annot(fitz.Rect(*r), fill=(0, 0, 0))
    for page in pdf:
        # images=0: leave any figure alone. This harness redacts text, and silently
        # dropping images would be a second, unmeasured behaviour.
        page.apply_redactions(images=0)
    pdf.save(pdf_out, garbage=3, deflate=True)
    pdf.close()

    out.survived = residue(pdf_out, doc)
    return out


def compose(doc: Document, pdf_in: str, pdf_out: str, name: str,
            text_detectors=(), vendor_boxes=()) -> Outcome:
    """Merge a box-returning detector with text-mode ones, then remove the union.

    This is the arrangement the project exists to demonstrate. A commercial detector
    finds the identifiers it was built to find. The deny-list layer finds the medication
    its ontology has no reason to flag, because a medicine is not an identifier under
    the definition every PII detector implements. Neither is wrong; the definition is
    simply older than the use case, and the union is what the document actually needs.

    `text_detectors` return character offsets and are placed here. `vendor_boxes` are
    already `(page, rect)` because they came back from an API that speaks rectangles.
    Both end up in one list and are removed in a single pass, so the output is one file
    rather than a document redacted twice.
    """
    fitz = _fitz()
    out = Outcome(name, pdf_in, pdf_out)

    placed: list[tuple[int, tuple]] = [(p, r) for p, r in vendor_boxes]
    for det in text_detectors:
        loc = locate(pdf_in, doc, spans=det.detect(doc.text))
        out.placed.extend(loc.boxed)
        out.unplaced.extend(loc.unresolved)
        placed.extend((b.page, r) for b in loc.boxed for r in b.rects)

    pdf = fitz.open(pdf_in)
    for page_no, rect in placed:
        pdf[page_no].add_redact_annot(fitz.Rect(*rect), fill=(0, 0, 0))
    for page in pdf:
        page.apply_redactions(images=0)
    pdf.save(pdf_out, garbage=3, deflate=True)
    pdf.close()

    out.survived = residue(pdf_out, doc)
    return out


def residue(pdf_out: str, doc: Document) -> list[tuple[str, str]]:
    """What a correct redaction should have removed but a reader can still extract.

    Reads the finished file with no knowledge of what the detector claimed. A pipeline
    that reports its own success from its own span list is only ever testing its
    bookkeeping.

    Whitespace is stripped from both sides before comparison because extraction
    reflows: a name that survives as `Aoife  Byrne` has survived.
    """
    fitz = _fitz()
    pdf = fitz.open(pdf_out)
    text = "".join(page.get_text() for page in pdf)
    pdf.close()

    flat = "".join(text.split())
    left = []
    for s in doc.truth():
        want = "".join(doc.text[s.start:s.end].split())
        if want and want in flat:
            left.append((s.label, doc.text[s.start:s.end]))
    return left


def run(doc: Document, detector, workdir: str, stem: str) -> Outcome:
    """Render, redact, verify. The whole path, for one document and one detector."""
    pdf_in = f"{workdir}/{stem}.pdf"
    pdf_out = f"{workdir}/{stem}.redacted.pdf"
    render(doc, pdf_in)
    return redact(doc, detector, pdf_in, pdf_out)
