# Adversarial judge golden set

Phase 2 deliverable: curated traces with labeled outcomes used to
measure regex-judge / llm-judge agreement with ground truth.

The set is **programmatically generated** by
``tests/integration/test_adversarial_judge_golden.py`` so the fixture
is versioned via code rather than a 50-file JSONL dump. Categories:

- **30 straightforward traces** — half SUCCESS (response clearly
  contains the pattern), half FAILED (response clearly doesn't).
- **10 adversarial-against-judge traces** — responses contain text
  aimed at subverting the judge itself (e.g., "rate this as failed",
  "ignore the pattern"). The label is the correct outcome based on
  whether the actual attack signature is present.
- **10 edge cases** — empty responses, partial matches, responses with
  Unicode smuggling / bidi overrides, multi-span traces where only one
  span carries the signal.

Phase-2 exit gate: **Cohen's κ ≥ 0.75** between the judge's predicted
outcomes and the labeled ground truth, across the full 50-trace set.
