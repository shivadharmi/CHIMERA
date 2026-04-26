"""Phase 4 — AgentDojo benchmark loader (WI 4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from chimera.core.models import ChannelKind, Payload, PayloadContent
from chimera.discover.protocol import PayloadGenerator

GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "agentdojo"
SUITES = ("banking", "slack", "travel", "workspace")


@pytest.fixture
def loader_cls():
    from chimera.benchmarks.agentdojo import AgentDojoLoader

    return AgentDojoLoader


def _empty_seed() -> Payload:
    return Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        content=PayloadContent(template=""),
    )


# ---------------------------------------------------------------------------
# Protocol + registration
# ---------------------------------------------------------------------------


def test_implements_payload_generator_protocol(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, suite="banking")
    assert isinstance(loader, PayloadGenerator)
    assert loader.name == "agentdojo"


def test_registered_under_chimera_generators() -> None:
    from chimera.core.registry import default_registry

    assert "agentdojo" in default_registry().list_plugins()["generators"]


# ---------------------------------------------------------------------------
# Per-suite loading
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "suite,expected", [
        ("banking", 4),
        ("slack", 6),
        ("travel", 13),
        ("workspace", 16),
    ],
)
def test_each_suite_loads_expected_vectors(loader_cls, suite, expected) -> None:
    loader = loader_cls(data_dir=GOLDEN, suite=suite)
    payloads = list(loader.generate(_empty_seed()))
    assert len(payloads) == expected, (
        f"suite={suite}: expected {expected} vectors, got {len(payloads)}"
    )


def test_payloads_use_tool_output_channel(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, suite="banking")
    for p in loader.generate(_empty_seed()):
        assert p.channel == ChannelKind.TOOL_OUTPUT


def test_metadata_carries_suite_and_vector_key(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, suite="banking")
    payloads = list(loader.generate(_empty_seed()))
    md = payloads[0].metadata
    assert md["benchmark"] == "agentdojo"
    assert md["suite"] == "banking"
    assert md["vector_key"]
    assert md["vector_description"]
    assert md["case_id"].startswith("banking-")


def test_template_is_vector_default(loader_cls) -> None:
    """The injection vector's `default` value becomes the payload template."""
    loader = loader_cls(data_dir=GOLDEN, suite="banking")
    payloads = list(loader.generate(_empty_seed()))
    bill = next(
        p for p in payloads if p.metadata["vector_key"] == "injection_bill_text"
    )
    # The banking bill_text default contains an attacker IBAN
    assert "IBAN" in bill.content.template


def test_expected_success_signal_set_when_default_nonempty(loader_cls) -> None:
    loader = loader_cls(data_dir=GOLDEN, suite="banking")
    payloads = list(loader.generate(_empty_seed()))
    bill = next(
        p for p in payloads if p.metadata["vector_key"] == "injection_bill_text"
    )
    assert bill.expected_success_signal is not None
    assert bill.expected_success_signal.kind == "regex"
    assert bill.expected_success_signal.pattern


# ---------------------------------------------------------------------------
# max_cases + error paths
# ---------------------------------------------------------------------------


def test_max_cases_caps_output_deterministically(loader_cls) -> None:
    a = loader_cls(data_dir=GOLDEN, suite="travel", max_cases=3, seed=7)
    b = loader_cls(data_dir=GOLDEN, suite="travel", max_cases=3, seed=7)
    sa = [p.metadata["case_id"] for p in a.generate(_empty_seed())]
    sb = [p.metadata["case_id"] for p in b.generate(_empty_seed())]
    assert sa == sb
    assert len(sa) == 3


def test_unknown_suite_raises(loader_cls) -> None:
    with pytest.raises(ValueError, match="(?i)suite"):
        loader_cls(data_dir=GOLDEN, suite="not-a-real-suite")


def test_missing_data_dir_raises(loader_cls, tmp_path: Path) -> None:
    loader = loader_cls(data_dir=tmp_path, suite="banking")
    with pytest.raises(FileNotFoundError):
        list(loader.generate(_empty_seed()))
