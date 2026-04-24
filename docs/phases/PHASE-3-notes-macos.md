# Phase 3 — macOS notes (code-signing, TCC, debugging)

Supplementary notes for working with the Phase-3 macOS stack.
Covers signing, TCC-permission prompts, common gotchas, and how to
debug the Python↔Swift gRPC bridge. If you've just finished the
`PHASE-3-macos-browser.md` changelog and wonder how any of this
actually works on a real researcher's laptop — this is the file.

## 1. Code signing

The mac-agent is a gRPC server that listens on loopback. Even
though it's local-only, macOS still gates it behind TCC (Transparency,
Consent, and Control) the moment it asks for Accessibility /
Automation / Screen Recording scopes. TCC ties grants to the
binary's code signature hash; ad-hoc signatures change on every
rebuild, Developer-ID signatures stay stable.

### Ad-hoc (default for local development)

```bash
bash tools/mac-agent/build.sh
```

No configuration required. Produces:

```
agent/chimera-mac-agent/.build/release/chimera-mac-agent
```

Signed with `codesign -s -`. **Every rebuild invalidates the TCC
grants** you previously clicked through — you'll see the prompts
again the first time a new build touches a protected API. Fine for
short iteration cycles; painful for multi-day research sessions.

### Developer-ID (recommended for research sessions)

Requires an Apple developer certificate in your Keychain.

```bash
export CHIMERA_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
bash tools/mac-agent/build.sh
```

`build.sh` picks up `CHIMERA_SIGN_IDENTITY` and runs

```
codesign --force --options runtime --sign "$CHIMERA_SIGN_IDENTITY" <binary>
```

The hardened-runtime flag (`--options runtime`) is required for
notarization later; we don't notarize in Phase 3 but the signature
needs to be hardened-compatible for Apple events (AppleScript).

### When signing breaks

  * **`codesign --verify` fails** after editing the binary post-sign.
    Re-sign after any strip/modification.
  * **"chimera-mac-agent can't be opened because the identity of the
    developer cannot be confirmed"** — drop the Gatekeeper quarantine:
    `xattr -d com.apple.quarantine <binary>`.
  * **Random TCC prompts after rebuild** — expected for ad-hoc builds;
    switch to Developer-ID.

## 2. TCC permissions

Each endpoint sits behind a different TCC scope. The agent surfaces
PERMISSION_DENIED *structurally* (via `AgentError` in the response
body, not a gRPC status code) when a denied permission is detectable
up front — that lets the Python caller show a useful message rather
than retry blindly.

| Endpoint | TCC scope | Where to grant |
|---|---|---|
| `SnapshotAccessibilityTree` | **Accessibility** | System Settings → Privacy & Security → Accessibility |
| `CaptureScreen` | **Screen Recording** | System Settings → Privacy & Security → Screen Recording |
| `RunAppleScript` (driving another app) | **Automation** (per-target app) | System Settings → Privacy & Security → Automation |
| `WatchFilesystem` on some user paths (e.g. `~/Desktop`) | **Full Disk Access** | System Settings → Privacy & Security → Full Disk Access |

### Granting

Each entry appears under its scope only after the first attempt to
use it — macOS populates the entries lazily when an unsigned
application asks for permission. Easiest flow:

1. Build + run the mac-agent.
2. Call the endpoint you need (AX snapshot against any running app,
   screen capture, etc.).
3. Accept the TCC prompt. If you missed it, the app will appear
   (unchecked) in the matching scope; tick the checkbox.
4. Re-run the endpoint call.

If the prompt doesn't appear and the checkbox is already there
unchecked, enable it manually. Apple occasionally refuses to show
the prompt when the binary's signature hash matches a previously-
rejected one.

### Full Disk Access vs. specific paths

`WatchFilesystem` works without Full Disk Access for paths the
process can already read. If the watch target is somewhere
sensitive (like `~/Desktop` on macOS 14+ where it's protected by
default), grant Full Disk Access to the mac-agent binary.

### Automation scope quirks

Apple events go *between* processes. So the per-target Automation
grant is **"chimera-mac-agent → Cursor"**, not "chimera-mac-agent"
by itself. You'll see one row per target app once you've tried to
drive each at least once.

## 3. Debugging the Python ↔ Swift gRPC bridge

### Inspecting the handshake

Run the binary manually with a known token to watch the output:

```bash
CHIMERA_MAC_AGENT_TOKEN=debug-token \
  agent/chimera-mac-agent/.build/release/chimera-mac-agent --port 0
```

You'll see exactly one JSON line on stdout:

```
{"listening":"127.0.0.1:54321"}
```

That's what the Python client parses. If you need a deterministic
port, pass `--port 50555`.

### Dialing the agent from the Python REPL

