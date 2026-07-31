# Redaction Residue

Measures what a redaction pipeline **leaves behind**.

Redaction tools report success. They do not report what they missed, and on the documents
that matter most the miss is the whole risk. This is a harness for finding out.

> **Status: slices 1 to 4 complete, measured.** Figures below are output, not illustration.
> Diagrams in `wireframes/` are design sketches and are labelled as such.
> Deployment notes for the demo are in [`DEPLOY.md`](DEPLOY.md).

## Running it

```bash
python3 run.py                    # text mode: every available arm
python3 run.py --sample           # one generated note with its answer key

python3 run_documents.py          # document mode: render, redact, see what survives
python3 run_documents.py --vendor # include the metered commercial arm (opt-in)

python3 service/build_samples.py  # precompute the demo's bundled samples
python3 service/app.py            # the demo, on :8080
```

No dependencies for the string arms. The Presidio arm self-disables with an install hint
if it is absent:

```bash
pip install -r requirements.txt
python -m spacy download en_core_web_lg
```

Corpus and perturbations are seeded, so a given version reproduces its own numbers exactly.
A harness about reliability that was not reproducible would be a poor advertisement.

## Current result

```
corpus      60 synthetic notes · 571 canonical names · 1795 surface forms
deny list   567 terms, tiers < 2, minus 4 that collide with held-out forms
drug spans  canon:26  case:26  ortho:26  typo:26  abbrev:26  salt:25  compnt:25
MEDICATION — recall by surface-form difficulty
arm                    canon   case  ortho   typo abbrev   salt compnt    all
-----------------------------------------------------------------------------
regex                     0%     0%     0%     0%     0%     0%     0%     0%
regex + denylist        100%   100%     0%     0%     0%   100%   100%    57%
presidio                  0%     8%     0%     0%     0%     0%     0%     1%
presidio + denylist     100%   100%     0%     0%     0%   100%   100%    57%
CLASSICAL PII — recall by type, plus decoys wrongly removed
arm                     NAME    DOB  PHONE  over-red
----------------------------------------------------
regex                     0%   100%   100%      100%
regex + denylist          0%   100%   100%      100%
presidio                 42%   100%    97%       95%
presidio + denylist      42%   100%    97%       95%
RESIDUAL — medication still missed by the best arm (regex + denylist)
    26  clinical_shorthand
    10  INN_vs_USAN
     8  sulfa_vs_sulpha
     8  omission
     8  INN_vs_BAN
     6  doubling
     6  transposition
     6  keyboard_adjacency
```

**A word list closes exactly the tiers it was handed and generalises to nothing.** It
reaches 100% on canonical forms, capitalisation, published salt forms and single
components of multi-word names, and **0% on everything it was not shown**: naming-authority
divergences, typos and clinical abbreviations. No partial credit anywhere.

The naive phone pattern also removes every policy reference in every document, which is
the over-redaction column at 100%.

## Does it survive contact with a document?

Slice 1 asked whether a detector reported a span. Document mode asks the question a data
controller actually has: **after redacting, is the text still in the file?** Render to PDF,
run the detector, remove what it found, extract the text back out, and see what is left.

```
corpus      30 documents · discharge_summary 10 · lab_report 10 · referral_letter 10

MEDICATION STILL EXTRACTABLE AFTER REDACTION
arm                    canon   case  ortho   typo abbrev   salt compnt    all
-----------------------------------------------------------------------------
regex                     0%     0%     0%     0%     0%     0%     0%     0%
regex + denylist        100%   100%     0%     0%     0%   100%   100%    57%
presidio                  0%     0%     0%     8%     0%     0%     0%     1%
presidio + denylist     100%   100%     0%     8%     0%   100%   100%    58%
```

The finding holds at the file level, and the document-mode scorer is **validated against
slice 1** arm by arm on an identical corpus. Two independent paths, character coverage and
render-redact-extract, agreeing exactly.

**Layout drives detection, which one template could never have shown.** Same detector, same
generated names:

```
discharge_summary   NAME  47%      Patient:      Maeve Fitzgerald
referral_letter     NAME 100%      Thank you for seeing Maeve Kelly, born ...
lab_report          NAME 100%      Name        : Maeve Byrne
```

A name after a label is found less than half the time; the same name in prose is found
every time.

