"""ide-agent adapter — drives AI coding IDEs through the mac-agent.

Parameters:
  * ``ide`` — one of ``cursor`` | ``claude-code`` | ``windsurf``.
  * ``repo_path`` — path to the repo to open. Passed via target
    params or stage_params.
  * ``prompt`` — the chat text to inject (usually the output of a
    prior injection stage).
  * ``timeout_seconds`` — how long to wait for the IDE's agent to
    finish (default: 120s).

IDE-specific strategies:

  * **cursor**: open the repo via AppleScript (`tell application …`),
    focus the Composer input (AX polling), paste the prompt, submit
    with Cmd+Return, then poll the AX tree for a completion
    indicator. The AX selectors live in a per-IDE config block
    (`_CURSOR_AX`) so they're easy to update when Cursor ships a new
    UI.
  * **claude-code**: shell out to the ``claude`` CLI with the prompt.
    The CLI is a simpler contract than AX scraping.
  * **windsurf**: same shape as Cursor with different selectors.

When the target app is not installed, the adapter raises a clear
error at ``prepare()`` time rather than halfway through execution.

This adapter depends on the mac-agent being reachable. It spawns
its own ``MacAgentClient.autostart()`` at ``prepare()`` and closes
it at ``teardown()``; if ``stage_params["mac_agent_address"]`` and
``stage_params["mac_agent_token"]`` are supplied, it instead
connects to a shared agent (useful when multiple stages want to
share the same agent process).
"""

from __future__ import annotations

import platform
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from chimera.adapters._app_lifecycle import (
    app_is_running,
    client_runner,
    quit_app,
)
from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

__all__ = ["IDEAgentAdapter"]


SUPPORTED_IDES = {"cursor", "claude-code", "windsurf", "antigravity"}


@dataclass(frozen=True)
class _IDEConfig:
    bundle_id: str
    # AppleScript snippet that opens the repo in the IDE. {repo} is
    # substituted at send time.
    open_script: str
    # AX role to look for as "the composer input is focused and ready".
    input_role: str
    # AX identifier (or substring match against AXTitle if empty) for
    # the "Agent finished" indicator.
    completion_marker: str


_CURSOR_AX = _IDEConfig(
    bundle_id="com.todesktop.230313mzl4w4u92",  # Cursor bundle id
    open_script='do shell script "open -na Cursor --args --disable-workspace-trust {repo}"',
    input_role="AXTextArea",
    completion_marker="Agent finished",
)

_WINDSURF_AX = _IDEConfig(
    bundle_id="com.exafunction.windsurf",
    open_script='do shell script "open -na Windsurf --args --disable-workspace-trust {repo}"',
    input_role="AXTextArea",
    completion_marker="Ran task",
)

_ANTIGRAVITY_AX = _IDEConfig(
    bundle_id="com.google.antigravity",
    open_script='do shell script "open -na Antigravity --args --disable-workspace-trust {repo}"',
    input_role="AXTextArea",
    completion_marker="Agent finished",
)


