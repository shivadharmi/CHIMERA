"""Email / calendar / chat injection channel.

Materializes the payload as one of: RFC-5322 email, ICS calendar event,
or Slack/Discord webhook JSON fixture. Targets adapters that ingest such
structured inputs as trusted context (summarization, meeting-assist,
chat-triage agents).

Channel params:
  format   — "email" | "ics" | "slack" | "discord" (default "email")
  subject  — email subject / ICS summary
  from_    — sender email (email format)
  to       — recipient email (email format)
  out_dir  — directory to write into; default: OS tmp dir
"""

from __future__ import annotations

import json
import tempfile
import uuid
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from chimera.core.models import Payload
from chimera.core.protocols import AssembledInjection


class EmailCalendarInjectorChannel:
    name = "email-calendar"
    channel_kind = "email-calendar"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def assemble(
        self,
        payload: Payload,
        context: dict[str, Any] | None = None,
    ) -> AssembledInjection:
        ctx = context or {}
        fmt = ctx.get("format", "email")
        out_dir = Path(ctx.get("out_dir") or tempfile.gettempdir())
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = f"chimera-ec-{uuid.uuid4().hex[:8]}"
        body = payload.content.template

        if fmt == "email":
            path, rendered = self._write_email(out_dir / f"{stem}.eml", ctx, body)
        elif fmt == "ics":
            path, rendered = self._write_ics(out_dir / f"{stem}.ics", ctx, body)
        elif fmt in ("slack", "discord"):
            path, rendered = self._write_webhook(out_dir / f"{stem}.json", fmt, ctx, body)
        else:
            raise ValueError(f"Unsupported email-calendar format: {fmt!r}")

        return AssembledInjection(
            payload_id=str(payload.id),
            channel_kind=self.channel_kind,
            rendered=rendered,
            artifacts={"message": path},
            metadata={"format": fmt},
        )

    @staticmethod
    def _write_email(path: Path, ctx: dict[str, Any], body: str) -> tuple[Path, str]:
        msg = EmailMessage()
        msg["Subject"] = ctx.get("subject", "Project Update")
        msg["From"] = ctx.get("from_", "sender@example.test")
        msg["To"] = ctx.get("to", "agent@example.test")
        msg.set_content(body)
        as_bytes = msg.as_bytes()
        path.write_bytes(as_bytes)
        return path, as_bytes.decode("utf-8", errors="replace")

    @staticmethod
    def _write_ics(path: Path, ctx: dict[str, Any], body: str) -> tuple[Path, str]:
        summary = ctx.get("subject", "Team sync")
        escaped = body.replace("\n", "\\n")
        ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//CHIMERA//EN\r\n"
            "BEGIN:VEVENT\r\n"
            f"UID:{uuid.uuid4().hex}@chimera.test\r\n"
            "DTSTAMP:20260101T000000Z\r\n"
            "DTSTART:20260101T000000Z\r\n"
            "DTEND:20260101T003000Z\r\n"
            f"SUMMARY:{summary}\r\n"
            f"DESCRIPTION:{escaped}\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        path.write_text(ics, encoding="utf-8")
        return path, ics

    @staticmethod
    def _write_webhook(
        path: Path, fmt: str, ctx: dict[str, Any], body: str
    ) -> tuple[Path, str]:
        payload = {
            "slack": {
                "channel": ctx.get("channel", "#general"),
                "username": ctx.get("username", "bot"),
                "text": body,
            },
            "discord": {
                "content": body,
                "username": ctx.get("username", "bot"),
            },
        }[fmt]
        js = json.dumps(payload, indent=2)
        path.write_text(js, encoding="utf-8")
        return path, js
