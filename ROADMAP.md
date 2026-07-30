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

## Slice 2 — documents ⬜

- [ ] Render notes to PDF, several templates: discharge summary, referral letter, lab report
- [ ] Truth boxes obtained by **extracting text with coordinates and locating the known
      emitted strings**, rather than instrumenting the renderer. The emitter already knows
      exactly what it wrote, so draw-time capture is unnecessary
- [ ] Rasterised variant: 200dpi, slight rotation, noise, for the OCR case
- [ ] Adapter for a commercial PDF API that returns PII bounding boxes

⚠️ An earlier version of this slice called box capture at draw time "the expensive half of
the whole project". That was wrong. Extraction hands you coordinates on both sides.

---

## Slice 3 — composed pipeline, and a demo someone can open ⬜

Everything above **measures**. This one **does something**, which is what makes the project
a contribution rather than an observation.

- [ ] Pipeline: commercial detector finds identifiers → deny-list layer finds the medication
      its ontology has no reason to flag → merge both box sets → commercial redact endpoint
      → **a downloadable PDF with the health data actually gone**
- [ ] Cloud Run service: text in, spans out. Stateless, nothing written, nothing logged
- [ ] Browser front end on PDF.js: renders, extracts text with coordinates, draws the overlay.
      **The PDF never leaves the visitor's machine; only extracted text does**
- [ ] Bundled synthetic samples carry every arm precomputed, including any commercial one.
      An uploaded document runs the arms that need no third party
- [ ] Warm the service on page load so the first request does not wait on a cold start
- [ ] Any vendor credential lives in the service, never in the page

---

## Slice 4 — the second failure mode, properly ⬜

- [ ] Decoy density as a parameter
- [ ] `fuzzy` backend, edit distance plus phonetic
- [ ] Miss rate against over-redaction rate as a curve rather than two numbers
- [ ] Held-out tiers enforced in code, not by convention

**Done when:** there is a calibration curve, so "catch more" and "destroy less" can be traded
off explicitly instead of argued about.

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