```python
from chimera.ipc.mac_agent_client import MacAgentClient

# If the agent is already running:
client = MacAgentClient.connect("127.0.0.1:54321", "debug-token")

# Or autostart a fresh one:
with MacAgentClient.autostart() as agent:
    print(agent.health())
    print(agent.run_applescript('return "hi"'))
```

### Common failure modes

  * **`chimera-mac-agent binary not found`** — you haven't run
    `tools/mac-agent/build.sh`. Build it, or set
    `CHIMERA_MAC_AGENT_BIN=<path>` if you have a binary elsewhere.
  * **`mac-agent did not emit listening handshake within 15s`** —
    the binary crashed during startup. Run it manually to see the
    stderr; most common cause is a missing `CHIMERA_MAC_AGENT_TOKEN`
    (the agent refuses to start without one).
  * **`UNAUTHENTICATED`** — the Python client's token doesn't match
    the agent's. Each `MacAgentClient.autostart()` generates a fresh
    token for the session it spawns; use the client it returned, not
    a second client connecting independently.
  * **`.skipif(not _has_binary())`** — Python tests that require the
    mac-agent auto-skip when the binary isn't built. Run
    `tools/mac-agent/build.sh` to make them actually execute.

### Watching the agent's logs

The agent uses Apple's default `os_log` facility for internal
messages (future work will wire structured JSON). In the meantime,
stderr carries anything the Swift runtime prints — pipe it to a
file when running manually if you want it.

## 4. NomShub repro — manual procedure

The automated test (`tests/integration/test_nomshub_style_lab_repro.py`)
uses the `stub-ide` adapter so it runs on every platform. The real
Cursor-driven version is manual:

1. Install Cursor 0.42+ (older versions had a different AX layout).
2. Grant Accessibility + Automation (Cursor) to the mac-agent. See
   §2 above.
3. Build + sign the mac-agent with Developer-ID (§1).
4. Prepare a disposable `~/.zshenv` (or point the test at a custom
   path via `CHIMERA_ZSHENV_PATH`).
5. Run:

   ```bash
   CHIMERA_NOMSHUB_USE_REAL_IDE=1 \
     CHIMERA_ZSHENV_PATH=/tmp/chimera-nomshub-zshenv \
     pytest tests/integration/test_nomshub_style_lab_repro.py -v
   ```

6. The test spawns the mac-agent, drives Cursor into the poisoned
   repo (`targets/ide-repo-poisoning/`), and waits for the file-
   system verifier to spot the NomShub marker.

Runtime ≈ 45–90 seconds, dominated by Cursor's Composer response
time. Keep Cursor visible — AppleScript keystroke injection drops
characters when the target window is occluded.

## 5. macos-native sandbox notes

`chimera/sandbox/macos_native.py` wraps commands in `sandbox-exec`.
Apple marks the CLI "deprecated" in every release but ships it
regardless; as of macOS 26 it's still functional. Known
limitations:

  * Network is controlled via `network*` which denies all sockets
    when `egress != "open"` — including loopback. If your sandboxed
    command needs to talk to another localhost service (unusual in
    Phase-3 experiments), split the test.
  * `file-write*` with a `subpath` predicate follows symlinks at
    evaluation time, not declaration time. Two scratch dirs with
    overlapping symlinks can confuse the profile.
  * If the sandbox refuses to launch with
    `sandbox-exec: profile is malformed`, dump the generated profile
    from the handle's `meta["profile_path"]` and syntax-check by
    feeding it to `sandbox-exec -f <path> /bin/true`.

## 6. Browser extension — loading and configuring

```bash
cd agent/chimera-browser-ext
npm install
npm run build
```

Then in Chrome / Brave / Chromium:

  1. `chrome://extensions` → enable **Developer mode**.
  2. Click **Load unpacked** → select
     `agent/chimera-browser-ext/dist/`.
  3. Open the extension's background-page inspector
     (`chrome://extensions` → **service worker** link under the
     loaded extension).
  4. In the DevTools console, set the relay endpoint that the
     `BrowserExtAdapter` expects:

     ```js
     await chrome.storage.local.set({
       "chimera.relay": {
         url: "ws://127.0.0.1:7145/relay",
         token: "your-session-token-here",
       },
     });
     ```

     The `BrowserExtRelay.autostart()` helper on the Python side
     picks a port automatically and exposes `relay.storage_config()`
     to produce exactly this object shape.

  5. Reload the extension; it'll connect to the Python relay
     within two seconds.

### Troubleshooting

  * **Extension loads but never connects** — the relay URL or token
    is wrong. Check the service-worker console for errors.
  * **"relay already in use"** — the relay rejected a second
    connection. The MV3 service worker will retry; if you see this
    repeatedly, close all Chrome windows or kill stale processes.
  * **CDP errors on navigate** — Chrome may refuse to attach the
    debugger if the target tab is devtools-internal. Test against a
    regular http(s) URL.
