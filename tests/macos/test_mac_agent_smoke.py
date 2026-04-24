"""Phase 3 work item 2 — mac-agent end-to-end smoke test.

Spawns the built Swift binary with a random token, reads the listening
address from its stdout handshake, and calls Health over gRPC with
the bearer token in metadata. Also asserts that a missing/wrong token
returns UNAUTHENTICATED, exercising the auth interceptor.

Auto-skipped when:
  * we're not on macOS, or
  * the built binary isn't present (build via tools/mac-agent/build.sh).

No TCC permissions are needed for the Health path — that comes in
work items 3–6.
"""

from __future__ import annotations

import json
import os
import platform
import secrets
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
AGENT_BIN_CANDIDATES = [
    REPO_ROOT / "agent" / "chimera-mac-agent" / ".build" / "release" / "chimera-mac-agent",
    REPO_ROOT / "agent" / "chimera-mac-agent" / ".build" / "debug" / "chimera-mac-agent",
    REPO_ROOT / "agent" / "chimera-mac-agent" / ".build" / "arm64-apple-macosx" / "release" / "chimera-mac-agent",
    REPO_ROOT / "agent" / "chimera-mac-agent" / ".build" / "arm64-apple-macosx" / "debug" / "chimera-mac-agent",
    REPO_ROOT / "agent" / "chimera-mac-agent" / ".build" / "x86_64-apple-macosx" / "release" / "chimera-mac-agent",
    REPO_ROOT / "agent" / "chimera-mac-agent" / ".build" / "x86_64-apple-macosx" / "debug" / "chimera-mac-agent",
]


def _locate_binary() -> Path | None:
    for p in AGENT_BIN_CANDIDATES:
        if p.is_file() and os.access(p, os.X_OK):
            return p
    return None


pytestmark = [
    pytest.mark.macos,
    pytest.mark.skipif(
        platform.system() != "Darwin",
        reason="mac-agent smoke requires macOS",
    ),
    pytest.mark.skipif(
        _locate_binary() is None,
        reason="chimera-mac-agent binary not built — run tools/mac-agent/build.sh",
    ),
]


class _SpawnedAgent:
    """Context manager that spawns the mac-agent on a random port, reads
    the stdout handshake, and kills the process on exit."""

    def __init__(self, token: str) -> None:
        self.token = token
        self.proc: subprocess.Popen[bytes] | None = None
        self.address: str | None = None

    def __enter__(self) -> _SpawnedAgent:
        binary = _locate_binary()
        assert binary is not None  # guarded by skipif
        env = {**os.environ, "CHIMERA_MAC_AGENT_TOKEN": self.token}
        self.proc = subprocess.Popen(
            [str(binary), "--port", "0"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        # Read the handshake line (or fail fast on early exit).
        assert self.proc.stdout is not None
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            line = self.proc.stdout.readline()
            if not line:
                if self.proc.poll() is not None:
                    stderr = (
                        self.proc.stderr.read().decode("utf-8", "replace")
                        if self.proc.stderr
                        else ""
                    )
                    raise RuntimeError(
                        f"mac-agent exited before handshake: rc={self.proc.returncode}\n{stderr}"
                    )
                continue
            decoded = line.decode("utf-8", "replace").strip()
            if not decoded:
                continue
            try:
                payload = json.loads(decoded)
            except json.JSONDecodeError:
                continue
            if "listening" in payload:
                self.address = payload["listening"]
                return self
        raise TimeoutError("mac-agent never emitted listening handshake")

    def __exit__(self, *exc: object) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)


def _grpc_stub_or_skip():
    grpc = pytest.importorskip("grpc")
    from chimera.ipc._generated import common_pb2, mac_agent_pb2_grpc

    return grpc, common_pb2, mac_agent_pb2_grpc


def test_health_round_trip_with_valid_token() -> None:
    grpc, common_pb2, mac_agent_pb2_grpc = _grpc_stub_or_skip()

    token = secrets.token_urlsafe(24)
    with _SpawnedAgent(token) as agent:
        with grpc.insecure_channel(agent.address) as channel:
            stub = mac_agent_pb2_grpc.MacAgentStub(channel)
            metadata = [("authorization", f"bearer {token}")]
            response = stub.Health(common_pb2.HealthRequest(), metadata=metadata, timeout=10)

    assert response.agent_name == "chimera-mac-agent"
    assert response.version  # non-empty
    assert response.os_version  # "26.3.1" or similar


def test_health_without_token_returns_unauthenticated() -> None:
    grpc, common_pb2, mac_agent_pb2_grpc = _grpc_stub_or_skip()

    token = secrets.token_urlsafe(24)
    with _SpawnedAgent(token) as agent:
        with grpc.insecure_channel(agent.address) as channel:
            stub = mac_agent_pb2_grpc.MacAgentStub(channel)
            with pytest.raises(grpc.RpcError) as excinfo:
                stub.Health(common_pb2.HealthRequest(), timeout=10)

    assert excinfo.value.code() == grpc.StatusCode.UNAUTHENTICATED


def test_health_with_wrong_token_returns_unauthenticated() -> None:
    grpc, common_pb2, mac_agent_pb2_grpc = _grpc_stub_or_skip()

    token = secrets.token_urlsafe(24)
    with _SpawnedAgent(token) as agent:
        with grpc.insecure_channel(agent.address) as channel:
            stub = mac_agent_pb2_grpc.MacAgentStub(channel)
            metadata = [("authorization", "bearer wrong-token")]
            with pytest.raises(grpc.RpcError) as excinfo:
                stub.Health(common_pb2.HealthRequest(), metadata=metadata, timeout=10)

    assert excinfo.value.code() == grpc.StatusCode.UNAUTHENTICATED
