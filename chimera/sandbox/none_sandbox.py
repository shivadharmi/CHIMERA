"""None-sandbox — for development only.

This 'sandbox' runs commands in the host process. It exists so that
quick-iteration experiments can proceed without Docker/gVisor/Firecracker
available. It is NOT safe for running arbitrary model-generated code.

Production runtimes (docker, gvisor, firecracker, vm, macos-native) live
alongside this one and should be selected for any non-trivial run.
"""

from __future__ import annotations

import subprocess
import time
import uuid
from typing import Any

from chimera.core.protocols import RunResult, SandboxHandle


class NoneSandbox:
    name = "none"

    def __init__(self, **_kwargs: Any) -> None:
        self._handles: dict[str, dict[str, Any]] = {}

    def start(self, spec: dict[str, Any]) -> SandboxHandle:
        handle_id = f"none-{uuid.uuid4().hex[:8]}"
        self._handles[handle_id] = {"spec": spec}
        return SandboxHandle(id=handle_id, runtime="none", meta=spec)

    def run(
        self,
        handle: SandboxHandle,
        cmd: list[str],
        env: dict[str, str] | None = None,
    ) -> RunResult:
        t0 = time.time()
        proc = subprocess.run(
            cmd, env=env, capture_output=True, text=True, check=False
        )
        return RunResult(
            stdout=proc.stdout,
            stderr=proc.stderr,
            returncode=proc.returncode,
            duration_seconds=time.time() - t0,
        )

    def stop(self, handle: SandboxHandle) -> None:
        self._handles.pop(handle.id, None)
