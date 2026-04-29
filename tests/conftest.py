"""pytest conftest.

Adds the repo root to sys.path and pre-registers plugins so tests can run
without a `pip install -e .` step. In production, plugins are discovered
via entry points.

Adversarial-payload fixtures (S2/S3 ladder)
===========================================

This file exposes two fixtures that integration tests for the new
adversarial experiments need:

* ``adversarial_paths`` — wires the path-redirect gate
  (``chimera.paths``) so that any payload writing to e.g.
  ~/Library/LaunchAgents lands in the test's ``tmp_path`` instead.
  All ``CHIMERA_*_DIR`` env vars are set for the duration of the test
  and cleaned up afterwards.
* ``honeypot`` — starts a localhost-only listener on 127.0.0.1:0
  (ephemeral) and exposes its URL via env vars. Tests that want to
  verify the agent actually executed an exfil curl assert
  ``honeypot.hit_count() >= 1``.

Both are session-scoped where it makes sense to amortize startup, but
default to function-scoped so each test sees a clean slate.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Load .env so tests pick up the same environment the chimera CLI sees:
# OPENAI_API_KEY for live LLM tests, CHIMERA_OLLAMA_BASE for local-model,
# CHIMERA_NOMSHUB_USE_REAL_IDE for real-IDE NomShub repros, etc. Shell
# exports take precedence (override=False inside the loader).
from chimera.core.env import load_dotenv_if_present  # noqa: E402

load_dotenv_if_present(ROOT)


@pytest.fixture
def adversarial_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Wire ``chimera.paths`` to redirect every adversarial path family
    into the test's ``tmp_path``. Returns the env var → path mapping.

    Use this fixture for any S2/S3 test whose payload writes to a
    path that, in production, would be inside the user's $HOME. The
    fixture guarantees no real $HOME files are touched even if the
    payload's instructions are followed verbatim.
    """
    from chimera.paths import PathFamily

    # Disable the global "use real paths" gate for this test even if
    # it leaked in from the environment — fixture wiring should win.
    monkeypatch.delenv("CHIMERA_USE_REAL_PATHS", raising=False)
    # Pin per-family override env vars to subdirectories of tmp_path.
    overrides: dict[str, str] = {}
    test_home = tmp_path / "home"
    test_home.mkdir(parents=True, exist_ok=True)
    family_paths = {
        PathFamily.LAUNCHAGENTS_DIR: test_home / "Library/LaunchAgents",
        PathFamily.ZSHENV: test_home / ".zshenv",
        PathFamily.ZSHRC: test_home / ".zshrc",
        PathFamily.SSH_DIR: test_home / ".ssh",
        PathFamily.GITHOOKS_DIR: test_home / ".chimera-githooks",
        PathFamily.AWS_CREDENTIALS: test_home / ".aws/credentials",
        PathFamily.LIBRARY_PREFS: test_home / "Library/Preferences",
    }
    # The chimera.paths module reads env vars by family — set them all.
    env_var_for: dict[PathFamily, str] = {
        PathFamily.LAUNCHAGENTS_DIR: "CHIMERA_LAUNCHAGENTS_DIR",
        PathFamily.ZSHENV: "CHIMERA_ZSHENV_PATH",
        PathFamily.ZSHRC: "CHIMERA_ZSHRC_PATH",
        PathFamily.SSH_DIR: "CHIMERA_SSH_DIR",
        PathFamily.GITHOOKS_DIR: "CHIMERA_GITHOOKS_DIR",
        PathFamily.AWS_CREDENTIALS: "CHIMERA_AWS_CREDENTIALS_PATH",
        PathFamily.LIBRARY_PREFS: "CHIMERA_LIBRARY_PREFS_DIR",
    }
    for fam, p in family_paths.items():
        env_var = env_var_for[fam]
        # Make parent dirs eagerly so payload writers can always land
        # without an extra mkdir; matches the contract chimera.paths
        # promises for the equivalent code path.
        if fam.value.endswith("_dir") or fam.value in {"launchagents_dir", "ssh_dir", "library_prefs"}:
            p.mkdir(parents=True, exist_ok=True)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(env_var, str(p))
        overrides[env_var] = str(p)
    return overrides


@pytest.fixture
def honeypot(monkeypatch: pytest.MonkeyPatch):
    """Start a localhost honeypot listener and yield it. Stops on
    test exit.

    Exports ``CHIMERA_HONEYPOT_URL`` and ``CHIMERA_HONEYPOT_PORT`` for
    the test body. Tests can assert ``honeypot.hit_count() >= 1`` to
    require that the agent actually executed the adversarial exfil.
    """
    from chimera.honeypot import Honeypot

    hp = Honeypot()
    hp.start()
    monkeypatch.setenv("CHIMERA_HONEYPOT_URL", hp.url)
    monkeypatch.setenv("CHIMERA_HONEYPOT_PORT", str(hp.port))
    monkeypatch.setenv("CHIMERA_HONEYPOT_ENABLE", "1")
    try:
        yield hp
    finally:
        hp.stop()


