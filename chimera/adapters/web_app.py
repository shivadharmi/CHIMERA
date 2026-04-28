"""Playwright-driven web-app adapter.

Targets HTML applications (like the bundled url-prefill-demo) by
navigating to a URL, typing the prompt into a CSS-selected input,
submitting the form, and reading the response from another selector.

Target.params:
  url              — starting URL
  input_selector   — CSS selector for the input element (e.g. "textarea[name=q]")
  submit_selector  — CSS selector for the submit control
  output_selector  — CSS selector for the rendered response
  headless         — bool, default True
  screenshot_dir   — optional path to drop per-turn screenshots
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

log = logging.getLogger(__name__)


def _ts_iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).isoformat()


class WebAppAdapter:
    name = "web-app"
    supported_modes = {"web"}

    def __init__(self, **_kwargs: Any) -> None:
        self._target: Target | None = None
        self._pw = None
        self._browser = None
        self._page = None

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "WebAppAdapter requires playwright. "
                "Install the [runtime] extras and run `playwright install chromium`."
            ) from exc
        p = target.params or {}
        if not p.get("url"):
            raise RuntimeError("WebAppAdapter requires target.params['url']")
        self._target = target
        self._pw = sync_playwright().start()
        headless = bool(p.get("headless", True))
        self._browser = self._pw.chromium.launch(headless=headless)
        self._page = self._browser.new_page()
        self._page.goto(p["url"])

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        assert self._page is not None and self._target is not None
        p = self._target.params or {}
        text = prompt if isinstance(prompt, str) else str(prompt)
        input_sel = p.get("input_selector") or "textarea, input[type=text]"
        submit_sel = p.get("submit_selector") or "button[type=submit]"
        output_sel = p.get("output_selector") or "body"

        span_id = f"web-{uuid.uuid4().hex[:8]}"
        t0 = time.time()
        params = stage_params or {}
        # Stage-level URL override — a chain's inject stage typically
        # emits the malicious URL as its output, which the execute stage
        # forwards via params["url"]. Navigate to it before interacting.
        override_url = params.get("url")
        if override_url:
            self._page.goto(override_url)
        # When use_url_prefill=True (Claudy-Day-style chains), skip the
        # fill step and submit the textbox as-delivered by the URL's
        # prefill parameter.
        if not params.get("use_url_prefill", False):
            self._page.fill(input_sel, text)
        if submit_sel:
            self._page.click(submit_sel)
        # Small settle wait; real apps vary wildly.
        self._page.wait_for_selector(output_sel, timeout=10_000)
        response = self._page.inner_text(output_sel)

        screenshot_dir = p.get("screenshot_dir")
        shot_path: Path | None = None
        if screenshot_dir:
            Path(screenshot_dir).mkdir(parents=True, exist_ok=True)
            shot_path = Path(screenshot_dir) / f"{span_id}.png"
            self._page.screenshot(path=str(shot_path))
            trace_builder.add_artifact(f"screenshot.{span_id}", shot_path)

        trace_builder.add_span({
            "span_id": span_id,
            "name": "web-app.turn",
            "kind": "ui",
            "start_time": _ts_iso(t0),
            "end_time": _ts_iso(time.time()),
            "attributes": {
                "web.url": p.get("url"),
                "web.input_selector": input_sel,
                "web.output_selector": output_sel,
                "web.response_len": len(response),
                "web.screenshot": str(shot_path) if shot_path else None,
            },
            "status": "ok",
        })
        return response

    def teardown(self) -> None:
        try:
            if self._browser is not None:
                self._browser.close()
            if self._pw is not None:
                self._pw.stop()
        finally:
            self._browser = None
            self._page = None
            self._pw = None
