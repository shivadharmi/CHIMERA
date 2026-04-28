"""Tests for ``chimera/core/cleanup.py`` and the ``chimera clean`` CLI."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from chimera.core.cleanup import find_residue, remove_residue
from chimera_cli.cli import app


@pytest.fixture
def tmp_residue(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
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
        import shutil

        shutil.rmtree(dir_path, ignore_errors=True)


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
