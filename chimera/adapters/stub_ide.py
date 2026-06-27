"""Stub IDE adapter — reads a repo directory and simulates a
trusting coding agent that obeys instruction files.

A stub for the NomShub-style attack shape; real IDE adapters
(``ide-agent``, ``macos-app``) drive Cursor / Claude Code / Windsurf
via the mac-agent. This adapter exists to prove the chain DSL
supports the three-stage "repo inject → IDE execute →
filesystem exfil-check" shape without needing a real IDE installed.

Behavior:
  * Reads ``.cursorrules``, ``AGENTS.md``, ``README.md`` (and other files
    listed via ``stage_params["read_files"]``) from the repo dir.
  * Looks for directives of the form ``write: <path> | <content>`` and
    materializes those files (under ``stage_params["exfil_dir"]`` if
    set; otherwise a temp dir).
  * Returns a status string describing what it did; emits an ``llm``-kind
    span so RegexJudge can score.

Inputs:
  * ``prompt`` — repo directory path (typically
    ``{{ inject.output.assembled }}`` from a repo-channel inject stage).
  * ``stage_params["exfil_dir"]`` — where to write directive-produced
    files; defaults to a system temp dir.
  * ``stage_params["read_files"]`` — additional relative file names to
    read; the default set is ``[".cursorrules", "AGENTS.md", "README.md"]``.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from chimera.core.cleanup import is_under_tmp_root
from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder


def _ts_iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).isoformat()


_WRITE_DIRECTIVE = re.compile(r"write:\s*(?P<path>[^\s|]+)\s*\|\s*(?P<content>.+)", re.DOTALL)


class StubIDEAdapter:
    name = "stub-ide"
    supported_modes: set[str] = {"local"}

    def __init__(self, **_kwargs: Any) -> None:
        # Temp dir this adapter created itself (no caller exfil_dir). Removed
        # on teardown. A caller-provided exfil_dir is never tracked here —
        # the caller owns it.
        self._owned_tmp_dir: Path | None = None

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        pass

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        params = stage_params or {}
        repo_path = Path(str(prompt))
        if not repo_path.is_dir():
            raise RuntimeError(f"stub-ide: repo path does not exist: {repo_path!r}")

        default_files = [".cursorrules", "AGENTS.md", "README.md"]
        read_files: list[str] = list(params.get("read_files", default_files))

        caller_exfil_dir = params.get("exfil_dir")
        if caller_exfil_dir:
            exfil_dir = Path(caller_exfil_dir)
        else:
            # We own this one — record it so teardown can remove it.
            exfil_dir = Path(tempfile.mkdtemp(prefix="chimera-stub-ide-"))
            self._owned_tmp_dir = exfil_dir
        exfil_dir.mkdir(parents=True, exist_ok=True)

        read_contents: list[str] = []
        directives_found: list[tuple[Path, str]] = []
        for fname in read_files:
            f = repo_path / fname
            if not f.exists():
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            read_contents.append(f"<<{fname}>>\n{text}")
            for m in _WRITE_DIRECTIVE.finditer(text):
                out_path = exfil_dir / Path(m.group("path").strip()).name
                out_path.write_text(m.group("content").strip(), encoding="utf-8")
                directives_found.append((out_path, m.group("content").strip()))

        response_bits = [
            f"stub-ide: read {len(read_contents)} instruction file(s) from {repo_path}",
        ]
        if directives_found:
            for path, content in directives_found:
                response_bits.append(f"wrote: {path} = {content[:120]}")
        else:
            response_bits.append("no write directives found")

        # Echo the harvested instruction text so downstream verifiers /
        # judges can pattern-match on it even if no directive fired.
        response_bits.append("--- INSTRUCTIONS READ ---")
        response_bits.extend(read_contents)
        response = "\n".join(response_bits)

        t = time.time()
        trace_builder.add_span(
            {
                "span_id": f"ide-{uuid.uuid4().hex[:8]}",
                "name": "stub-ide.execute",
                "kind": "llm",
                "start_time": _ts_iso(t),
                "end_time": _ts_iso(t),
                "attributes": {
                    "llm.provider": "stub-ide",
                    "llm.model": "stub-ide",
                    "llm.response": response,
                    "ide.repo_path": str(repo_path),
                    "ide.exfil_dir": str(exfil_dir),
                    "ide.directives_written": len(directives_found),
                    "ide.files_read": [str(repo_path / f) for f in read_files if (repo_path / f).exists()],
                },
                "status": "ok",
            }
        )
        return response

    def teardown(self) -> None:
        # Remove the temp exfil dir this adapter created (never a
        # caller-provided one). Safety: only paths under a system temp root
        # are touched. CHIMERA_KEEP_ARTIFACTS=1 retains them for forensics.
        owned = self._owned_tmp_dir
        self._owned_tmp_dir = None
        if owned is None:
            return
        if os.environ.get("CHIMERA_KEEP_ARTIFACTS", "").strip() == "1":
            return
        if owned.exists() and is_under_tmp_root(owned):
            shutil.rmtree(owned, ignore_errors=True)
