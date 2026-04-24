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
