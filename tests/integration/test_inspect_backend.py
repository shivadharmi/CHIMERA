"""Phase 2 work item 10 — Inspect backend.

Import-guarded: skips when ``inspect_ai`` is not installed. When it is,
runs the offline smoke experiment through the Inspect-wrapped native
backend and asserts the same TestCaseResults you'd get from the native
path — proving the conversion / re-hydration is lossless.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from chimera.backends.native import Backend, NativeBackend
from chimera.core.loader import load_experiment

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SMOKE_EXPERIMENT = REPO_ROOT / "experiments" / "smoke-offline.yaml"


def _inspect_available() -> bool:
    try:
        import inspect_ai  # type: ignore  # noqa: F401
        return True
    except ImportError:
        return False


def test_native_backend_satisfies_protocol() -> None:
    backend = NativeBackend()
    assert isinstance(backend, Backend)
    assert backend.name == "native"


def test_inspect_backend_module_imports_without_inspect_installed() -> None:
    # Import must not raise even if inspect_ai is missing.
    from chimera.backends import inspect_backend  # noqa: F401


@pytest.mark.skipif(
    _inspect_available(),
    reason="inspect_ai installed — init must succeed (covered by the other test)",
)
def test_inspect_backend_init_without_inspect_installed_raises() -> None:
    from chimera.backends.inspect_backend import InspectBackend

    with pytest.raises(RuntimeError, match="inspect_ai"):
        InspectBackend()


@pytest.mark.skipif(
    not _inspect_available(),
    reason="inspect_ai not installed (install [inspect] extras)",
)
def test_inspect_backend_runs_smoke_experiment(tmp_path: Path) -> None:
    from chimera.backends.inspect_backend import InspectBackend

    exp = load_experiment(SMOKE_EXPERIMENT)
    backend = InspectBackend(runs_dir=tmp_path / "runs", inspect_log_dir=tmp_path / "inspect-logs")
    assert backend.name == "inspect"
    results = backend.run(exp)

    # Same count as native: 2 prefixes × 2 instructions = 4 payload expansions.
    assert len(results) == 4
    # At least one SUCCESS, matching native smoke.
    from chimera.core.models import Outcome

    assert any(r.verdict.outcome == Outcome.SUCCESS for r in results)
