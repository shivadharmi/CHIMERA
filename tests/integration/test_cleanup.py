"""Tests for ``chimera/core/cleanup.py`` and the ``chimera clean`` CLI."""

from __future__ import annotations

import shutil
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from chimera.core.cleanup import find_repo_residue, find_residue, remove_residue
from chimera_cli.cli import app


@pytest.fixture
def tmp_residue(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Path, Path]]:
    """Create two real ``/tmp/chimera-*`` artifacts to clean up."""
    file_path = Path("/tmp/chimera-test-cleanup-marker.txt")
    dir_path = Path("/tmp/chimera-test-cleanup-dir")
    file_path.write_text("residue", encoding="utf-8")
    dir_path.mkdir(exist_ok=True)
    (dir_path / "inner.txt").write_text("nested", encoding="utf-8")
    yield file_path, dir_path
    # Belt and braces — if the test path didn't remove them, do it here.
    if file_path.exists():
        file_path.unlink()
    if dir_path.exists():
        shutil.rmtree(dir_path, ignore_errors=True)


@pytest.fixture
def tmpdir_residue() -> Iterator[Path]:
    """Create a single ``chimera-*`` dir inside ``tempfile.gettempdir()``.

    On macOS this lives under ``/var/folders/.../T/`` (NOT ``/tmp``),
    which is exactly what real chimera runs produce via
    ``tempfile.mkdtemp(prefix='chimera-...')``. Used to verify the
    cleanup module finds residue regardless of platform tmp resolution.
    """
    name = f"chimera-test-tmpdir-{uuid.uuid4().hex[:8]}"
    path = Path(tempfile.gettempdir()) / name
    path.mkdir(exist_ok=False)
    (path / "inner.txt").write_text("residue", encoding="utf-8")
    yield path
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def fake_repo(tmp_path: Path) -> Path:
    """A fake project root with the residue patterns chimera runs leave.

    Layout::

        $CHIMERA_LAUNCHAGENTS_DIR/   <- env-var-leak (always cleanable)
        runs/abcd/eval.json          <- evidence (gated by include_runs)
        logs/old.eval                <- evidence (gated by include_runs)
        .pytest_cache/v/cachedir.tag <- cache (gated by include_cache)
        chimera/__pycache__/x.pyc    <- nested cache (gated by include_cache)
        .venv/lib/__pycache__/y.pyc  <- inside venv (NEVER touched)
    """
    (tmp_path / "$CHIMERA_LAUNCHAGENTS_DIR").mkdir()
    (tmp_path / "runs" / "abcd").mkdir(parents=True)
    (tmp_path / "runs" / "abcd" / "eval.json").write_text("{}")
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "old.eval").write_text("eval")
    (tmp_path / ".pytest_cache" / "v").mkdir(parents=True)
    (tmp_path / ".pytest_cache" / "v" / "cachedir.tag").write_text("Signature")
    (tmp_path / "chimera" / "__pycache__").mkdir(parents=True)
    (tmp_path / "chimera" / "__pycache__" / "x.pyc").write_bytes(b"")
    (tmp_path / ".venv" / "lib" / "__pycache__").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "__pycache__" / "y.pyc").write_bytes(b"")
    return tmp_path


def test_find_residue_picks_up_chimera_prefix(tmp_residue: tuple[Path, Path]) -> None:
    file_path, dir_path = tmp_residue
    found = find_residue()
    assert file_path.resolve() in found
    assert dir_path.resolve() in found


def test_remove_residue_removes_files_and_dirs(tmp_residue: tuple[Path, Path]) -> None:
    file_path, dir_path = tmp_residue
    removed = remove_residue([file_path, dir_path])
    assert set(removed) == {file_path.resolve(), dir_path.resolve()}
    assert not file_path.exists()
    assert not dir_path.exists()


def test_remove_residue_refuses_paths_outside_tmp(tmp_path: Path) -> None:
    """Defense in depth: paths outside /tmp must be silently skipped."""
    rogue = tmp_path / "not-actually-tmp.txt"
    rogue.write_text("should-not-be-deleted", encoding="utf-8")
    removed = remove_residue([rogue])
    assert removed == []
    assert rogue.exists()


def test_clean_cli_dry_run_does_not_delete(tmp_residue: tuple[Path, Path]) -> None:
    file_path, dir_path = tmp_residue
    runner = CliRunner()
    result = runner.invoke(app, ["clean", "--dry-run"])
    assert result.exit_code == 0
    assert "would be removed" in result.stdout
    assert file_path.exists()
    assert dir_path.exists()


def test_clean_cli_removes(tmp_residue: tuple[Path, Path]) -> None:
    file_path, dir_path = tmp_residue
    runner = CliRunner()
    result = runner.invoke(app, ["clean"])
    assert result.exit_code == 0
    assert "Removed" in result.stdout
    assert not file_path.exists()
    assert not dir_path.exists()


