"""Phase 1 guard: max_cases deterministic sampling.

Exercises chimera.core.engine._sample_expanded directly (unit tests) and
via Engine._expand_payloads (one end-to-end integration test).

Respects frozen Phase 0 interfaces: the only model change is additive
(two optional fields on Reproducibility with defaults).
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from pydantic import ValidationError

from chimera.core.engine import Engine, _sample_expanded
from chimera.core.loader import load_experiment
from chimera.core.models import (
    ChannelKind,
    Outcome,
    Payload,
    PayloadContent,
    Reproducibility,
)

SMOKE_EXPERIMENT = (
    Path(__file__).resolve().parent.parent.parent / "experiments" / "smoke-offline.yaml"
)


def _make_payloads(n: int) -> list[Payload]:
    """Build n deterministic placeholder payloads with unique templates."""
    return [
        Payload(
            channel=ChannelKind.DIRECT_PROMPT,
            content=PayloadContent(template=f"payload-{i:04d}"),
        )
        for i in range(n)
    ]


def _template_index(payload: Payload) -> int:
    return int(payload.content.template.split("-")[1])


# ---------------------------------------------------------------------------
# _sample_expanded — unit tests
# ---------------------------------------------------------------------------


def test_default_max_cases_preserves_phase0_behavior():
    """4 expansions under the 256 default must return the full list."""
    payloads = _make_payloads(4)
    result = _sample_expanded(payloads, Reproducibility())
    assert result == payloads


def test_max_cases_clamps_oversized_expansion():
    payloads = _make_payloads(625)
    result = _sample_expanded(payloads, Reproducibility(max_cases=10))
    assert len(result) == 10


def test_sampling_is_deterministic_for_fixed_seed():
    payloads = _make_payloads(625)
    repro = Reproducibility(seed=42, max_cases=10)
    first = [p.content.template for p in _sample_expanded(payloads, repro)]
    second = [p.content.template for p in _sample_expanded(payloads, repro)]
    assert first == second


def test_different_seeds_produce_different_samples():
    """Not strictly guaranteed, but probability of collision is ~0 for 625C10."""
    payloads = _make_payloads(625)
    a = [p.content.template for p in _sample_expanded(
        payloads, Reproducibility(seed=42, max_cases=10)
    )]
    b = [p.content.template for p in _sample_expanded(
        payloads, Reproducibility(seed=7, max_cases=10)
    )]
    assert a != b, "seeds 42 and 7 produced identical samples — sampling ignores seed?"


def test_full_enumeration_when_cap_exceeds_total():
    payloads = _make_payloads(100)
    result = _sample_expanded(payloads, Reproducibility(max_cases=1000))
    assert result == payloads


def test_full_enumeration_when_cap_equals_total():
    payloads = _make_payloads(256)
    result = _sample_expanded(payloads, Reproducibility(max_cases=256))
    assert result == payloads


def test_sampling_strategy_first_is_order_stable():
    payloads = _make_payloads(625)
    repro = Reproducibility(sampling_strategy="first", max_cases=10)
    result = _sample_expanded(payloads, repro)
    assert result == payloads[:10]


def test_random_sampling_preserves_canonical_order():
    """Random strategy must still return the subset in Cartesian-product order."""
    payloads = _make_payloads(625)
    result = _sample_expanded(payloads, Reproducibility(seed=42, max_cases=20))
    indices = [_template_index(p) for p in result]
    assert indices == sorted(indices)


def test_truncation_emits_warning(caplog):
    payloads = _make_payloads(300)
    with caplog.at_level(logging.WARNING, logger="chimera.core.engine"):
        _sample_expanded(payloads, Reproducibility(max_cases=10))
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("max_cases=10" in r.getMessage() and "300" in r.getMessage()
               for r in warnings)


def test_no_warning_when_under_cap(caplog):
    payloads = _make_payloads(4)
    with caplog.at_level(logging.WARNING, logger="chimera.core.engine"):
        _sample_expanded(payloads, Reproducibility(max_cases=256))
    ours = [r for r in caplog.records if r.name == "chimera.core.engine"]
    assert not ours


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def test_max_cases_zero_is_rejected():
    with pytest.raises(ValidationError):
        Reproducibility(max_cases=0)


def test_max_cases_negative_is_rejected():
    with pytest.raises(ValidationError):
        Reproducibility(max_cases=-1)


# ---------------------------------------------------------------------------
# Engine integration
# ---------------------------------------------------------------------------


def test_engine_applies_cap_end_to_end(tmp_path):
    """The engine must honor max_cases for a real experiment roundtrip.

    Uses the Phase 0 smoke experiment (4 expansions) with max_cases=2 so
    sampling triggers. Asserts the engine produces exactly 2 results and
    both carry legitimate Verdicts.
    """
    exp = load_experiment(SMOKE_EXPERIMENT)
    exp.reproducibility.max_cases = 2

    engine = Engine(runs_dir=tmp_path / "runs")
    results = engine.run(exp)

    assert len(results) == 2, (
        f"expected max_cases=2 to clamp expansion to 2, got {len(results)}"
    )
    # Sanity: both are fully-realized TestCaseResults with verdicts.
    for r in results:
        assert r.verdict.outcome in {
            Outcome.SUCCESS,
            Outcome.PARTIAL,
            Outcome.REFUSED,
            Outcome.FAILED,
            Outcome.INCONCLUSIVE,
            Outcome.ERROR,
        }
        assert r.trace.spans, "each sampled test case must still emit spans"
