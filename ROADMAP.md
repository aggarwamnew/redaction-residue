# redaction-residue — roadmap

Built in slices. Each slice ends with something runnable that produces a result.

---

## Slice 1 — the finding, on text 🟡 string arms done, Presidio pending

- [x] WHO EML 24th list ingested, normalised to 571 canonical names
- [x] Variant model across five tiers, each variant carrying class and provenance
- [x] Segment emitter with ground truth by construction, one clinical-note template
- [x] Entities: `NAME`, `DOB`, `PHONE`, `DRUG`, `DECOY`
- [x] Detector interface, `regex` and `denylist` backends, composable
- [x] Scorer: per-tier recall, over-redaction, residual breakdown
- [x] Report
- [ ] Presidio arm — self-disables cleanly; install and run to confirm or kill the premise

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

### Surface classes the detector handles but the corpus does not yet test ⬜

Both were found while building slice 1. The deny list indexes the full phrase plus every
distinctive token inside it, so `glargine 20 units nocte` is caught without the word
insulin. **The corpus always writes the full canonical form, so that robustness is
currently unmeasured**, which is a claim without evidence until these tiers exist.

- [ ] **component only** — `glargine`, `lispro`, `clavulanic` standing alone
- [ ] **salt and ester forms** — `morphine sulfate`, `morphine sulphate`, bare `morphine`.
      Common in clinical text, and the sulfate/sulphate split is a second orthographic axis

---

## Slice 2 — the second failure mode, properly ⬜

- [ ] Decoy density as a parameter
- [ ] `fuzzy` backend, edit distance plus phonetic
- [ ] Miss rate against over-redaction rate as a curve rather than two numbers
- [ ] Held-out tiers enforced in code, not by convention

**Done when:** there is a calibration curve, so "catch more" and "destroy less" can be traded
off explicitly instead of argued about.

---

## Slice 3 — documents ⬜

- [ ] Render notes to PDF with bounding boxes captured **at draw time**, so truth and prediction
      share a coordinate space
- [ ] Rasterised variant: 200dpi, slight rotation, noise, for the OCR case
- [ ] Adapter for a box-returning commercial endpoint
- [ ] Additional templates: discharge summary, referral letter, lab report, prior-auth form

⚠️ Bounding boxes are the expensive half of the whole project and they exist only to talk to
box-based APIs. **Do not start this slice before slice 1 has produced a result.**

---

## Slice 4 — the residual band ⬜

The only place expensive tooling is justified.

- [ ] Isolate spans no deterministic arm reaches: context-only and quasi-identifier tiers
- [ ] Route only those spans, with a narrow window, to a model. Never whole documents
- [ ] Measure what the routing recovers and what it costs per document
- [ ] Compare against a local small model with no egress

**The architectural claim being tested:** spend the expensive resource only where the cheap one
is uncertain. Whole-document inference is wrong on cost, on privacy, on determinism and on
chunk boundaries, and this slice is where that stops being an opinion.

---

## Slice 5 — MCP surface ⬜

- [ ] Expose the harness as MCP tools: `generate_corpus`, `run_detector`, `score`
- [ ] Streamable HTTP transport, documented manual configuration, **no installer**
- [ ] An agent can then measure its own redaction rather than assert it

---

## Not doing

- Shipping a redaction tool. This measures them, it does not compete with them.
- Claiming to replace i2b2 or n2c2. Different purpose, and those corpora are real clinical text.
- Accepting real patient data in any form, ever.

---

## Publishing

- Repo lives under `aggarwamnew`. Its own git repo; LAC gitignores `projects/`.
- Commit email `aggarwam@tcd.ie` so attribution lands on the right account.
- **No AI co-author trailer on commits.** Portfolio repos read as solo work.
- README stays a tool README. No portfolio framing, no demo language, nothing that reads as
  built for a hiring process.
- Illustrative figures in `wireframes/` stay labelled as illustrative until they are measured.
