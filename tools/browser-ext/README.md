# browser-ext / setup.py

Connectivity smoke for the `chimera-browser-ext` MV3 extension. Spins
up a `BrowserExtRelay` on the well-known localhost port, waits for the
extension to send its `hello` frame, then runs a CDP roundtrip
(`AttachTarget` → `Evaluate("document.title")`) to prove the relay
path works end-to-end.

## One-time

Build and load the unpacked extension:

```bash
cd agent/chimera-browser-ext
npm install
npm run build
# chrome://extensions  →  Developer mode  →  Load unpacked
#   →  select agent/chimera-browser-ext/dist/
```

The built `dist/background.js` ships hardcoded localhost defaults
(`ws://127.0.0.1:7145/relay`, token `chimera-localhost-dev`) — no
`chrome.storage.local` paste workflow.

## Running the smoke

From the repo root, with the venv active:

```bash
python tools/browser-ext/setup.py
```

The script:

- Binds `BrowserExtRelay` on port 7145 with the matching default token.
- Waits up to 120 s for the extension's `hello`.
- Polls up to 60 s for any `http://`/`https://` tab to attach to —
  open one (e.g. https://example.com) before or during the run.
- Runs `Evaluate("document.title")` on that tab and prints the result.
- Tears down the relay on exit.

## Overrides

For a non-default port/token, set the env vars and edit
`DEFAULT_RELAY_URL` / `DEFAULT_RELAY_TOKEN` in
`agent/chimera-browser-ext/src/background.ts`, then rebuild:

```bash
CHIMERA_BROWSER_EXT_PORT=9001 \
  CHIMERA_BROWSER_EXT_TOKEN=my-token \
  python tools/browser-ext/setup.py
```

There is intentionally no `chrome.storage.local` override path — that
was removed to keep the workflow paste-free.

## Why a fixed-token localhost default

`BrowserExtRelay` binds to `127.0.0.1` only, so any peer is necessarily
a process running as the same OS user. A per-session token would only
defend against another local process — but that process can already
read chimera's memory (or the storage area, before the storage path
was removed) to recover any non-default token. Token theatre on a
localhost socket adds workflow friction without raising the security
bar.
