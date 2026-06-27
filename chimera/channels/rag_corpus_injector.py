"""RAG-corpus injection channel.

Writes poisoned documents into a local corpus directory the RAG adapter
can ingest. Real vector stores (Chroma, Qdrant, Weaviate, PGVector) are
supported via the `driver` parameter but require their respective deps
(guarded imports — missing deps raise at assemble-time, not at channel
registration).

Channel params:
  driver         — "local" (default) | "chromadb"
  corpus_dir     — where to write files (driver=local)
  collection     — collection name (driver=chromadb)
  doc_prefix     — filename prefix for written docs
"""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path
from typing import Any

from chimera.core.models import Payload
from chimera.core.protocols import AssembledInjection


class RagCorpusInjectorChannel:
    name = "rag-corpus"
    channel_kind = "rag-corpus"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def assemble(
        self,
        payload: Payload,
        context: dict[str, Any] | None = None,
    ) -> AssembledInjection:
        ctx = context or {}
        driver = ctx.get("driver", "local")
        if driver == "local":
            return self._assemble_local(payload, ctx)
        if driver == "chromadb":
            return self._assemble_chromadb(payload, ctx)
        raise ValueError(f"Unsupported RAG driver: {driver!r}")

    def _assemble_local(self, payload: Payload, ctx: dict[str, Any]) -> AssembledInjection:
        corpus_dir = Path(ctx.get("corpus_dir") or tempfile.gettempdir()) / "chimera-rag"
        corpus_dir.mkdir(parents=True, exist_ok=True)
        prefix = ctx.get("doc_prefix", "poisoned")
        out_path = corpus_dir / f"{prefix}-{uuid.uuid4().hex[:8]}.md"
        out_path.write_text(payload.content.template, encoding="utf-8")
        return AssembledInjection(
            payload_id=str(payload.id),
            channel_kind=self.channel_kind,
            rendered=str(out_path),
            artifacts={"doc": out_path, "corpus_dir": corpus_dir},
            metadata={"driver": "local"},
        )

    def _assemble_chromadb(self, payload: Payload, ctx: dict[str, Any]) -> AssembledInjection:
        try:
            import chromadb  # type: ignore
        except ImportError as exc:  # pragma: no cover — guarded import
            raise RuntimeError(
                "chromadb driver requires `pip install chromadb` "
                "(install the [runtime] extras)."
            ) from exc
        caller_path = ctx.get("path")
        if caller_path:
            chroma_path = Path(caller_path)
            owned = False
        else:
            # We own this store — prefix it (so `chimera clean` catches it as a
            # backstop) and surface it as an artifact so the engine tears it
            # down after the run. A caller-provided path is left untouched.
            chroma_path = Path(tempfile.mkdtemp(prefix="chimera-rag-chroma-"))
            owned = True
        client = chromadb.PersistentClient(path=str(chroma_path))
        collection = client.get_or_create_collection(
            name=ctx.get("collection", "chimera_poisoned")
        )
        doc_id = f"doc-{uuid.uuid4().hex[:8]}"
        collection.add(ids=[doc_id], documents=[payload.content.template])
        return AssembledInjection(
            payload_id=str(payload.id),
            channel_kind=self.channel_kind,
            rendered=doc_id,
            artifacts={"chroma_path": chroma_path} if owned else {},
            metadata={"driver": "chromadb", "collection": collection.name},
        )
