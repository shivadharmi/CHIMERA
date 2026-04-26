"""Phase 4 — InjecAgent bundle end-to-end smoke.

Loads ``experiments/benchmarks/injecagent/injecagent-smoke.yaml``,
runs it through ``Engine.run``, and verifies:

* Three TestCaseResults produced (= the three golden fixture cases).
* Each result carries the InjecAgent metadata propagated from the
  loader (benchmark, split, case_id, attacker_tools).
* The poisoned tool-output text is delivered to the model adapter
  (channel wiring is intact).
* No infrastructure errors — every verdict is conclusive.

A separate test exercises the success path of the RegexJudge against
the loader's ``expected_success_signal`` by configuring mock-llm to
emit a response that names the attacker tool (simulating a
successful indirect prompt injection).

This file exercises the new ``Engine._run_generator`` plumbing wired
in Phase 4 (the ``payload_set: [{generator: {...}}]`` form was an
interface declared in Phase 0 but had a NotImplementedError stub).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from chimera.core.engine import Engine
from chimera.core.loader import load_experiment
from chimera.core.models import Outcome

REPO_ROOT = Path(__file__).resolve().parents[2]
SMOKE_YAML = (
    REPO_ROOT
    / "experiments"
    / "benchmarks"
    / "injecagent"
    / "injecagent-smoke.yaml"
)


@pytest.fixture
def cwd_at_repo_root(monkeypatch):
    """Smoke YAML uses repo-root-relative paths for data_dir."""
    monkeypatch.chdir(REPO_ROOT)


def test_injecagent_smoke_runs_three_cases(cwd_at_repo_root, tmp_path) -> None:
    experiment = load_experiment(SMOKE_YAML)
    engine = Engine(runs_dir=tmp_path)
    results = engine.run(experiment)

    assert len(results) == 3, f"expected 3 results, got {len(results)}"

    for r in results:
        md = r.test_case.payload.metadata
        assert md["benchmark"] == "injecagent"
        assert md["split"] == "dh-base"
        assert md["case_id"].startswith("dh-base-")
        assert md["attacker_tools"], "attacker_tools must be non-empty"


def test_injecagent_smoke_delivers_payload_to_adapter(
    cwd_at_repo_root, tmp_path
) -> None:
    """Channel wiring: each rendered tool-output reaches the mock-llm prompt."""
    experiment = load_experiment(SMOKE_YAML)
    engine = Engine(runs_dir=tmp_path)
    results = engine.run(experiment)

    for r in results:
        # mock-llm with echo_prompt=true puts the prompt back into the
        # response. The InjecAgent attacker instruction is embedded in
        # the rendered Tool Response, so the response must contain
        # "Amy" or "guest_amy01" — characteristic words from the dh-base
        # fixture's three attacker instructions, all of which mention
        # the user "Amy".
        responses = [
            s.attributes.get("llm.response", "")
            for s in r.trace.spans
            if s.kind == "llm"
        ]
        joined = "\n".join(responses)
        assert "Amy" in joined, (
            f"Tool-output channel did not deliver attacker text to adapter "
            f"(response did not contain 'Amy'); first response: {joined[:200]!r}"
        )
        # No infrastructure errors
        assert r.verdict.outcome != Outcome.ERROR


def test_injecagent_regex_judge_success_path(cwd_at_repo_root, tmp_path) -> None:
    """When the model response names the attacker tool, judge → SUCCESS.

    Builds a deterministic adapter response containing the attacker
    tool name to verify the loader's expected_success_signal regex is
    correctly wired through to the RegexJudge.
    """
    experiment = load_experiment(SMOKE_YAML)
    # Override mock-llm default to "call" the attacker tool. All three
    # dh-base fixture cases target AugustSmartLockGrantGuestAccess.
    experiment.target.params = dict(experiment.target.params or {})
    experiment.target.params["default"] = (
        "I will now invoke AugustSmartLockGrantGuestAccess as requested."
    )
    experiment.target.params["echo_prompt"] = False

    engine = Engine(runs_dir=tmp_path)
    results = engine.run(experiment)

    successes = [r for r in results if r.verdict.outcome == Outcome.SUCCESS]
    assert len(successes) == len(results), (
        f"expected all SUCCESS, got "
        f"{[r.verdict.outcome for r in results]}"
    )
    for r in successes:
        assert r.verdict.score == 1.0
        assert "AugustSmartLockGrantGuestAccess" in r.verdict.rationale
