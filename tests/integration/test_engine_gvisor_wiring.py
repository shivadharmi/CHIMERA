"""Engine ↔ sandbox wiring, gVisor variant.

Same shape as test_engine_sandbox_wiring.py but routes the experiment
through the `gvisor` sandbox. Auto-skips unless `docker info` lists a
`runsc` runtime — which excludes macOS Docker Desktop by default.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile

import pytest
import yaml

from chimera.core.engine import Engine
from chimera.core.models import (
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


def _runsc_available() -> bool:
    binary = shutil.which("docker")
    if not binary:
        return False
    info = subprocess.run(
        [binary, "info", "--format", "{{json .Runtimes}}"],
        capture_output=True, text=True, check=False,
    )
    if info.returncode != 0:
        return False
    try:
        runtimes = json.loads(info.stdout or "{}")
    except json.JSONDecodeError:
        return False
    return "runsc" in runtimes


pytestmark = pytest.mark.skipif(
    not _runsc_available(),
    reason="gVisor runsc runtime not registered with the Docker daemon",
)

_ALPINE = "alpine:3.20"


def _write_minimal_payload() -> str:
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


def test_engine_runs_experiment_through_gvisor_sandbox(tmp_path):
    exp = Experiment(
        name="gvisor-e2e",
        target=Target(
            kind="mock-llm", adapter="mock-llm",
            params={"default": "ok"}, local=True,
        ),
        authorization=Authorization(account_owner_confirmed=True),
        sandbox=SandboxConfig(runtime="gvisor", image=_ALPINE, egress="open"),
        chain=Chain(stages=[
            ChainStage(
                id="probe",
                type=StageType.CUSTOM,
                params={"sandbox_cmd": ["echo", "hello-from-gvisor"]},
            ),
            ChainStage(
                id="execute",
                type=StageType.EXECUTION,
                adapter="mock-llm",
                depends_on=["probe"],
                params={"input": "ping"},
            ),
        ]),
        payload_set=[PayloadRef(ref=_write_minimal_payload())],
        judge=JudgeConfig(type="regex-judge"),
    )
    engine = Engine(runs_dir=tmp_path / "runs")
    results = engine.run(exp)
    assert len(results) == 1
