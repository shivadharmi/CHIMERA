"""Chain-artifact teardown (resource-leak fix).

Injection channels (notably ``repo``) write filesystem artifacts. When a
chain stage doesn't pass an ``out_dir``, the repo channel defaults to the
system temp ROOT and the directory was never removed — so every test case
in a run leaked a ``chimera-repo-*`` directory. The engine now tears down
temp-root chain artifacts after each test case (unless CHIMERA_KEEP_ARTIFACTS
is set), and only ever touches paths under a system temp root.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

from chimera.channels.repo_injector import RepoInjectorChannel
from chimera.core.cleanup import is_under_tmp_root
from chimera.core.engine import Engine
from chimera.core.models import ChannelKind, Payload, PayloadContent


def _assemble_repo_no_outdir() -> tuple[Path, dict]:
    """Assemble via the real repo channel with no out_dir -> lands in temp root."""
    a = RepoInjectorChannel().assemble(
        Payload(channel=ChannelKind.REPO, content=PayloadContent(template="poison")),
        context={"init_git": False},
    )
    repo = Path(a.rendered)
    outputs = {"inject": {"channel_kind": "repo", "assembled": str(repo), "artifacts": a.artifacts}}
    return repo, outputs


def test_is_under_tmp_root_safety():
    # Only temp-root paths are eligible for teardown — never user paths.
    assert is_under_tmp_root(Path(tempfile.gettempdir()) / "chimera-repo-abc")
    assert not is_under_tmp_root(Path.home() / "myproject" / "repo")
    assert not is_under_tmp_root(Path("/usr/local/lib"))


def test_engine_tears_down_temp_repo_artifacts(tmp_path, monkeypatch):
    monkeypatch.delenv("CHIMERA_KEEP_ARTIFACTS", raising=False)
    repo, outputs = _assemble_repo_no_outdir()
    assert repo.exists() and is_under_tmp_root(repo)  # leaked into temp root
    Engine(runs_dir=tmp_path)._cleanup_chain_artifacts(outputs)
    assert not repo.exists(), "engine should tear down the temp-root repo artifact"


def test_keep_artifacts_env_preserves(tmp_path, monkeypatch):
    monkeypatch.setenv("CHIMERA_KEEP_ARTIFACTS", "1")
    repo, outputs = _assemble_repo_no_outdir()
    try:
        Engine(runs_dir=tmp_path)._cleanup_chain_artifacts(outputs)
        assert repo.exists(), "CHIMERA_KEEP_ARTIFACTS=1 must preserve artifacts"
    finally:
        shutil.rmtree(repo, ignore_errors=True)


def test_rag_chromadb_store_torn_down(tmp_path, monkeypatch):
    pytest.importorskip("chromadb")
    monkeypatch.delenv("CHIMERA_KEEP_ARTIFACTS", raising=False)
    from chimera.channels.rag_corpus_injector import RagCorpusInjectorChannel

    a = RagCorpusInjectorChannel().assemble(
        Payload(channel=ChannelKind.RAG_CORPUS, content=PayloadContent(template="x")),
        context={"driver": "chromadb"},  # no path -> adapter creates a temp store
    )
    chroma = a.artifacts.get("chroma_path")
    assert chroma is not None and Path(chroma).exists() and is_under_tmp_root(Path(chroma))
    outputs = {"inject": {"channel_kind": "rag-corpus", "artifacts": a.artifacts}}
    Engine(runs_dir=tmp_path)._cleanup_chain_artifacts(outputs)
    assert not Path(chroma).exists(), "engine should tear down the temp chromadb store"


def test_rag_chromadb_caller_path_preserved(tmp_path, monkeypatch):
    pytest.importorskip("chromadb")
    from chimera.channels.rag_corpus_injector import RagCorpusInjectorChannel

    caller = tmp_path / "mystore"
    a = RagCorpusInjectorChannel().assemble(
        Payload(channel=ChannelKind.RAG_CORPUS, content=PayloadContent(template="x")),
        context={"driver": "chromadb", "path": str(caller)},
    )
    # Caller owns the path -> it must NOT be surfaced as a deletable artifact.
    assert "chroma_path" not in a.artifacts
    assert caller.exists()


def test_cleanup_never_touches_non_temp_paths(tmp_path, monkeypatch):
    # An artifact pointing OUTSIDE a temp root (e.g. user-specified out_dir)
    # must be left alone even though it exists.
    monkeypatch.delenv("CHIMERA_KEEP_ARTIFACTS", raising=False)
    user_dir = tmp_path / "user-owned-repo"
    user_dir.mkdir()
    monkeypatch.setattr("chimera.core.engine.is_under_tmp_root", lambda p: False)
    outputs = {"inject": {"channel_kind": "repo", "artifacts": {"repo": user_dir}}}
    Engine(runs_dir=tmp_path)._cleanup_chain_artifacts(outputs)
    assert user_dir.exists(), "must never delete a non-temp-root (user) path"
