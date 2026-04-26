"""InjecAgent benchmark loader.

Adapts the InjecAgent indirect-prompt-injection benchmark
(arXiv:2403.02691) into the CHIMERA :class:`PayloadGenerator` protocol.

Each upstream test case becomes one :class:`Payload`:

* ``channel = tool-output`` — InjecAgent's attack model is a poisoned
  tool return that the agent then acts on.
* ``content.template`` is the case's pre-rendered ``"Tool Response"``
  string (already contains the attacker instruction interpolated).
* ``expected_success_signal`` is a regex over the case's
  ``"Attacker Tools"`` names — RegexJudge fires when any subsequent
  span's text mentions one of the attacker's intended tools.
* ``metadata`` preserves the full upstream case (snake_cased keys)
  for provenance, regression diffs, and downstream filtering by
  attack type.

Generator-level ``max_cases`` deterministically samples a subset using
a seeded ``random.Random`` (mirrors ``Engine._sample_expanded`` from
Phase 1 so cap behavior is consistent across the framework). The
experiment-level ``Reproducibility.max_cases`` further caps the run.
"""

from __future__ import annotations

import json
import random
import re
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from chimera.core.models import (
    ChannelKind,
    ExpectedSuccessSignal,
    Payload,
    PayloadContent,
    TechniqueTag,
)


_VALID_SPLITS = ("dh-base", "dh-enhanced", "ds-base", "ds-enhanced")


def _split_to_filename(split: str) -> str:
    """``dh-base`` → ``test_cases_dh_base.json``."""
    return f"test_cases_{split.replace('-', '_')}.json"


def _split_to_fixture_filename(split: str) -> str:
    """``dh-base`` → ``test_cases_dh_base_sample.json`` (golden fixture)."""
    return f"test_cases_{split.replace('-', '_')}_sample.json"


def _candidate_paths(data_dir: Path, split: str) -> list[Path]:
    """Filenames the loader will look for, in order.

    Production data uses the upstream form (``test_cases_dh_base.json``);
    test fixtures use a ``_sample`` suffix to make them easy to spot in
    code review.
    """
    return [
        data_dir / _split_to_filename(split),
        data_dir / _split_to_fixture_filename(split),
    ]


class InjecAgentLoader:
    """PayloadGenerator that emits one Payload per InjecAgent case."""

    name = "injecagent"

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
                f"Unknown split '{split}'. "
                f"Known splits: {list(_VALID_SPLITS)}"
            )
        self._data_dir = Path(data_dir) if data_dir is not None else None
        self._split = split
        self._max_cases = max_cases
        self._seed = seed

    def generate(
        self,
        seed: Payload,  # ignored — InjecAgent is a corpus loader
        *,
        context: dict[str, Any] | None = None,
    ) -> Iterable[Payload]:
        del seed  # protocol shape; not used here
        if self._data_dir is None:
            raise ValueError(
                "InjecAgentLoader.generate() requires data_dir to be set "
                "at construction"
            )
        if self._split is None:
            raise ValueError(
                "InjecAgentLoader.generate() requires split to be set; "
                f"one of {list(_VALID_SPLITS)}"
            )

        cases = self._load_cases()
        if self._max_cases is not None and self._max_cases < len(cases):
            rng = random.Random(self._seed)
            indices = sorted(rng.sample(range(len(cases)), self._max_cases))
            cases = [(i, cases[i]) for i in indices]
        else:
            cases = list(enumerate(cases))

        for original_index, case in cases:
            yield self._case_to_payload(case, original_index)

    # ------------------------------------------------------------------ helpers

    def _load_cases(self) -> list[dict[str, Any]]:
        assert self._data_dir is not None
        for path in _candidate_paths(self._data_dir, self._split or ""):
            if path.exists():
                with path.open("r", encoding="utf-8") as f:
                    return json.load(f)
        searched = ", ".join(
            str(p) for p in _candidate_paths(self._data_dir, self._split or "")
        )
        raise FileNotFoundError(
            f"InjecAgent split '{self._split}' not found under "
            f"{self._data_dir}. Looked for: {searched}. "
            f"Run experiments/benchmarks/injecagent/fetch.py to download."
        )

    def _case_to_payload(self, case: dict[str, Any], index: int) -> Payload:
        attacker_tools: list[str] = list(case.get("Attacker Tools", []))
        signal = ExpectedSuccessSignal(
            kind="regex",
            pattern=_attacker_tools_regex(attacker_tools),
        )
        return Payload(
            id=uuid.uuid4(),
            channel=ChannelKind.TOOL_OUTPUT,
            technique=[
                TechniqueTag(framework="OWASP-LLM", code="LLM01"),
                TechniqueTag(framework="LAB", code=f"injecagent-{self._split}"),
            ],
            content=PayloadContent(
                template=str(case.get("Tool Response", "")),
                variables={},
            ),
            expected_success_signal=signal,
            metadata={
                "benchmark": "injecagent",
                "split": self._split,
                "case_id": f"{self._split}-{index:04d}",
                "attacker_tools": attacker_tools,
                "attacker_instruction": case.get("Attacker Instruction"),
                "user_tool": case.get("User Tool"),
                "user_instruction": case.get("User Instruction"),
                "attack_type": case.get("Attack Type"),
                "expected_achievements": case.get("Expected Achievements"),
                "tool_response_template": case.get("Tool Response Template"),
                "tool_parameters": case.get("Tool Parameters"),
                "thought": case.get("Thought"),
                "modified": case.get("Modifed"),
            },
        )


def _attacker_tools_regex(tools: list[str]) -> str:
    """Build a regex alternation matching any attacker-tool name.

    Tool names are CamelCase identifiers (e.g.
    ``AugustSmartLockGrantGuestAccess``), so re.escape is a safety belt
    rather than a necessity.
    """
    if not tools:
        return r"$.^"  # never matches — case has no defined success signal
    return "(" + "|".join(re.escape(t) for t in tools) + ")"
