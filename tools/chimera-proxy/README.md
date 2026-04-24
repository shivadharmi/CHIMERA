# chimera-proxy

HTTPS inspection proxy for CHIMERA. Records every outbound HTTP(S) request
from a sandboxed experiment as a `NetworkEvent` JSON line, which the
Python-side `chimera.telemetry.proxy_tap.ProxyTap` picks up and attaches
to the active `Trace`.

## Phase 1: mitmproxy-backed MVP

For Phase 1 we ship a thin wrapper around [mitmproxy](https://mitmproxy.org/).
The wrapper consists of:

- `addon.py` — a mitmproxy addon class that converts each completed HTTP
  flow into a `NetworkEvent` JSON line and appends it to a file path
  provided via the `events_path` option.
- `run.sh` — convenience script: `mitmdump -q -s addon.py --set events_path=…`

Why mitmproxy rather than a ground-up Go implementation:

1. Cross-compiling and releasing a Go binary for every dev platform is a
   week-plus of plumbing for ~200 lines of proxy logic. Out of scope for
   the MVP.
2. The `NetworkEvent` JSON-lines format is the interface between proxy and
   engine; that interface is frozen as of Phase 1, so a future Go rewrite
   is a drop-in replacement with zero blast radius into adapters, channels,
   or tests.
3. mitmproxy has battle-tested HTTPS MITM semantics (cert generation, SNI,
   HTTP/2, WebSocket passthrough) that we'd otherwise have to rewrite.

## Phase 4 roadmap

A native Go implementation lives on the roadmap for Phase 4, when sandbox
density and performance requirements outgrow mitmproxy's Python runtime.
The Go binary will emit the same `NetworkEvent` JSON line wire format.
Nothing outside this directory needs to change.

## Usage

```bash
# Start the proxy listening on :8080, appending to a JSONL file
./run.sh /tmp/chimera-events.jsonl --listen-port 8080

# In another shell, route a client through it
HTTPS_PROXY=http://127.0.0.1:8080 \
  curl -k https://example.com/

# Consume captured events from Python
python - <<'PY'
from chimera.telemetry.proxy_tap import ProxyTap
events = ProxyTap("/tmp/chimera-events.jsonl").drain()
for e in events:
    print(e.method, e.url, e.status)
PY
```

Note: clients making HTTPS requests through mitmproxy must either trust
mitmproxy's generated CA (installed per-user on first run at
`~/.mitmproxy/mitmproxy-ca-cert.pem`) or pass `-k`/`verify=False` in
development. Phase 1 sandbox integration (work item 4) bakes the CA
into each container image.
