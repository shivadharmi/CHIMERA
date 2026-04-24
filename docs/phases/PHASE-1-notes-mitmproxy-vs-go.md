# PHASE-1 note — chimera-proxy: mitmproxy wrapper vs. Go rewrite

## Decision

Phase 1 ships `chimera-proxy` as a Python addon over
[mitmproxy](https://mitmproxy.org/) (`tools/chimera-proxy/addon.py`)
rather than the Go binary originally sketched in the plan. The Go
rewrite is deferred to **Phase 4**, when throughput requirements
outgrow mitmproxy's Python runtime.

## Why not Go now

1. **Cross-compilation + release pipeline cost.** A Go binary needs
   builds for `darwin-arm64`, `darwin-amd64`, `linux-amd64`,
   `linux-arm64` minimum, plus signing + distribution infrastructure.
   That is a week-plus of plumbing for ~200 lines of proxy logic.
2. **mitmproxy has solved the hard bits.** HTTPS MITM with on-the-fly
   cert generation, SNI, HTTP/2 upgrade, WebSocket passthrough —
   reimplementing any of these in Go means either vendoring
   `github.com/google/martian` or writing raw TLS code. Both are out of
   scope for an MVP.
3. **The interface, not the language, is the load-bearing contract.**
   The `NetworkEvent` JSON-lines wire format is frozen as of Phase 1.
   A future Go rewrite is a drop-in replacement with zero blast radius
   into `chimera.telemetry.proxy_tap`, adapters, channels, or tests.

## When Go becomes the right move

- Sandbox density rises (Phase 2's concurrent experiments run many
  containers in parallel) and the Python proxy's GIL starts to bottleneck.
- Latency between the sandboxed client and the external target matters
  more than the ~2–3 ms mitmproxy adds today.
- eBPF-level process/FS/network telemetry (`tools/chimera-tap`, Phase 4)
  wants to share a process with the proxy for correlated event emission.

## Implementation notes

- `tools/chimera-proxy/addon.py` writes one JSON line per completed
  HTTP(S) flow. Matches `chimera.core.models.NetworkEvent` exactly so
  `ProxyTap.drain()` can `NetworkEvent.model_validate_json()` without
  translation.
- `tools/chimera-proxy/run.sh` is a convenience wrapper around
  `mitmdump`. CI tests spawn mitmdump directly via `subprocess.Popen`.
- The test `tests/integration/test_proxy_https_capture.py` exercises
  the HTTPS path using mitmproxy's auto-generated CA. The CA lives at
  `$HOME/.mitmproxy/mitmproxy-ca-cert.pem`; tests point `HOME` at
  `tmp_path` to keep the developer's config clean.

## Migration checklist when the Go rewrite lands

1. New `tools/chimera-proxy/main.go` emits the same JSON-line format.
2. `run.sh` switches from `mitmdump` to the Go binary.
3. `tests/integration/test_proxy_*.py` update to launch the Go binary
   (paths/commands change; assertions stay the same).
4. `[phase1]` extras can drop `mitmproxy` if the Go binary is always
   present (or keep it as an optional Python fallback).

No changes to `chimera.telemetry.proxy_tap`, adapters, channels,
reporters, or the data model are required.