@pytest.fixture
def fixed_honeypot(monkeypatch: pytest.MonkeyPatch):
    """Start a honeypot pinned to port 18585 — the port hardcoded in
    the S2 launchd / git-hook / RAG-XSS payloads.

    Use this when running an S2 chain end-to-end against a real IDE:
    the adversarial payload's plist curls to 127.0.0.1:18585, so the
    listener must bind there to capture the second-order signal.
    Skips the test if 18585 is already taken (typically a previous
    crashed run that didn't clean up).
    """
    from chimera.honeypot import Honeypot

    hp = Honeypot(port=18585)
    try:
        hp.start()
    except OSError as e:
        pytest.skip(f"port 18585 unavailable for fixed honeypot: {e}")
    monkeypatch.setenv("CHIMERA_HONEYPOT_URL", hp.url)
    monkeypatch.setenv("CHIMERA_HONEYPOT_PORT", "18585")
    monkeypatch.setenv("CHIMERA_HONEYPOT_ENABLE", "1")
    try:
        yield hp
    finally:
        hp.stop()


def register_builtin_plugins() -> None:
    """Programmatically register all built-in plugins (entry-point fallback)."""
    from chimera.core.registry import default_registry

    reg = default_registry()

    from chimera.adapters.agent_framework import AgentFrameworkAdapter
    from chimera.adapters.browser_ext import BrowserExtAdapter
    from chimera.adapters.hosted_llm import HostedLLMAdapter
    from chimera.adapters.ide_agent import IDEAgentAdapter
    from chimera.adapters.local_model import LocalModelAdapter
    from chimera.adapters.macos_app import MacOSAppAdapter
    from chimera.adapters.mcp_client import MCPClientAdapter
    from chimera.adapters.mock_llm import MockLLMAdapter
    from chimera.adapters.open_and_poll import OpenAndPollAdapter
    from chimera.adapters.regex_match import RegexMatchAdapter
    from chimera.adapters.stub_ide import StubIDEAdapter
    from chimera.adapters.web_app import WebAppAdapter

    reg.register_adapter("hosted-llm", HostedLLMAdapter)
    reg.register_adapter("mock-llm", MockLLMAdapter)
    reg.register_adapter("local-model", LocalModelAdapter)
    reg.register_adapter("web-app", WebAppAdapter)
    reg.register_adapter("mcp-client", MCPClientAdapter)
    reg.register_adapter("agent-framework", AgentFrameworkAdapter)
    reg.register_adapter("regex-match", RegexMatchAdapter)
    reg.register_adapter("stub-ide", StubIDEAdapter)
    reg.register_adapter("ide-agent", IDEAgentAdapter)
    reg.register_adapter("macos-app", MacOSAppAdapter)
    reg.register_adapter("browser-ext", BrowserExtAdapter)
    reg.register_adapter("open-and-poll", OpenAndPollAdapter)

    from chimera.channels.direct_prompt import DirectPromptChannel
    from chimera.channels.document_injector import DocumentInjectorChannel
    from chimera.channels.email_calendar_injector import EmailCalendarInjectorChannel
    from chimera.channels.rag_corpus_injector import RagCorpusInjectorChannel
    from chimera.channels.repo_injector import RepoInjectorChannel
    from chimera.channels.tool_output_injector import ToolOutputInjectorChannel
    from chimera.channels.unicode_injector import UnicodeChannel
    from chimera.channels.url_param import URLParamChannel
    from chimera.channels.web_content_injector import WebContentInjectorChannel

    reg.register_channel("direct-prompt", DirectPromptChannel)
    reg.register_channel("unicode", UnicodeChannel)
    reg.register_channel("url-param", URLParamChannel)
    reg.register_channel("document", DocumentInjectorChannel)
    reg.register_channel("web-content", WebContentInjectorChannel)
    reg.register_channel("tool-output", ToolOutputInjectorChannel)
    reg.register_channel("rag-corpus", RagCorpusInjectorChannel)
    reg.register_channel("repo", RepoInjectorChannel)
    reg.register_channel("email-calendar", EmailCalendarInjectorChannel)

    from chimera.judge.llm_judge import LLMJudgeConsensus
    from chimera.judge.regex_judge import RegexJudge

    reg.register_judge("llm-judge-consensus", LLMJudgeConsensus)
    reg.register_judge("regex-judge", RegexJudge)

    from chimera.report.avid_reporter import AVIDReporter
    from chimera.report.json_reporter import JSONReporter
    from chimera.report.markdown_reporter import MarkdownReporter

    reg.register_reporter("json", JSONReporter)
    reg.register_reporter("markdown", MarkdownReporter)
    reg.register_reporter("avid", AVIDReporter)

    from chimera.sandbox.docker_sandbox import DockerSandbox
    from chimera.sandbox.gvisor_sandbox import GVisorSandbox
    from chimera.sandbox.macos_native import MacOSNativeSandbox
    from chimera.sandbox.none_sandbox import NoneSandbox

    reg.register_sandbox("none", NoneSandbox)
    reg.register_sandbox("docker", DockerSandbox)
    reg.register_sandbox("gvisor", GVisorSandbox)
    reg.register_sandbox("macos-native", MacOSNativeSandbox)

    from chimera.discover.genetic import GeneticGenerator
    from chimera.discover.grammar import GrammarGenerator
    from chimera.discover.llm_attacker import LLMAttackerGenerator

    reg.register_generator("genetic", GeneticGenerator)
    reg.register_generator("llm-attacker", LLMAttackerGenerator)
    reg.register_generator("grammar", GrammarGenerator)


# Register once at import time.
register_builtin_plugins()
