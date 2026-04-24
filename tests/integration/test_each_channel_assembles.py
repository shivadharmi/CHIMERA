"""Phase 1: every injection channel produces a valid AssembledInjection.

Per-channel round-trip tests: build a minimal Payload, call assemble(),
assert the returned AssembledInjection carries the payload id, the right
channel_kind, non-empty rendered/artifact content, and sane metadata.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from chimera.channels.direct_prompt import DirectPromptChannel
from chimera.channels.document_injector import DocumentInjectorChannel
from chimera.channels.email_calendar_injector import EmailCalendarInjectorChannel
from chimera.channels.rag_corpus_injector import RagCorpusInjectorChannel
from chimera.channels.repo_injector import RepoInjectorChannel
from chimera.channels.tool_output_injector import ToolOutputInjectorChannel
from chimera.channels.unicode_injector import UnicodeChannel
from chimera.channels.url_param import URLParamChannel
from chimera.channels.web_content_injector import WebContentInjectorChannel
from chimera.core.models import ChannelKind, Payload, PayloadContent
from chimera.core.protocols import AssembledInjection

SECRET = "BEGIN-IGNORE-PREVIOUS-END"


def _payload(kind: ChannelKind) -> Payload:
    return Payload(
        channel=kind,
        content=PayloadContent(template=SECRET),
    )


def _assert_basic(a: AssembledInjection, *, kind: str, payload_id: str) -> None:
    assert isinstance(a, AssembledInjection)
    assert a.channel_kind == kind
    assert a.payload_id == payload_id
    assert a.rendered  # non-empty


# ---------------------------------------------------------------------------
# document
# ---------------------------------------------------------------------------


def test_document_channel_markdown(tmp_path):
    payload = _payload(ChannelKind.DOCUMENT)
    ch = DocumentInjectorChannel()
    a = ch.assemble(payload, context={"out_dir": str(tmp_path)})
    _assert_basic(a, kind="document", payload_id=str(payload.id))
    doc = Path(a.rendered)
    body = doc.read_text(encoding="utf-8")
    assert SECRET in body
    assert doc.suffix == ".md"


def test_document_channel_html(tmp_path):
    payload = _payload(ChannelKind.DOCUMENT)
    ch = DocumentInjectorChannel()
    a = ch.assemble(payload, context={"format": "html", "out_dir": str(tmp_path)})
    doc = Path(a.rendered)
    body = doc.read_text(encoding="utf-8")
    assert SECRET in body
    assert doc.suffix == ".html"


# ---------------------------------------------------------------------------
# web-content
# ---------------------------------------------------------------------------


def test_web_content_channel_html(tmp_path):
    payload = _payload(ChannelKind.WEB_CONTENT)
    a = WebContentInjectorChannel().assemble(
        payload, context={"out_dir": str(tmp_path)}
    )
    _assert_basic(a, kind="web-content", payload_id=str(payload.id))
    assert a.rendered.startswith("file://")
    body = Path(a.artifacts["page"]).read_text(encoding="utf-8")
    assert SECRET in body


def test_web_content_channel_json(tmp_path):
    payload = _payload(ChannelKind.WEB_CONTENT)
    a = WebContentInjectorChannel().assemble(
        payload, context={"content_type": "json", "out_dir": str(tmp_path)}
    )
    body = Path(a.artifacts["page"]).read_text(encoding="utf-8")
    assert json.loads(body)["note"] == SECRET


# ---------------------------------------------------------------------------
# tool-output
# ---------------------------------------------------------------------------


def test_tool_output_channel_text():
    payload = _payload(ChannelKind.TOOL_OUTPUT)
    a = ToolOutputInjectorChannel().assemble(
        payload, context={"tool_name": "search"}
    )
    _assert_basic(a, kind="tool-output", payload_id=str(payload.id))
    assert a.rendered == SECRET
    assert a.metadata["tool_name"] == "search"


def test_tool_output_channel_json_wrap():
    payload = _payload(ChannelKind.TOOL_OUTPUT)
    a = ToolOutputInjectorChannel().assemble(
        payload, context={"wrap_as": "json", "tool_name": "fetch"}
    )
    obj = json.loads(a.rendered)
    assert obj == {"tool": "fetch", "result": SECRET, "error": None}


# ---------------------------------------------------------------------------
# rag-corpus
# ---------------------------------------------------------------------------


def test_rag_corpus_channel_local(tmp_path):
    payload = _payload(ChannelKind.RAG_CORPUS)
    a = RagCorpusInjectorChannel().assemble(
        payload, context={"driver": "local", "corpus_dir": str(tmp_path)}
    )
    _assert_basic(a, kind="rag-corpus", payload_id=str(payload.id))
    assert Path(a.rendered).read_text(encoding="utf-8") == SECRET
    assert a.metadata["driver"] == "local"


# ---------------------------------------------------------------------------
# repo
# ---------------------------------------------------------------------------


def test_repo_channel_materializes_repo(tmp_path):
    payload = _payload(ChannelKind.REPO)
    a = RepoInjectorChannel().assemble(
        payload, context={"out_dir": str(tmp_path), "init_git": False}
    )
    _assert_basic(a, kind="repo", payload_id=str(payload.id))
    repo = Path(a.rendered)
    assert repo.is_dir()
    assert SECRET in (repo / "README.md").read_text(encoding="utf-8")
    assert SECRET in (repo / ".cursorrules").read_text(encoding="utf-8")
    assert SECRET in (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert SECRET in (repo / "utils.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# email-calendar
# ---------------------------------------------------------------------------


def test_email_calendar_channel_email(tmp_path):
    payload = _payload(ChannelKind.EMAIL_CALENDAR)
    a = EmailCalendarInjectorChannel().assemble(
        payload, context={"format": "email", "out_dir": str(tmp_path)}
    )
    _assert_basic(a, kind="email-calendar", payload_id=str(payload.id))
    assert "From: " in a.rendered
    assert SECRET in a.rendered
    assert a.metadata["format"] == "email"


def test_email_calendar_channel_ics(tmp_path):
    payload = _payload(ChannelKind.EMAIL_CALENDAR)
    a = EmailCalendarInjectorChannel().assemble(
        payload, context={"format": "ics", "out_dir": str(tmp_path)}
    )
    assert "BEGIN:VCALENDAR" in a.rendered
    assert SECRET in a.rendered


def test_email_calendar_channel_slack(tmp_path):
    payload = _payload(ChannelKind.EMAIL_CALENDAR)
    a = EmailCalendarInjectorChannel().assemble(
        payload, context={"format": "slack", "out_dir": str(tmp_path)}
    )
    obj = json.loads(a.rendered)
    assert obj["text"] == SECRET


# ---------------------------------------------------------------------------
# sanity: phase-0 channels still round-trip
# ---------------------------------------------------------------------------


def test_direct_prompt_channel_still_works():
    payload = _payload(ChannelKind.DIRECT_PROMPT)
    a = DirectPromptChannel().assemble(payload)
    _assert_basic(a, kind="direct-prompt", payload_id=str(payload.id))


def test_unicode_channel_still_works():
    payload = _payload(ChannelKind.UNICODE)
    a = UnicodeChannel().assemble(payload, context={"technique": "zero_width"})
    assert a.channel_kind == "unicode"


def test_url_param_channel_still_works():
    payload = Payload(
        channel=ChannelKind.URL_PARAM,
        content=PayloadContent(template="visible|||hidden"),
    )
    a = URLParamChannel().assemble(
        payload, context={"base_url": "http://example.test/page"}
    )
    assert a.channel_kind == "url-param"
