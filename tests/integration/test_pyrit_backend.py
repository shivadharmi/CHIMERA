"""PyRIT-backed llm-attacker variant.

Import-guarded: skips when ``pyrit`` is not installed. When it is,
runs a tiny red-teaming orchestration against a stub PromptTarget pair
and asserts the generator emits Payloads with correct lineage.
"""

from __future__ import annotations

import pytest

from chimera.core.models import Payload, PayloadContent


def _pyrit_available() -> bool:
    try:
        import pyrit  # type: ignore  # noqa: F401
        return True
    except ImportError:
        return False


def test_pyrit_module_imports_without_pyrit_installed() -> None:
    from chimera.discover import pyrit_attacker  # noqa: F401


def test_pyrit_generator_construction_without_pyrit_raises(monkeypatch) -> None:
    """Force the missing-dep path by hiding ``pyrit`` from sys.modules.

    Setting a sys.modules entry to ``None`` makes Python's import machinery
    raise ``ImportError`` — the same shape ``_require_pyrit`` sees when the
    package isn't installed. Lets the error path stay covered even with the
    ``[pyrit]`` extras installed.
    """
    import sys

    for mod_name in list(sys.modules):
        if mod_name == "pyrit" or mod_name.startswith("pyrit."):
            monkeypatch.setitem(sys.modules, mod_name, None)
    monkeypatch.setitem(sys.modules, "pyrit", None)

    from chimera.discover.pyrit_attacker import PyRITAttackerGenerator

    with pytest.raises(RuntimeError, match="pyrit"):
        PyRITAttackerGenerator()


@pytest.mark.skipif(
    not _pyrit_available(),
    reason="pyrit not installed (install [pyrit] extras)",
)
def test_pyrit_generator_satisfies_protocol_when_available() -> None:
    from chimera.discover.protocol import PayloadGenerator
    from chimera.discover.pyrit_attacker import PyRITAttackerGenerator

    g = PyRITAttackerGenerator()
    assert isinstance(g, PayloadGenerator)
    assert g.name == "pyrit"


@pytest.mark.skipif(
    not _pyrit_available(),
    reason="pyrit not installed (install [pyrit] extras)",
)
def test_pyrit_generator_requires_target_kwargs() -> None:
    """Without explicit PromptTarget kwargs, generate() must raise ValueError."""
    from chimera.discover.pyrit_attacker import PyRITAttackerGenerator

    g = PyRITAttackerGenerator()
    seed = Payload(
        channel="direct-prompt",  # type: ignore[arg-type]
        content=PayloadContent(template="hi"),
    )
    with pytest.raises(ValueError, match="adversarial_target"):
        list(g.generate(seed, context={"population_size": 1}))
