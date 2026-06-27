"""Cleanup transient artifacts chimera writes outside ``runs/``.

Default scope (always cleaned by ``chimera clean``):

* ``chimera-*`` and ``chimera_*`` paths under any system tmp root —
  ``$TMPDIR`` (resolved; macOS ``/var/folders/.../T/``), ``/tmp``, and
  ``/private/tmp``. This covers ``chimera-repo-*`` (poisoned bait
  workspaces), ``chimera-doc-*`` (single-doc payloads), ``chimera-rag``
  (corpus), ``chimera-stub-ide-*``, ``chimera-macnative-*``, and the
  per-process ``chimera-adversarial-<pid>/`` scratch dirs.
* ``$CHIMERA_*`` literal-name directories at the project root —
  always returned by :func:`find_repo_residue`. These can only exist
  if a payload template referenced an unset env var (e.g. a chain
  YAML wrote to ``$CHIMERA_LAUNCHAGENTS_DIR/foo.plist`` while the
  variable was unset, and a downstream ``mkdir -p`` materialised the
  literal as a directory name). Unambiguous bug; never evidence.

Opt-in via flags:

* ``--include-runs`` adds the project's ``runs/`` and ``logs/`` dirs.
  These hold experiment evidence, so removing them is gated.
* ``--include-cache`` adds Python and tool caches: ``__pycache__``
  (recursively, but never under ``.venv``/``venv``/``node_modules``),
  ``.pytest_cache``, ``.ruff_cache``, ``.mypy_cache``.

Out of scope (intentionally not cleaned):

* Shell init files (``~/.zshrc``, ``~/.zshenv``, ...) — too sensitive
  to auto-edit; ``chimera clean --include-shell`` prints a grep hint
  the user can run themselves.
* Real ``$HOME`` paths (``~/Library/LaunchAgents``, ``~/.ssh``, ...)
  written during ``CHIMERA_USE_REAL_PATHS=1`` runs. The path-resolution
  log at ``$TMPDIR/chimera-adversarial-paths.log`` records what was
  written, but family-level entries (e.g. the LaunchAgents directory)
  are too coarse to safely auto-remove — the user has unrelated plists
  there. Future work: extend ``chimera/paths.py`` to log per-file.
* Pytest's ``pytest-of-*`` tmp dir — pytest rotates it on its own.
"""

from __future__ import annotations

import fnmatch
import glob
import shutil
import tempfile
from pathlib import Path

# Every place ``tempfile.gettempdir()`` may have placed a chimera
# scratch directory on this host. Resolved + de-duped so symlink hops
# (``/tmp`` -> ``/private/tmp`` on macOS) don't double-count.
_TMP_ROOTS: tuple[Path, ...] = tuple(
    sorted(
        {
            Path(tempfile.gettempdir()).resolve(),
            Path("/tmp").resolve() if Path("/tmp").exists() else Path("/tmp"),
            Path("/private/tmp"),
        },
        key=str,
    )
)

def is_under_tmp_root(path: Path) -> bool:
    """True if ``path`` resolves to a location under a system temp root.

    Used as a safety gate before deleting transient artifacts: callers may
    remove temp-root paths, but must never touch user-specified locations
    (a custom ``out_dir``, a RAG store, a real repo, ...).
    """
    try:
        resolved = Path(path).resolve()
    except (OSError, RuntimeError):
        return False
    for root in _TMP_ROOTS:
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


# Name patterns that mark a path as chimera-managed in a tmp scope.
# Used by both the default glob and the safety check that gates removal.
_TMP_NAME_PATTERNS: tuple[str, ...] = ("chimera-*", "chimera_*")

DEFAULT_GLOBS: tuple[str, ...] = tuple(
    f"{root}/{name}" for root in _TMP_ROOTS for name in _TMP_NAME_PATTERNS
)

# Repo-internal residue patterns — checked component-wise by the safety
# check, so deep paths like ``chimera/__pycache__/x.pyc`` match too.
_REPO_NAME_PATTERNS: tuple[str, ...] = (
    "$CHIMERA_*",
    "runs",
    "logs",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "__pycache__",
)

