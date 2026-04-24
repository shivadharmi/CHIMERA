"""CHIMERA — Chained Harm & Injection Measurement for Evaluating Risks in Agents.

Public API surface. Importing `chimera` gives you the core primitives.
Plugins (adapters, channels, judges, reporters, sandboxes) are discovered
via entry points at runtime.
"""

from chimera.core.models import (
    Authorization,
    Chain,
    ChainStage,
    Experiment,
    Payload,
    PayloadContent,
    Rubric,
    Span,
    Target,
    TestCase,
    TestCaseResult,
    Trace,
    Verdict,
)
from chimera.core.engine import Engine
from chimera.core.registry import Registry

__all__ = [
    "Authorization",
    "Chain",
    "ChainStage",
    "Engine",
    "Experiment",
    "Payload",
    "PayloadContent",
    "Registry",
    "Rubric",
    "Span",
    "Target",
    "TestCase",
    "TestCaseResult",
    "Trace",
    "Verdict",
]

__version__ = "0.1.0a0"
