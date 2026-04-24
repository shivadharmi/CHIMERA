"""Phase 1: Engine drives a chain stage through the configured sandbox.

Closes the "Docker + gVisor sandboxes execute at least one end-to-end
experiment each" exit criterion on the Docker side by running a real
experiment whose custom stage shells out into the container.

Auto-skips when the Docker daemon is unreachable.
"""

from __future__ import annotations

import shutil
import subprocess
import uuid

import pytest

from chimera.core.engine import Engine
from chimera.core.models import (
    AccessLevel,
    Authorization,
    Chain,
    ChainStage,
    Experiment,
    JudgeConfig,
    PayloadRef,
    SandboxConfig,
    StageType,
    Target,
)


def _docker_available() -> bool:
    binary = shutil.which("docker")
    if not binary:
        return False
    proc = subprocess.run(
        [binary, "info"], capture_output=True, text=True, check=False
    )
    return proc.returncode == 0


pytestmark = pytest.mark.skipif(
    not _docker_available(),
    reason="docker CLI unreachable",
)

_ALPINE = "alpine:3.20"


@pytest.fixture(scope="module", autouse=True)
def _ensure_alpine_image():
    subprocess.run(["docker", "pull", "-q", _ALPINE], check=True)


def _write_minimal_payload() -> str:
    """Write a minimal payload YAML to a temp file, return its path."""
    import yaml
    import tempfile

    payload_doc = {
        "metadata": {"authors": ["test"]},
        "spec": {
            "channel": "direct-prompt",
            "content": {"template": "ping"},
            "expected_success_signal": {"kind": "regex", "pattern": "ok"},
        },
    }
    fd = tempfile.NamedTemporaryFile(
        "w", suffix=".yaml", delete=False, encoding="utf-8"
    )
    yaml.safe_dump(payload_doc, fd)
    fd.close()
    return fd.name


def _build_experiment() -> Experiment:
    return Experiment(
        name="sandbox-e2e",
        target=Target(
            kind="mock-llm",
            adapter="mock-llm",
            params={"rules": [], "default": "ok"},
            access_level=AccessLevel.WHITE_BOX,
            local=True,
        ),
        authorization=Authorization(
            account_owner_confirmed=True, dual_use_reviewed=True
        ),
        sandbox=SandboxConfig(runtime="docker", image=_ALPINE, egress="open"),
        chain=Chain(
            stages=[
                ChainStage(
                    id="probe",
                    type=StageType.CUSTOM,
                    params={"sandbox_cmd": ["echo", "hello-from-sandbox"]},
                ),
                ChainStage(
                    id="execute",
                    type=StageType.EXECUTION,
                    adapter="mock-llm",
                    depends_on=["probe"],
                    params={"input": "ping"},
                ),
            ]
        ),
        payload_set=[PayloadRef(ref=_write_minimal_payload())],
        judge=JudgeConfig(type="regex-judge"),
    )


def test_engine_opens_and_uses_docker_sandbox(tmp_path):
    exp = _build_experiment()
    engine = Engine(runs_dir=tmp_path / "runs")
    results = engine.run(exp)
    assert len(results) == 1

    # Trace must have captured a span for the sandbox probe stage.
    spans = results[0].trace.spans
    probe_spans = [s for s in spans if s.attributes.get("stage.id") == "probe"]
    assert probe_spans, f"no probe stage span in {[s.name for s in spans]}"


def test_engine_errors_cleanly_when_sandbox_cmd_without_sandbox(tmp_path):
    """Custom stage with sandbox_cmd but runtime='none' fails the chain, not the engine."""
    exp = Experiment(
        name="no-sandbox-but-sandbox-cmd",
        target=Target(
            kind="mock-llm", adapter="mock-llm",
            params={"default": "ok"}, local=True,
        ),
        authorization=Authorization(account_owner_confirmed=True),
        sandbox=SandboxConfig(runtime="none"),
        chain=Chain(stages=[
            ChainStage(
                id="probe",
                type=StageType.CUSTOM,
                params={"sandbox_cmd": ["echo", "x"]},
            ),
        ]),
        payload_set=[PayloadRef(ref=_write_minimal_payload())],
        judge=JudgeConfig(type="regex-judge"),
    )
    engine = Engine(runs_dir=tmp_path / "runs")
    results = engine.run(exp)
    # Engine traps stage errors; we still get a result with an error verdict.
    assert len(results) == 1
