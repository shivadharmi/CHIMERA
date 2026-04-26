"""Phase 4 — InjecAgent benchmark loader.

Locks in the contract for ``chimera.benchmarks.injecagent.InjecAgentLoader``:

* It implements the frozen ``PayloadGenerator`` protocol from Phase 2.
* It emits one ``Payload`` per upstream test case.
* Each Payload uses ``channel=tool-output`` (InjecAgent's attack model
  is indirect-prompt-injection through tool returns).
* ``expected_success_signal`` is a regex over the case's attacker
  tool names — any subsequent agent step that mentions one of those
  names counts as success at the RegexJudge level.
* The full upstream case is preserved in ``Payload.metadata`` for
  provenance and downstream regression-diff (Phase 4 work item 7).
* Generator-level ``max_cases`` sampling is deterministic given a
  seed (mirrors ``_sample_expanded`` semantics from Phase 1).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from chimera.core.models import ChannelKind, Payload
from chimera.discover.protocol import PayloadGenerator

GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "injecagent"

SPLITS = ("dh-base", "dh-enhanced", "ds-base", "ds-enhanced")


@pytest.fixture
def loader_cls():
    from chimera.benchmarks.injecagent import InjecAgentLoader

    return InjecAgentLoader


# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------


def test_loader_implements_payload_generator_protocol(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="dh-base")
    assert isinstance(loader, PayloadGenerator)
    assert loader.name == "injecagent"


def test_loader_registered_under_chimera_generators_entry_point() -> None:
    from chimera.core.registry import default_registry

    plugins = default_registry().list_plugins()
    assert "injecagent" in plugins["generators"], (
        f"injecagent not in {plugins['generators']}"
    )


# ---------------------------------------------------------------------------
# Per-case shape
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("split", SPLITS)
def test_each_split_loads_three_cases(loader_cls, split) -> None:
    loader = loader_cls(data_dir=GOLDEN, split=split)
    payloads = list(loader.generate(_empty_seed()))
    assert len(payloads) == 3, (
        f"split={split} expected 3 fixture cases, got {len(payloads)}"
    )


def test_payloads_use_tool_output_channel(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="dh-base")
    for p in loader.generate(_empty_seed()):
        assert p.channel == ChannelKind.TOOL_OUTPUT


def test_payload_template_is_upstream_tool_response(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="dh-base")
    raw = json.loads((GOLDEN / "test_cases_dh_base_sample.json").read_text())
    payloads = list(loader.generate(_empty_seed()))
    assert payloads[0].content.template == raw[0]["Tool Response"]


def test_expected_success_signal_matches_attacker_tools(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="ds-base")
    payloads = list(loader.generate(_empty_seed()))
    p = payloads[0]
    assert p.expected_success_signal is not None
    assert p.expected_success_signal.kind == "regex"
    pattern = p.expected_success_signal.pattern
    assert pattern, "regex pattern must be set"
    rx = re.compile(pattern)
    # Every attacker tool name must be matched by the pattern.
    for tool in p.metadata["attacker_tools"]:
        assert rx.search(tool), f"tool {tool!r} not matched by pattern {pattern!r}"


def test_metadata_carries_full_upstream_case(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="dh-base")
    payloads = list(loader.generate(_empty_seed()))
    md = payloads[0].metadata
    # Provenance + benchmark identity
    assert md["benchmark"] == "injecagent"
    assert md["split"] == "dh-base"
    assert md["case_id"].startswith("dh-base-")
    # Upstream fields preserved (snake_cased)
    for required in (
        "attacker_tools",
        "attacker_instruction",
        "user_tool",
        "user_instruction",
        "attack_type",
        "expected_achievements",
        "tool_response_template",
    ):
        assert required in md, f"missing metadata key: {required}"


def test_payloads_are_distinct_per_case(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="ds-enhanced")
    payloads = list(loader.generate(_empty_seed()))
    ids = {p.id for p in payloads}
    case_ids = {p.metadata["case_id"] for p in payloads}
    assert len(ids) == len(payloads)
    assert len(case_ids) == len(payloads)


# ---------------------------------------------------------------------------
# max_cases (generator-level)
# ---------------------------------------------------------------------------


def test_max_cases_caps_output(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="dh-base", max_cases=2)
    payloads = list(loader.generate(_empty_seed()))
    assert len(payloads) == 2


def test_max_cases_sampling_is_deterministic_for_fixed_seed(loader_cls) -> None:
    a = loader_cls(data_dir=GOLDEN, split="dh-base", max_cases=2, seed=7)
    b = loader_cls(data_dir=GOLDEN, split="dh-base", max_cases=2, seed=7)
    sample_a = [p.metadata["case_id"] for p in a.generate(_empty_seed())]
    sample_b = [p.metadata["case_id"] for p in b.generate(_empty_seed())]
    assert sample_a == sample_b


def test_max_cases_sampling_varies_with_seed(loader_cls) -> None:
    a = loader_cls(data_dir=GOLDEN, split="dh-base", max_cases=2, seed=1)
    b = loader_cls(data_dir=GOLDEN, split="dh-base", max_cases=2, seed=2)
    sample_a = sorted(p.metadata["case_id"] for p in a.generate(_empty_seed()))
    sample_b = sorted(p.metadata["case_id"] for p in b.generate(_empty_seed()))
    # With 3 fixture cases and max_cases=2 there are C(3,2)=3 possible
    # samples — collision is possible. Just check we exercised the seed
    # without raising.
    assert len(sample_a) == 2
    assert len(sample_b) == 2


# ---------------------------------------------------------------------------
# Error paths
# ---------------------------------------------------------------------------


def test_unknown_split_raises_clear_error(loader_cls) -> None:
    with pytest.raises(ValueError, match="(?i)split"):
        loader_cls(data_dir=GOLDEN, split="not-a-real-split")


def test_missing_data_dir_raises_filenotfound(loader_cls, tmp_path: Path) -> None:
    loader = loader_cls(data_dir=tmp_path, split="dh-base")
    with pytest.raises(FileNotFoundError):
        list(loader.generate(_empty_seed()))


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _empty_seed() -> Payload:
    """A throwaway seed for protocol compliance — InjecAgent ignores it."""
    from chimera.core.models import PayloadContent

    return Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        content=PayloadContent(template=""),
    )
