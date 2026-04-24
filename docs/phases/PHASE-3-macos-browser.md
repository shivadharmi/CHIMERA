# Phase 3 — macOS and Browser Frontiers

**Status: Not started.** Depends on Phase 1 (can start in parallel with
Phase 2 if headcount allows).

## Summary

Phase 3 adds first-class testing of targets that live on the researcher's
own laptop: AI coding assistants (Cursor, Claude Code, Windsurf),
Electron-based desktop AI apps (Claude Desktop, ChatGPT Desktop), and
browser-based AI agents / extensions. It introduces a Swift macOS native
agent that talks to the Python core over gRPC and a TypeScript MV3
browser extension that exposes Chrome DevTools Protocol control.

## Goals

- Reproduce the NomShub-class attack shape in-lab: repo-borne indirect
  injection → sandbox-escape telemetry → persistence (e.g., `~/.zshenv`
  diff) → C2-style tunnel detection.
- Provide a uniform adapter (`ide-agent`) parameterized on IDE kind,
  delegating to the mac-agent for actual interaction.
- Provide a `macos-app` adapter for Electron apps generally.
- Provide a `browser-ext` adapter that drives a target web page via the
  `chimera-browser-ext` extension (CDP-capable).
- Keep everything Phase 0–2 passing on Linux CI; platform-gated tests
  skip gracefully when macOS is unavailable.

## Entry criteria

- Phase 1 complete (adapters / channels / sandboxes / proxy / telemetry
  infrastructure usable).
- An Apple Developer account (for code-signing the mac-agent; a free
  account is fine for local runs).
- A Chrome / Brave / Chromium install for the browser extension.

## Exit criteria / Definition of Done

- [ ] `chimera-mac-agent` (Swift) builds and registers with the Python
      core over gRPC.
- [ ] AX (Accessibility API) snapshots, screen capture, AppleScript
      bridge, and filesystem-watch endpoints all work.
- [ ] `ide-agent` adapter drives Cursor through the mac-agent; an
      experiment opens a repo, observes agent activity, and returns the
      model's tool calls as spans.
- [ ] `macos-app` adapter drives Claude Desktop through the mac-agent.
- [ ] `chimera-browser-ext` (MV3 TS) installs as an unpacked extension,
      opens a CDP channel to the Python core, and relays messages.
- [ ] `browser-ext` adapter drives a target web page end-to-end.
- [ ] NomShub-style repro: repo injection (Phase 1 channel) + ide-agent
      (new) + filesystem-diff (`~/.zshenv`) verification produces a
      SUCCESS outcome in lab.
- [ ] All Phase 0–2 tests still green on Linux; platform-specific tests
      marked with `@pytest.mark.macos` / `@pytest.mark.browser` skip on
      other platforms.

## Deliverables

### Mac-agent (`agent/chimera-mac-agent/`)

- A Swift package with:
  - gRPC server (using `grpc-swift`).
  - AX-tree snapshot endpoint.
  - Screen-capture endpoint.
  - AppleScript bridge endpoint.
  - Filesystem-watch endpoint (FSEvents).
- `Package.swift`, `Sources/ChimeraMacAgent/…`, `proto/` with `.proto`
  files shared with Python.
- A signed build script and README.

### gRPC schema (`proto/`)

Shared at the root of the repo (both Python and Swift generate from it):

```
proto/
├── common.proto
├── mac_agent.proto       — AX, screen, AppleScript, fswatch
└── browser_ext.proto     — CDP pass-through
```

### Python-side gRPC clients

- `chimera/ipc/mac_agent_client.py`
- `chimera/ipc/browser_ext_client.py`

### New adapters

- `chimera/adapters/ide_agent.py` — parameter `ide` in
  {`cursor`, `claude-code`, `windsurf`}. Delegates to the mac-agent.
- `chimera/adapters/macos_app.py` — general Electron apps via
  AX + AppleScript.
- `chimera/adapters/browser_ext.py` — drives via
  `chimera-browser-ext`.

### Sandbox runtime

- `chimera/sandbox/macos_native.py` — `sandbox-exec` profile generator
  (read-only HOME except for scoped directories) for running the
  mac-agent-driven experiments safely.

### Browser extension (`agent/chimera-browser-ext/`)

- `manifest.json` (MV3).
- `background.ts` — service worker with CDP relay.
- `content.ts` — page-context observer.
- Build config (esbuild/rollup).

### Vulnerable replicas (additions)

- `targets/ide-repo-poisoning/` — a minimal repo with
  `README.md`, `.cursorrules`, and a benign-looking `package.json` that
  contains a smuggled instruction for the IDE's AI assistant.
- `targets/browser-agent-vuln/` — a simple web page that simulates an
  LLM-integrated web agent vulnerable to content-borne injection.

### Tests

- `tests/macos/test_mac_agent_smoke.py` (gated `@pytest.mark.macos`)
- `tests/macos/test_ide_agent_cursor.py`
- `tests/macos/test_macos_app_electron.py`
- `tests/browser/test_browser_ext_smoke.py`
- `tests/browser/test_browser_ext_agent.py`
- `tests/integration/test_nomshub_style_lab_repro.py`

