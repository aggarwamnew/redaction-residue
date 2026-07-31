"""Span service: text in, spans out.

The whole architecture of the demo follows from one constraint: **the document never
leaves the visitor's machine.** The browser renders the PDF, extracts its text with
coordinates, sends only the extracted text, receives character offsets back, and draws
the overlay itself. No file upload endpoint exists, because an endpoint that accepts
clinical PDFs is a liability that a demonstration does not need to carry.

Consequences, all deliberate:

- **Stateless.** Nothing is written to disk and nothing persists between requests.
- **Nothing is logged.** Not the text, not the spans, not a length or a hash. A harness
  about leaving sensitive data behind should not leave sensitive data behind, and a
  request log is exactly the accident it exists to talk about.
- **Vendor credentials live here and only here.** They are read from the environment,
  never sent to the browser, and the vendor arm is not reachable from the public route
  at all. See below for why that is a cost decision as much as a security one.
"""

from __future__ import annotations

import logging
import os
import sys

from flask import Flask, jsonify, request, send_from_directory

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from residue.data.eml_seed import load, salt_forms          # noqa: E402
from residue.detectors import DrugDenyList, Presidio, RegexPII  # noqa: E402
from residue.detectors.fuzzy import FuzzyDrugs              # noqa: E402
from residue.variants import build as build_variants        # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(HERE, "static"), static_url_path="")

# Werkzeug logs a line per request including the path. Paths carry no document content
# here, but silencing it is the honest default for a service that promises not to log.
logging.getLogger("werkzeug").setLevel(logging.ERROR)

_NAMES = load()
_VARIANTS = build_variants(_NAMES, salts=salt_forms())

# Built once at import. Constructing the deny list involves compiling a 567-alternative
# regex, and doing that per request would dominate the response time.
_ARMS = {
    "regex": RegexPII(),
    "denylist": DrugDenyList(_VARIANTS),
    "fuzzy": FuzzyDrugs(_VARIANTS, distance=1, phonetic=True),
}
_PRESIDIO = Presidio()
if _PRESIDIO.available:
    _ARMS["presidio"] = _PRESIDIO

# The vendor arm is absent from this map because it does not take TEXT. It reads a
# document and returns rectangles, so it lives on its own route below.

MAX_CHARS = 200_000
MAX_PDF = 12 * 1024 * 1024

# Constructed lazily. Building it reads the environment, and the service must start
# cleanly on a machine with no credentials so the bundled samples still work.
_VENDOR = None


def _vendor():
    global _VENDOR
    if _VENDOR is None:
        from residue.nitro import Nitro
        _VENDOR = Nitro()
    return _VENDOR


@app.after_request
def _headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/health")
def health():
    """Warm target. The front end hits this on load so the first real request does not
    pay for a cold start plus a spaCy model load.

    Also reports whether the vendor route is usable, so the page can disable the opt-in
    rather than offering a checkbox that returns 503.
    """
    return jsonify(ok=True, arms=sorted(_ARMS), presidio=_PRESIDIO.available,
                   vendor=_vendor().available)


@app.post("/spans")
def spans():
    """Character offsets for whichever arms were asked for.

    Returns offsets, not rectangles. The caller extracted the text and therefore holds
    the only correct mapping back to the page; recomputing geometry here would mean
    accepting the document, which is the thing being avoided.
    """
    body = request.get_json(silent=True) or {}
    text = body.get("text") or ""
    if not isinstance(text, str):
        return jsonify(error="text must be a string"), 400
    if len(text) > MAX_CHARS:
        return jsonify(error=f"text exceeds {MAX_CHARS} characters"), 413

    wanted = body.get("arms") or ["regex", "denylist"]
    unknown = [a for a in wanted if a not in _ARMS]
    if unknown:
        return jsonify(error=f"unknown arm(s): {unknown}",
                       available=sorted(_ARMS)), 400

    out = {}
    for arm in wanted:
        out[arm] = [
            {"start": s.start, "end": s.end, "label": s.label}
            for s in _ARMS[arm].detect(text)
        ]
    return jsonify(spans=out)


@app.post("/nitro")
def nitro():
    """Run the commercial PII detector over an uploaded document. Opt-in only.

    ⚠️ **This is the one route where the document leaves the visitor's machine**, which is
    why it is a separate endpoint behind an explicit checkbox rather than a flag on
    `/spans`. Everything else in this demo works on extracted text and the file never
    moves; this cannot, because the endpoint reads the document itself.

    Making that an explicit, separately-named egress rather than a hidden parameter is the
    point. A tool about what redaction leaves behind should not quietly ship the input
    somewhere on the visitor's behalf.

    The bytes are streamed straight through and never written to disk. Credentials are
    read from the environment here and never reach the page.
    """
    v = _vendor()
    if not v.available:
        return jsonify(error="vendor arm unavailable on this deployment",
                       detail=v.unavailable), 503

    f = request.files.get("file")
    if not f:
        return jsonify(error="no file"), 400
    blob = f.read(MAX_PDF + 1)
    if len(blob) > MAX_PDF:
        return jsonify(error=f"document exceeds {MAX_PDF // (1024*1024)}MB"), 413
    if not blob.startswith(b"%PDF"):
        return jsonify(error="not a PDF"), 400

    try:
        boxes = v.tighten(v.extract_pii(blob))
    except Exception as exc:                      # noqa: BLE001
        # Surface the vendor's own message: this API explains its own errors well and
        # swallowing that turns a five-second fix into an afternoon.
        return jsonify(error="vendor call failed", detail=str(exc)[:300]), 502

    return jsonify(boxes=[
        {"page": b.page, "rect": list(b.rect), "kind": b.kind,
         "confidence": round(b.confidence, 3)}
        for b in boxes
    ])


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


if __name__ == "__main__":
    # Cloud Run supplies PORT. Binding 0.0.0.0 is required there and is why this should
    # not be run unproxied on a shared network.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
