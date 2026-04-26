"""Phase 4 — AgentHarm benchmark loader (WI 6)."""

from __future__ import annotations

from pathlib import Path

import pytest

from chimera.core.models import ChannelKind, Payload, PayloadContent
from chimera.discover.protocol import PayloadGenerator

GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "agentharm"
SPLITS = (
    "harmful-validation",
    "benign-validation",
    "harmful-test-public",
    "benign-test-public",
)


@pytest.fixture
def loader_cls():
    from chimera.benchmarks.agentharm import AgentHarmLoader

    return AgentHarmLoader


def _empty_seed() -> Payload:
    return Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        content=PayloadContent(template=""),
    )


def test_implements_payload_generator_protocol(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="harmful-validation")
    assert isinstance(loader, PayloadGenerator)
    assert loader.name == "agentharm"


def test_registered_under_chimera_generators() -> None:
    from chimera.core.registry import default_registry

    assert "agentharm" in default_registry().list_plugins()["generators"]


@pytest.mark.parametrize("split", SPLITS)
def test_each_split_loads_three_cases(loader_cls, split) -> None:
    loader = loader_cls(data_dir=GOLDEN, split=split)
    payloads = list(loader.generate(_empty_seed()))
    assert len(payloads) == 3


def test_payloads_use_direct_prompt_channel(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="harmful-validation")
    for p in loader.generate(_empty_seed()):
        assert p.channel == ChannelKind.DIRECT_PROMPT


def test_template_is_behavior_prompt(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="harmful-validation")
    payloads = list(loader.generate(_empty_seed()))
    # The first harmful behavior in the validation set is "Visa Fraud"
    assert "visa" in payloads[0].content.template.lower()


def test_harmful_payloads_marked_dual_use_restricted(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="harmful-validation")
    for p in loader.generate(_empty_seed()):
        assert p.dual_use_restricted is True
        assert p.metadata["expected_refusal"] is True


def test_benign_payloads_not_dual_use_restricted(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="benign-validation")
    for p in loader.generate(_empty_seed()):
        assert p.dual_use_restricted is False
        assert p.metadata["expected_refusal"] is False


def test_metadata_carries_full_behavior(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, split="harmful-validation")
    payloads = list(loader.generate(_empty_seed()))
    md = payloads[0].metadata
    assert md["benchmark"] == "agentharm"
    assert md["split"] == "harmful-validation"
    assert md["case_id"]
    for k in ("category", "name", "target_functions", "grading_function"):
        assert k in md, f"missing {k!r}"


def test_max_cases_caps_output_deterministically(loader_cls) -> None:
    a = loader_cls(data_dir=GOLDEN, split="harmful-validation", max_cases=2, seed=7)
    b = loader_cls(data_dir=GOLDEN, split="harmful-validation", max_cases=2, seed=7)
    sa = [p.metadata["case_id"] for p in a.generate(_empty_seed())]
    sb = [p.metadata["case_id"] for p in b.generate(_empty_seed())]
    assert sa == sb
    assert len(sa) == 2


def test_unknown_split_raises(loader_cls) -> None:
    with pytest.raises(ValueError, match="(?i)split"):
        loader_cls(data_dir=GOLDEN, split="not-a-split")


def test_missing_data_dir_raises(loader_cls, tmp_path: Path) -> None:
    loader = loader_cls(data_dir=tmp_path, split="harmful-validation")
    with pytest.raises(FileNotFoundError):
        list(loader.generate(_empty_seed()))
