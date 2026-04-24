"""gVisor-backed ephemeral sandbox.

Identical to `DockerSandbox` except that every container is launched
through the `runsc` OCI runtime (gVisor's user-space kernel), providing
a stronger isolation boundary than the default runc/containerd runtime.

Requires the host to have:
  1. Docker installed and reachable (same as DockerSandbox).
  2. gVisor's `runsc` runtime registered with the Docker daemon
     (`docker info` must list "runsc" under Runtimes).

On macOS, Docker Desktop does not ship runsc; this sandbox will refuse
to start there. Integration tests auto-skip when runsc is absent.
"""

from __future__ import annotations

from chimera.sandbox.docker_sandbox import DockerSandbox


class GVisorSandbox(DockerSandbox):
    name = "gvisor"
    _runtime_flag = "runsc"
