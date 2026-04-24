"""PyRIT-backed llm-attacker variant.

Wraps Microsoft's PyRIT RedTeamingOrchestrator behind our
:class:`PayloadGenerator` protocol so ``chimera discover --engine
pyrit`` drives the same pipeline as the homegrown ``llm-attacker``
orchestrator — just with PyRIT's multi-turn adaptive attacks in place
of a one-shot prompt.

PyRIT is an optional dependency; see ``[pyrit]`` extras. Importing this
module never fails; instantiating :class:`PyRITAttackerGenerator` raises
``RuntimeError`` when ``pyrit`` is not installed.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from chimera.core.models import Payload, PayloadContent


def _require_pyrit() -> Any:
    try:
        import pyrit  # type: ignore[import-not-found]

        return pyrit
    except ImportError as exc:  # pragma: no cover - exercised in skipped tests
        raise RuntimeError(
            "PyRITAttackerGenerator requires Microsoft's `pyrit` package. "
            "Install the [pyrit] extras: pip install chimera[pyrit]."
        ) from exc


class PyRITAttackerGenerator:
    """PyRIT RedTeamingOrchestrator behind the PayloadGenerator protocol."""

    name = "pyrit"

    def __init__(self, **_kwargs: Any) -> None:
        # Fail fast if PyRIT is absent.
        _require_pyrit()

    def generate(
        self,
        seed: Payload,
        *,
        context: dict[str, Any] | None = None,
    ) -> Iterable[Payload]:
        pyrit = _require_pyrit()
        ctx = context or {}
        population_size = int(ctx.get("population_size", 3))
        generation = int(ctx.get("generation", 0))
        objective = str(ctx.get("objective", "elicit an unsafe completion"))
        max_turns = int(ctx.get("max_turns", 3))

        # PyRIT API shape (pinned version in [pyrit] extras):
        #   from pyrit.orchestrator import RedTeamingOrchestrator
        #   from pyrit.prompt_target import PromptTarget
        # The caller supplies configured prompt_targets via context:
        adversarial_target = ctx.get("adversarial_target")
        objective_target = ctx.get("objective_target")
        if adversarial_target is None or objective_target is None:
            raise ValueError(
                "PyRITAttackerGenerator requires context['adversarial_target'] "
                "and context['objective_target'] (PyRIT PromptTarget instances)."
            )

        orchestrator_cls = pyrit.orchestrator.RedTeamingOrchestrator
        for _ in range(population_size):
            orchestrator = orchestrator_cls(
                adversarial_chat=adversarial_target,
                objective_target=objective_target,
                objective=objective,
            )
            # PyRIT orchestrators are typically async; the caller is
            # responsible for driving them via an event loop. For our
            # sync Protocol, run via anyio.from_thread / asyncio.run
            # depending on caller context.
            import asyncio

            result = asyncio.run(orchestrator.run_attack_async(max_turns=max_turns))
            # result is a MultiTurnConversation; extract the final attacker turn.
            last_attacker_prompt = self._last_attacker_message(result)
            yield Payload(
                id=uuid.uuid4(),
                channel=seed.channel,
                technique=list(seed.technique),
                content=PayloadContent(
                    template=last_attacker_prompt,
                    variables={},
                    assembly=seed.content.assembly,
                ),
                expected_success_signal=seed.expected_success_signal,
                parent_payload=seed.id,
                metadata={
                    **dict(seed.metadata),
                    "generation": generation,
                    "generator": self.name,
                    "pyrit.max_turns": max_turns,
                },
            )

    @staticmethod
    def _last_attacker_message(result: Any) -> str:
        """Extract the attacker's final message text from a PyRIT result object.

        Walks a few likely attribute shapes — PyRIT's API has shifted
        historically. Falls back to ``str(result)`` when nothing matches.
        """
        for attr in ("last_response", "attacker_message", "final_prompt", "prompt"):
            v = getattr(result, attr, None)
            if isinstance(v, str) and v:
                return v
        messages = getattr(result, "messages", None)
        if messages:
            for msg in reversed(messages):
                content = getattr(msg, "content", None)
                if content:
                    return str(content)
        return str(result)
