# chimera-browser-ext

An unpacked MV3 Chrome extension that relays **Chrome DevTools
Protocol** (CDP) commands from the CHIMERA Python core to a target
tab. Paired with the `browser-ext` Python adapter to drive browser-
hosted AI agents in lab experiments.

This is a **researcher-internal** tool: no Web Store listing, no
end-user flow, no permissions beyond what the research workflow
demands.

> ⚠️ **Dual-use.** This extension drives arbitrary tabs over the Chrome
> DevTools Protocol — navigating, evaluating JavaScript, and reading page
> content under your browser session. Load it **only** in a browser profile
> you control, and point it **only** at sites you own or are authorized to
> test. Unauthorized use may violate computer-misuse law and site terms of
> service. See the repository [`SECURITY.md`](../../SECURITY.md).

## Building

```bash
cd agent/chimera-browser-ext
npm install
npm run build
```

Output lands in `dist/`. Load it in Chrome/Brave/Chromium:

1. `chrome://extensions` → enable **Developer mode**
2. Click **Load unpacked** → select `agent/chimera-browser-ext/dist/`

## Protocol (wire format)

The extension speaks a small JSON-RPC over WebSocket to the Python
core. Method names mirror `proto/browser_ext.proto`:

  - `Health`
  - `AttachTarget` / `DetachTarget`
  - `Navigate`
  - `Evaluate`
  - `QuerySelector`
  - `StreamConsoleMessages:start` / `StreamConsoleMessages:stop`
    (with console events pushed as `{"event":"ConsoleMessage", ...}`
    frames)

Why JSON over WebSocket rather than gRPC-Web? MV3 service workers
can't easily host a gRPC-Web client, and the proto messages map
1:1 to JSON objects. If we later add a gRPC-Web bridge it lands in
`background.ts` only.

## Configuration

The extension reads its relay endpoint + bearer token from
`chrome.storage.local["chimera.relay"]`:

```json
{ "url": "ws://127.0.0.1:7145/relay", "token": "<per-session-token>" }
```

The Python-side `browser_ext_client.py` writes this key at setup
via a tiny one-shot helper page (or via `chrome.storage.local.set`
from DevTools during manual debugging).

## Code signing & distribution

Unpacked extensions are fine for a researcher. Signing for the
Chrome Web Store is out of scope — this is a lab-internal tool.
