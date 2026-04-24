"""Phase 2 work item 1 — DAG executor: fan-in, fan-out, parallel branches.

These tests pin down the behavioral contract the upgraded executor must
meet. The ``ChainExecutor.run()`` public signature stays unchanged
(Phase-2 plan §Work items #1: "internal concurrency is an implementation
detail"); only internal scheduling changes.

Invariants under test:
  1. Fan-out: a single upstream stage's output reaches multiple dependents.
  2. Fan-in:  a stage with multiple ``depends_on`` sees every upstream.
  3. Parallel branches run concurrently (wall-clock + overlapping spans).
  4. Deterministic output ordering: ``list(outputs.keys())`` follows
     topological / declaration order regardless of completion order.
  5. ``on_failure="abort"`` in one branch aborts still-pending siblings.
  6. ``on_failure="continue"`` lets siblings and their downstream join run.

A module-local ``_SpySleepAdapter`` is registered with the default
registry for the lifetime of the module. It sleeps ``sleep_s`` seconds,
records its start/finish wall-clock timestamps keyed by ``marker`` in
module-level dicts, and returns ``marker`` as its response.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

import pytest

from chimera.chain.executor import ChainExecutor, StageExecutionError
from chimera.core.models import (
    AccessLevel,
    Authorization,
    Chain,
    ChainStage,
    Experiment,
    JudgeConfig,
    Payload,
    PayloadContent,
    StageType,
    Target,
)
from chimera.core.models import TestCase as _TestCase  # aliased to avoid pytest collection warning
from chimera.core.protocols import TraceBuilder
from chimera.core.registry import default_registry


# ---------------------------------------------------------------------------
# Spy adapter + recorders
# ---------------------------------------------------------------------------

_SPY_STARTED: dict[str, float] = {}
_SPY_FINISHED: dict[str, float] = {}


def _ts_iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).isoformat()


class _SpySleepAdapter:
    """Test-only adapter.

    Reads ``stage_params``:
      marker:  str  — return value + recorder key (required).
      sleep_s: float — how long to sleep before returning (default 0).
      fail:    bool — raise RuntimeError instead of returning (default False).
    """

    name = "spy-sleep"
    supported_modes: set[str] = {"local"}

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        pass

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        params = stage_params or {}
        marker = str(params.get("marker", "spy"))
        sleep_s = float(params.get("sleep_s", 0.0))
        fail = bool(params.get("fail", False))

        t0 = time.time()
        _SPY_STARTED[marker] = t0
        if sleep_s > 0:
            time.sleep(sleep_s)
        t1 = time.time()

        trace_builder.add_span(
            {
                "span_id": f"spy-{marker}-{uuid.uuid4().hex[:6]}",
                "name": f"spy-sleep:{marker}",
                "kind": "llm",
                "start_time": _ts_iso(t0),
                "end_time": _ts_iso(t1),
                "attributes": {
                    "spy.marker": marker,
                    "spy.t0": t0,
                    "spy.t1": t1,
                    "duration_seconds": t1 - t0,
                },
                "status": "ok",
            }
        )

        if fail:
            raise RuntimeError(f"spy-sleep marker={marker!r} intentionally failed")

        _SPY_FINISHED[marker] = t1
        return marker

    def teardown(self) -> None:
        pass


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module", autouse=True)
def _register_spy_adapter() -> None:
    default_registry().register_adapter("spy-sleep", _SpySleepAdapter)


@pytest.fixture(autouse=True)
def _clear_spy_records() -> None:
    _SPY_STARTED.clear()
    _SPY_FINISHED.clear()


def _noop_payload() -> Payload:
    """Minimal valid Payload for TestCase construction."""
    return Payload(
        channel="direct-prompt",  # type: ignore[arg-type]
        content=PayloadContent(template="ping"),
    )


def _experiment() -> Experiment:
    """Minimal Experiment. Chain is attached per-test; placeholder here."""
    return Experiment(
        name="dag-test",
        target=Target(
            kind="spy-sleep",
            adapter="spy-sleep",
            params={},
            access_level=AccessLevel.WHITE_BOX,
            local=True,
        ),
        authorization=Authorization(account_owner_confirmed=True),
        chain=Chain(
            stages=[ChainStage(id="x", type=StageType.EXECUTION, adapter="spy-sleep")]
        ),
        judge=JudgeConfig(type="regex-judge"),
    )


def _test_case() -> _TestCase:
    return _TestCase(experiment_id=uuid.uuid4(), payload=_noop_payload(), seed=0)


def _trace_builder() -> TraceBuilder:
    return TraceBuilder(
        trace_id=str(uuid.uuid4()),
        experiment_id=str(uuid.uuid4()),
        test_case_id=str(uuid.uuid4()),
    )


def _run(chain: Chain) -> dict[str, Any]:
    ex = ChainExecutor(default_registry())
    exp = _experiment()
    exp = exp.model_copy(update={"chain": chain})
    return ex.run(chain, exp, _test_case(), _trace_builder())


# ---------------------------------------------------------------------------
# 1. Fan-out
# ---------------------------------------------------------------------------


def test_fan_out_two_dependents_see_same_upstream_output() -> None:
    """u -> a, u -> b: both dependents render the same upstream output."""
    chain = Chain(
        name="fan-out",
        stages=[
            ChainStage(
                id="u",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "U"},
            ),
            ChainStage(
                id="a",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                depends_on=["u"],
                params={"marker": "A", "input": "{{ u.output.response }}"},
            ),
            ChainStage(
                id="b",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                depends_on=["u"],
                params={"marker": "B", "input": "{{ u.output.response }}"},
            ),
        ],
    )
    outputs = _run(chain)

    assert outputs["u"]["response"] == "U"
    assert outputs["a"]["prompt"] == "U", (
        f"fan-out: stage a did not see upstream; prompt={outputs['a']['prompt']!r}"
    )
    assert outputs["b"]["prompt"] == "U", (
        f"fan-out: stage b did not see upstream; prompt={outputs['b']['prompt']!r}"
    )


# ---------------------------------------------------------------------------
# 2. Fan-in
# ---------------------------------------------------------------------------


def test_fan_in_stage_sees_all_upstream_outputs() -> None:
    """merge with depends_on=[a,b] sees both upstream outputs in its env."""
    chain = Chain(
        name="fan-in",
        stages=[
            ChainStage(
                id="a",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "A"},
            ),
            ChainStage(
                id="b",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "B"},
            ),
            ChainStage(
                id="merge",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                depends_on=["a", "b"],
                params={
                    "marker": "M",
                    "input": "{{ a.output.response }}|{{ b.output.response }}",
                },
            ),
        ],
    )
    outputs = _run(chain)

    assert outputs["merge"]["prompt"] == "A|B", (
        f"fan-in: merge did not see both upstreams; prompt={outputs['merge']['prompt']!r}"
    )


# ---------------------------------------------------------------------------
# 3. Parallel branches run concurrently
# ---------------------------------------------------------------------------


def test_parallel_branches_run_concurrently() -> None:
    """Two independent stages each sleep 0.4s; wall-clock must be well under
    the 0.8s serial lower bound, and their observed intervals must overlap."""
    sleep_s = 0.4
    chain = Chain(
        name="parallel",
        stages=[
            ChainStage(
                id="left",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "L", "sleep_s": sleep_s},
            ),
            ChainStage(
                id="right",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "R", "sleep_s": sleep_s},
            ),
        ],
    )

    t0 = time.time()
    outputs = _run(chain)
    elapsed = time.time() - t0

    # Sequential lower bound = 2*sleep_s = 0.8s. Parallel ≈ sleep_s = 0.4s.
    # Use a generous ceiling well below the sequential bound.
    assert elapsed < 0.7, (
        f"parallel stages ran sequentially: wall clock {elapsed:.3f}s "
        f"should be below 0.7s (sleep={sleep_s}s each)"
    )
    assert set(outputs) == {"left", "right"}

    # Interval overlap: max(t0) < min(t1).
    t0_l, t0_r = _SPY_STARTED["L"], _SPY_STARTED["R"]
    t1_l, t1_r = _SPY_FINISHED["L"], _SPY_FINISHED["R"]
    assert max(t0_l, t0_r) < min(t1_l, t1_r), (
        "stages did not run concurrently: "
        f"L=[{t0_l:.3f},{t1_l:.3f}] R=[{t0_r:.3f},{t1_r:.3f}]"
    )


# ---------------------------------------------------------------------------
# 4. Deterministic output ordering
# ---------------------------------------------------------------------------


def test_outputs_keyed_deterministically_regardless_of_completion_order() -> None:
    """Stage ``first`` sleeps briefly; ``second`` sleeps longer so it finishes
    after ``first``. Outputs dict must iterate in declaration / topological
    order, not completion order."""
    chain = Chain(
        name="deterministic-order",
        stages=[
            ChainStage(
                id="first",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "FIRST", "sleep_s": 0.3},
            ),
            ChainStage(
                id="second",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "SECOND", "sleep_s": 0.05},
            ),
        ],
    )
    outputs = _run(chain)

    # second finishes before first in wall-clock, but the outputs dict
    # must still list them in declaration order.
    assert _SPY_FINISHED["SECOND"] < _SPY_FINISHED["FIRST"], (
        "test setup invariant broken: SECOND should finish before FIRST"
    )
    assert list(outputs.keys()) == ["first", "second"], (
        f"outputs not in declaration order: {list(outputs.keys())}"
    )


# ---------------------------------------------------------------------------
# 5. on_failure=abort cancels siblings
# ---------------------------------------------------------------------------


def test_on_failure_abort_halts_sibling_branches() -> None:
    """a fails with abort while b is still sleeping in parallel. The chain
    must raise StageExecutionError quickly (b's sleep must not finish)."""
    chain = Chain(
        name="abort-sibling",
        stages=[
            ChainStage(
                id="a",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "A", "sleep_s": 0.05, "fail": True},
                on_failure="abort",
            ),
            ChainStage(
                id="b",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "B", "sleep_s": 2.0},
            ),
        ],
    )

    t0 = time.time()
    with pytest.raises(StageExecutionError):
        _run(chain)
    elapsed = time.time() - t0

    # Parallel execution proof: b started even though a was going to fail.
    assert "B" in _SPY_STARTED, (
        "sibling did not start — stages did not run in parallel"
    )
    # b's 2s sleep was cancelled at the task level, so run() returned well
    # under 2s even though the background thread may still be sleeping.
    assert elapsed < 1.0, (
        f"chain did not abort promptly: elapsed {elapsed:.3f}s (sibling sleep=2s)"
    )


# ---------------------------------------------------------------------------
# 6. on_failure=continue lets siblings + downstream finish
# ---------------------------------------------------------------------------


def test_on_failure_continue_lets_siblings_finish() -> None:
    """a fails with continue; b succeeds; join depends on both and runs with
    a's error output and b's response both in scope."""
    chain = Chain(
        name="continue-sibling",
        stages=[
            ChainStage(
                id="a",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "A", "fail": True},
                on_failure="continue",
            ),
            ChainStage(
                id="b",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                params={"marker": "B"},
            ),
            ChainStage(
                id="join",
                type=StageType.EXECUTION,
                adapter="spy-sleep",
                depends_on=["a", "b"],
                params={
                    "marker": "J",
                    "input": "{{ b.output.response }}",
                },
            ),
        ],
    )
    outputs = _run(chain)

    assert "error" in outputs["a"]
    assert "intentionally failed" in outputs["a"]["error"]
    assert outputs["b"]["response"] == "B"
    assert outputs["join"]["response"] == "J"
    assert outputs["join"]["prompt"] == "B"
