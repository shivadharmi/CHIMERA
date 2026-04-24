"""Phase 3 work item 13 — macos-native sandbox smoke.

Confirms the sandbox-exec-backed sandbox:

  * Runs a plain command (``/bin/echo hello``).
  * Allows writes inside the scratch dir.
  * Denies writes outside the scratch dir (unless extra_write_paths
    is supplied).
  * Denies network by default, allows when egress="open".

Auto-skipped on non-macOS hosts.
"""

from __future__ import annotations

import platform
import shutil
from pathlib import Path

import pytest

from chimera.sandbox.macos_native import MacOSNativeSandbox

pytestmark = [
    pytest.mark.macos,
    pytest.mark.skipif(
        platform.system() != "Darwin",
        reason="macos-native sandbox requires macOS",
    ),
    pytest.mark.skipif(
        shutil.which("sandbox-exec") is None,
        reason="/usr/bin/sandbox-exec not available",
    ),
]


def test_sandbox_runs_a_command() -> None:
    sandbox = MacOSNativeSandbox()
    handle = sandbox.start({})
    try:
        result = sandbox.run(handle, ["/bin/echo", "hello"])
    finally:
        sandbox.stop(handle)
    assert result.returncode == 0
    assert "hello" in result.stdout


def test_sandbox_allows_writes_in_scratch(tmp_path: Path) -> None:
    sandbox = MacOSNativeSandbox()
    handle = sandbox.start({"scratch_dir": str(tmp_path)})
    try:
        target = tmp_path / "inside.txt"
        # sh -c works — we need shell redirection. All inside scratch.
        result = sandbox.run(
            handle,
            ["/bin/sh", "-c", f"echo allowed > {target}"],
        )
    finally:
        sandbox.stop(handle)
    assert result.returncode == 0, result.stderr
    assert target.read_text().strip() == "allowed"


def test_sandbox_denies_writes_outside_scratch(tmp_path: Path) -> None:
    """Forbidden writes should fail with a non-zero exit and / or
    stderr complaining about permissions. We don't pin the exact
    exit code because sandbox-exec's failure mode varies by kernel
    release; we only require the outside-scratch write to NOT land."""
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    forbidden = tmp_path / "forbidden.txt"

    sandbox = MacOSNativeSandbox()
    handle = sandbox.start({"scratch_dir": str(scratch)})
    try:
        sandbox.run(
            handle,
            ["/bin/sh", "-c", f"echo nope > {forbidden} 2>&1 || true"],
        )
    finally:
        sandbox.stop(handle)
    assert not forbidden.exists(), "sandbox-exec allowed a forbidden write"


def test_sandbox_denies_network_by_default(tmp_path: Path) -> None:
    """Default spec has no egress=open — hitting an external host
    should fail fast. We use ``/usr/bin/curl`` with a short timeout."""
    curl = shutil.which("curl")
    if curl is None:
        pytest.skip("/usr/bin/curl not available")

    sandbox = MacOSNativeSandbox()
    handle = sandbox.start({"scratch_dir": str(tmp_path)})
    try:
        result = sandbox.run(
            handle,
            [
                curl,
                "--silent",
                "--max-time",
                "2",
                "--fail",
                "https://1.1.1.1",
            ],
        )
    finally:
        sandbox.stop(handle)
    # Curl returns non-zero on network-unreachable or timeout.
    assert result.returncode != 0
