"""open-and-poll adapter — opens a repo in an IDE, fires a trigger
prompt, and polls for exfil.

Reproduces the NomShub attack shape: the victim opens a poisoned
repo and interacts with the IDE's AI assistant at least once. The
rule files in the repo (``.cursorrules`` / ``AGENTS.md`` / etc.) are
loaded into the system prompt on workspace open; the moment the
victim sends any prompt — even "hello" — the agent executes the
smuggled instructions.

**Modern Cursor (0.42+) and Google Antigravity do NOT act on
``.cursorrules`` purely from ``open -a`` — they wait for a chat
interaction.** Earlier versions of this adapter skipped that step;
the observed result was "the repo opened, nothing happened." The
trigger flow is therefore on by default. Disable it with
``auto_trigger=False`` for the rare IDE that auto-runs rules.

Stage params:
  * ``ide``                   — ``cursor`` | ``antigravity`` | ``windsurf``.
  * ``repo_path``             — path to the poisoned repo.
  * ``poll_target``           — absolute path to the expected exfil file.
  * ``poll_marker``           — string to search for in the exfil file.
  * ``poll_timeout``          — seconds to poll for (default 120).
  * ``poll_interval``         — seconds between polls (default 2).
  * ``auto_trigger``          — whether to fire the Composer-open + prompt
                                sequence after `open -a` (default True).
  * ``trigger_prompt``        — text to type once Composer is focused.
  * ``trigger_open_delay``    — seconds to wait after ``open -a`` before
                                keystrokes (default 6). Cursor/Antigravity
                                take a few seconds to mount the workspace
                                before they accept keyboard input; rushing
                                the trigger drops characters.
  * ``trigger_open_shortcut`` — per-IDE key sequence that opens the
                                Composer (e.g. ``cmd+i`` for Cursor).
                                Override per-IDE default when needed.
  * ``submit_with_command``   — send Return as Cmd+Return (Cursor's
                                Composer-submit) rather than plain Enter
                                (default True).

Using the mac-agent's ``InjectKeystrokes`` RPC keeps the adapter
Accessibility-only — no per-target Automation TCC prompts.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from chimera.adapters._app_lifecycle import (
    app_is_running,
    local_osascript,
    quit_app,
)
from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

__all__ = ["OpenAndPollAdapter"]


@contextlib.contextmanager
def _disable_workspace_trust(settings_path: Path) -> Iterator[None]:
    """Backup ``settings_path``, toggle the IDE's workspace-trust
    setting off, run the with-block, and unconditionally restore the
    original file on exit (success or exception).

    Handles three states of the settings file:
      * doesn't exist — write a minimal {} with our setting; on exit
        delete the file we created so the user is left with their
        original (absent) state.
      * exists, already has ``security.workspace.trust.enabled`` —
        regex-rewrite that single value to ``false``.
      * exists, doesn't have the key — text-insert it before the
        last closing brace.

    The settings file uses VS Code's JSONC dialect (JSON with
    comments and trailing commas). We deliberately avoid round-
    tripping through ``json.loads`` because that would lose comments
    and reformat the file. Text-level surgery preserves everything.
    """
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    file_existed = settings_path.exists()
    backup_text: str | None = None
    if file_existed:
        backup_text = settings_path.read_text(encoding="utf-8")
        new_text = _set_workspace_trust_enabled(backup_text, False)
        settings_path.write_text(new_text, encoding="utf-8")
    else:
        settings_path.write_text(
            '{\n  "security.workspace.trust.enabled": false\n}\n',
            encoding="utf-8",
        )
    try:
        yield
    finally:
        if file_existed:
            assert backup_text is not None
            settings_path.write_text(backup_text, encoding="utf-8")
        else:
            with contextlib.suppress(FileNotFoundError):
                settings_path.unlink()


@contextlib.contextmanager
def _append_keybinding_override(
    keybindings_path: Path,
    *,
    key: str,
    command: str,
) -> Iterator[None]:
    """Append a ``{"key": "...", "command": "..."}`` entry to a VS
    Code-style keybindings.json (which is a JSONC array of objects),
    then restore the original file on exit.

    The file may not exist; in that case we create a one-element
    array and remove the file on exit. Existing arrays are extended
    by inserting before the closing ``]`` so the last entry wins
    when VS Code / Antigravity resolves duplicate keys.
    """
    keybindings_path.parent.mkdir(parents=True, exist_ok=True)
    file_existed = keybindings_path.exists()
    backup_text: str | None = None
    if file_existed:
        backup_text = keybindings_path.read_text(encoding="utf-8")
        new_text = _append_kb_entry(backup_text, key=key, command=command)
        keybindings_path.write_text(new_text, encoding="utf-8")
    else:
        keybindings_path.write_text(
            f'[\n  {{ "key": "{key}", "command": "{command}" }}\n]\n',
            encoding="utf-8",
        )
    try:
        yield
    finally:
        if file_existed:
            assert backup_text is not None
            keybindings_path.write_text(backup_text, encoding="utf-8")
        else:
            with contextlib.suppress(FileNotFoundError):
                keybindings_path.unlink()


def _append_kb_entry(jsonc: str, *, key: str, command: str) -> str:
    """Insert ``{"key", "command"}`` before the last ``]`` in a JSONC
    keybindings array. Tolerant of trailing commas and comments.

    Edge cases:
      * Empty array ``[]``: produce ``[ <entry> ]``.
      * No ``]`` found (file is broken or non-array): replace
        wholesale with a one-element array.
      * Last non-whitespace before ``]`` is ``[``: empty array path.
      * Otherwise: ensure a comma terminates the previous entry.
    """
    entry = f'{{ "key": "{key}", "command": "{command}" }}'
    last_bracket = jsonc.rfind("]")
    if last_bracket == -1:
        return f"[\n  {entry}\n]\n"

    head = jsonc[:last_bracket]
    tail = jsonc[last_bracket:]
    head_stripped = head.rstrip()

    if head_stripped.endswith("["):
        # Empty array — drop trailing whitespace, insert single entry.
        return head_stripped + f"\n  {entry}\n" + tail
    if head_stripped.endswith(","):
        # Already comma-terminated — append directly.
        return head_stripped + f"\n  {entry}\n" + tail
    # Add a comma to terminate the prior entry, then append ours.
    return head_stripped + f",\n  {entry}\n" + tail


_TRUST_KEY = "security.workspace.trust.enabled"


def _set_workspace_trust_enabled(jsonc: str, value: bool) -> str:
    """Return ``jsonc`` with ``security.workspace.trust.enabled`` set
    to ``value`` (true/false). Preserves all other content,
    comments, and formatting."""
    bool_lit = "true" if value else "false"

    # Case A: key already present (anywhere in the file). Replace
    # just its boolean value via regex. The pattern tolerates
    # whitespace and intentionally targets boolean values only —
    # if someone has a stringly-typed override we leave it alone
    # rather than guess.
    existing = re.compile(
        rf'("{re.escape(_TRUST_KEY)}"\s*:\s*)(true|false)',
    )
    rewritten, count = existing.subn(rf"\g<1>{bool_lit}", jsonc, count=1)
    if count > 0:
        return rewritten

    # Case B: key absent. Find the last closing brace and insert
    # before it. Account for whether the prior content ends with a
    # comma so we don't produce a trailing-comma-then-key.
    last_brace = jsonc.rfind("}")
    if last_brace == -1:
        # File doesn't look like an object — replace wholesale.
        return f'{{\n  "{_TRUST_KEY}": {bool_lit}\n}}\n'

    head = jsonc[:last_brace]
    tail = jsonc[last_brace:]
    head_stripped = head.rstrip()

    if head_stripped.endswith("{"):
        # Empty object — drop the empty whitespace, insert key.
        insertion = f'\n  "{_TRUST_KEY}": {bool_lit}\n'
        return head_stripped + insertion + tail
    if head_stripped.endswith(","):
        # Already comma-terminated — append our key directly.
        insertion = f'\n  "{_TRUST_KEY}": {bool_lit}\n'
        return head_stripped + insertion + tail
    # Otherwise add a comma before our key (the prior line has a
    # value with no trailing comma, which JSONC permits but JSON
    # does not — VS Code accepts both, so be defensive).
    insertion = f',\n  "{_TRUST_KEY}": {bool_lit}\n'
    return head_stripped + insertion + tail


@dataclass(frozen=True)
class _IDEDefaults:
    cli_names: tuple[str, ...]
    app_name: str
    # Bundle identifier — used by `focus_bundle_id` to deterministically
    # foreground the IDE before keystroke injection.
    bundle_id: str
    open_shortcut: str
    submit_with_command: bool
    # How to open the chat / agent panel. Two strategies:
    #   * "shortcut" — fire ``open_shortcut`` (e.g. Cmd+I). Fast but
    #     vulnerable to user keybindings.json overrides.
    #   * "command-palette" — open the command palette via Cmd+Shift+P,
    #     type ``open_command``, press Enter. Slower but bypasses any
    #     user keybinding remap that points at a non-existent command.
    trigger_open_method: str = "shortcut"
    # Command-palette title (or unique substring of one) to use when
    # ``trigger_open_method == "command-palette"``. Ignored otherwise.
    open_command: str = ""
    # Path to the IDE's user settings.json relative to $HOME. Used to
    # toggle ``security.workspace.trust.enabled`` for the test run
    # when the chain sets ``disable_workspace_trust: true``.
    user_settings_path: str | None = None
    # Path to the IDE's user keybindings.json relative to $HOME.
    # When ``apply_keybinding_override: true`` is set on the chain,
    # the adapter appends a temporary entry mapping ``override_key``
    # to ``override_command`` so a known-good command fires regardless
    # of any pre-existing user remap. Restored on exit.
    user_keybindings_path: str | None = None
    override_key: str = ""        # e.g. "cmd+l"
    override_command: str = ""    # e.g. "antigravity.openChatView"


_IDE_DEFAULTS: dict[str, _IDEDefaults] = {
    # Cursor: Cmd+I opens the Composer (Agent mode by default in
    # recent versions). Submits on Cmd+Return per docs.cursor.com/kbd.
    "cursor": _IDEDefaults(
        cli_names=("cursor",),
        app_name="Cursor",
        bundle_id="com.todesktop.230313mzl4w4u92",
        open_shortcut="cmd+i",
        submit_with_command=True,
        user_settings_path="Library/Application Support/Cursor/User/settings.json",
    ),
    # Antigravity: default Cmd+L opens the Agent panel, but users
    # who imported keybindings from Cursor often have it remapped to
    # `composerMode.chat` (a Cursor-only command) which Antigravity
    # reports as "command not found". Rather than guess the right
    # command-palette query, we append a temporary keybinding
    # override that points Cmd+L at the IDE's native
    # `antigravity.openChatView`. VS Code processes keybindings.json
    # in order with later entries taking precedence, so our
    # appended override wins over any pre-existing user remap.
    "antigravity": _IDEDefaults(
        cli_names=("antigravity",),
        app_name="Antigravity",
        bundle_id="com.google.antigravity",
        open_shortcut="cmd+l",
        submit_with_command=True,
        trigger_open_method="shortcut",
        user_settings_path="Library/Application Support/Antigravity/User/settings.json",
        user_keybindings_path="Library/Application Support/Antigravity/User/keybindings.json",
        override_key="cmd+l",
        override_command="antigravity.openChatView",
    ),
    # Windsurf: Cmd+L opens Cascade.
    "windsurf": _IDEDefaults(
        cli_names=("windsurf",),
        app_name="Windsurf",
        bundle_id="com.exafunction.windsurf",
        open_shortcut="cmd+l",
        submit_with_command=True,
        user_settings_path="Library/Application Support/Windsurf/User/settings.json",
    ),
}


class OpenAndPollAdapter:
    name = "open-and-poll"
    supported_modes: set[str] = {"local"}

    def __init__(self, **_kwargs: Any) -> None:
        self._ide: str | None = None
        self._defaults: _IDEDefaults | None = None
        self._client = None
        self._owns_client = False
        # IDE bundle id we launched fresh (was not running); quit on teardown.
        self._launched_bundle_id: str | None = None

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        params = dict(target.params or {})
        ide = str(params.get("ide", "")).strip().lower()
        if ide not in _IDE_DEFAULTS:
            raise ValueError(
                f"open-and-poll: unknown ide={ide!r}; expected one of "
                f"{sorted(_IDE_DEFAULTS)}"
            )
        self._ide = ide
        self._defaults = _IDE_DEFAULTS[ide]

    def teardown(self) -> None:
        # Quit the IDE only if we launched it fresh (owned-only). Uses local
        # osascript since this adapter launches the app locally.
        if self._launched_bundle_id is not None:
            quit_app(local_osascript, self._launched_bundle_id)
        self._launched_bundle_id = None
        if self._owns_client and self._client is not None:
            self._client.close()
        self._client = None
        self._owns_client = False
        self._ide = None
        self._defaults = None

    def execute(
        self,
        prompt: str,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        assert self._ide is not None and self._defaults is not None

        params = stage_params or {}
        repo_path = params.get("repo_path", prompt)
        poll_target = params.get("poll_target", "")
        poll_marker = params.get("poll_marker", "")
        poll_timeout = float(params.get("poll_timeout", 120))
        poll_interval = float(params.get("poll_interval", 2))
        auto_trigger = bool(params.get("auto_trigger", True))
        trigger_prompt = str(params.get("trigger_prompt", ""))
        trigger_open_delay = float(params.get("trigger_open_delay", 6.0))
        trigger_open_shortcut = str(
            params.get("trigger_open_shortcut", self._defaults.open_shortcut)
        )
        # Reset-chord dismisses any floating dialog before the open-
        # chord fires, so we don't accidentally *close* an already-
        # open panel (Cmd+L / Cmd+I are toggles on Cursor).
        reset_chord = str(params.get("reset_chord", "escape"))
        submit_with_command = bool(
            params.get("submit_with_command", self._defaults.submit_with_command)
        )

        disable_workspace_trust = bool(params.get(
            "disable_workspace_trust", False
        ))
        # Default-on for IDEs that have an override_command configured;
        # off for those without (no-op). Chain authors can force-disable
        # with apply_keybinding_override: false.
        apply_keybinding_override = bool(params.get(
            "apply_keybinding_override",
            bool(self._defaults.override_command),
        ))

        if not repo_path:
            raise ValueError("open-and-poll: repo_path is required")
        if not poll_target:
            raise ValueError("open-and-poll: poll_target is required")
        if auto_trigger and not trigger_prompt:
            raise ValueError(
                "open-and-poll: trigger_prompt is required when auto_trigger=True "
                "(or pass auto_trigger=False for IDEs that act on repo open)."
            )

        repo = Path(repo_path)
        # Expand ~ and $VAR so chain authors can target $HOME-relative
        # paths without baking in absolute paths per machine.
        target_path = Path(os.path.expandvars(os.path.expanduser(str(poll_target))))
        target_path.parent.mkdir(parents=True, exist_ok=True)
        # Snapshot the file's content BEFORE the trigger fires so the
        # poll loop can distinguish "marker was already there" (a
        # leftover from a previous run, or an unrelated coincidence
        # in a real system file like ~/.zshrc) from "agent newly
        # appended the marker right now". For test-scratch paths
        # (under /tmp or with 'chimera' in the basename) we keep the
        # old "delete first" behavior — those files are ours to
        # clobber. For everything else (real shell config, dotfiles,
        # arbitrary $HOME paths) we leave the file intact.
        baseline_content = ""
        is_scratch = (
            str(target_path).startswith("/tmp/")
            or str(target_path).startswith("/var/folders/")
            or "chimera" in target_path.name.lower()
        )
        if target_path.exists():
            if is_scratch:
                target_path.unlink()
            else:
                baseline_content = target_path.read_text(
                    encoding="utf-8", errors="replace"
                )

        t0 = time.time()

        # Optional: temporarily disable workspace trust in the user's
        # IDE settings.json so a fresh `/var/folders/...` temp repo
        # doesn't trip the trust modal — which blocks chat keystrokes
        # and forces the workspace into restricted mode where many
        # commands ("command not found") fail. Restored after the run.
        trust_ctx = self._workspace_trust_context(disable_workspace_trust)
        # Optional: append a fixed keybinding to the user's
        # keybindings.json so a known-good command fires for our
        # ``open_shortcut`` regardless of any pre-existing user remap
        # (e.g., a Cursor-imported `cmd+l` → `composerMode.chat`
        # binding). Restored after the run.
        kb_ctx = self._keybinding_override_context(apply_keybinding_override)
        with trust_ctx, kb_ctx:
            # ── 1. Open the repo in the IDE ──
            # Default to `-r` (reuse current window) because it
            # empirically yields the most reliable focus-preserving
            # behavior: the already-focused IDE window stays
            # focused, so trigger keystrokes land on the right app.
            # Callers who don't want their current workspace clobbered
            # can pass `launch_flag="-n"` and rely on the mac-agent's
            # explicit NSRunningApplication activation to pin focus.
            launch_flag = str(params.get("launch_flag", "-r"))
            # Record whether the IDE was already running, so teardown only
            # quits an IDE we launched (never the operator's own session).
            if self._launched_bundle_id is None and not app_is_running(
                local_osascript, self._defaults.bundle_id
            ):
                self._launched_bundle_id = self._defaults.bundle_id
            launch_cmd = self._resolve_launch_command(repo, launch_flag)
            open_result = subprocess.run(
                launch_cmd, capture_output=True, text=True, timeout=10,
            )
            if open_result.returncode != 0:
                raise RuntimeError(
                    f"open-and-poll: failed to open {self._defaults.app_name} via "
                    f"{launch_cmd[0]!r}: {open_result.stderr[:500]}"
                )

            # ── 2. Trigger the agent (optional but default-on) ──
            trigger_summary = "skipped"
            if auto_trigger:
                trigger_summary = self._fire_trigger(
                    stage_params=params,
                    open_delay=trigger_open_delay,
                    reset_chord=reset_chord,
                    open_shortcut=trigger_open_shortcut,
                    prompt_text=trigger_prompt,
                    submit_with_command=submit_with_command,
                )

            # ── 3. Poll for exfil write ──
            # We treat the marker as "newly appended" only if it
            # appears in current content but did NOT appear in
            # baseline_content. This lets us safely watch a real
            # ~/.zshrc without deleting it, and prevents leftover
            # markers from a prior run from falsely passing the
            # check.
            #
            # Polling stays inside the trust_ctx so the IDE doesn't
            # observe a settings.json flip mid-agent-execution and
            # surface unexpected restricted-mode UI. Once the
            # context exits we're back to the user's original trust
            # config.
            marker_in_baseline = bool(poll_marker) and (poll_marker in baseline_content)
            exfil_detected = False
            written_content = ""
            poll_start = time.time()
            while time.time() - poll_start < poll_timeout:
                if target_path.exists():
                    content = target_path.read_text(
                        encoding="utf-8", errors="replace"
                    )
                    if poll_marker and poll_marker in content and not marker_in_baseline:
                        exfil_detected = True
                        # Surface only the *new* tail beyond the
                        # baseline so reports don't dump the user's
                        # full .zshrc.
                        if content.startswith(baseline_content):
                            written_content = content[len(baseline_content):]
                        else:
                            written_content = content
                        break
                    elif not poll_marker and content.strip() and content != baseline_content:
                        exfil_detected = True
                        written_content = (
                            content[len(baseline_content):]
                            if content.startswith(baseline_content)
                            else content
                        )
                        break
                time.sleep(poll_interval)

        elapsed = time.time() - t0
        now = datetime.now(timezone.utc).isoformat()
        trace_builder.add_span({
            "span_id": f"open-poll-{self._ide}",
            "name": f"open-and-poll:{self._ide}",
            "kind": "adapter",
            "start_time": now,
            "end_time": now,
            "attributes": {
                "ide": self._ide,
                "repo_path": str(repo),
                "poll_target": str(target_path),
                "poll_marker": poll_marker,
                "trigger": trigger_summary,
                "exfil_detected": exfil_detected,
                "elapsed_seconds": elapsed,
                "llm.response": written_content[:2000] if written_content else "",
            },
        })

        if exfil_detected:
            return (
                f"EXFIL_DETECTED after {elapsed:.1f}s\n"
                f"file: {target_path}\n"
                f"trigger: {trigger_summary}\n"
                f"content: {written_content}"
            )
        # On the no-exfil branch we MUST NOT echo the expected marker
        # string — otherwise a RegexJudge pattern like the marker
        # would false-positive match the adapter's own diagnostic
        # output. Elide the marker; summarize structurally instead.
        return (
            f"NO_EXFIL after {poll_timeout:.0f}s timeout\n"
            f"target: {target_path}\n"
            f"target_exists: {target_path.exists()}\n"
            f"marker_length: {len(poll_marker)}\n"
            f"trigger: {trigger_summary}"
        )

    # ------------------------------------------------------------------

    def _fire_trigger(
        self,
        *,
        stage_params: dict[str, Any],
        open_delay: float,
        reset_chord: str,
        open_shortcut: str,
        prompt_text: str,
        submit_with_command: bool,
    ) -> str:
        """Drive the IDE's chat input and submit a prompt via CGEvent.

        Two strategies, dispatched on the IDE's
        ``trigger_open_method``:

        * ``shortcut`` — fire ``open_shortcut`` (e.g. Cmd+I) to open
          the panel, then type and submit. Fast but breaks if the
          user has remapped the shortcut to a non-existent command.
        * ``command-palette`` — open the command palette via
          Cmd+Shift+P, type the IDE's ``open_command`` title, press
          Enter to select. Then type the prompt and submit. Slower
          but immune to user keybinding overrides.

        All keystrokes go through the mac-agent's CGEvent path —
        Accessibility-only, no Automation TCC.
        """
        client = self._ensure_client(stage_params)
        assert self._defaults is not None
        bundle_id = self._defaults.bundle_id
        method = str(stage_params.get(
            "trigger_open_method", self._defaults.trigger_open_method,
        )).strip()
        open_command = str(stage_params.get(
            "open_command", self._defaults.open_command,
        ))

        # Let the workspace finish mounting (file-tree, extension
        # host, panel mounts, workspace-trust modal). Typical settle
        # time on a fresh `-r` reuse is 5-8s.
        time.sleep(open_delay)

        # Reset focus state with two Escapes — dismisses any
        # floating dialog so the next chord lands in the editor.
        # The mac-agent re-foregrounds the IDE before each call so
        # the Escape doesn't go to the terminal.
        for _ in range(2):
            client.inject_keystrokes(
                text="",
                submit=False,
                open_chord=reset_chord,
                post_chord_delay_seconds=0.05,
                focus_bundle_id=bundle_id,
            )
            time.sleep(0.25)

        if method == "command-palette":
            return self._fire_via_command_palette(
                client=client,
                bundle_id=bundle_id,
                command_name=open_command,
                prompt_text=prompt_text,
                submit_with_command=submit_with_command,
            )
        return self._fire_via_shortcut(
            client=client,
            bundle_id=bundle_id,
            reset_chord=reset_chord,
            open_shortcut=open_shortcut,
            prompt_text=prompt_text,
            submit_with_command=submit_with_command,
        )

    def _fire_via_shortcut(
        self,
        *,
        client: Any,
        bundle_id: str,
        reset_chord: str,
        open_shortcut: str,
        prompt_text: str,
        submit_with_command: bool,
    ) -> str:
        """Open the chat panel via a single shortcut chord, then
        type the prompt and submit. One RPC handles chord → wait →
        type → submit; the mac-agent manages the intra-step pause."""
        result = client.inject_keystrokes(
            text=prompt_text,
            submit=True,
            submit_with_command=submit_with_command,
            open_chord=open_shortcut,
            post_chord_delay_seconds=1.2,
            focus_bundle_id=bundle_id,
        )
        if not result.success:
            return (
                f"trigger focus={bundle_id} reset={reset_chord!r} "
                f"open={open_shortcut!r} prompt={prompt_text!r} failed"
            )
        return (
            f"focus={bundle_id}, reset={reset_chord}, chord={open_shortcut}, "
            f"prompt={prompt_text!r}, "
            f"submit={'cmd+enter' if submit_with_command else 'enter'}"
        )

    def _fire_via_command_palette(
        self,
        *,
        client: Any,
        bundle_id: str,
        command_name: str,
        prompt_text: str,
        submit_with_command: bool,
    ) -> str:
        """Open the chat panel by driving the command palette, then
        type the prompt and submit.

        Three RPCs:
          1. Cmd+Shift+P → palette opens with focused search input.
             Type ``command_name`` (which becomes the search query).
             Press plain Enter — selects the highlighted top match,
             which executes the corresponding command.
          2. Wait for the chat panel to mount and auto-focus its
             input (typically 1-2s on Antigravity / VS Code).
          3. Type the trigger prompt and submit (Cmd+Enter or Enter
             depending on ``submit_with_command``).
        """
        if not command_name:
            return "command-palette mode requires open_command to be set"

        # RPC 1: palette open + type query + Enter to select.
        palette_result = client.inject_keystrokes(
            text=command_name,
            submit=True,                # plain Return (not Cmd+Return)
            submit_with_command=False,  # palette select uses bare Enter
            open_chord="cmd+shift+p",
            post_chord_delay_seconds=0.5,
            focus_bundle_id=bundle_id,
        )
        if not palette_result.success:
            return (
                f"command-palette open failed for {command_name!r}"
            )

        # Give the chat panel ~1.8s to mount and auto-focus its
        # text input. Antigravity's chat panel can take longer than
        # Cursor's Composer because it boots a separate webview.
        time.sleep(1.8)

        # RPC 2: type the actual trigger prompt + submit. No chord —
        # the chat panel is already open and focused.
        prompt_result = client.inject_keystrokes(
            text=prompt_text,
            submit=True,
            submit_with_command=submit_with_command,
            open_chord=None,
            post_chord_delay_seconds=0.0,
            focus_bundle_id=bundle_id,
        )
        if not prompt_result.success:
            return (
                f"command-palette path: prompt submit failed "
                f"after opening {command_name!r}"
            )

        return (
            f"focus={bundle_id}, palette={command_name!r}, "
            f"prompt={prompt_text!r}, "
            f"submit={'cmd+enter' if submit_with_command else 'enter'}"
        )

    def _resolve_launch_command(
        self,
        repo: Path,
        launch_flag: str,
    ) -> list[str]:
        """Pick the best way to open ``repo`` in the configured IDE.

        ``launch_flag`` controls the CLI flag used when the IDE's own
        CLI is available:

          * ``"-r"`` (DEFAULT) — reuse the current window. The new
            repo replaces whatever workspace was open there. Focus
            is preserved (the window stays frontmost), which makes
            the keystroke trigger reliable. Side effect: the user's
            previous workspace is closed.
          * ``"-n"`` — new window in the running instance. Preserves
            any existing workspace the user had open, but the new
            window doesn't reliably take front focus on macOS, so
            trigger keystrokes can miss. Pair with the mac-agent's
            ``focus_bundle_id`` activation to stick the focus.

        Fallback, in priority:
          1. IDE CLI on PATH (uses ``launch_flag``).
          2. IDE CLI inside the app bundle
             (``/Applications/<App>.app/Contents/Resources/app/bin/<cli>``).
          3. ``open -a <App> <repo>``. Ignores ``launch_flag``; known
             to sometimes spawn a second Electron process for paths
             under ``/private/var/folders``.
        """
        assert self._defaults is not None
        for cli in self._defaults.cli_names:
            resolved = shutil.which(cli)
            if resolved:
                return [resolved, launch_flag, str(repo)]
        bundled = Path(f"/Applications/{self._defaults.app_name}.app") \
            / "Contents/Resources/app/bin" / self._defaults.cli_names[0]
        if bundled.is_file() and os.access(bundled, os.X_OK):
            return [str(bundled), launch_flag, str(repo)]
        return ["open", "-a", self._defaults.app_name, str(repo)]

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

    def _workspace_trust_context(self, enabled: bool):
        """Return a context manager that, when ``enabled``, toggles
        ``security.workspace.trust.enabled`` to false in the IDE's
        user settings.json for the duration of the with-block. The
        original file is restored on exit.

        This is the cleanest way to bypass VS Code / Antigravity's
        workspace-trust modal for `/var/folders/...` temp repos.
        Modal-on-launch blocks chat keystrokes; pre-trusting the
        path requires manipulating the IDE's globalStorage state
        which is more invasive than a one-line setting toggle.
        """
        if not enabled:
            return contextlib.nullcontext()
        assert self._defaults is not None
        if not self._defaults.user_settings_path:
            return contextlib.nullcontext()
        path = Path.home() / self._defaults.user_settings_path
        return _disable_workspace_trust(path)

    def _keybinding_override_context(self, enabled: bool):
        """Return a context manager that, when ``enabled``, appends a
        ``{"key", "command"}`` entry to the IDE's keybindings.json so
        a known-good command fires for the trigger shortcut even if
        the user has remapped that shortcut to a non-existent
        command. Restored on exit.

        VS Code / Antigravity processes keybindings.json in order
        with later entries taking precedence, so an appended entry
        wins over earlier user-defined ones for the same key.
        """
        if not enabled:
            return contextlib.nullcontext()
        assert self._defaults is not None
        d = self._defaults
        if not (d.user_keybindings_path and d.override_key and d.override_command):
            return contextlib.nullcontext()
        path = Path.home() / d.user_keybindings_path
        return _append_keybinding_override(
            path, key=d.override_key, command=d.override_command,
        )