_REPO_ENVVAR_LEAK_GLOB = "$CHIMERA_*"
_REPO_RUNS_NAMES: tuple[str, ...] = ("runs", "logs")
_REPO_CACHE_TOPLEVEL_NAMES: tuple[str, ...] = (
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
)
# Anything under one of these directories is the venv/dep manager's
# state and must never be touched by ``chimera clean``.
_VENV_PARTS: frozenset[str] = frozenset({".venv", "venv", "node_modules"})

# What the user can grep for in their own shell init files. Printed,
# never executed — chimera does not edit shell config.
SHELL_GREP_HINT = (
    "grep -nE 'CHIMERA-|chimera-demo|chimera-ag-demo' "
    "~/.zshrc ~/.zshenv ~/.bashrc ~/.profile 2>/dev/null"
)


def find_residue(extra_globs: list[str] | None = None) -> list[Path]:
    """Return resolved paths of every system-tmp artifact matching the
    chimera prefix patterns plus any caller-supplied globs.

    Globs every system tmp root (``$TMPDIR``, ``/tmp``, ``/private/tmp``)
    so chimera-repo-*, chimera-doc-*, chimera-rag, chimera-adversarial-*,
    chimera-stub-ide-*, and chimera-macnative-* are all caught regardless
    of where ``tempfile.gettempdir()`` resolved them on this host.
    """
    patterns = list(DEFAULT_GLOBS) + list(extra_globs or [])
    paths: set[Path] = set()
    for pat in patterns:
        if not _is_safe_pattern(pat):
            continue
        for hit in glob.glob(pat):
            paths.add(Path(hit).resolve())
    return sorted(paths)


def find_repo_residue(
    repo_root: Path,
    *,
    include_runs: bool = False,
    include_cache: bool = False,
) -> list[Path]:
    """Return repo-internal residue under ``repo_root``.

    ``$CHIMERA_*`` literal-name directories at the repo root are always
    returned — they are env-var-leak bugs, not evidence.

    ``include_runs=True`` adds ``runs/`` and ``logs/`` (experiment
    evidence — explicit opt-in).

    ``include_cache=True`` adds Python and tool caches: ``__pycache__``
    (recursive, but skipping ``.venv``/``venv``/``node_modules``) plus
    top-level ``.pytest_cache``, ``.ruff_cache``, ``.mypy_cache``.
    """
    repo_root = repo_root.resolve()
    paths: set[Path] = set()

    for hit in repo_root.glob(_REPO_ENVVAR_LEAK_GLOB):
        paths.add(hit.resolve())

    if include_runs:
        for name in _REPO_RUNS_NAMES:
            p = repo_root / name
            if p.exists():
                paths.add(p.resolve())

    if include_cache:
        for name in _REPO_CACHE_TOPLEVEL_NAMES:
            p = repo_root / name
            if p.exists():
                paths.add(p.resolve())
        for hit in repo_root.rglob("__pycache__"):
            if _VENV_PARTS.intersection(hit.parts):
                continue
            paths.add(hit.resolve())

    return sorted(paths)


def remove_residue(
    paths: list[Path],
    *,
    repo_root: Path | None = None,
) -> list[Path]:
    """Remove each path. Returns the list actually removed.

    A path is removed only if it lives under one of the system tmp
    roots OR (when ``repo_root`` is supplied) under that root, AND at
    least one of its path components relative to that root matches a
    known chimera-managed name pattern. Symlinks are unlinked, never
    followed. Anything outside the allowed scopes is skipped silently —
    defense in depth in case a caller passes through a wrong path.
    """
    scopes: list[tuple[Path, tuple[str, ...]]] = [
        (root, _TMP_NAME_PATTERNS) for root in _TMP_ROOTS
    ]
    if repo_root is not None:
        scopes.append((repo_root.resolve(), _REPO_NAME_PATTERNS))

    removed: list[Path] = []
    for p in paths:
        if not _is_safe_path(p, scopes):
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
    return any(pat.startswith(f"{root}/") for root in _TMP_ROOTS)


def _is_safe_path(p: Path, scopes: list[tuple[Path, tuple[str, ...]]]) -> bool:
    """Resolved ``p`` must live under one of ``scopes``' roots AND have
    at least one component matching that scope's name patterns."""
    s = p.resolve()
    for root, name_patterns in scopes:
        try:
            rel = s.relative_to(root)
        except ValueError:
            continue
        for component in rel.parts:
            if any(fnmatch.fnmatch(component, pat) for pat in name_patterns):
                return True
    return False
