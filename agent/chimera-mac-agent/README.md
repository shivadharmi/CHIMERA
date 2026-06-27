# chimera-mac-agent

A macOS native agent (Swift) that uses the Accessibility API to observe
and drive GUI apps like Cursor, Claude Code, Windsurf, and Claude Desktop.
Communicates with the Python core over gRPC.

> ⚠️ **Dual-use.** This agent injects keystrokes, captures the screen, and
> drives arbitrary applications via the Accessibility API — it can act as
> the user at the keyboard. Run it **only** on machines you own or are
> explicitly authorized to test. Unauthorized use may violate computer-misuse
> and wiretapping law. See the repository [`SECURITY.md`](../../SECURITY.md).

Capabilities:
  * Accessibility tree snapshots of the target app.
  * Screen capture (for evidence).
  * AppleScript bridge for scripting apps with scripting dictionaries.
  * File-system watcher for detecting exfil patterns like `~/.zshenv`
    modification.

## gRPC interface

The wire-format contract lives at the repo root under `proto/`:

  * `proto/common.proto`       — Health, Capability enum, AgentError.
  * `proto/mac_agent.proto`    — MacAgent service.
  * `proto/browser_ext.proto`  — BrowserExt service (companion agent).

These are stable wire formats. Any breaking change bumps the package
version (e.g., `chimera.mac_agent.v2`).

## Building

`Package.swift` defines the build. Generated Swift stubs live under
`Sources/ChimeraMacAgent/Generated/` (six files, grpc-swift v2) so a
plain `swift build` does not require a local `protoc` install.

To regenerate from source after editing a `.proto`:

```bash
brew install protobuf grpc-swift swift-protobuf
bash tools/proto/regen.sh
```

`regen.sh` auto-detects the Swift toolchain and handles both grpc-swift
v1 (`protoc-gen-grpc-swift`) and v2 (`protoc-gen-grpc-swift-2`); the
current Homebrew formula installs v2. If the plugins are absent only
the Python stubs regenerate and a hint is printed.

## Code signing

Unsigned binaries struggle on recent macOS. The build script
(`tools/mac-agent/build.sh`) signs the agent ad-hoc by default; set
`CHIMERA_SIGN_IDENTITY` to a Developer-ID identity if you want TCC
grants to survive across rebuilds.

## Recommended: install as a per-user LaunchAgent

The default Python flow (`MacAgentClient.autostart`) spawns the agent
as a child of the harness via `subprocess.Popen`. When the agent
calls Accessibility APIs from that context, macOS's TCC walks the
parent chain and attributes the request to the *responsible parent
process* — usually whichever terminal or IDE launched Python
(Terminal, iTerm, VS Code's integrated terminal, Cursor's integrated
terminal, …). The grant lives on that parent, not on the agent, so
switching launching contexts triggers a fresh prompt every time.

Running the agent under launchd makes it its own responsible process.
The Accessibility grant then anchors to the .app's bundle ID
(`com.bogalassr.chimera.macagent`) and persists across reboots,
terminals, and Python harness sessions.

**Install:**

```bash
bash tools/mac-agent/install-launchagent.sh --build
```

This builds the agent (if `--build` is passed), copies the signed
.app to `~/Library/Application Support/Chimera/ChimeraMacAgent.app`,
generates a per-user bearer token, renders the LaunchAgent plist into
`~/Library/LaunchAgents/com.bogalassr.chimera.macagent.plist`, and
loads it via `launchctl bootstrap gui/$(id -u)`.

The first time you run after install, grant Accessibility once:

> System Settings → Privacy & Security → Accessibility → "+" →
> drag in `~/Library/Application Support/Chimera/ChimeraMacAgent.app`
> → toggle on.

Pair with `CHIMERA_SIGN_IDENTITY` (Developer-ID or a self-signed
Keychain code-signing cert) so rebuilds don't change the cdhash and
invalidate the grant.

**Status / uninstall:**

```bash
bash tools/mac-agent/install-launchagent.sh --status
bash tools/mac-agent/install-launchagent.sh --uninstall
```

**How the Python client picks it up:** production adapters
(`macos_app`, `ide_agent`, `open_and_poll`) call
`MacAgentClient.connect_or_autostart()`, which prefers an installed
LaunchAgent and falls back to spawning a child if none is present.
Tests still use `MacAgentClient.autostart()` directly so each test
gets a fresh isolated process.
