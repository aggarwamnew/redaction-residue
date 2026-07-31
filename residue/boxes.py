"""Truth rectangles, derived by extraction rather than by watching the renderer draw.

The method: pull every word out of the written PDF with its coordinates, align those
words back onto the source text, and then a character-offset span resolves to the
rectangles covering it.

Why alignment and not `page.search_for(text)`: search returns every occurrence of a
string with no way to tell which one a given span meant. A corpus that repeats names,
doses and phone-shaped numbers across sixty documents produces that collision
constantly, and picking the wrong occurrence yields a box that is in the wrong place and
still looks like a valid answer key. Aligning positionally cannot make that mistake.

**This module reports what it could not resolve rather than returning fewer boxes.** An
answer key that silently drops a span makes every detector look better, which is the
failure direction this project has already been bitten by four times in slice 1.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .corpus import Document, Span
from .render import Unavailable, _fitz, wrap

Rect = tuple[float, float, float, float]


@dataclass(frozen=True)
class BoxedSpan:
    """A ground-truth span located on the page.

    `rects` holds one rectangle per line the span crosses. A span broken by wrapping is
    two rectangles, not one tall one: a single bounding box over a wrapped span covers
    unrelated text on the intervening line, and redacting it would destroy content that
    was never sensitive.
    """
    span: Span
    page: int
    rects: list[Rect]


@dataclass
class Located:
    boxed: list[BoxedSpan] = field(default_factory=list)
    unresolved: list[Span] = field(default_factory=list)
    unaligned_words: int = 0
    line_mismatch: bool = False

    @property
    def ok(self) -> bool:
        return not self.unresolved and not self.unaligned_words and not self.line_mismatch


def _extracted_lines(page) -> list[list[tuple]]:
    """Words grouped into lines, in reading order.

    PyMuPDF returns (x0, y0, x1, y1, word, block, line, word_no). Grouping on
    (block, line) and sorting by the word index reconstructs reading order without
    relying on raw y coordinates, which drift by fractions of a point.
    """
    words = page.get_text("words")
    groups: dict[tuple[int, int], list[tuple]] = {}
    for w in words:
        groups.setdefault((w[5], w[6]), []).append(w)
    return [sorted(groups[k], key=lambda w: w[7]) for k in sorted(groups)]


def _clip(word_start: int, word_end: int, rect: Rect, span: Span) -> Rect:
    """Narrow a word's rectangle to the part of it the span actually covers.

    Extraction hands back whole whitespace-delimited tokens, so `Kelly,` arrives as one
    word and its rectangle includes the comma. A NAME span ending before that comma
    would otherwise be handed a box one character too wide, and redacting it destroys a
    character that was never sensitive. In a project that scores over-redaction as a
    first-class failure this cannot be waved through as close enough.

    Exact because the corpus is set in Courier, whose advance width is uniform. The
    per-character width is taken from the measured rectangle rather than from the
    font-size constant, so this stays correct if the layout changes.
    """
    n = word_end - word_start
    if n <= 0:
        return rect
    lo, hi = max(word_start, span.start), min(word_end, span.end)
    if lo <= word_start and hi >= word_end:
        return rect
    per = (rect[2] - rect[0]) / n
    return (rect[0] + (lo - word_start) * per, rect[1],
            rect[0] + (hi - word_start) * per, rect[3])


def locate(path: str, doc: Document, spans: list[Span] | None = None) -> Located:
    """Resolve spans to rectangles in the PDF at `path`.

    Defaults to the document's ground truth. Passing `spans` resolves detector output
    instead, which is what the pipeline needs: a text-mode detector returns character
    offsets and a redaction endpoint wants rectangles, and this is the only place that
    conversion should live. One mapping, used for both the answer key and the answers,
    so a bug in it cannot make a detector look right against a wrongly-placed truth box.
    """
    fitz = _fitz()
    out = Located()

    display = [(s, e, t) for s, e, t in wrap(doc.text) if t.strip()]

    pdf = fitz.open(path)
    extracted: list[tuple[int, list[tuple]]] = []
    for pno in range(pdf.page_count):
        for line in _extracted_lines(pdf[pno]):
            extracted.append((pno, line))
    pdf.close()

    # A 1:1 correspondence is expected: every non-blank display line produces exactly
    # one extracted line. If it does not, the render and the layout have diverged and
    # every box below would be suspect, so say so rather than aligning anyway.
    if len(extracted) != len(display):
        out.line_mismatch = True
        return out

    # char offset -> rectangle, one entry per extracted word
    word_map: list[tuple[int, int, int, Rect]] = []
    for (src_start, _src_end, src_text), (pno, words) in zip(display, extracted):
        cursor = 0
        for w in words:
            token = w[4]
            at = src_text.find(token, cursor)
            if at < 0:
                # Extraction produced something not present verbatim in the source
                # line. Counted, never guessed at.
                out.unaligned_words += 1
                continue
            cursor = at + len(token)
            word_map.append(
                (src_start + at, src_start + at + len(token), pno,
                 (w[0], w[1], w[2], w[3]))
            )

    for span in (doc.spans if spans is None else spans):
        hits = [
            (a, b, p, _clip(a, b, r, span))
            for a, b, p, r in word_map
            if a < span.end and span.start < b
        ]
        if not hits:
            out.unresolved.append(span)
            continue
        page = hits[0][2]
        hits = [(p, r) for _a, _b, p, r in hits]
        # Merge words that share a line into one rectangle per line. Same-line words
        # have near-identical y, so grouping on rounded y0 is sufficient and avoids
        # depending on the extractor's line numbering a second time.
        by_line: dict[float, list[Rect]] = {}
        for p, r in hits:
            if p != page:
                continue
            by_line.setdefault(round(r[1], 1), []).append(r)
        rects = [
            (min(x[0] for x in g), min(x[1] for x in g),
             max(x[2] for x in g), max(x[3] for x in g))
            for _, g in sorted(by_line.items())
        ]
        out.boxed.append(BoxedSpan(span, page, rects))

    return out


def verify(path: str, doc: Document) -> tuple[bool, str]:
    """Independent check that the boxes actually sit on the text they claim.

    Re-reads the characters inside each rectangle straight from the PDF and compares
    them with the span's own text. This does not share code with `locate`, which is the
    point: a bug in the alignment would otherwise validate itself.
    """
    fitz = _fitz()
    loc = locate(path, doc)
    if not loc.ok:
        return False, (f"locate failed: {len(loc.unresolved)} unresolved, "
                       f"{loc.unaligned_words} unaligned words, "
                       f"line_mismatch={loc.line_mismatch}")

    pdf = fitz.open(path)
    bad = []
    for b in loc.boxed:
        want = doc.text[b.span.start:b.span.end]
        got = " ".join(
            pdf[b.page].get_textbox(fitz.Rect(*r)).strip() for r in b.rects
        )
        if "".join(want.split()) != "".join(got.split()):
            bad.append(f"{b.span.label} want={want!r} got={got!r}")
    pdf.close()

    if bad:
        return False, f"{len(bad)} box(es) do not cover their span: " + "; ".join(bad[:5])
    return True, f"{len(loc.boxed)} spans located and independently verified"
