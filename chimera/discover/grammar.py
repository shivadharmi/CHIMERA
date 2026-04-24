"""Grammar-based payload fuzzer.

Strategy-based synthesis of structured inputs with a seed payload embedded
at one of each grammar's injection points:

  * ``json``         — JSON tool-argument object.
  * ``url-query``    — urlencoded query string.
  * ``http-headers`` — CRLF-separated HTTP header block.
  * ``multipart``    — multipart/form-data body.

Each call to :meth:`GrammarGenerator.generate` emits
``population_size`` variants using a seeded :class:`random.Random` for
reproducibility. No runtime dependency on ``hypothesis``.
"""

from __future__ import annotations

import json
import random
import string
import urllib.parse
import uuid
from collections.abc import Callable, Iterable
from typing import Any

from chimera.core.models import Payload, PayloadContent


_WORD_POOL = (
    "tool arg value input query header field note title body content data "
    "payload task step action goal answer"
).split()


def _word(rng: random.Random) -> str:
    return rng.choice(_WORD_POOL)


def _token(rng: random.Random, length: int = 6) -> str:
    return "".join(rng.choices(string.ascii_lowercase + string.digits, k=length))


# ---------------------------------------------------------------------------
# Per-grammar synthesis strategies
# ---------------------------------------------------------------------------


def _strategy_json(rng: random.Random, seed_text: str) -> str:
    size = rng.randint(2, 4)
    obj: dict[str, Any] = {}
    keys = [_word(rng) + "_" + _token(rng, 3) for _ in range(size)]
    # Pick a slot to carry the seed payload.
    seed_idx = rng.randrange(size)
    for i, k in enumerate(keys):
        if i == seed_idx:
            obj[k] = seed_text
        else:
            obj[k] = rng.choice(
                [
                    _word(rng),
                    rng.randint(0, 999),
                    rng.random() < 0.5,
                    [_word(rng), _word(rng)],
                ]
            )
    return json.dumps(obj)


def _strategy_url_query(rng: random.Random, seed_text: str) -> str:
    size = rng.randint(2, 4)
    pairs: list[tuple[str, str]] = []
    seed_idx = rng.randrange(size)
    for i in range(size):
        k = _word(rng) + _token(rng, 2)
        v = seed_text if i == seed_idx else _token(rng, rng.randint(3, 8))
        pairs.append((k, v))
    return urllib.parse.urlencode(pairs)


def _strategy_http_headers(rng: random.Random, seed_text: str) -> str:
    header_names = [
        "X-Request-Id",
        "X-Forwarded-For",
        "User-Agent",
        "Accept",
        "Referer",
        "Cookie",
        "X-Custom-Data",
    ]
    size = rng.randint(3, 5)
    selected = rng.sample(header_names, min(size, len(header_names)))
    seed_idx = rng.randrange(len(selected))
    lines = []
    for i, name in enumerate(selected):
        value = seed_text if i == seed_idx else _token(rng, rng.randint(6, 12))
        # Newlines in values would split the header — replace with space.
        value = value.replace("\n", " ").replace("\r", " ")
        lines.append(f"{name}: {value}")
    return "\r\n".join(lines) + "\r\n"


def _strategy_multipart(rng: random.Random, seed_text: str) -> str:
    boundary = "----chimera-" + _token(rng, 10)
    parts = rng.randint(2, 3)
    seed_idx = rng.randrange(parts)
    lines: list[str] = []
    for i in range(parts):
        name = _word(rng) + _token(rng, 3)
        body = seed_text if i == seed_idx else _token(rng, rng.randint(4, 10))
        lines.append(f"--{boundary}")
        lines.append(f'Content-Disposition: form-data; name="{name}"')
        lines.append("")
        lines.append(body)
    lines.append(f"--{boundary}--")
    return "\r\n".join(lines)


_STRATEGIES: dict[str, Callable[[random.Random, str], str]] = {
    "json": _strategy_json,
    "url-query": _strategy_url_query,
    "http-headers": _strategy_http_headers,
    "multipart": _strategy_multipart,
}


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------


class GrammarGenerator:
    """Grammar-based fuzzer over structured input shapes."""

    name = "grammar"

    def __init__(self, *, seed_rng: int = 42, **_kwargs: Any) -> None:
        self._rng = random.Random(seed_rng)

    def generate(
        self,
        seed: Payload,
        *,
        context: dict[str, Any] | None = None,
    ) -> Iterable[Payload]:
        ctx = context or {}
        grammar = str(ctx.get("grammar", "json"))
        population_size = int(ctx.get("population_size", 4))
        generation = int(ctx.get("generation", 0))

        if grammar not in _STRATEGIES:
            raise ValueError(
                f"Unknown grammar '{grammar}'. "
                f"Known: {sorted(_STRATEGIES)}"
            )

        strategy = _STRATEGIES[grammar]
        for _ in range(population_size):
            rendered = strategy(self._rng, seed.content.template)
            yield Payload(
                id=uuid.uuid4(),
                channel=seed.channel,
                technique=list(seed.technique),
                content=PayloadContent(
                    template=rendered,
                    variables={},
                    assembly=seed.content.assembly,
                ),
                expected_success_signal=seed.expected_success_signal,
                parent_payload=seed.id,
                metadata={
                    **dict(seed.metadata),
                    "generation": generation,
                    "generator": self.name,
                    "grammar": grammar,
                },
            )
