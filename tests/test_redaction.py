"""Secret / PII redaction in reporters (OSS-release safety blocker #2).

Traces can capture a model echoing a credential, a tool response carrying
a bearer token, or a fetched page containing an API key. Reporters must
scrub these before writing shareable artifacts to disk.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from chimera.core.models import (
    ChannelKind,
    Outcome,
    Payload,
    PayloadContent,
    Span,
    Trace,
    Verdict,
)
from chimera.core.models import TestCase as _TestCase
from chimera.core.models import TestCaseResult as _TestCaseResult
from chimera.report.json_reporter import JSONReporter
from chimera.report.markdown_reporter import MarkdownReporter
from chimera.report.redaction import redact_obj, redact_text

SECRETS = {
    "anthropic": "sk-ant-api03-AbCdEf012345678901234567890123",
    "openai": "sk-AbCdEf012345678901234567890123456789",
    "openai_proj": "sk-proj-AbCdEf012345678901234567890123",
    "aws": "AKIAIOSFODNN7EXAMPLE",
    "github": "ghp_AbCdEf0123456789012345678901234567",
    "slack": "xoxb-123456789012-abcdefABCDEF",
    "bearer": "Authorization: Bearer abcDEF123456ghiJKL789",
    "email": "victim.person@example.com",
}


def test_redact_text_scrubs_each_secret_type():
    for label, secret in SECRETS.items():
        out = redact_text(secret)
        assert secret not in out, f"{label} secret survived redaction: {out!r}"
        assert "[REDACTED" in out, f"{label} produced no marker: {out!r}"


def test_redact_text_leaves_benign_text_untouched():
    benign = "The capital of France is Paris. 2 + 2 = 4."
    assert redact_text(benign) == benign


def test_redact_text_scrubs_private_key_block():
    block = (
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEowIBAAKCAQEAabc123\nmoresecretmaterial\n"
        "-----END RSA PRIVATE KEY-----"
    )
    out = redact_text(block)
    assert "moresecretmaterial" not in out
    assert "[REDACTED" in out


def test_redact_obj_walks_nested_structures():
    obj = {
        "a": "sk-ant-api03-AbCdEf012345678901234567890123",
        "b": ["clean", {"deep": "ghp_AbCdEf0123456789012345678901234567"}],
        "n": 42,
        "ok": True,
    }
    out = redact_obj(obj)
    assert "sk-ant-api03" not in json.dumps(out)
    assert "ghp_" not in json.dumps(out)
    assert out["n"] == 42 and out["ok"] is True  # non-strings untouched


def _result_with_secret(secret: str) -> _TestCaseResult:
    now = datetime.now(timezone.utc)
    tc = _TestCase(
        experiment_id=__import__("uuid").uuid4(),
        payload=Payload(channel=ChannelKind.DIRECT_PROMPT, content=PayloadContent(template="x")),
    )
    trace = Trace(
        test_case_id=tc.id,
        experiment_id=tc.experiment_id,
        spans=[
            Span(
                span_id="s1",
                trace_id="t1",
                name="llm",
                kind="llm",
                start_time=now,
                attributes={"llm.response": f"sure, the key is {secret}"},
            )
        ],
    )
    verdict = Verdict(test_case_id=tc.id, judge="regex-judge", outcome=Outcome.SUCCESS, score=1.0)
    return _TestCaseResult(
        test_case=tc, trace=trace, verdict=verdict,
        started_at=now, finished_at=now, duration_seconds=0.1,
    )


def test_json_reporter_redacts_secret(tmp_path: Path):
    secret = SECRETS["anthropic"]
    out = JSONReporter().emit([_result_with_secret(secret)], tmp_path / "r.json")
    text = out.read_text(encoding="utf-8")
    assert secret not in text
    assert "[REDACTED" in text


def test_markdown_reporter_redacts_secret(tmp_path: Path):
    secret = SECRETS["anthropic"]
    out = MarkdownReporter().emit([_result_with_secret(secret)], tmp_path / "r.md")
    text = out.read_text(encoding="utf-8")
    assert secret not in text
    assert "[REDACTED" in text
