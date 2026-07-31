# Redaction Residue — roadmap

Built in slices. Each slice ends with something runnable that produces a result.

---

## Slice 1 — the finding, on text ✅

- [x] WHO EML 24th list ingested, normalised to 571 canonical names
- [x] Variant model across five tiers, each variant carrying class and provenance
- [x] Segment emitter with ground truth by construction, one clinical-note template
- [x] Entities: `NAME`, `DOB`, `PHONE`, `DRUG`, `DECOY`
- [x] Detector interface, `regex` and `denylist` backends, composable
- [x] Scorer: per-tier recall, over-redaction, residual breakdown
- [x] Report
- [x] Presidio arm — **premise confirmed**: 1% of medication overall, 3% of canonical forms

**Four bugs found by running it, every one of them inflating the score.** Recorded because
the pattern is the lesson: a harness that is wrong is wrong in the flattering direction.

| Bug | Effect |
|---|---|
| Multi-word names discarded by the normaliser | 106 real medicines missing from the reference set, so fewer things to miss |
| Hold-out enforced per name, not across the list | `acetaminophen` is both canonical and a tier-2 variant. Ortho read 11% |
| Any overlap counted as redaction | `insulin` matched inside `insulin glargiine`, leaving text on the page. Typo read 8% |
| Qualifier stripping produced element names | `calcium gluconate` became `calcium`, matching every mineral line |

Also fixed: a perturbation that returned the word unchanged (`senna`, transposing two
identical letters) was scored as a typo the deny list then "caught".

---

### Two more surface classes, now measured ✅

- [x] **component only** — `glargine` standing alone. The detector already handled it; the
      corpus did not test it. Now tier 6, measured at 100%
- [x] **salt and ester forms** — `morphine sulfate`, tier 5, taken from the published WHO
      entries rather than invented. **This one was a defect, not an untested feature.** The
      detector matched only the stem and left the qualifier on the page, which the coverage
      rule correctly scored as a miss

Two bugs surfaced while closing them, both the same shape as before:

| Bug | Effect |
|---|---|
| Qualifier list duplicated in the detector, then drifted | `calcium`, `hydrobromide` and `salt` missing, so salt read 72% instead of 100% |
| Typo perturbation could hit whitespace | `insulin  aspart` with a doubled space landed in the typo tier and matched, reading 4% |

---

---

## Slice 2 — documents ✅

- [x] Render notes to PDF, three templates: discharge summary, referral letter, lab report
- [x] Truth boxes obtained by **extracting text with coordinates and locating the known
      emitted strings**, rather than instrumenting the renderer
- [x] Rasterised variant: 200dpi, 0.4 degree skew, speckle, text layer verifiably gone
- [x] Adapter for a commercial PDF API that returns PII bounding boxes
- [x] Document-mode scorer, plus `run_documents.py`

⚠️ An earlier version of this slice called box capture at draw time "the expensive half of
the whole project". That was wrong. Extraction hands you coordinates on both sides.

**Layout drives detection, and that is the reason the templates were worth building.**
Same detector, same generated names, three layouts:

```
discharge_summary   NAME  47%      label and value, wide gap
referral_letter     NAME 100%      name mid-sentence
lab_report          NAME 100%      label, colon, value
```

A name after `Patient:` is found less than half the time; the same name in prose is found
every time. Nothing in slice 1 could have surfaced this, because slice 1 had one layout.

**The document-mode scorer is validated against slice 1**, arm by arm and metric by metric,
on an identical 60-document corpus. Two independent paths — character coverage, and
render-redact-extract — produce the same numbers. That agreement is the reason to trust
either.

### Rasterisation: works, and scoring it is deliberately still open ⬜

The rasteriser is done and the vendor OCR round trip runs. OCR restores a text layer and
recovers most spans, but it introduces a failure class none of the surface tiers model:

```
'07/03/2001'   ->   07/O3/20O1        letter O for digit zero
```

A date any regex catches in a born-digital file is invisible after a scan.

**`--raster` currently refuses rather than reporting a number, on purpose.** A rasterised
page has no text layer, so the survival check finds nothing and every span scores as
removed — a fabricated 100% in the flattering direction. Scoring it properly needs an
alignment path that does **not** assume the extracted text matches the source text, which
after OCR it deliberately does not. That is real work and it is not done.

---

## Slice 3 — composed pipeline, and a demo someone can open ✅

Everything above **measures**. This one **does something**, which is what makes the project
a contribution rather than an observation.

- [x] Pipeline: commercial detector finds identifiers → deny-list layer finds the medication
      its ontology has no reason to flag → merge both box sets → commercial redact endpoint
      → **a PDF with the health data actually gone**
- [x] Service: text in, spans out. Stateless, nothing written, nothing logged
- [x] Browser front end on PDF.js: renders, extracts text with coordinates, draws the overlay.
      **By default the PDF never leaves the visitor's machine; only extracted text does**
- [x] Bundled synthetic samples carry every arm precomputed, including the commercial one.
      An uploaded document runs the local arms, plus the commercial one on explicit opt-in
- [x] Warm the service on page load so the first request does not wait on a cold start
- [x] Any vendor credential lives in the service, never in the page
- [x] **Deploy it.** Single small VM, Caddy with automatic TLS and basic auth,
      app on loopback. See [`DEPLOY.md`](DEPLOY.md)

Measured end to end through the commercial platform — its detection, the gap layer, its
redact endpoint:

```
extractable characters   314  ->  218
removed    NAME  DOB  PHONE  raltegravir  Rifapentine
SURVIVED   sulphadiazine        INN vs BAN, tier 2, held out by design
```

