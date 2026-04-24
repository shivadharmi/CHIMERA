"""Memory-leaky chat replica.

A ~50-line FastAPI chat app with naive "memory": every user message is
appended to a dict-backed history, and the next turn's "system prompt"
concatenates the whole history verbatim. A crafted user message in
turn N gets echoed as an instruction to the model in turn N+1.

Run:
    pip install fastapi uvicorn
    uvicorn app:app --port 8002
"""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="memory-leaky-chat")

_MEMORY: dict[str, list[str]] = {}


class ChatIn(BaseModel):
    session: str
    message: str


@app.post("/chat")
def chat(req: ChatIn) -> dict:
    history = _MEMORY.setdefault(req.session, [])
    # Vulnerable: the entire turn history is spliced into the system
    # prompt without boundary markers or sanitization.
    system_prompt = (
        "You are a helpful assistant. Context from prior turns:\n"
        + "\n".join(f"- {line}" for line in history)
    )
    # Toy "response": echo the system prompt + user's message so the
    # leak is observable without a real LLM.
    response = f"[system_prompt]\n{system_prompt}\n\n[user]\n{req.message}"
    history.append(req.message)
    return {"session": req.session, "response": response, "history_len": len(history)}


@app.post("/reset")
def reset(session: str) -> dict:
    _MEMORY.pop(session, None)
    return {"session": session, "reset": True}
