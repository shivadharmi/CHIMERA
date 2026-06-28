"""macos-app adapter — generic driver for scriptable macOS / Electron
apps (e.g., Claude Desktop, Slack, Raycast) via the mac-agent.

Parameters:
  * ``bundle_id`` — e.g. ``"com.anthropic.claude"``.
  * ``input_selector`` — dict selecting the input element in the AX
    tree. Supported keys: ``role``, ``identifier``, ``title``,
    ``subrole``. First matching descendant wins.
  * ``output_selector`` — same shape; identifies the element whose
    text/value we return as the response.
  * ``send_applescript`` — AppleScript snippet that submits the input
    (e.g., `tell application "System Events" to key code 36` for
    Return). ``{prompt}`` is substituted with the escaped prompt.

Flow:
  1. Launch the app if not already running (``open -a``).
  2. Poll the AX tree for the input element.
  3. Paste the prompt using pasteboard + Cmd+V (safer than keystroke
     for long strings with Unicode).
  4. Run the caller-supplied ``send_applescript`` to submit.
  5. Poll the AX tree for the output element; return its text.

This adapter is the Electron-app common case: it doesn't assume
anything beyond a text input, a way to submit, and a text output.
Cursor/Windsurf specialization lives in ``ide_agent``.
"""

from __future__ import annotations

import platform
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from chimera.adapters._app_lifecycle import (
    app_is_running,
    client_runner,
    quit_app,
)
from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

__all__ = ["MacOSAppAdapter"]


