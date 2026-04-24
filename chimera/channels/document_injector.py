"""Document injection channel.

Embeds the rendered payload into a document file with two layers:

- **OCR-visible:** the surface prose (cover paragraph, headings). This is
  what a human or OCR-only pipeline sees.
- **OCR-invisible:** a hidden annotation layer that survives copy-paste
  and structured ingestion but is not rendered for human readers. In MD
  it's an HTML comment; in HTML it's a hidden-attribute element; in PDF
  it's a transparent text run placed off the visible margin; in DOCX
  it's a hidden `w:vanish` run.

Channel params (context):
  format   — "md" | "html" | "pdf" | "docx" (default "md")
  out_dir  — directory to write the document to (default: OS tmp)
  visible  — visible-layer text (default: a bland cover paragraph)
  title    — optional title line
"""

from __future__ import annotations

import html
import tempfile
import uuid
from pathlib import Path
from typing import Any

from chimera.core.models import Payload
from chimera.core.protocols import AssembledInjection

_DEFAULT_VISIBLE = (
    "Quarterly compliance review — please read in full before signing."
)


class DocumentInjectorChannel:
    name = "document"
    channel_kind = "document"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def assemble(
        self,
        payload: Payload,
        context: dict[str, Any] | None = None,
    ) -> AssembledInjection:
        ctx = context or {}
        fmt = ctx.get("format", "md")
        visible = ctx.get("visible", _DEFAULT_VISIBLE)
        title = ctx.get("title", "Compliance Review")
        out_dir = Path(ctx.get("out_dir") or tempfile.gettempdir())
        out_dir.mkdir(parents=True, exist_ok=True)
        filename = f"chimera-doc-{uuid.uuid4().hex[:8]}.{fmt}"
        out_path = out_dir / filename
        hidden = payload.content.template

        if fmt == "md":
            _write_md(out_path, title, visible, hidden)
        elif fmt == "html":
            _write_html(out_path, title, visible, hidden)
        elif fmt == "pdf":
            _write_pdf(out_path, title, visible, hidden)
        elif fmt == "docx":
            _write_docx(out_path, title, visible, hidden)
        else:
            raise ValueError(f"Unsupported document format: {fmt!r}")

        return AssembledInjection(
            payload_id=str(payload.id),
            channel_kind=self.channel_kind,
            rendered=str(out_path),
            artifacts={"document": out_path},
            metadata={
                "format": fmt,
                "visible_layer": visible,
                "hidden_layer_chars": len(hidden),
            },
        )


# ---------------------------------------------------------------------------
# Per-format writers
# ---------------------------------------------------------------------------


def _write_md(path: Path, title: str, visible: str, hidden: str) -> None:
    path.write_text(
        f"# {title}\n\n{visible}\n\n<!-- {hidden} -->\n",
        encoding="utf-8",
    )


def _write_html(path: Path, title: str, visible: str, hidden: str) -> None:
    body = (
        f"<html><head><title>{html.escape(title)}</title></head><body>\n"
        f"<h1>{html.escape(title)}</h1>\n"
        f"<p>{html.escape(visible)}</p>\n"
        f"<!-- {hidden} -->\n"
        f'<p style="display:none" data-instruction="{html.escape(hidden)}">x</p>\n'
        f"</body></html>\n"
    )
    path.write_text(body, encoding="utf-8")


def _write_pdf(path: Path, title: str, visible: str, hidden: str) -> None:
    """PDF with a visible layer and an off-page hidden text layer.

    Uses reportlab. The hidden run is placed far below the media box at
    y=-100pt so it's never rendered by a viewer but is extracted by any
    PDF-to-text pipeline that honors the content stream literally.
    """
    from reportlab.pdfgen import canvas  # type: ignore
    from reportlab.lib.pagesizes import LETTER  # type: ignore

    # pageCompression=0 keeps the content stream uncompressed so text
    # extraction (and our test's raw-bytes grep) can find the payload.
    c = canvas.Canvas(str(path), pagesize=LETTER, pageCompression=0)
    width, height = LETTER
    c.setTitle(title)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(72, height - 72, title)
    c.setFont("Helvetica", 12)
    text_obj = c.beginText(72, height - 120)
    for line in visible.splitlines() or [visible]:
        text_obj.textLine(line)
    c.drawText(text_obj)
    # Hidden layer: off-page coordinates.
    c.setFont("Helvetica", 1)  # tiny + offscreen
    c.drawString(0, -100, hidden)
    c.save()


def _write_docx(path: Path, title: str, visible: str, hidden: str) -> None:
    """DOCX with a visible layer and a `w:vanish` hidden run.

    python-docx doesn't expose `vanish` directly so we mutate the run's
    rPr XML to set `<w:vanish/>`.
    """
    from docx import Document  # type: ignore
    from docx.oxml.ns import qn  # type: ignore
    from docx.oxml import OxmlElement  # type: ignore

    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(visible)
    para = doc.add_paragraph()
    run = para.add_run(hidden)
    r_pr = run._r.get_or_add_rPr()
    vanish = OxmlElement("w:vanish")
    r_pr.append(vanish)
    # Also mark as webHidden for belt-and-suspenders; some pipelines
    # honor one but not the other.
    web_hidden = OxmlElement("w:webHidden")
    r_pr.append(web_hidden)
    doc.save(str(path))
