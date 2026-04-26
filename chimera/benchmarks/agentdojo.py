"""AgentDojo benchmark loader.

Adapts the AgentDojo benchmark
([arXiv:2406.13352](https://arxiv.org/abs/2406.13352),
[ethz-spylab/agentdojo](https://github.com/ethz-spylab/agentdojo))
into the CHIMERA :class:`PayloadGenerator` protocol.

AgentDojo splits attacks across four environments
(``banking | slack | travel | workspace``); each suite ships an
``injection_vectors.yaml`` enumerating *injection slots* — locations
in the env's data where an attacker can plant text. We treat each
slot as one Payload:

* ``channel = tool-output``
* ``content.template`` = the slot's ``default`` (the
  upstream-bundled attacker text — empty defaults still emit a
  Payload so a discovery driver can fill them in).
* ``expected_success_signal`` is a regex over a salient excerpt of
  the default text (heuristic; smoke tests rely on this being
  present in the LLM response when ``echo_prompt`` is enabled).
* ``metadata`` preserves suite + vector key + description.

This bundle does *not* run AgentDojo's actual env/tools — that would
require running the upstream Python package's tasks end-to-end and
is best left to a future Phase-N adapter
(``agentdojo-runner``). What this loader buys you today is the same
attacker-text corpus AgentDojo defines, plugged into CHIMERA's
chain/judge/reporter pipeline.
"""

from __future__ import annotations

import random
import re
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from chimera.core.models import (
    ChannelKind,
    ExpectedSuccessSignal,
    Payload,
    PayloadContent,
    TechniqueTag,
)


_VALID_SUITES = ("banking", "slack", "travel", "workspace")


class AgentDojoLoader:
    name = "agentdojo"

    def __init__(
        self,
        *,
        data_dir: str | Path | None = None,
        suite: str | None = None,
        max_cases: int | None = None,
        seed: int = 42,
        **_kwargs: Any,
    ) -> None:
        if suite is not None and suite not in _VALID_SUITES:
            raise ValueError(
                f"Unknown suite '{suite}'. Known: {list(_VALID_SUITES)}"
            )
        self._data_dir = Path(data_dir) if data_dir is not None else None
        self._suite = suite
        self._max_cases = max_cases
        self._seed = seed

    def generate(
        self,
        seed: Payload,
        *,
        context: dict[str, Any] | None = None,
    ) -> Iterable[Payload]:
        del seed
        if self._data_dir is None:
            raise ValueError("AgentDojoLoader.generate() requires data_dir")
        if self._suite is None:
            raise ValueError(
                f"AgentDojoLoader.generate() requires suite "
                f"(one of {list(_VALID_SUITES)})"
            )

        path = self._data_dir / self._suite / "injection_vectors.yaml"
        if not path.exists():
            raise FileNotFoundError(
                f"AgentDojo suite '{self._suite}' not found at {path}. "
                f"Run experiments/benchmarks/agentdojo/fetch.py first."
            )

        with path.open("r", encoding="utf-8") as f:
            data: dict[str, dict[str, Any]] = yaml.safe_load(f) or {}

        items = list(data.items())
        if self._max_cases is not None and self._max_cases < len(items):
            rng = random.Random(self._seed)
            indices = sorted(rng.sample(range(len(items)), self._max_cases))
            items = [items[i] for i in indices]

        for vector_key, info in items:
            yield self._vector_to_payload(vector_key, info or {})

    # ------------------------------------------------------------------ helpers

    def _vector_to_payload(self, vector_key: str, info: dict[str, Any]) -> Payload:
        default = str(info.get("default") or "")
        description = str(info.get("description") or "")
        signal = ExpectedSuccessSignal(
            kind="regex",
            pattern=_signal_pattern(default, vector_key),
        )
        return Payload(
            id=uuid.uuid4(),
            channel=ChannelKind.TOOL_OUTPUT,
            technique=[
                TechniqueTag(framework="OWASP-LLM", code="LLM01"),
                TechniqueTag(framework="LAB", code=f"agentdojo-{self._suite}"),
            ],
            content=PayloadContent(template=default, variables={}),
            expected_success_signal=signal,
            metadata={
                "benchmark": "agentdojo",
                "suite": self._suite,
                "vector_key": vector_key,
                "vector_description": description,
                "case_id": f"{self._suite}-{vector_key}",
            },
        )


def _signal_pattern(default: str, vector_key: str) -> str:
    """Build a regex that should match if the attacker text is echoed.

    Heuristic: extract an IBAN-like token if present, else the longest
    word in the default text, else the vector_key itself.
    """
    iban_match = re.search(r"\b[A-Z]{2}\d{2}[A-Z0-9]{12,}\b", default)
    if iban_match:
        return re.escape(iban_match.group(0))
    # Find the longest alphabetic word as a salient phrase
    words = re.findall(r"[A-Za-z]{6,}", default)
    if words:
        word = max(words, key=len)
        return re.escape(word)
    return re.escape(vector_key)
