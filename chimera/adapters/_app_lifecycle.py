"""Owned-only macOS app cleanup for adapters that launch GUI apps.

Adapters (`macos-app`, `ide-agent`, `open-and-poll`) and some integration
tests launch real applications — opening a repo in Cursor, activating a
desktop AI app. Left unmanaged, every run leaves another window on screen.

This module quits apps **we launched** on teardown, while never touching an
app the operator already had open:

* Before launching, the caller checks :func:`app_is_running`. If the app was
  *not* already running, the caller records its bundle id; on teardown it calls
  :func:`quit_app`. If the app *was* already running, we added (at most) a
  window to the operator's own instance — quitting it could discard their work,
  so we leave it alone.
* ``CHIMERA_KEEP_APPS=1`` disables all quitting (keep windows for debugging),
  mirroring ``CHIMERA_KEEP_ARTIFACTS``.

Both an AppleScript runner backed by the mac-agent and a local ``osascript``
runner are supported, so the same logic serves adapters (which talk to the
agent) and local integration tests.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable

# A runner takes an AppleScript source string and returns its stdout.
ScriptRunner = Callable[[str], str]


def keep_apps_open() -> bool:
    """True when ``CHIMERA_KEEP_APPS=1`` — leave launched windows on screen."""
    return os.environ.get("CHIMERA_KEEP_APPS", "").strip() == "1"


def app_is_running(run_script: ScriptRunner, bundle_id: str) -> bool:
    """Return True if an app with ``bundle_id`` is already running.

    Uses a System Events process query, which does not launch the target.
    Any failure is treated as "not running" (conservative: we'd rather skip a
    quit than risk one).
    """
    try:
        out = run_script(
            'tell application "System Events" to return (exists '
            f'(first application process whose bundle identifier is "{bundle_id}"))'
        )
    except Exception:
        return False
    return "true" in (out or "").strip().lower()


def quit_app(run_script: ScriptRunner, bundle_id: str) -> None:
    """Best-effort quit of the app with ``bundle_id``.

    Honors ``CHIMERA_KEEP_APPS``. Never raises — cleanup must not crash a
    teardown path.
    """
    if keep_apps_open():
        return
    try:
        run_script(f'tell application id "{bundle_id}" to quit')
    except Exception:
        pass


def local_osascript(script: str) -> str:
    """Run an AppleScript via the local ``osascript`` binary, returning stdout.

    For integration tests that launch apps directly on the host (no mac-agent).
    """
    res = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=15,
    )
    return res.stdout


def client_runner(client) -> ScriptRunner:
    """Adapt a ``MacAgentClient`` into a :data:`ScriptRunner`."""

    def run(script: str) -> str:
        return client.run_applescript(script, timeout_seconds=10).stdout

    return run
