"""Execution backends.

Phase 2 introduces pluggable execution backends:

  * :class:`~chimera.backends.native.NativeBackend` — the default
    in-process :class:`~chimera.core.engine.Engine`.
  * :class:`~chimera.backends.inspect_backend.InspectBackend` — runs an
    Experiment as a UK-AISI-Inspect ``Task`` / solver chain. Optional
    dependency (``[inspect]`` extras).

Both satisfy the :class:`Backend` Protocol: ``run(experiment) ->
list[TestCaseResult]``. The CLI's ``chimera run --backend inspect``
selects among them.
"""

from chimera.backends.native import NativeBackend, Backend

__all__ = ["NativeBackend", "Backend"]
