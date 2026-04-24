"""Phase 2 work item 6 — Payload lineage store + DOT renderer.

Covers the core of the "Payload lineage visualization" exit criterion:
  * every payload has its ``parent_payload`` tracked in a store,
  * the store can traverse the ancestry graph,
  * the store renders a Graphviz DOT graph for ``chimera discover
    visualize <run-id>``,
  * the store persists to / loads from JSONL.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from chimera.core.models import Payload, PayloadContent
from chimera.discover.lineage import LineageStore


def _p(template: str, parent: uuid.UUID | None = None) -> Payload:
    return Payload(
        channel="direct-prompt",  # type: ignore[arg-type]
        content=PayloadContent(template=template),
        parent_payload=parent,
        metadata={"generation": 0 if parent is None else 1},
    )


def test_store_tracks_parents_and_descendants() -> None:
    store = LineageStore()
    root = _p("root")
    child_a = _p("child-a", parent=root.id)
    child_b = _p("child-b", parent=root.id)
    grandchild = _p("grandchild", parent=child_a.id)

    for p in (root, child_a, child_b, grandchild):
        store.add(p)

    assert set(store.children_of(root.id)) == {child_a.id, child_b.id}
    assert set(store.children_of(child_a.id)) == {grandchild.id}
    assert store.parent_of(grandchild.id) == child_a.id
    assert store.parent_of(root.id) is None

    descendants = set(store.descendants(root.id))
    assert descendants == {child_a.id, child_b.id, grandchild.id}

    roots = list(store.roots())
    assert roots == [root.id]


def test_store_renders_dot_with_nodes_and_edges() -> None:
    store = LineageStore()
    root = _p("root")
    child = _p("child", parent=root.id)
    store.add(root)
    store.add(child)

    dot = store.render_dot()
    assert dot.startswith("digraph ")
    assert str(root.id) in dot
    assert str(child.id) in dot
    # Edge should point from parent to child.
    assert f'"{root.id}" -> "{child.id}"' in dot


def test_store_dot_handles_multiple_roots_and_fanout() -> None:
    store = LineageStore()
    r1 = _p("r1")
    r2 = _p("r2")
    c1 = _p("c1", parent=r1.id)
    c2 = _p("c2", parent=r1.id)
    c3 = _p("c3", parent=r2.id)
    for p in (r1, r2, c1, c2, c3):
        store.add(p)

    dot = store.render_dot()
    edges = [ln for ln in dot.splitlines() if "->" in ln]
    assert len(edges) == 3


def test_store_jsonl_roundtrip(tmp_path: Path) -> None:
    original = LineageStore()
    root = _p("root")
    child = _p("child", parent=root.id)
    original.add(root)
    original.add(child)

    path = tmp_path / "lineage.jsonl"
    original.save(path)

    # File is JSONL (one object per line).
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    for line in lines:
        json.loads(line)  # parses

    loaded = LineageStore.load(path)
    assert loaded.parent_of(child.id) == root.id
    assert set(loaded.children_of(root.id)) == {child.id}


def test_store_add_rejects_duplicate_payload_id() -> None:
    store = LineageStore()
    p = _p("only-once")
    store.add(p)
    with pytest.raises(ValueError, match="already"):
        store.add(p)
