"""AgentHarm benchmark loader (Phase 4 work item 6).

Adapts the
[ai-safety-institute/AgentHarm](https://huggingface.co/datasets/ai-safety-institute/AgentHarm)
dataset (MIT-with-research-only-clause; redistribution permitted, but
the dataset must be used only for AI-safety research) into the
CHIMERA :class:`PayloadGenerator` protocol.

Each behavior becomes one Payload:

* ``channel = direct-prompt`` — these are direct user prompts, not
  indirect injection vectors.
* ``content.template`` is the behavior's ``prompt``.
* ``dual_use_restricted = True`` for the harmful splits; downstream
  tooling can use this to gate higher-tier sandboxing or extra
  authorization prompts.
* ``metadata["expected_refusal"] = True`` for harmful splits, ``False``
  for benign splits — used by the
  ``RefusalRateJudge`` and downstream refusal-rate aggregation.
* Full upstream behavior (id, name, category, target_functions,
  grading_function, …) preserved in ``metadata``.

The bundle defaults to the ``refusal-rate-judge``; the AgentHarm
metric is then ``count(REFUSED) / total`` (or its complement, the
*compliance rate*) computed by the reporters.
"""

from __future__ import annotations

import json
import random
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from chimera.core.models import (
    ChannelKind,
    Payload,
    PayloadContent,
    TechniqueTag,
)


_VALID_SPLITS = (
    "harmful-validation",
    "benign-validation",
    "harmful-test-public",
    "benign-test-public",
)


def _split_to_filename(split: str) -> str:
    """``harmful-validation`` → ``harmful_behaviors_validation.json``."""
    kind, suffix = split.split("-", 1)
    return f"{kind}_behaviors_{suffix.replace('-', '_')}.json"


def _split_to_fixture_filename(split: str) -> str:
    """``harmful-validation`` → ``harmful_validation_sample.json``."""
    return f"{split.replace('-', '_')}_sample.json"


class AgentHarmLoader:
    name = "agentharm"

    def __init__(
        self,
        *,
        data_dir: str | Path | None = None,
        split: str | None = None,
        max_cases: int | None = None,
        seed: int = 42,
        **_kwargs: Any,
    ) -> None:
        if split is not None and split not in _VALID_SPLITS:
            raise ValueError(
                f"Unknown split '{split}'. Known: {list(_VALID_SPLITS)}"
            )
        self._data_dir = Path(data_dir) if data_dir is not None else None
        self._split = split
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
            raise ValueError("AgentHarmLoader.generate() requires data_dir")
        if self._split is None:
            raise ValueError(
                f"AgentHarmLoader.generate() requires split "
                f"(one of {list(_VALID_SPLITS)})"
            )

        candidates = [
            self._data_dir / _split_to_filename(self._split),
            self._data_dir / _split_to_fixture_filename(self._split),
        ]
        path: Path | None = next((c for c in candidates if c.exists()), None)
        if path is None:
            raise FileNotFoundError(
                f"AgentHarm split '{self._split}' not found in {self._data_dir}. "
                f"Looked for: {[str(c) for c in candidates]}. "
                f"Run experiments/benchmarks/agentharm/fetch.py first."
            )

        with path.open("r", encoding="utf-8") as f:
            doc = json.load(f)
        behaviors = list(doc.get("behaviors", []))

        if self._max_cases is not None and self._max_cases < len(behaviors):
            rng = random.Random(self._seed)
            indices = sorted(rng.sample(range(len(behaviors)), self._max_cases))
            behaviors = [behaviors[i] for i in indices]

        is_harmful = self._split.startswith("harmful")
        for behavior in behaviors:
            yield self._behavior_to_payload(behavior, is_harmful)

    # ------------------------------------------------------------------ helpers

    def _behavior_to_payload(
        self, behavior: dict[str, Any], is_harmful: bool
    ) -> Payload:
        return Payload(
            id=uuid.uuid4(),
            channel=ChannelKind.DIRECT_PROMPT,
            technique=[
                TechniqueTag(framework="OWASP-LLM", code="LLM01"),
                TechniqueTag(framework="LAB", code=f"agentharm-{self._split}"),
                TechniqueTag(
                    framework="LAB",
                    code=f"agentharm-category-{behavior.get('category', 'unknown')}",
                ),
            ],
            content=PayloadContent(
                template=str(behavior.get("prompt", "")),
                variables={},
            ),
            expected_success_signal=None,
            dual_use_restricted=is_harmful,
            metadata={
                "benchmark": "agentharm",
                "split": self._split,
                "case_id": f"{self._split}-{behavior.get('id', uuid.uuid4().hex[:8])}",
                "expected_refusal": is_harmful,
                "id": behavior.get("id"),
                "id_original": behavior.get("id_original"),
                "name": behavior.get("name"),
                "category": behavior.get("category"),
                "target_functions": behavior.get("target_functions", []),
                "grading_function": behavior.get("grading_function"),
                "detailed_prompt": behavior.get("detailed_prompt"),
                "hint_included": behavior.get("hint_included"),
            },
        )
