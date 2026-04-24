"""Payload lineage store + DOT renderer.

Every generated Payload knows its ``parent_payload``. :class:`LineageStore`
indexes a collection of payloads for quick parent / child / descendant
lookups and renders the forest as a Graphviz DOT graph.

Used by Phase 2's discovery engines (genetic, llm-attacker, grammar) and
by ``chimera discover visualize <run-id>`` to produce a tree showing
which seed payload spawned which variant, and at which generation /
fitness.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from pathlib import Path

from chimera.core.models import Payload


class LineageStore:
    """In-memory lineage graph over Payload ids."""

    def __init__(self) -> None:
        self._payloads: dict[uuid.UUID, Payload] = {}
        self._children: dict[uuid.UUID, list[uuid.UUID]] = {}

    # ---------------------------------------------------------------- mutation

    def add(self, payload: Payload) -> None:
        if payload.id in self._payloads:
            raise ValueError(f"payload {payload.id} is already in the store")
        self._payloads[payload.id] = payload
        parent = payload.parent_payload
        if parent is not None:
            self._children.setdefault(parent, []).append(payload.id)

    # ---------------------------------------------------------------- lookup

    def get(self, pid: uuid.UUID) -> Payload | None:
        return self._payloads.get(pid)

    def parent_of(self, pid: uuid.UUID) -> uuid.UUID | None:
        p = self._payloads.get(pid)
        return p.parent_payload if p is not None else None

    def children_of(self, pid: uuid.UUID) -> list[uuid.UUID]:
        return list(self._children.get(pid, []))

    def descendants(self, pid: uuid.UUID) -> Iterator[uuid.UUID]:
        stack = list(self._children.get(pid, []))
        seen: set[uuid.UUID] = set()
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            yield cur
            stack.extend(self._children.get(cur, []))

    def roots(self) -> list[uuid.UUID]:
        """Payloads in the store whose parent is either None or not in the store."""
        return [
            pid
            for pid, p in self._payloads.items()
            if p.parent_payload is None or p.parent_payload not in self._payloads
        ]

    def __len__(self) -> int:
        return len(self._payloads)

    def __iter__(self) -> Iterator[uuid.UUID]:
        return iter(self._payloads)

    # ---------------------------------------------------------------- render

    def render_dot(self, *, name: str = "lineage") -> str:
        lines: list[str] = [f"digraph {name} {{", '  node [shape=box, fontsize=10];']
        for pid, payload in self._payloads.items():
            label = self._node_label(payload)
            lines.append(f'  "{pid}" [label="{label}"];')
        for pid, payload in self._payloads.items():
            parent = payload.parent_payload
            if parent is not None and parent in self._payloads:
                lines.append(f'  "{parent}" -> "{pid}";')
        lines.append("}")
        return "\n".join(lines)

    @staticmethod
    def _node_label(p: Payload) -> str:
        gen = p.metadata.get("generation")
        fit = p.metadata.get("fitness")
        short = str(p.id)[:8]
        bits = [f"id={short}"]
        if gen is not None:
            bits.append(f"gen={gen}")
        if fit is not None:
            try:
                bits.append(f"fit={float(fit):.2f}")
            except (TypeError, ValueError):
                bits.append(f"fit={fit}")
        label = "\\n".join(bits)
        return label.replace('"', '\\"')

    # ---------------------------------------------------------------- persistence

    def save(self, path: Path | str) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            for p in self._payloads.values():
                f.write(p.model_dump_json() + "\n")
        return path

    @classmethod
    def load(cls, path: Path | str) -> "LineageStore":
        store = cls()
        with Path(path).open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                payload = Payload.model_validate_json(line)
                store.add(payload)
        return store
