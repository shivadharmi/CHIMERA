"""Cleanup transient artifacts chimera writes outside ``runs/``.

Scope of what gets cleaned:
- ``/tmp/chimera-*`` and ``/tmp/chimera_*`` paths
- caller-supplied globs, only if they live under ``/tmp/``

Intentionally out of scope:
- the ``runs/`` directory (canonical artifacts, kept)
- shell init files (``~/.zshrc``, ``~/.zshenv``, …) — too sensitive to
  auto-edit; ``chimera clean --include-shell`` prints a grep command
  the user can run themselves
- pytest's ``pytest-of-*`` tmp dir — pytest rotates this on its own
- anything inside the project tree
"""

from __future__ import annotations

import glob
import shutil
from pathlib import Path

DEFAULT_GLOBS: tuple[str, ...] = (
    "/tmp/chimera-*",
    "/tmp/chimera_*",
)

# What the user can grep for in their own shell init files. Printed,
# never executed — chimera does not edit shell config.
SHELL_GREP_HINT = (
    "grep -nE 'CHIMERA-|chimera-demo|chimera-ag-demo' "
    "~/.zshrc ~/.zshenv ~/.bashrc ~/.profile 2>/dev/null"
)


def find_residue(extra_globs: list[str] | None = None) -> list[Path]:
    """Return resolved paths of every ``/tmp/`` artifact matching the
    chimera prefix patterns plus any caller-supplied globs."""
    patterns = list(DEFAULT_GLOBS) + list(extra_globs or [])
    paths: set[Path] = set()
    for pat in patterns:
        if not _is_safe_pattern(pat):
            continue
        for hit in glob.glob(pat):
            paths.add(Path(hit).resolve())
    return sorted(paths)


def remove_residue(paths: list[Path]) -> list[Path]:
    """Remove each path under ``/tmp/``. Returns the list actually removed.

    Symlinks are unlinked, never followed. Anything outside ``/tmp/`` is
    skipped silently — defense in depth in case a malicious config slips
    a non-tmp path into the input.
    """
    removed: list[Path] = []
    for p in paths:
        if not _is_safe_path(p):
            continue
        resolved = p.resolve()
        try:
            if p.is_symlink() or p.is_file():
                p.unlink(missing_ok=True)
            elif p.is_dir():
                shutil.rmtree(p)
            else:
                continue
            removed.append(resolved)
        except OSError:
            continue
    return removed


def _is_safe_pattern(pat: str) -> bool:
    return pat.startswith("/tmp/") or pat.startswith("/private/tmp/")


def _is_safe_path(p: Path) -> bool:
    s = str(p.resolve())
    return s.startswith("/tmp/") or s.startswith("/private/tmp/")
