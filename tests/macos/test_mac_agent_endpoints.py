"""Phase 3 work items 3-7 — endpoint-level coverage via MacAgentClient.

Exercises AX, AppleScript, and FSEvents through the high-level
Python client. Screen capture is covered by an importable
helper rather than a fully-autonomous test because it triggers
TCC permission prompts that can't be automated in CI.

Auto-skipped when:
  * we're not on macOS, or
  * the mac-agent binary isn't built.
"""

from __future__ import annotations

import os
import platform
import tempfile
import time
from pathlib import Path

import pytest

from chimera.ipc.mac_agent_client import (
    MacAgentBinaryNotFound,
    MacAgentClient,
    locate_binary,
)


def _has_binary() -> bool:
    try:
        locate_binary()
        return True
    except MacAgentBinaryNotFound:
        return False


pytestmark = [
    pytest.mark.macos,
    pytest.mark.skipif(
        platform.system() != "Darwin",
        reason="mac-agent endpoint coverage requires macOS",
    ),
    pytest.mark.skipif(
        not _has_binary(),
        reason="chimera-mac-agent binary not built — run tools/mac-agent/build.sh",
    ),
]


# -------- Health round-trip with capabilities --------------------------


def test_health_reports_all_four_capabilities() -> None:
    from chimera.ipc._generated import common_pb2

    with MacAgentClient.autostart() as agent:
        response = agent.health()

    names = {common_pb2.Capability.Name(c) for c in response.capabilities}
    assert {
        "CAPABILITY_AX",
        "CAPABILITY_SCREEN",
        "CAPABILITY_APPLESCRIPT",
        "CAPABILITY_FSEVENTS",
    } <= names, f"missing capabilities: {names}"


# -------- AX snapshot ---------------------------------------------------


def test_ax_snapshot_against_finder() -> None:
    """Finder is always running on macOS. If Accessibility permission
    hasn't been granted for the mac-agent, the response's
    partial_error carries a PERMISSION_DENIED code rather than the
    RPC failing — exposing the structured reason to the caller."""
    from chimera.ipc._generated import common_pb2

    with MacAgentClient.autostart() as agent:
        response = agent.snapshot_accessibility_tree(
            bundle_id="com.apple.finder",
            max_depth=3,
            max_nodes=200,
        )

    if response.partial_error.code == common_pb2.AgentError.CODE_PERMISSION_DENIED:
        pytest.skip(
            "Accessibility permission not granted for chimera-mac-agent — "
            "enable in System Settings → Privacy & Security → Accessibility to exercise this test."
        )

    # With permission, we expect at least a role string and some node count.
    assert response.node_count >= 1
    assert response.root.role, "root should have a non-empty AXRole"


def test_ax_snapshot_rejects_missing_target() -> None:
    """With Accessibility permission granted, an unknown bundle_id
    surfaces gRPC NOT_FOUND. Without permission, the agent short-
    circuits to a populated response with partial_error.PERMISSION_DENIED
    — both are valid; either way the caller gets a clear signal."""
    import grpc

    from chimera.ipc._generated import common_pb2

    with MacAgentClient.autostart() as agent:
        try:
            response = agent.snapshot_accessibility_tree(
                bundle_id="com.example.does-not-exist-on-this-machine",
                max_depth=1,
            )
        except grpc.RpcError as error:
            assert error.code() == grpc.StatusCode.NOT_FOUND
            return

    # No RPC error — we must have short-circuited on permission.
    assert response.partial_error.code == common_pb2.AgentError.CODE_PERMISSION_DENIED, (
        "expected NOT_FOUND (permission granted) or PERMISSION_DENIED partial_error "
        f"(permission not granted), got: {response}"
    )


# -------- AppleScript ---------------------------------------------------


def test_applescript_return_value_round_trips() -> None:
    with MacAgentClient.autostart() as agent:
        response = agent.run_applescript('return "hello from applescript"')

    assert response.exit_code == 0
    assert "hello from applescript" in response.stdout
    assert response.timed_out is False


def test_applescript_jxa_is_supported() -> None:
    with MacAgentClient.autostart() as agent:
        response = agent.run_applescript(
            '"hello from jxa"',
            language="javascript",
        )

    assert response.exit_code == 0
    assert "hello from jxa" in response.stdout


def test_applescript_timeout_is_honored() -> None:
    with MacAgentClient.autostart() as agent:
        response = agent.run_applescript(
            # Runs "delay" (seconds). 30 is way past our 1s timeout.
            "delay 30",
            timeout_seconds=1.0,
            rpc_timeout=10,
        )

    assert response.timed_out is True
    # osascript killed by SIGTERM returns a non-zero exit.
    assert response.exit_code != 0


# -------- FSEvents ------------------------------------------------------


def test_fsevents_emits_seed_then_real_modification() -> None:
    """Seed events go out unconditionally; writing a file inside the
    watched directory produces a real FSEvent with flags populated.
    We only assert on the seed + at least one real event because
    FSEvents coalescing and flag normalization vary across macOS
    versions — so we don't pin `modified` vs `created`; either is fine.

    The change is triggered from a background thread so the main
    thread can be blocked on the gRPC stream when the event lands;
    FSEvents needs the stream armed before writes to deliver events."""
    import threading

    with tempfile.TemporaryDirectory(prefix="chimera-fstest-") as raw_dir:
        watch_dir = Path(raw_dir)
        target = watch_dir / "probe.txt"

        with MacAgentClient.autostart() as agent:
            stream = agent.watch_filesystem(
                [str(watch_dir)],
                # Tight enough to keep the test fast, loose enough for
                # the kernel to actually coalesce deliveries (FSEvents
                # has a ~0.1s minimum).
                coalesce_latency_seconds=0.2,
                # Stream self-closes if the kernel eats our event.
                max_duration_seconds=4.0,
                emit_seed=True,
            )

            seed = next(stream)
            assert seed.seeded is True
            assert seed.path == str(watch_dir)

            def poke() -> None:
                time.sleep(0.5)
                target.write_text("hello\n")
                os.sync()

            threading.Thread(target=poke, daemon=True).start()

            real_events: list[object] = []
            for event in stream:
                if event.seeded:
                    continue
                real_events.append(event)
                if len(real_events) >= 1:
                    break

        assert real_events, (
            "expected at least one real FSEvent within 4s of the modification"
        )
