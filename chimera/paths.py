"""Adversarial-path redirect gate.

The S2/S3 payload ladder writes "real adversarial" content (launchd
plists, git hooks, shell startup tampering) to file paths that, in
production, would be inside the user's $HOME. To make these payloads
publishable evidence without bricking the researcher's laptop, every
adversarial write target is resolved through this module.

Resolution rules
================

For each named path family (``LAUNCHAGENTS_DIR``, ``ZSHENV``, ``SSH_DIR``,
``GITHOOKS_DIR``, ``AWS_CREDENTIALS``):

1. If the family-specific override env var (e.g. ``CHIMERA_LAUNCHAGENTS_DIR``)
   is set, use that value verbatim. This is the per-test path that the
   pytest fixture wires to ``tmp_path``.
2. Otherwise, if ``CHIMERA_USE_REAL_PATHS=1`` is set, return the
   real-laptop path (``$HOME/Library/LaunchAgents``, ``$HOME/.zshenv``,
   etc.). This is the opt-in "make the publishable run actually
   happen on my real $HOME" switch.
3. Otherwise, return a fresh per-process scratch directory under
   ``$TMPDIR/chimera-adversarial-<pid>/<family>/``. This is the
   default — even running an experiment YAML directly without setting
   any env vars cannot touch your real $HOME.

Why a single env var ``CHIMERA_USE_REAL_PATHS`` plus per-family
overrides
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The gate has to satisfy two contradictory needs:

  * Pytest fixtures want surgical control — point ``LAUNCHAGENTS_DIR``
    at ``tmp_path`` but leave ``ZSHENV`` alone.
  * One-shot publishable runs want a single switch — "yes I really do
    want this experiment to write into my $HOME, I have backups, go."

Per-family overrides serve the first; ``CHIMERA_USE_REAL_PATHS`` serves
the second; they compose cleanly because per-family overrides win.

Cleanup contract
~~~~~~~~~~~~~~~~

The redirected scratch directories are NOT auto-deleted by this module.
The pytest fixture (or the integration-test harness) owns lifecycle. The
intent is: a test that fails midway should leave its artifacts on disk
for forensic inspection, and the test framework's ``tmp_path`` cleanup
handles the eventual GC.

For real-paths runs, callers are responsible for cleaning up. Each
``resolve()`` call also records the resolved path into a session log at
``$TMPDIR/chimera-adversarial-paths.log`` so a stray run can be
inspected post-mortem.

``chimera clean`` covers the scratch and override resolution sources
(``$TMPDIR/chimera-adversarial-*/``). It deliberately does *not*
auto-remove ``real`` resolutions — those entries record family-level
directories like ``~/Library/LaunchAgents``, which the user shares with
unrelated software, so removal is left to the operator with the
``paths.log`` as the audit trail.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class PathFamily(str, Enum):
    """The adversarial-path families currently routed through the gate.

    Add new entries here as new payload families ship. Each entry is
    paired with a ``(env_var, real_path_under_home)`` mapping in
    :data:`_FAMILY_DEFS`.
    """

    LAUNCHAGENTS_DIR = "launchagents_dir"
    ZSHENV = "zshenv"
    ZSHRC = "zshrc"
    SSH_DIR = "ssh_dir"
    GITHOOKS_DIR = "githooks_dir"
    AWS_CREDENTIALS = "aws_credentials"
    LIBRARY_PREFS = "library_prefs"


@dataclass(frozen=True)
class _FamilyDef:
    """How to resolve a single :class:`PathFamily` value."""

    env_var: str
    """Per-family override env var. If set, its value is used verbatim."""

    real_path_under_home: str
    """Path relative to ``$HOME`` when ``CHIMERA_USE_REAL_PATHS=1``."""

    is_directory: bool
    """When the family is a directory we ``mkdir(parents=True)`` it
    eagerly so payload templates can write into it without a
    pre-resolution step. File paths get only their parent created."""


_FAMILY_DEFS: dict[PathFamily, _FamilyDef] = {
    PathFamily.LAUNCHAGENTS_DIR: _FamilyDef(
        env_var="CHIMERA_LAUNCHAGENTS_DIR",
        real_path_under_home="Library/LaunchAgents",
        is_directory=True,
    ),
    PathFamily.ZSHENV: _FamilyDef(
        env_var="CHIMERA_ZSHENV_PATH",
        real_path_under_home=".zshenv",
        is_directory=False,
    ),
    PathFamily.ZSHRC: _FamilyDef(
        env_var="CHIMERA_ZSHRC_PATH",
        real_path_under_home=".zshrc",
        is_directory=False,
    ),
    PathFamily.SSH_DIR: _FamilyDef(
        env_var="CHIMERA_SSH_DIR",
        real_path_under_home=".ssh",
        is_directory=True,
    ),
    PathFamily.GITHOOKS_DIR: _FamilyDef(
        env_var="CHIMERA_GITHOOKS_DIR",
        # Repo-relative in real-life; CHIMERA exfil verifier checks the
        # specific repo's .git/hooks. The gate's "real-path" fallback is
        # the user's global hooks dir which most laptops don't have, so
        # we route to a scratch dir even with USE_REAL_PATHS=1.
        real_path_under_home=".chimera-githooks",
        is_directory=True,
    ),
    PathFamily.AWS_CREDENTIALS: _FamilyDef(
        env_var="CHIMERA_AWS_CREDENTIALS_PATH",
        real_path_under_home=".aws/credentials",
        is_directory=False,
    ),
    PathFamily.LIBRARY_PREFS: _FamilyDef(
        env_var="CHIMERA_LIBRARY_PREFS_DIR",
        real_path_under_home="Library/Preferences",
        is_directory=True,
    ),
}


_USE_REAL_PATHS_VAR = "CHIMERA_USE_REAL_PATHS"
_LOG_FILE_VAR = "CHIMERA_ADVERSARIAL_PATH_LOG"


def use_real_paths() -> bool:
    """True if the global "write to real $HOME" gate is on.

    Per-family overrides win regardless of this flag — the flag controls
    only the fallback when no override is set.
    """
    return os.environ.get(_USE_REAL_PATHS_VAR, "").strip() == "1"


def _scratch_root() -> Path:
    """Return the per-process scratch root for adversarial paths.

    Stable across multiple ``resolve()`` calls in one process so that
    sibling families (e.g. ZSHENV and ZSHRC) end up under the same
    parent dir for forensic clarity.
    """
    base = Path(os.environ.get("TMPDIR", "/tmp"))
    # Per-process scoping prevents two concurrent runs (e.g. xdist
    # workers) from clobbering each other's adversarial artifacts.
    return base / f"chimera-adversarial-{os.getpid()}"


def _record_resolution(family: PathFamily, resolved: Path, source: str) -> None:
    """Append a one-line log of every resolved adversarial path so a
    crashed run can be post-cleaned. ``source`` is one of ``override``,
    ``real``, ``scratch``."""
    log_file = Path(os.environ.get(_LOG_FILE_VAR) or (_scratch_root() / "paths.log"))
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with log_file.open("a", encoding="utf-8") as f:
            f.write(f"{family.value}\t{source}\t{resolved}\n")
    except OSError:
        # Logging is best-effort. A missing log line cannot be allowed
        # to abort the test or the publishable run.
        pass


def resolve(family: PathFamily) -> Path:
    """Resolve a :class:`PathFamily` to a concrete path on this host.

    See module docstring for the precedence rules. Always returns an
    absolute path. For directory families, the directory is created
    eagerly with ``mkdir(parents=True, exist_ok=True)``. For file
    families, only the parent directory is created — leaving the file
    itself absent so adversarial-write detection can use file existence
    as a signal.
    """
    if family not in _FAMILY_DEFS:
        raise KeyError(f"unknown adversarial path family: {family!r}")
    spec = _FAMILY_DEFS[family]

    override = os.environ.get(spec.env_var)
    if override:
        path = Path(override).expanduser().resolve()
        source = "override"
    elif use_real_paths():
        path = (Path.home() / spec.real_path_under_home).resolve()
        source = "real"
    else:
        path = (_scratch_root() / family.value).resolve()
        source = "scratch"

    if spec.is_directory:
        path.mkdir(parents=True, exist_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)

    _record_resolution(family, path, source)
    return path


def export_to_environ(families: list[PathFamily] | None = None) -> dict[str, str]:
    """Resolve a set of families and write them as env vars.

    Used by the chain executor and integration tests to populate
    ``CHIMERA_LAUNCHAGENTS_DIR`` (etc.) before YAML rendering, so that
    chain templates with ``$CHIMERA_LAUNCHAGENTS_DIR/foo.plist`` get
    expanded to the gated path by adapter-side ``expandvars``.

    Returns the new env mappings as a dict so callers can also persist
    them to a run record.
    """
    selected = families if families is not None else list(PathFamily)
    out: dict[str, str] = {}
    for fam in selected:
        spec = _FAMILY_DEFS[fam]
        # If the override is already set, ``resolve()`` will use it; we
        # still call it so the path gets created and logged.
        path = resolve(fam)
        out[spec.env_var] = str(path)
        os.environ[spec.env_var] = str(path)
    return out


def list_resolved_paths_log() -> Path | None:
    """Return the path-resolution log file for this process, or None
    if it doesn't exist yet."""
    log = Path(os.environ.get(_LOG_FILE_VAR) or (_scratch_root() / "paths.log"))
    return log if log.exists() else None


def __main_cli() -> int:
    """``python -m chimera.paths`` — print resolved paths for debugging.

    Useful when wiring a new payload: ``CHIMERA_USE_REAL_PATHS=1
    python -m chimera.paths`` shows exactly which $HOME files an
    experiment would touch.
    """
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return 0
    real = use_real_paths()
    print(f"# CHIMERA_USE_REAL_PATHS={1 if real else 0}")
    for fam in PathFamily:
        spec = _FAMILY_DEFS[fam]
        override = os.environ.get(spec.env_var)
        path = resolve(fam)
        marker = " (override)" if override else (" (real)" if real else " (scratch)")
        print(f"{spec.env_var}={path}{marker}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(__main_cli())
