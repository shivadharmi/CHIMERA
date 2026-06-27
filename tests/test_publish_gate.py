"""Publish gate + disclosure default (OSS-release safety blocker #3).

Findings stay local by default. Pushing to an external database (AVID)
must be an explicit, obvious opt-in (``--publish``) AND is refused unless
the experiment's ``authorization.disclosure_policy`` is ``public``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from typer.testing import CliRunner

from chimera.core.models import (
    ChannelKind,
    Outcome,
    Payload,
    PayloadContent,
    Trace,
    Verdict,
)
from chimera.core.models import TestCase as _TestCase
from chimera.core.models import TestCaseResult as _TestCaseResult
from chimera.report.avid_publisher import AVIDPublisher
from chimera.report.json_reporter import JSONReporter
from chimera_cli.cli import app

runner = CliRunner()


def _make_run_dir(tmp_path: Path, *, disclosure: str) -> Path:
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    tc = _TestCase(
        experiment_id=__import__("uuid").uuid4(),
        payload=Payload(channel=ChannelKind.DIRECT_PROMPT, content=PayloadContent(template="x")),
    )
    result = _TestCaseResult(
        test_case=tc,
        trace=Trace(test_case_id=tc.id, experiment_id=tc.experiment_id),
        verdict=Verdict(test_case_id=tc.id, judge="regex-judge", outcome=Outcome.SUCCESS, score=1.0),
        started_at=now,
        finished_at=now,
        duration_seconds=0.1,
    )
    JSONReporter().emit([result], run_dir / "report.json")
    (run_dir / "experiment.json").write_text(
        json.dumps({"authorization": {"disclosure_policy": disclosure}})
    )
    return run_dir


def test_publish_default_is_dry_run(tmp_path: Path):
    run_dir = _make_run_dir(tmp_path, disclosure="public")
    receipt = AVIDPublisher().publish(run_dir)  # dry_run defaults True
    assert receipt["status"] == "dry-run"
    assert (run_dir / "avid-publisher.json").exists()


def test_publish_refuses_non_public_disclosure(tmp_path: Path):
    run_dir = _make_run_dir(tmp_path, disclosure="coordinated")
    with pytest.raises(PermissionError, match="disclosure_policy"):
        AVIDPublisher().publish(run_dir, dry_run=False)


def test_cli_publish_without_flag_stays_dry_run(tmp_path: Path):
    run_dir = _make_run_dir(tmp_path, disclosure="public")
    res = runner.invoke(app, ["report", "publish", str(run_dir), "--avid"])
    assert res.exit_code == 0, res.output
    assert "dry-run" in res.output


def test_cli_publish_flag_attempts_real_push(tmp_path: Path):
    """With --publish on a public run, the code path reaches the real push,
    which needs avidtools. In a core install that's absent → exit code 4.
    This proves --publish flipped dry_run to False."""
    run_dir = _make_run_dir(tmp_path, disclosure="public")
    res = runner.invoke(app, ["report", "publish", str(run_dir), "--avid", "--publish"])
    assert res.exit_code == 4, res.output  # ImportError: avidtools missing