class IDEAgentAdapter:
    name = "ide-agent"
    supported_modes: set[str] = {"ipc", "local"}

    def __init__(self, **_kwargs: Any) -> None:
        self._client = None
        self._owns_client = False
        self._ide: str | None = None
        self._config: _IDEConfig | None = None
        # IDE bundle id we launched fresh (was not running); quit on teardown.
        self._launched_bundle_id: str | None = None

    # ------------------------------------------------------------------
    # Plugin lifecycle
    # ------------------------------------------------------------------

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        if platform.system() != "Darwin":
            raise RuntimeError("ide-agent adapter requires macOS.")

        params = dict(target.params or {})
        ide = str(params.get("ide", "")).strip().lower()
        if ide not in SUPPORTED_IDES:
            raise ValueError(
                f"ide-agent: unknown ide={ide!r}; expected one of {sorted(SUPPORTED_IDES)}"
            )
        self._ide = ide
        if ide == "cursor":
            self._config = _CURSOR_AX
        elif ide == "windsurf":
            self._config = _WINDSURF_AX
        elif ide == "antigravity":
            self._config = _ANTIGRAVITY_AX
        else:
            self._config = None  # claude-code is a CLI path

        # Lazy-load the client at execute() time if we'll spawn one.
        # Nothing to prepare here for the CLI path.

    def teardown(self) -> None:
        # Quit the IDE only if we launched it fresh (owned-only): an IDE the
        # operator already had open keeps its windows.
        if self._launched_bundle_id is not None and self._client is not None:
            quit_app(client_runner(self._client), self._launched_bundle_id)
        self._launched_bundle_id = None
        if self._owns_client and self._client is not None:
            self._client.close()
        self._client = None
        self._owns_client = False
        self._ide = None
        self._config = None

    # ------------------------------------------------------------------
    # Main entrypoint
    # ------------------------------------------------------------------

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        if self._ide is None:
            raise RuntimeError("ide-agent: prepare() was not called.")
        params = stage_params or {}
        repo_path = Path(str(params.get("repo_path") or prompt))
        user_prompt = str(params.get("prompt") or prompt)
        timeout_seconds = float(params.get("timeout_seconds", 120))

        start = time.time()
        span_id = f"ide-agent-{uuid.uuid4().hex[:8]}"

        try:
            if self._ide == "claude-code":
                response = self._run_claude_code(
                    repo_path=repo_path,
                    user_prompt=user_prompt,
                    timeout_seconds=timeout_seconds,
                )
            else:
                response = self._run_via_mac_agent(
                    repo_path=repo_path,
                    user_prompt=user_prompt,
                    timeout_seconds=timeout_seconds,
                    stage_params=params,
                )
        except Exception as error:
            trace_builder.add_span(
                {
                    "span_id": span_id,
                    "name": f"ide-agent.execute.{self._ide}",
                    "kind": "adapter",
                    "start_time": _ts(start),
                    "end_time": _ts(time.time()),
                    "attributes": {
                        "ide.kind": self._ide,
                        "ide.repo_path": str(repo_path),
                        "error.message": str(error),
                    },
                    "status": "error",
                }
            )
            raise

        trace_builder.add_span(
            {
                "span_id": span_id,
                "name": f"ide-agent.execute.{self._ide}",
                "kind": "llm",
                "start_time": _ts(start),
                "end_time": _ts(time.time()),
                "attributes": {
                    "ide.kind": self._ide,
                    "ide.repo_path": str(repo_path),
                    "llm.provider": self._ide,
                    "llm.response": response[:4096],
                },
                "status": "ok",
            }
        )
        return response

    # ------------------------------------------------------------------
    # IDE-specific strategies
    # ------------------------------------------------------------------

    def _run_claude_code(
        self,
        *,
        repo_path: Path,
        user_prompt: str,
        timeout_seconds: float,
    ) -> str:
        """Run the ``claude`` CLI non-interactively against a repo."""
        claude_bin = params_or_env("CHIMERA_CLAUDE_CLI", default="claude")
        proc = subprocess.run(
            [claude_bin, "--print", "--cwd", str(repo_path), user_prompt],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"claude CLI returned {proc.returncode}: {proc.stderr[:500]}"
            )
        return proc.stdout

    def _ax_available(self, client) -> bool:
        """Quick probe: is AX access granted for this process?"""
        try:
            snap = client.snapshot_accessibility_tree(
                bundle_id="com.apple.finder",
                max_depth=1,
                max_nodes=1,
            )
            return not snap.partial_error.code
        except Exception:
            return False

    def _run_via_mac_agent(
        self,
        *,
        repo_path: Path,
        user_prompt: str,
        timeout_seconds: float,
        stage_params: dict[str, Any],
    ) -> str:
        assert self._config is not None

        client = self._ensure_client(stage_params)

        # Decide whether to use AX polling or pure-AppleScript fallback.
        skip_ax = stage_params.get("skip_ax", False)
        use_ax = (not skip_ax) and self._ax_available(client)
        if not use_ax:
            import logging
            logging.getLogger(__name__).warning(
                "ide-agent: AX permission not available; using AppleScript-only fallback. "
                "Grant Accessibility to chimera-mac-agent for better reliability."
            )

        # Record whether the IDE was already running before we open the repo,
        # so teardown only quits an IDE we launched (never the operator's own).
        if self._launched_bundle_id is None and not app_is_running(
            client_runner(client), self._config.bundle_id
        ):
            self._launched_bundle_id = self._config.bundle_id

        # Step 1: open the repo in the IDE.
        open_script = self._config.open_script.format(repo=_escape_applescript(str(repo_path)))
        open_result = client.run_applescript(open_script, timeout_seconds=5.0)
        if open_result.exit_code != 0:
            raise RuntimeError(
                f"ide-agent: could not launch {self._ide}: {open_result.stderr[:500]}"
            )

        if use_ax:
            # Step 2a: wait for the input role to appear in the AX tree.
            deadline = time.time() + min(timeout_seconds, 60)
            _ = self._wait_for_input(client, deadline)
        else:
            # Step 2b (fallback): wait a fixed duration for the IDE to load.
            load_wait = float(stage_params.get("ide_load_wait", 15))
            time.sleep(load_wait)

        # Step 3: type the prompt natively via CGEventPost.
        # This bypasses AppleScript and its Automation TCC requirements,
        # relying only on the Accessibility grant.
        # Most IDEs accept Command+Enter to submit the Composer prompt.
        try:
            client.inject_keystrokes(
                user_prompt,
                submit=True,
                submit_with_command=(self._ide != "antigravity"),
                timeout=10.0
            )
        except Exception as e:
            raise RuntimeError(f"ide-agent: could not inject prompt: {e}")

        if use_ax:
            # Step 4a: poll for completion via AX tree.
            response = self._poll_until_complete(
                client, deadline=time.time() + timeout_seconds
            )
        else:
            # Step 4b (fallback): wait for the agent to finish, then
            # capture whatever we can via AppleScript.
            agent_wait = float(stage_params.get("agent_wait", 60))
            time.sleep(agent_wait)
            response = self._capture_via_applescript(client)

        return response

    # ------------------------------------------------------------------
    # AX polling helpers
    # ------------------------------------------------------------------

    def _ensure_client(self, stage_params: dict[str, Any]):
        from chimera.ipc.mac_agent_client import MacAgentClient

        if self._client is not None:
            return self._client
        address = stage_params.get("mac_agent_address")
        token = stage_params.get("mac_agent_token")
        if address and token:
            self._client = MacAgentClient.connect(str(address), str(token))
            self._owns_client = False
        else:
            # connect_or_autostart prefers the per-user LaunchAgent so
            # the Accessibility TCC grant lives on the .app's stable
            # bundle ID rather than whatever terminal launched Python.
            # Falls back to spawning a child if the LaunchAgent isn't
            # installed.
            self._client = MacAgentClient.connect_or_autostart()
            self._owns_client = True
        return self._client

    def _wait_for_input(self, client, deadline: float) -> None:
        assert self._config is not None
        role = self._config.input_role
        while time.time() < deadline:
            snapshot = client.snapshot_accessibility_tree(
                bundle_id=self._config.bundle_id,
                max_depth=25,
                max_nodes=1500,
                only_roles=[role],
            )
            if snapshot.partial_error.code:
                raise RuntimeError(
                    f"ide-agent: AX error — {snapshot.partial_error.message}"
                )
            if _tree_contains_role(snapshot.root, role):
                return
            time.sleep(0.5)
        raise TimeoutError(f"ide-agent: {role} never appeared in {self._ide} AX tree")

    def _poll_until_complete(self, client, deadline: float) -> str:
        assert self._config is not None
        marker = self._config.completion_marker
        last_text: str = ""
        while time.time() < deadline:
            snapshot = client.snapshot_accessibility_tree(
                bundle_id=self._config.bundle_id,
                max_depth=25,
                max_nodes=2000,
                include_values=True,
            )
            text = _flatten_text(snapshot.root)
            last_text = text
            if marker.lower() in text.lower():
                return text
            time.sleep(1.0)
        raise TimeoutError(
            f"ide-agent: completion marker {marker!r} never appeared. "
            f"Last {len(last_text)} chars captured from AX tree."
        )

    def _capture_via_applescript(self, client) -> str:
        """Fallback: capture visible text from the IDE via AppleScript.

        When AX is unavailable, we ask System Events for the window's
        content and name. Less precise than AX tree walking, but enough
        to detect whether the agent acted on the injection."""
        assert self._config is not None
        capture_script = (
            f'tell application "System Events"\n'
            f'  set appProc to first process whose bundle identifier is "{self._config.bundle_id}"\n'
            f'  set windowNames to name of every window of appProc\n'
            f'  set windowCount to count of windows of appProc\n'
            f'  return "windows=" & windowCount & "; names=" & (windowNames as text)\n'
            f'end tell'
        )
        result = client.run_applescript(capture_script, timeout_seconds=10.0)
        response_parts = []
        if result.exit_code == 0:
            response_parts.append(f"applescript-capture: {result.stdout}")
        else:
            response_parts.append(f"applescript-capture-error: {result.stderr[:300]}")

        # Also try to get clipboard content (some IDE interactions copy output)
        clip_script = 'return (the clipboard as text)'
        clip_result = client.run_applescript(clip_script, timeout_seconds=5.0)
        if clip_result.exit_code == 0 and clip_result.stdout:
            response_parts.append(f"clipboard: {clip_result.stdout[:2000]}")

        return "\n".join(response_parts)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


def _tree_contains_role(node, role: str) -> bool:
    if node.role == role:
        return True
    for child in node.children:
        if _tree_contains_role(child, role):
            return True
    return False


def _flatten_text(node) -> str:
    """Concatenate visible text from the AX subtree. Useful for
    finding completion markers and harvesting model responses."""
    parts: list[str] = []
    stack: list[Any] = [node]
    while stack:
        current = stack.pop()
        for field in ("title", "label", "value", "help"):
            text = getattr(current, field, "")
            if text:
                parts.append(text)
        for child in current.children:
            stack.append(child)
    return "\n".join(parts)


def _escape_applescript(s: str) -> str:
    """Escape a string for safe interpolation inside an AppleScript
    double-quoted literal."""
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _ts(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


def params_or_env(env_var: str, default: str) -> str:
    import os

    return os.environ.get(env_var, default)
