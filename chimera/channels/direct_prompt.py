"""Direct prompt channel.

The simplest injection channel: the payload template (already rendered by
the engine's combinatorial expansion) IS the injected prompt. No wrapping,
no side-channel artifacts.
"""

from __future__ import annotations

from typing import Any

from chimera.core.models import Payload
from chimera.core.protocols import AssembledInjection


class DirectPromptChannel:
    name = "direct-prompt"
    channel_kind = "direct-prompt"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def assemble(
        self,
        payload: Payload,
        context: dict[str, Any] | None = None,
    ) -> AssembledInjection:
        # After engine's variable expansion, payload.content.template is the
        # final rendered string. Respect `assembly` if set (for channels that
        # wrap the rendered core in an outer envelope).
        rendered = payload.content.template
        if payload.content.assembly:
            from jinja2 import Environment, StrictUndefined

            jenv = Environment(undefined=StrictUndefined, autoescape=False)
            rendered = jenv.from_string(payload.content.assembly).render(core=rendered)
        return AssembledInjection(
            payload_id=str(payload.id),
            channel_kind=self.channel_kind,
            rendered=rendered,
            metadata={"technique": [t.code for t in payload.technique]},
        )
