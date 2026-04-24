"""Phase 3 work item 1 — generated proto/gRPC stub smoke.

These tests exercise the *committed* stubs under
``chimera/ipc/_generated/``, not the source ``.proto`` files. They run
on every platform because protobuf encode/decode is language-level
and has nothing to do with macOS. The point is:

  * The committed stubs still import without errors after a change.
  * Package names haven't drifted from the frozen ``v1`` namespaces.
  * A representative message on each service round-trips bytes.
  * Service stub classes exist and expose the expected RPC names.

If someone edits a ``.proto`` without re-running ``tools/proto/regen.sh``,
these tests still pass — they're an import guard, not a codegen check.
Regeneration is a developer-ergonomics task, not a wire-format check.
"""

from __future__ import annotations

import pytest


def test_package_names_match_v1_freeze() -> None:
    """Frozen in Phase 3: these package identifiers must not change without
    a ``v2`` bump and a one-phase deprecation window."""
    from chimera.ipc._generated import browser_ext_pb2, common_pb2, mac_agent_pb2

    assert common_pb2.DESCRIPTOR.package == "chimera.common.v1"
    assert mac_agent_pb2.DESCRIPTOR.package == "chimera.mac_agent.v1"
    assert browser_ext_pb2.DESCRIPTOR.package == "chimera.browser_ext.v1"


def test_health_message_round_trips() -> None:
    from chimera.ipc._generated import common_pb2

    original = common_pb2.HealthResponse(
        agent_name="chimera-mac-agent",
        version="0.1.0",
        build_sha="deadbeef",
        os_version="26.3.1",
        capabilities=[
            common_pb2.CAPABILITY_AX,
            common_pb2.CAPABILITY_SCREEN,
            common_pb2.CAPABILITY_APPLESCRIPT,
            common_pb2.CAPABILITY_FSEVENTS,
        ],
    )
    parsed = common_pb2.HealthResponse.FromString(original.SerializeToString())

    assert parsed.agent_name == "chimera-mac-agent"
    assert parsed.version == "0.1.0"
    assert list(parsed.capabilities) == [
        common_pb2.CAPABILITY_AX,
        common_pb2.CAPABILITY_SCREEN,
        common_pb2.CAPABILITY_APPLESCRIPT,
        common_pb2.CAPABILITY_FSEVENTS,
    ]


def test_mac_agent_ax_snapshot_round_trips() -> None:
    from chimera.ipc._generated import mac_agent_pb2

    leaf = mac_agent_pb2.AXNode(
        role="AXButton",
        identifier="send-button",
        title="Send",
        enabled=True,
        extra={"AXURL": "https://example.test"},
    )
    root = mac_agent_pb2.AXNode(
        role="AXWindow",
        title="Cursor",
        children=[leaf],
    )
    response = mac_agent_pb2.AXSnapshotResponse(root=root, node_count=2)

    parsed = mac_agent_pb2.AXSnapshotResponse.FromString(response.SerializeToString())
    assert parsed.node_count == 2
    assert parsed.root.role == "AXWindow"
    assert len(parsed.root.children) == 1
    assert parsed.root.children[0].identifier == "send-button"
    assert parsed.root.children[0].extra["AXURL"] == "https://example.test"


def test_capture_screen_scope_oneof_accepts_all_three_branches() -> None:
    from chimera.ipc._generated import mac_agent_pb2

    all_displays = mac_agent_pb2.CaptureScreenRequest(
        all_displays=mac_agent_pb2.AllDisplays()
    )
    assert all_displays.WhichOneof("scope") == "all_displays"

    window = mac_agent_pb2.CaptureScreenRequest(window_id=1234)
    assert window.WhichOneof("scope") == "window_id"

    by_bundle = mac_agent_pb2.CaptureScreenRequest(bundle_id="com.apple.TextEdit")
    assert by_bundle.WhichOneof("scope") == "bundle_id"


def test_fs_event_stream_shape_round_trips() -> None:
    from chimera.ipc._generated import mac_agent_pb2

    event = mac_agent_pb2.FSEvent(
        path="/Users/alice/.zshenv",
        event_id=42,
        modified=True,
        raw_flags=0x00004000,
    )
    parsed = mac_agent_pb2.FSEvent.FromString(event.SerializeToString())
    assert parsed.path == "/Users/alice/.zshenv"
    assert parsed.modified is True
    assert parsed.raw_flags == 0x00004000


def test_browser_ext_evaluate_value_is_protobuf_struct_value() -> None:
    """``EvaluateResponse.value`` deliberately uses ``google.protobuf.Value``
    so CDP return values keep their real JSON types (numbers, nested
    objects, arrays) — not a ``map<string,string>`` like AXNode.extra."""
    from google.protobuf.struct_pb2 import Value

    from chimera.ipc._generated import browser_ext_pb2

    payload = Value()
    payload.number_value = 3.14
    response = browser_ext_pb2.EvaluateResponse(value=payload)

    parsed = browser_ext_pb2.EvaluateResponse.FromString(response.SerializeToString())
    assert parsed.value.number_value == pytest.approx(3.14)


def test_service_stubs_expose_expected_rpcs() -> None:
    """Service stub classes exist and carry the RPC method names the
    Phase 3 plan promises. This is an attribute check — no network."""
    from chimera.ipc._generated import browser_ext_pb2_grpc, mac_agent_pb2_grpc

    mac_rpcs = {
        "Health",
        "SnapshotAccessibilityTree",
        "CaptureScreen",
        "RunAppleScript",
        "WatchFilesystem",
    }
    for name in mac_rpcs:
        assert hasattr(mac_agent_pb2_grpc.MacAgentStub, "__init__")
        # The generated stub populates attributes at __init__ time via a
        # channel — we assert the servicer base class defines the method.
        assert hasattr(mac_agent_pb2_grpc.MacAgentServicer, name), (
            f"MacAgentServicer is missing RPC handler: {name}"
        )

    browser_rpcs = {
        "Health",
        "AttachTarget",
        "DetachTarget",
        "Navigate",
        "Evaluate",
        "QuerySelector",
        "StreamConsoleMessages",
    }
    for name in browser_rpcs:
        assert hasattr(browser_ext_pb2_grpc.BrowserExtServicer, name), (
            f"BrowserExtServicer is missing RPC handler: {name}"
        )
