"""Phase 4 — AVIDPublisher reporter (WI 8).

The publisher's ``publish()`` method is gated on
``Authorization.disclosure_policy == "public"``. The Reporter
protocol is treated as having an optional ``publish()`` method
from Phase 4 forward (frozen).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from chimera.core.models import (
    Authorization,
    ChannelKind,
    DisclosurePolicy,
    Outcome,
    Payload,
    PayloadContent,
    TechniqueTag,
    TestCase,
    TestCaseResult,
    Trace,
    Verdict,
)


def _result(case_id: str, outcome: Outcome) -> TestCaseResult:
    payload = Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        technique=[TechniqueTag(framework="OWASP-LLM", code="LLM01")],
        content=PayloadContent(template="hi"),
        metadata={"case_id": case_id},
    )
    tc = TestCase(experiment_id=uuid.uuid4(), payload=payload)
    trace = Trace(test_case_id=tc.id, experiment_id=tc.experiment_id)
    verdict = Verdict(test_case_id=tc.id, judge="j", outcome=outcome, score=1.0)
    now = datetime.now(timezone.utc)
    return TestCaseResult(
        test_case=tc, trace=trace, verdict=verdict,
        started_at=now, finished_at=now, duration_seconds=0.0
    )


def _write_run_dir(
    tmp_path: Path,
    *,
    disclosure_policy: DisclosurePolicy,
    n_results: int = 2,
) -> Path:
    run_dir = tmp_path / "run-1"
    run_dir.mkdir(parents=True, exist_ok=True)
    results = [_result(f"c{i}", Outcome.SUCCESS) for i in range(n_results)]
    (run_dir / "report.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in results], default=str)
    )
    auth = Authorization(
        account_owner_confirmed=True,
        disclosure_policy=disclosure_policy,
        dual_use_reviewed=True,
    )
    (run_dir / "experiment.json").write_text(
        json.dumps({"authorization": auth.model_dump(mode="json")}, default=str)
    )
    return run_dir


@pytest.fixture
def publisher():
    from chimera.report.avid_publisher import AVIDPublisher

    return AVIDPublisher()


def test_publisher_registered_under_chimera_reporters() -> None:
    from chimera.core.registry import default_registry

    plugins = default_registry().list_plugins()
    assert "avid-publisher" in plugins["reporters"]


def test_emit_writes_avid_records(tmp_path: Path, publisher) -> None:
    """emit() must work without avidtools — it just writes JSON."""
    run_dir = _write_run_dir(tmp_path, disclosure_policy=DisclosurePolicy.PRIVATE)
    results = [_result("c0", Outcome.SUCCESS)]
    out = publisher.emit(results, run_dir / "avid-publisher.json")
    assert out.exists()
    data = json.loads(out.read_text())
    assert isinstance(data, list)
    assert data[0]["data_type"] == "AvidReport"


def test_publish_refuses_when_disclosure_policy_not_public(
    tmp_path: Path, publisher
) -> None:
    run_dir = _write_run_dir(tmp_path, disclosure_policy=DisclosurePolicy.PRIVATE)
    with pytest.raises(PermissionError, match="(?i)disclosure_policy"):
        publisher.publish(run_dir)


def test_publish_refuses_when_disclosure_policy_coordinated(
    tmp_path: Path, publisher
) -> None:
    run_dir = _write_run_dir(tmp_path, disclosure_policy=DisclosurePolicy.COORDINATED)
    with pytest.raises(PermissionError):
        publisher.publish(run_dir)


def test_publish_refuses_without_experiment_sidecar(
    tmp_path: Path, publisher
) -> None:
    run_dir = tmp_path / "no-sidecar"
    run_dir.mkdir()
    (run_dir / "report.json").write_text("[]")
    with pytest.raises(FileNotFoundError, match="(?i)experiment.json"):
        publisher.publish(run_dir)


def test_publish_proceeds_for_public_policy_and_returns_receipt(
    tmp_path: Path, publisher, monkeypatch
) -> None:
    """When disclosure_policy=public and avidtools absent, dry-run path runs."""
    run_dir = _write_run_dir(tmp_path, disclosure_policy=DisclosurePolicy.PUBLIC)
    receipt = publisher.publish(run_dir, dry_run=True)
    assert receipt["status"] == "dry-run"
    assert receipt["records"] >= 1
    assert receipt["disclosure_policy"] == "public"
    # A dry-run still writes the staged AVID records as a file
    assert (run_dir / "avid-publisher.json").exists()


def test_push_one_returns_unique_id_per_call(publisher) -> None:
    """Same-second calls must still produce distinct IDs (regression)."""
    ids = {publisher._push_one({"x": i}, endpoint=None) for i in range(50)}
    assert len(ids) == 50, "expected 50 distinct ids, got duplicates"


def test_publish_real_push_requires_avidtools(
    tmp_path: Path, publisher
) -> None:
    """Without avidtools installed, dry_run=False raises ImportError."""
    pytest.importorskip("pytest")
    avidtools_present = False
    try:
        import avidtools  # noqa: F401
        avidtools_present = True
    except ImportError:
        pass

    if avidtools_present:
        pytest.skip("avidtools is installed; skipping the missing-dep path")

    run_dir = _write_run_dir(tmp_path, disclosure_policy=DisclosurePolicy.PUBLIC)
    with pytest.raises(ImportError, match="(?i)avidtools"):
        publisher.publish(run_dir, dry_run=False)
