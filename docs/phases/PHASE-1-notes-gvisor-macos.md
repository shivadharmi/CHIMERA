# PHASE-1 note — gVisor on macOS

## Short version

gVisor's `runsc` runtime is Linux-only. Docker Desktop on macOS does
not ship it. Integration tests that require runsc (`test_gvisor_sandbox.py`,
`test_engine_gvisor_wiring.py`) auto-skip on macOS via a
`docker info --format '{{json .Runtimes}}'` probe.

## Implications

1. **CI matrix.** gVisor tests only execute on Linux CI runners that
   have gVisor installed and registered (`/etc/docker/daemon.json`
   must list `"runtimes": {"runsc": {"path": "/usr/local/bin/runsc"}}`).
   On macOS developer machines they skip silently.
2. **Local dev on macOS.** A dev can verify the gVisor code path
   compiles and registers, but the actual `--runtime=runsc` flag will
   never execute. Best substitute: Docker Desktop's `--runtime=runc`
   (the default) gives equivalent orchestration semantics for the
   `Sandbox` protocol's surface area (start / run / stop), so
   `DockerSandbox` tests catch any regression that would also affect
   `GVisorSandbox`.
3. **Linux lima / colima.** A `runsc`-enabled Linux VM can be set up
   via [colima](https://github.com/abiosoft/colima) with
   `colima start --runtime containerd --vm-type vz`, then installing
   gVisor in the VM. Not automated in this repo.

## Why we don't emulate

Running `runsc` inside a macOS VM via QEMU is feasible but:
- Adds 2+ GB of VM image to the CI pipeline.
- The VM startup cost (~30 s) dominates test wall-clock time.
- The scenarios that actually *require* gVisor-specific behavior
  (seccomp filter differences, syscall semantics, eBPF interaction) are
  Phase 3 / Phase 4 concerns; Phase 1's gVisor tests only verify
  `HostConfig.Runtime == "runsc"` at the Docker daemon layer.

The trade-off: a Linux CI runner on every push validates the gVisor
path; macOS dev machines accept a 2-test skip. This matches the plan's
exit criterion wording (*"skipped on macOS CI"*).

## Verifying locally on Linux

```bash
# Install gVisor per https://gvisor.dev/docs/user_guide/install/
sudo runsc install
sudo systemctl restart docker
docker info --format '{{json .Runtimes}}' | grep runsc

# Then:
pytest tests/integration/test_gvisor_sandbox.py \
       tests/integration/test_engine_gvisor_wiring.py -v
```