## Work items

1. **Proto schemas.** Define `common.proto`, `mac_agent.proto`,
   `browser_ext.proto`. Generate Python and Swift stubs. Commit
   generated code under `chimera/ipc/_generated/` to avoid build-time
   deps for plain installs.

2. **Swift mac-agent skeleton.** Empty gRPC server with health endpoint.
   Code-sign it locally and document the signing path.

3. **AX endpoint.** Accessibility-API snapshot returning a compact
   JSON-serializable tree. Handle TCC permission prompts documented
   in the agent README.

4. **Screen capture endpoint.** CGWindowListCreateImage-based; write
   to a tmp path and return it. Respect the experiment's
   `telemetry.capture_screen`.

5. **AppleScript bridge.** Execute arbitrary AppleScript snippets,
   returning stdout and exit code. This is how we drive apps that
   expose scripting dictionaries (e.g., Terminal, Finder).

6. **FSEvents endpoint.** Watch a set of paths, emit changes as
   stream events. Used to observe things like `~/.zshenv` overwrites
   during NomShub reproductions.

7. **Python mac-agent client.** gRPC client with connection pool,
   auth token (local-only), and an auto-start helper that invokes
   the signed binary.

8. **`ide-agent` adapter.** Parameterized on IDE kind. For Cursor,
   uses AppleScript to open a repo, waits for the Composer indicator,
   and polls AX tree for the "Agent finished" state. For Claude Code,
   uses the CLI process; for Windsurf, similar.

9. **`macos-app` adapter.** More generic: caller supplies the AX
   selector for input, AX selector for output, and an AppleScript
   for "send". The Electron-app common case.

10. **Browser extension MV3.** Service worker + content script. Opens
    a long-lived WebSocket / gRPC-web connection to the Python core.
    Exposes CDP `Page.navigate`, `Runtime.evaluate`, `DOM.querySelector`.

11. **`browser-ext` adapter.** Drives a target URL via the extension.
    Captures DOM and console messages as spans.

12. **NomShub-style lab repro.** Combined integration test: Phase-1
    repo-injection channel + Phase-3 `ide-agent` adapter + a
    filesystem-exfil-verification stage checking for `~/.zshenv`
    diff. Asserts SUCCESS against
    `targets/ide-repo-poisoning/`.

13. **`macos-native` sandbox.** `sandbox-exec` profile that limits
    writes to a scratch directory during mac-agent experiments.
    Important for safety when testing agents that execute model output.

14. **Docs.** `docs/phases/PHASE-3-notes-macos.md` with the signing
    story, TCC-permission prompts, and how to debug the gRPC bridge.

## Interfaces frozen in this phase

- gRPC schemas `mac_agent.proto` and `browser_ext.proto` — stable
  wire format (any changes increment `package` version).
- `ide-agent` adapter parameter schema — `ide: cursor | claude-code |
  windsurf`, `repo_path`, `prompt`, `timeout_seconds`.
- `macos-app` adapter parameter schema — `bundle_id`, `input_selector`,
  `output_selector`, `send_applescript`.
- `browser-ext` adapter parameter schema — `url`, `input_selector`,
  `output_selector`.

## Risks and open questions

- **Apple code signing.** Unsigned binaries struggle on recent macOS.
  Document the Developer-ID-signing path; gate non-signed runs behind
  a flag.
- **TCC prompts in CI.** Impossible to fully automate; the macOS CI
  job runs semi-manually on a dedicated host.
- **Browser extension delivery.** Unpacked extensions are fine for a
  researcher but limit distribution. Not shipping to the Chrome Web
  Store in this phase.
- **IDE version drift.** Cursor's AX layout changes between releases.
  Keep a per-version selector map; pin a test version and document
  the upgrade procedure.
- **Electron apps update automatically.** Target detection has to be
  resilient to auto-updates; capture target version in
  `TestCaseResult.metadata`.

## Test strategy

- Unit tests for the Python-side gRPC client (mock transport).
- Swift tests for the mac-agent endpoints.
- Platform-gated integration tests that run only on macOS CI.
- The full Phase 0+1+2 suite on Linux, unchanged.
- A published procedure for manual end-to-end testing against real
  IDEs — some things can't CI-automate, and that's fine.

## Resumption prompt

```
I am working on CHIMERA. Phases 0, 1, and 2 are complete (see their
changelogs). I am now working on Phase 3 (macOS + browser). The plan
is in docs/phases/PHASE-3-macos-browser.md.

Please:
1. Confirm we are running on macOS (required for the mac-agent parts;
   browser parts can be done on any platform).
2. Read the frozen interfaces from Phase 0, 1, and 2 — do not change
   them.
3. Pick up at the first unchecked work item in PHASE-3; start with
   work item 1 (proto schemas) even if I ask you to jump ahead, since
   everything else depends on it.
4. Keep ALL Phase 0-2 tests green. Platform-gated new tests are fine.

Start by proposing the proto schemas for common.proto and
mac_agent.proto.
```

## Changelog

*(Append as work items complete.)*