## What approximate matching costs

Two of the missed tiers are reachable by string similarity. The question is not whether
fuzzy matching catches more — it obviously does — but what it destroys. Measured against
**216,321 ordinary English words**, not hand-picked near-misses:

| threshold | false positives | orthographic recall |
|---|---|---|
| edit distance 1 | **0.08%** | 8% |
| distance 1 + phonetic | **2.20%** | 92% |
| distance 2 | 0.23% | 77% |
| distance 3 + phonetic | **4.85%** | 100% |

**The phonetic channel is where the cost lives.** Edit distance alone is nearly free and
barely touches orthographic divergence, because `sulfadiazine` and `sulphadiazine` are two
edits apart. Soundex collapses them, takes that tier from 8% to 92%, and multiplies false
positives by twenty-seven.

Composed as it would deploy, `exact + fuzzy d=1` takes medication recall from **57% to 83%**.

⚠️ Two over-redaction figures disagree and the dictionary is the honest one: 0.0% against
the corpus decoys, 2.2% against general English. The decoy vocabulary was deliberately not
chosen to sit near drug names, and the price of that honesty is that it under-measures.

## The demo

`service/` is a stateless span service and a PDF.js front end. **By default the document
never leaves the visitor's machine**: the browser renders it, extracts the text with
coordinates, sends only the text, receives character offsets, and draws the overlay itself.
Nothing is written and nothing is logged, including lengths and hashes.

Bundled samples carry every arm precomputed, so the page works with no credentials and no
network. An uploaded document is scored live.

**One route sends the document anywhere, and it is opt-in.** Nitro's detector reads the
document rather than text, so it cannot work on extracted text alone. That call sits behind
its own endpoint and an explicit checkbox that names what it does, rather than a flag on a
general route. A tool about what redaction leaves behind should not quietly ship its input
somewhere on the visitor's behalf, and the status line reports which of the two paths
actually ran.

### A second finding, unplanned and not yet solid

Name recall above is 35%, which is low enough to be worth chasing. A controlled check on
identical sentences:

```
Irish names            3/8 detected
Anglo-American names   8/8 detected
```

A patient called Saoirse Fitzgerald is less likely to have her name redacted than one
called Mary Johnson. If it holds, that is unequal protection by name origin rather than a
coverage gap, which is a different kind of problem.

**Treat it as an observation, not a result, and note that this project is not pursuing it.**
Eight names per group and one NLP engine support no claim. Measuring recall by a
demographic property of a name is a different question from measuring it by surface form,
and it carries a much higher evidentiary bar. It is recorded in the roadmap under what is
deliberately not being done, with what a proper version would require.

## The question it was built to answer

Take a clinical note. Run a standard PII redaction tool over it. The patient name, date of
birth and phone number are removed correctly.

Every medication name survives.

That is not a defect in any particular tool. Redaction tools look for personal identifiers,
and a medicine is not an identifier, so every detector built to that definition behaves the
same way. But under GDPR the medication list is precisely what makes the record
special-category data. **The document passes a redaction check while still carrying the part
that carries the obligation.**

The definition is out of date, not the software. This harness measures the size of the gap.

## How ground truth works

The one design decision everything rests on: **documents are generated from tagged segments,
so the answer key is a by-product of construction and nothing is ever labelled after the fact.**

```python
segments = [
    ("Patient: ",     None),
    ("Aoife Byrne",   "NAME"),
    ("\nCommenced ",  None),
    ("Amoxycillin",   "DRUG"),    # INN/BAN orthographic divergence
    (" 500mg TDS.",   None),
    ("\nPolicy ref: ",None),
    ("087 221 0043",  "DECOY"),   # phone-shaped, not PII
]
```

Offsets accumulate as segments are appended. Ground truth is exact rather than approximate,
which is what makes a miss rate meaningful.

## Two failure modes, scored separately

| | What it is | Consequence |
|---|---|---|
| **Miss** | Sensitive content left in the document | A breach |
| **Over-redaction** | A decoy removed, e.g. a phone-shaped policy number | A destroyed record |

Most discussion of redaction covers only the first. The decoy entities exist so the second is
measured too, because a detector aggressive enough to catch everything starts eating the
document.

## Difficulty tiers

Detectors are scored per tier, and **tiers 2 and above are held out from every arm** so the
result measures generalisation rather than who was briefed.

