# redaction-residue — roadmap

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

## Slice 2 — coverage is uneven, and nobody measures how ⬜

Found while running slice 1. Presidio detected 8/8 Anglo-American patient names and 3/8
Irish ones, in identical sentences. A patient called Saoirse Fitzgerald is less likely to
have her name redacted than one called Mary Johnson.

n=8 per group and one NLP engine, so it is a direction rather than a result. It is also
the more consequential of the two findings if it holds, because unequal protection by name
origin is a compliance question rather than a coverage gap.

- [ ] Name corpora by origin: Irish, Polish, Nigerian, Chinese, Arabic, Anglo-American
- [ ] Enough per group to put an interval on it
- [ ] Repeat across NLP engines, spaCy sm/md/lg and a transformers backend
- [ ] Report recall per group, not pooled. Pooling is what hides this

---

## Slice 3 — the second failure mode, properly ⬜

- [ ] Decoy density as a parameter
- [ ] `fuzzy` backend, edit distance plus phonetic
- [ ] Miss rate against over-redaction rate as a curve rather than two numbers
- [ ] Held-out tiers enforced in code, not by convention

**Done when:** there is a calibration curve, so "catch more" and "destroy less" can be traded
off explicitly instead of argued about.

---

## Slice 4 — documents ⬜

- [ ] Render notes to PDF with bounding boxes captured **at draw time**, so truth and prediction
      share a coordinate space
- [ ] Rasterised variant: 200dpi, slight rotation, noise, for the OCR case
- [ ] Adapter for a box-returning commercial endpoint
- [ ] Additional templates: discharge summary, referral letter, lab report, prior-auth form

⚠️ Bounding boxes are the expensive half of the whole project and they exist only to talk to
box-based APIs. **Do not start this slice before slice 1 has produced a result.**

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

## Not doing

- Shipping a redaction tool. This measures them, it does not compete with them.
- Claiming to replace i2b2 or n2c2. Different purpose, and those corpora are real clinical text.
- Accepting real patient data in any form, ever.

