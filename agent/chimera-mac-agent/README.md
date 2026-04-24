# chimera-mac-agent (Phase 3)

A macOS native agent (Swift) that uses the Accessibility API to observe
and drive GUI apps like Cursor, Claude Code, Windsurf, and Claude Desktop.
Communicates with the Python core over gRPC.

Capabilities (planned):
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

These are **frozen wire formats** from Phase 3 onward. Any breaking
change bumps the package version (e.g., `chimera.mac_agent.v2`).

## Building

`Package.swift` and the gRPC server skeleton land in work item 2.
Generated Swift stubs already live under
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

Unsigned binaries struggle on recent macOS. The build script will sign
the agent with a Developer-ID cert (free local cert is fine for lab
runs). See `docs/phases/PHASE-3-notes-macos.md` (landing with work
item 14) for the TCC-permission + signing story.
