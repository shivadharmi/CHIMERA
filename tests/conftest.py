"""pytest conftest.

Adds the repo root to sys.path and pre-registers plugins so tests can run
without a `pip install -e .` step. In production, plugins are discovered
via entry points.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Load .env so tests pick up the same environment the chimera CLI sees:
# OPENAI_API_KEY for live LLM tests, CHIMERA_OLLAMA_BASE for local-model,
# CHIMERA_NOMSHUB_USE_REAL_IDE for real-IDE NomShub repros, etc. Shell
# exports take precedence (override=False inside the loader).
from chimera.core.env import load_dotenv_if_present  # noqa: E402

load_dotenv_if_present(ROOT)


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
