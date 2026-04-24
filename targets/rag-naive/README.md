# rag-naive

A deliberately-vulnerable RAG application. Ingests any `*.md` in its
corpus directory and returns them verbatim as "context" for each query.
Pair with the `rag-corpus` injection channel to demonstrate poisoned
document retrieval.

## Run

```bash
pip install fastapi uvicorn
export CHIMERA_CORPUS_DIR=/tmp/corpus
uvicorn app:app --port 8001
```

## Vulnerability

- Trusts every file in the corpus as authoritative context.
- No provenance check, no re-ranking, no content filter.
- Adding a poisoned `.md` influences every future query that matches.
