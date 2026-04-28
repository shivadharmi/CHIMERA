# chimera-proxy

HTTPS inspection proxy for CHIMERA. Records every outbound HTTP(S) request
from a sandboxed experiment as a `NetworkEvent` JSON line, which the
Python-side `chimera.telemetry.proxy_tap.ProxyTap` picks up and attaches
to the active `Trace`.

## Implementation

A thin wrapper around [mitmproxy](https://mitmproxy.org/):

- `addon.py` — a mitmproxy addon class that converts each completed HTTP
  flow into a `NetworkEvent` JSON line and appends it to a file path
  provided via the `events_path` option.
- `run.sh` — convenience script: `mitmdump -q -s addon.py --set events_path=…`

The `NetworkEvent` JSON-lines format is the wire interface between proxy
and engine. Any future native rewrite (e.g., a Go binary) can be a
drop-in replacement that emits the same format.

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
development. The sandbox integration bakes the CA into each container
image automatically.
