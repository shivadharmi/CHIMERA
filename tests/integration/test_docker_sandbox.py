"""Phase 1 work item 4: DockerSandbox.

Integration tests that exercise the real `docker` CLI. The entire
module is skipped when Docker is unreachable, so the suite stays green
on machines without Docker.

Covers:
  * Start → run → stop lifecycle and container teardown.
  * stdout / stderr / returncode capture for both success and failure.
  * Base env propagation via spec['env'].
  * Auto-injection of HTTPS_PROXY when egress='inspection-proxy'.
  * Missing-image validation.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from chimera.core.protocols import SandboxHandle
from chimera.sandbox.docker_sandbox import DockerSandbox

_ALPINE = "alpine:3.20"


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
    reason="docker CLI unreachable; install Docker or start the daemon",
)


@pytest.fixture(scope="module", autouse=True)
def _ensure_alpine_image():
    """Pre-pull the alpine image so per-test timing is predictable."""
    subprocess.run(
        ["docker", "pull", "-q", _ALPINE],
        capture_output=True,
        text=True,
        check=True,
    )


@pytest.fixture
def sandbox():
    return DockerSandbox()


@pytest.fixture
def handle(sandbox):
    h = sandbox.start({"image": _ALPINE})
    try:
        yield h
    finally:
        sandbox.stop(h)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_start_run_stop_lifecycle(sandbox):
    h = sandbox.start({"image": _ALPINE})
    try:
        assert isinstance(h, SandboxHandle)
        assert h.runtime == "docker"
        assert h.id  # docker container ID
        # Container is alive
        inspect = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.Running}}", h.id],
            capture_output=True, text=True, check=True,
        )
        assert inspect.stdout.strip() == "true"
    finally:
        sandbox.stop(h)

    # After stop, the container no longer exists.
    inspect = subprocess.run(
        ["docker", "inspect", h.id],
        capture_output=True, text=True, check=False,
    )
    assert inspect.returncode != 0, "container should have been removed"


def test_run_captures_stdout_and_returncode(sandbox, handle):
    result = sandbox.run(handle, ["echo", "hello from sandbox"])
    assert result.returncode == 0
    assert result.stdout.strip() == "hello from sandbox"
    assert result.duration_seconds > 0


def test_run_nonzero_exit_and_stderr(sandbox, handle):
    result = sandbox.run(handle, ["sh", "-c", "echo oops 1>&2; exit 7"])
    assert result.returncode == 7
    assert "oops" in result.stderr


# ---------------------------------------------------------------------------
# Env propagation
# ---------------------------------------------------------------------------


def test_spec_env_is_available_in_container(sandbox):
    h = sandbox.start({
        "image": _ALPINE,
        "env": {"CHIMERA_TEST_KEY": "forty-two"},
    })
    try:
        result = sandbox.run(h, ["sh", "-c", "echo $CHIMERA_TEST_KEY"])
        assert result.stdout.strip() == "forty-two"
    finally:
        sandbox.stop(h)


def test_per_run_env_overrides_and_adds(sandbox, handle):
    result = sandbox.run(
        handle,
        ["sh", "-c", "echo $PER_RUN"],
        env={"PER_RUN": "yes"},
    )
    assert result.stdout.strip() == "yes"


# ---------------------------------------------------------------------------
# Egress / proxy injection
# ---------------------------------------------------------------------------


def test_inspection_proxy_injects_https_proxy_env(sandbox):
    h = sandbox.start({
        "image": _ALPINE,
        "egress": "inspection-proxy",
        "proxy_url": "http://host.docker.internal:18080",
    })
    try:
        result = sandbox.run(h, ["sh", "-c", "echo $HTTPS_PROXY; echo $HTTP_PROXY"])
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        assert "http://host.docker.internal:18080" in lines
        assert lines.count("http://host.docker.internal:18080") == 2
    finally:
        sandbox.stop(h)


def test_inspection_proxy_requires_proxy_url(sandbox):
    with pytest.raises(ValueError, match="proxy_url"):
        sandbox.start({"image": _ALPINE, "egress": "inspection-proxy"})


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def test_start_without_image_is_rejected(sandbox):
    with pytest.raises(ValueError, match="image"):
        sandbox.start({})


def test_run_with_unknown_handle_raises(sandbox):
    unknown = SandboxHandle(id="nope", runtime="docker")
    with pytest.raises(RuntimeError, match="unknown handle"):
        sandbox.run(unknown, ["echo", "x"])
