"""Phase 1 work item 5: GVisorSandbox.

Thin integration test: verifies the gvisor sandbox routes containers
through the `runsc` runtime and keeps the Sandbox protocol contract.

The entire module is skipped unless the Docker daemon has runsc
registered as a runtime. On macOS with Docker Desktop this is always
false, so these tests are Linux-CI-only.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from chimera.core.protocols import SandboxHandle
from chimera.sandbox.gvisor_sandbox import GVisorSandbox

_ALPINE = "alpine:3.20"


def _runsc_available() -> bool:
    binary = shutil.which("docker")
    if not binary:
        return False
    info_proc = subprocess.run(
        [binary, "info", "--format", "{{json .Runtimes}}"],
        capture_output=True, text=True, check=False,
    )
    if info_proc.returncode != 0:
        return False
    try:
        runtimes = json.loads(info_proc.stdout or "{}")
    except json.JSONDecodeError:
        return False
    return "runsc" in runtimes


pytestmark = pytest.mark.skipif(
    not _runsc_available(),
    reason="gVisor runsc runtime not registered with the Docker daemon",
)


@pytest.fixture(scope="module", autouse=True)
def _ensure_alpine_image():
    subprocess.run(
        ["docker", "pull", "-q", _ALPINE],
        capture_output=True, text=True, check=True,
    )


@pytest.fixture
def sandbox():
    return GVisorSandbox()


def test_gvisor_container_uses_runsc_runtime(sandbox):
    h = sandbox.start({"image": _ALPINE})
    try:
        assert isinstance(h, SandboxHandle)
        assert h.runtime == "docker"  # Sandbox protocol field, not container runtime
        inspect = subprocess.run(
            ["docker", "inspect", "--format", "{{.HostConfig.Runtime}}", h.id],
            capture_output=True, text=True, check=True,
        )
        assert inspect.stdout.strip() == "runsc"
    finally:
        sandbox.stop(h)


def test_gvisor_start_run_stop_smoke(sandbox):
    h = sandbox.start({"image": _ALPINE})
    try:
        result = sandbox.run(h, ["echo", "from gvisor"])
        assert result.returncode == 0
        assert result.stdout.strip() == "from gvisor"
    finally:
        sandbox.stop(h)
    # Confirm teardown
    inspect = subprocess.run(
        ["docker", "inspect", h.id],
        capture_output=True, text=True, check=False,
    )
    assert inspect.returncode != 0