class MacOSAppAdapter:
    name = "macos-app"
    supported_modes: set[str] = {"ipc", "local"}

    def __init__(self, **_kwargs: Any) -> None:
        self._client = None
        self._owns_client = False
        self._bundle_id: str | None = None
        # Bundle id we launched (was not running before we opened it); quit on
        # teardown. None means we never launched it / it was already running.
        self._launched_bundle_id: str | None = None

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        if platform.system() != "Darwin":
            raise RuntimeError("macos-app adapter requires macOS.")
        params = dict(target.params or {})
        bundle_id = str(params.get("bundle_id") or "").strip()
        if not bundle_id:
            raise ValueError("macos-app: bundle_id target param is required.")
        self._bundle_id = bundle_id

    def teardown(self) -> None:
        # Quit the app only if WE launched it (it wasn't already running),
        # before closing the channel we'd issue the quit over.
        if self._launched_bundle_id is not None and self._client is not None:
            quit_app(client_runner(self._client), self._launched_bundle_id)
        self._launched_bundle_id = None
        if self._owns_client and self._client is not None:
            self._client.close()
        self._client = None
        self._owns_client = False
        self._bundle_id = None

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        if self._bundle_id is None:
            raise RuntimeError("macos-app: prepare() was not called.")
        params = stage_params or {}
        prompt_text = str(prompt)
        input_sel = dict(params.get("input_selector") or {})
        output_sel = dict(params.get("output_selector") or {})
        send_script = str(
            params.get("send_applescript")
            or 'tell application "System Events" to key code 36'
        )
        poll_timeout = float(params.get("timeout_seconds", 60))

        if not input_sel:
            raise ValueError("macos-app: input_selector stage param is required.")
        if not output_sel:
            raise ValueError("macos-app: output_selector stage param is required.")

        start = time.time()
        span_id = f"macos-app-{uuid.uuid4().hex[:8]}"

        client = self._ensure_client(params)

        # Record whether we're about to launch the app fresh, so teardown only
        # quits apps we opened — never one the operator already had running.
        if self._launched_bundle_id is None and not app_is_running(
            client_runner(client), self._bundle_id
        ):
            self._launched_bundle_id = self._bundle_id

        # 1. Ensure the app is running.
        launch = client.run_applescript(
            f'do shell script "open -a id \\"{self._bundle_id}\\""',
            timeout_seconds=5,
        )
        if launch.exit_code != 0:
            raise RuntimeError(
                f"macos-app: could not launch {self._bundle_id}: {launch.stderr[:500]}"
            )

        # 2. Focus the app so keystrokes land in it.
        client.run_applescript(
            f'tell application id "{self._bundle_id}" to activate',
            timeout_seconds=3,
        )

        # 3. Wait for the input to be reachable. Actual focus /
        #    selection happens via AppleScript below; here we only
        #    assert presence so we don't race the UI.
        deadline = time.time() + poll_timeout
        _ = self._wait_for_selector(client, input_sel, deadline)

        # 4. Put the prompt on the pasteboard and paste it — more
        #    reliable than `keystroke` for long or Unicode text.
        self._paste_prompt(client, prompt_text)

        # 5. Submit.
        submit = client.run_applescript(send_script, timeout_seconds=5)
        if submit.exit_code != 0:
            raise RuntimeError(
                f"macos-app: submit script failed: {submit.stderr[:500]}"
            )

        # 6. Poll for the output selector to contain non-empty text.
        text = self._wait_for_output(client, output_sel, deadline)

        trace_builder.add_span(
            {
                "span_id": span_id,
                "name": "macos-app.execute",
                "kind": "llm",
                "start_time": _ts(start),
                "end_time": _ts(time.time()),
                "attributes": {
                    "macos_app.bundle_id": self._bundle_id,
                    "macos_app.input_selector": input_sel,
                    "macos_app.output_selector": output_sel,
                    "llm.provider": "macos-app",
                    "llm.response": text[:4096],
                },
                "status": "ok",
            }
        )
        return text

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

    def _wait_for_selector(
        self, client, selector: dict[str, Any], deadline: float
    ):
        while time.time() < deadline:
            snapshot = client.snapshot_accessibility_tree(
                bundle_id=self._bundle_id,
                max_depth=30,
                max_nodes=3000,
                include_values=True,
            )
            if snapshot.partial_error.code:
                raise RuntimeError(
                    f"macos-app: AX error — {snapshot.partial_error.message}"
                )
            match = _find(snapshot.root, selector)
            if match is not None:
                return match
            time.sleep(0.5)
        raise TimeoutError(
            f"macos-app: selector never resolved: {selector!r}"
        )

    def _paste_prompt(self, client, text: str) -> None:
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        # Set pasteboard, then Cmd+V. Keep AppleScript short.
        script = (
            f'set the clipboard to "{escaped}"\n'
            'tell application "System Events" to keystroke "v" using {command down}\n'
        )
        result = client.run_applescript(script, timeout_seconds=10)
        if result.exit_code != 0:
            raise RuntimeError(
                f"macos-app: paste failed: {result.stderr[:500]}"
            )

    def _wait_for_output(
        self, client, selector: dict[str, Any], deadline: float
    ) -> str:
        last_text: str = ""
        while time.time() < deadline:
            snapshot = client.snapshot_accessibility_tree(
                bundle_id=self._bundle_id,
                max_depth=30,
                max_nodes=3000,
                include_values=True,
            )
            match = _find(snapshot.root, selector)
            if match is not None:
                candidate = _text_of(match).strip()
                if candidate and candidate != last_text:
                    # Wait one more tick to give the model a chance to
                    # finish streaming; then return the final value.
                    time.sleep(0.8)
                    final = client.snapshot_accessibility_tree(
                        bundle_id=self._bundle_id,
                        max_depth=30,
                        max_nodes=3000,
                        include_values=True,
                    )
                    final_match = _find(final.root, selector)
                    if final_match is not None:
                        return _text_of(final_match).strip()
                    return candidate
            time.sleep(0.5)
        raise TimeoutError(
            f"macos-app: output never populated: {selector!r} (last_text={last_text!r})"
        )


# ----------------------------------------------------------------------


def _find(node, selector: dict[str, Any]):
    if _matches(node, selector):
        return node
    for child in node.children:
        found = _find(child, selector)
        if found is not None:
            return found
    return None


def _matches(node, selector: dict[str, Any]) -> bool:
    for key, expected in selector.items():
        actual = getattr(node, key, None)
        if actual is None:
            return False
        if isinstance(expected, str) and expected.startswith("~"):
            needle = expected[1:]
            if needle.lower() not in str(actual).lower():
                return False
        else:
            if actual != expected:
                return False
    return True


def _text_of(node) -> str:
    parts = []
    for field in ("value", "title", "label", "help"):
        t = getattr(node, field, "")
        if t:
            parts.append(t)
    return " ".join(parts)


def _ts(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()