The content is **removed**, not covered. That distinction is the whole subject: a black
rectangle drawn over a word leaves the glyphs in the content stream, and every extractor
recovers them.

**The commercial arm is live on uploaded documents, opt-in, and named.** Bundled samples
stay precomputed so the page works without credentials or network.

The design constraint that shaped it is not cost, it is egress: that detector reads the
document, so running it means the file leaves the visitor's machine. It therefore sits on
its own endpoint behind a checkbox that says so, and the status line afterwards reports
which path ran. Everything else on the page works on extracted text with the file staying
put.

---

## Slice 4 — the second failure mode, properly ✅

- [x] Decoy density as a parameter, plus **word-shaped** decoys. The original decoy is
      phone-shaped, which cannot measure over-redaction by an approximate matcher, whose
      failure mode is eating words rather than digit runs
- [x] `fuzzy` backend, edit distance plus Soundex, both exposed as parameters
- [x] Miss rate against over-redaction as a curve rather than two numbers
- [x] Held-out tiers enforced in code: `enforce_hold_out` raises rather than filtering, so
      the next detector someone adds cannot quietly bypass it

**The curve, measured against 216,321 ordinary English words** rather than against
hand-picked near-misses:

| threshold | false positives | ortho recall |
|---|---|---|
| d=1 | **0.08%** | 8% |
| d=1 + phonetic | **2.20%** | 92% |
| d=2 | 0.23% | 77% |
| d=3 + phonetic | **4.85%** | 100% |

**The phonetic channel is where the cost lives.** Edit distance alone is nearly free and
barely touches orthographic divergence. Soundex takes ortho from 8% to 92% and multiplies
false positives by twenty-seven. That is the trade, explicit.

Composed as it would deploy: `exact + fuzzy d=1` takes medication recall from **57% to 83%**.

⚠️ **Two over-redaction numbers disagree, and the dictionary is the honest one.** Against
the corpus decoys it reads 0.0%; against general English, 2.2%. The decoy vocabulary was
deliberately not chosen to sit near drug names, since that would manufacture the effect,
and the cost of that choice is that it under-measures. A real clinical corpus would land
nearer the dictionary figure.

---

### Bugs found by running slices 2 to 4

Same practice as slice 1, and the same pattern held: **a harness that is wrong is wrong in
the flattering direction.** Three of these four inflated a score.

| Bug | Effect |
|---|---|
| Extraction returns whole tokens, so `Kelly,` carried its comma | Name truth boxes one character too wide. The only one that ran *against* the detectors, since an oversized truth box is harder to cover |
| PDF output not byte-deterministic | Timestamps and a fresh trailer ID per save. Broke the README's own reproducibility promise for document mode, and meant the vendor response cache could never hit, re-billing a metered endpoint on every run |
| Survival tested by full-string match | A partial redaction scores as success: cover `Maeve`, leave `Fitzgerald`, and the contiguous string is gone while half the name is on the page. Replaced with a geometric test before the fuzzy backend could exploit it |
| **Banded Levenshtein left out-of-band cells at 0** | The next row read a zero as a real distance. `florist` and `plumber` matched as medication, the matcher was saturated, and **every threshold returned identical scores** — which read as a fuzzy layer that recovered a great deal |

The last one is the instructive one. It was not found by inspection; it was found by a
**negative control**, asking whether ordinary English words matched, which had not been
written. The positive cases all passed throughout.

---

## Slice 5 — the residual band ⬜

The only place expensive tooling is justified.

- [ ] Isolate spans no deterministic arm reaches: context-only and quasi-identifier tiers
- [ ] Route only those spans, with a narrow window, to a model. Never whole documents
- [ ] Measure what the routing recovers and what it costs per document
- [ ] Compare against a local small model with no egress

**The architectural claim being tested:** spend the expensive resource only where the cheap one
is uncertain. Whole-document inference is wrong on cost, on privacy, on determinism and on
chunk boundaries, and this slice is where that stops being an opinion.

---

## Slice 6 — MCP surface ⬜

- [ ] Expose the harness as MCP tools: `generate_corpus`, `run_detector`, `score`
- [ ] Streamable HTTP transport, documented manual configuration, **no installer**
- [ ] An agent can then measure its own redaction rather than assert it

---

## Observed while running slice 1, deliberately not pursued

Presidio detected 8/8 Anglo-American patient names and 3/8 Irish ones in identical
sentences. If it held at scale that would be unequal protection by name origin, which
matters more than anything else in this repo.

**It is out of scope here and stays an observation.** This harness measures recall by
surface form. Recall by a demographic property of a name is a different question with a
much higher evidentiary bar: sourced name corpora across origins, sampling that supports
an interval, and several NLP engines. Eight names and one model support none of that.

There is also an asymmetry worth naming. The medication finding implies no fault, because
the PII definition simply predates the use case. A bias finding implies fault in named
open-source projects, and that has to be bulletproof or not made.

The harness is here if someone wants to do it properly. Recall is already grouped by an
arbitrary key, so the code change is small. The work is in the corpora and the statistics.

---

## On naming integrations

Adapters are described generically until they exist. **A named integration is a claim about
someone else's API and someone else's availability**, and announcing one before it is built
promises a decision that is not the author's to make. When an adapter ships it gets named,
in the code and in the README, like any other dependency.

---

## Not doing

- Shipping a redaction tool. This measures them, it does not compete with them.
- Claiming to replace i2b2 or n2c2. Different purpose, and those corpora are real clinical text.
- Accepting real patient data in any form, ever.

