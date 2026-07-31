"""Text documents to PDF, with the source offsets preserved through layout.

Slice 1 scored character offsets. A document-mode detector returns rectangles, so the
harness needs to know where on the page each ground-truth span landed. The roadmap's
decision is to get that by **extracting text with coordinates and locating the known
strings**, not by instrumenting the renderer at draw time. `boxes.py` does the locating.
This module's only obligation is to lay the text out in a way that makes the locating
exact.

That obligation is the wrapping. Prose templates emit paragraphs far wider than the
page, so something has to break them, and a break loses the correspondence between a
character offset and a line unless the wrapper tracks it. So the wrapper here is not
`textwrap`: it returns each display line together with the **source character range it
came from**, which is what lets a span be resolved to the right line even when the same
words appear elsewhere in the document.

Monospace throughout. The lab report draws rules with `=` and `-` and expects them to
line up, and a proportional font also makes the layout depend on font metrics that vary
by platform, which would make the corpus non-reproducible across machines.
"""

from __future__ import annotations

from dataclasses import dataclass

from .corpus import Document

# A4 in points, and a layout that leaves the widest template comfortably inside it.
PAGE_W, PAGE_H = 595.0, 842.0
MARGIN_X, MARGIN_Y = 50.0, 60.0
FONT, FONT_SIZE, LEADING = "cour", 9.0, 12.0

# Courier advance width is exactly 0.6 em at every size, which is why the wrap column
# can be computed rather than measured.
CHAR_W = FONT_SIZE * 0.6
WRAP_COLS = int((PAGE_W - 2 * MARGIN_X) / CHAR_W)


class Unavailable(RuntimeError):
    pass


def _fitz():
    """Lazy import, so slice 1 keeps running on a machine with no PDF library."""
    try:
        import fitz
        return fitz
    except Exception as exc:                  # noqa: BLE001 - availability, not correctness
        raise Unavailable(
            f"PyMuPDF not importable ({exc}). pip install pymupdf"
        ) from None


@dataclass(frozen=True)
class Line:
    """One rendered line and the slice of source text it displays."""
    start: int          # source char offset, inclusive
    end: int            # source char offset, exclusive
    text: str
    page: int
    y: float            # baseline


def wrap(text: str, cols: int = WRAP_COLS) -> list[tuple[int, int, str]]:
    """Break text into display lines carrying their source ranges.

    Greedy on spaces, with a hard break for any single token longer than the column
    count so a long unbroken string cannot run off the page silently.

    The returned ranges are deliberately NOT contiguous: the space a line was broken on
    belongs to neither side, and a newline belongs to neither. Anything that consumes
    these has to work from the explicit ranges rather than assuming line N ends where
    line N+1 begins.
    """
    out: list[tuple[int, int, str]] = []
    pos = 0
    for raw in text.split("\n"):
        if not raw:
            out.append((pos, pos, ""))
            pos += 1                                   # the newline itself
            continue
        i = 0
        while i < len(raw):
            if len(raw) - i <= cols:
                out.append((pos + i, pos + len(raw), raw[i:]))
                break
            cut = raw.rfind(" ", i, i + cols + 1)
            if cut <= i:                               # no space: hard break
                cut = i + cols
                out.append((pos + i, pos + cut, raw[i:cut]))
                i = cut
            else:
                out.append((pos + i, pos + cut, raw[i:cut]))
                i = cut + 1                            # the break space is dropped
        pos += len(raw) + 1
    return out


def render(doc: Document, path: str) -> list[Line]:
    """Write the document to `path`. Returns the layout, one entry per display line.

    The layout is returned for inspection and testing. `boxes.py` does not depend on it:
    it re-derives positions from the written file, so that the same code path works on a
    PDF this project did not produce.
    """
    fitz = _fitz()
    pdf = fitz.open()
    page = pdf.new_page(width=PAGE_W, height=PAGE_H)

    lines: list[Line] = []
    y = MARGIN_Y
    page_no = 0
    for start, end, text in wrap(doc.text):
        if y > PAGE_H - MARGIN_Y:
            page = pdf.new_page(width=PAGE_W, height=PAGE_H)
            page_no += 1
            y = MARGIN_Y
        if text:
            page.insert_text((MARGIN_X, y), text, fontname=FONT, fontsize=FONT_SIZE)
        lines.append(Line(start, end, text, page_no, y))
        y += LEADING

    _make_deterministic(pdf)
    pdf.save(path, no_new_id=True)
    pdf.close()
    return lines


def _make_deterministic(pdf) -> None:
    """Strip everything that makes two identical renders differ byte for byte.

    A PDF writer stamps a creation date, a modification date and a fresh trailer ID on
    every save, so rendering the same document twice produces two different files. That
    costs this project in two ways.

    The README already promises that a given version reproduces its own numbers exactly,
    and that promise silently would not have extended to document mode.

    It is also money. The vendor cache is keyed on a hash of the file, the endpoint is
    metered with no free tier, and a key that changes on every render means the cache
    never hits and every run bills again. A cache that cannot hit is worse than no
    cache, because it looks like protection.
    """
    pdf.set_metadata({
        "producer": "redaction-residue",
        "creator": "redaction-residue",
        "creationDate": "D:20000101000000Z",
        "modDate": "D:20000101000000Z",
    })
    # The trailer ID is generated per save unless one already exists. Fixing it is the
    # remaining source of variance once the dates are pinned.
    try:
        pdf.xref_set_key(-1, "ID", "[<00000000000000000000000000000000>"
                                   "<00000000000000000000000000000000>]")
    except Exception:                         # noqa: BLE001 - older bindings differ
        pass