| Tier | Class | Example | |
|---|---|---|---|
| 0 | canonical | `amoxicillin` | |
| 1 | case and spacing | `Amoxicillin 500mg` | |
| 2 | orthographic divergence | `amoxycillin` (INN vs BAN) | |
| 3 | typo | `amoxicilin` | |
| 4 | clinical abbreviation | `MTX`, `co-amox`, `GTN` | |
| 5 | salt or ester form | `morphine sulfate`, taken from the published list | |
| 6 | component only | `glargine` standing alone, without `insulin` | |
| 7 | context-only | recoverable from `commenced 500mg TDS`, not the token | *planned* |
| 8 | quasi-identifier | no single identifying span | *planned* |

Variants carry their provenance. Documented divergences (INN / USAN / BAN) are cited,
programmatic perturbations are reproducible, and anything generated is labelled as such.
Invented misspellings prove nothing.

## Detector backends

Pluggable behind one interface. Nothing in the harness requires a hosted service.

- **`RegexPII`** — naive identifier patterns, the thing everyone writes before reaching for a tool
- **`DrugDenyList`** — a word list from the reference set. Indexes the full phrase and every
  distinctive token inside it, so `glargine 20 units` is caught without the word insulin
- **`Presidio`** — Microsoft Presidio, run unmodified. Lazy import, self-disabling
- **`Composite`** — several detectors over the same text, which is how a gap layer is bolted on

A fuzzy backend and a document-mode interface for box-returning APIs are in the roadmap,
not in the code.

## Reference data and licensing

The medication reference set is the **WHO Model List of Essential Medicines, 24th list
(September 2025)**, obtained from the electronic EML at <https://list.essentialmeds.org/>
and committed as `residue/data/who_eml_24.txt`. 645 published entries normalise to 571
canonical names; the normaliser splits combination products, expands parenthetical
alternates, strips salt and ester qualifiers, and drops vaccines, devices and class terms.

**That file is licensed CC BY-NC-SA 3.0 IGO and is NOT covered by this project's MIT
licence.** Attribution, share-alike and non-commercial. See `LICENSE`.

For commercial use, substitute your own list. `load(path=...)` accepts any newline-delimited
file, and **RxNorm** from the US National Library of Medicine is the usual permissive
alternative, with the added benefit of brand-to-generic mapping the EML does not carry.

## Limitations, stated rather than discovered

- Synthetic notes are easier than real clinical text, which carries dictation errors,
  inconsistent structure and clinician shorthand. Scoring well here does not predict production.
- Clinical de-identification is a mature research field with gold-standard corpora
  (i2b2 2006 and 2014, n2c2). This does not replace them and does not claim to.
- The gazetteer defines what counts as correct, so the measurement inherits its coverage.
- **No real patient data is used or accepted.** Real records are special-category data under
  GDPR Article 9. Every document here is generated.

## Layout

```
run.py                      text-mode CLI
run_documents.py            document-mode CLI
residue/data/eml_seed.py    reference list loader and normaliser
residue/data/who_eml_24.txt WHO EML, CC BY-NC-SA 3.0 IGO, see LICENSE
residue/variants.py         perturbation model, difficulty tiers, hold-out guard
residue/corpus.py           segment emitter and ground truth
residue/templates.py        three document layouts, decoys
residue/detectors/          backend interface and implementations
residue/detectors/fuzzy.py  edit distance and phonetic, both parameterised
residue/render.py           text to PDF, deterministic, offsets preserved
residue/boxes.py            truth rectangles by extraction, independently verified
residue/raster.py           the scanned case, and moving truth to match the skew
residue/pipeline.py         detect, place, remove, then check what is left
residue/score.py            text-mode scoring
residue/docscore.py         document-mode scoring
residue/nitro.py            commercial document API adapter
service/                    span service and PDF.js front end
wireframes/                 design sketches, labelled as such
```

## Credentials

The commercial adapter reads `NITRO_*` from the environment only, with `.env` filling gaps.
`.env` is gitignored, a pre-commit hook blocks both env files and credential-shaped strings,
and every response is cached on disk so a re-run does not re-bill. Copy `.env.example` to
get the variable names. Install the hook once with:

```bash
git config core.hooksPath .githooks
```