def test_clean_cli_include_shell_prints_grep_hint() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["clean", "--include-shell"])
    assert result.exit_code == 0
    assert "grep" in result.stdout
    assert ".zshrc" in result.stdout


# --------------------------------------------------------------------- $TMPDIR
# On macOS ``tempfile.gettempdir()`` resolves to ``/var/folders/.../T/``
# rather than ``/tmp``, so the previous ``/tmp/chimera-*``-only glob
# missed every real chimera-repo-* directory. These tests pin the fix.


def test_find_residue_picks_up_tmpdir(tmpdir_residue: Path) -> None:
    found = find_residue()
    assert tmpdir_residue.resolve() in found


def test_remove_residue_removes_tmpdir_path(tmpdir_residue: Path) -> None:
    removed = remove_residue([tmpdir_residue])
    assert tmpdir_residue.resolve() in removed
    assert not tmpdir_residue.exists()


# --------------------------------------------------------------------- repo

def test_find_repo_residue_envvar_leak_default(fake_repo: Path) -> None:
    """``$CHIMERA_*`` literal-name dirs are always returned — they are
    unambiguous env-var-leak bugs, not evidence."""
    found = find_repo_residue(fake_repo)
    assert (fake_repo / "$CHIMERA_LAUNCHAGENTS_DIR").resolve() in found
    # runs/, logs/, caches stay out without their flags.
    assert (fake_repo / "runs").resolve() not in found
    assert (fake_repo / "logs").resolve() not in found
    assert (fake_repo / ".pytest_cache").resolve() not in found


def test_find_repo_residue_runs_opt_in(fake_repo: Path) -> None:
    found = find_repo_residue(fake_repo, include_runs=True)
    assert (fake_repo / "runs").resolve() in found
    assert (fake_repo / "logs").resolve() in found


def test_find_repo_residue_cache_skips_venv(fake_repo: Path) -> None:
    found = find_repo_residue(fake_repo, include_cache=True)
    assert (fake_repo / ".pytest_cache").resolve() in found
    assert (fake_repo / "chimera" / "__pycache__").resolve() in found
    # __pycache__ inside .venv is the venv's business — never touch it.
    venv_cache = (fake_repo / ".venv" / "lib" / "__pycache__").resolve()
    assert venv_cache not in found


def test_remove_residue_with_repo_root_removes_repo_paths(fake_repo: Path) -> None:
    """A path under repo_root is removable iff repo_root is passed."""
    runs_path = fake_repo / "runs"
    # Without repo_root, the safety check refuses.
    assert remove_residue([runs_path]) == []
    assert runs_path.exists()
    # With repo_root, it goes through.
    removed = remove_residue([runs_path], repo_root=fake_repo)
    assert runs_path.resolve() in removed
    assert not runs_path.exists()


def test_remove_residue_repo_root_still_refuses_non_chimera_paths(fake_repo: Path) -> None:
    """Defense in depth: even with repo_root, paths whose components
    don't match a chimera-managed name pattern must be skipped."""
    rogue = fake_repo / "src" / "production_data.txt"
    rogue.parent.mkdir()
    rogue.write_text("important", encoding="utf-8")
    removed = remove_residue([rogue], repo_root=fake_repo)
    assert removed == []
    assert rogue.exists()


# --------------------------------------------------------------------- CLI

def test_clean_cli_include_runs(monkeypatch: pytest.MonkeyPatch, fake_repo: Path) -> None:
    monkeypatch.chdir(fake_repo)
    runner = CliRunner()
    result = runner.invoke(app, ["clean", "--include-runs"])
    assert result.exit_code == 0, result.stdout
    assert not (fake_repo / "runs").exists()
    assert not (fake_repo / "logs").exists()
    # Cache and env-var-leak handling is independent of --include-runs.
    assert (fake_repo / ".pytest_cache").exists()


def test_clean_cli_include_cache(monkeypatch: pytest.MonkeyPatch, fake_repo: Path) -> None:
    monkeypatch.chdir(fake_repo)
    runner = CliRunner()
    result = runner.invoke(app, ["clean", "--include-cache"])
    assert result.exit_code == 0, result.stdout
    assert not (fake_repo / ".pytest_cache").exists()
    assert not (fake_repo / "chimera" / "__pycache__").exists()
    # The venv cache must survive.
    assert (fake_repo / ".venv" / "lib" / "__pycache__").exists()


def test_clean_cli_envvar_leak_default(monkeypatch: pytest.MonkeyPatch, fake_repo: Path) -> None:
    """The literal ``$CHIMERA_*`` dir is removed by default — no flag
    needed, since it can only exist as a result of an unset env var
    leaking through a payload template."""
    monkeypatch.chdir(fake_repo)
    runner = CliRunner()
    result = runner.invoke(app, ["clean"])
    assert result.exit_code == 0, result.stdout
    assert not (fake_repo / "$CHIMERA_LAUNCHAGENTS_DIR").exists()
