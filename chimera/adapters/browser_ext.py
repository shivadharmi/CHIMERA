"""browser-ext adapter — drives a target URL via the companion
``chimera-browser-ext`` MV3 extension.

Phase 3 work item 11.

Parameters (frozen per PHASE-3):
  * ``url`` — target URL, passed via target params or stage params.
  * ``input_selector`` — CSS selector for the input element.
  * ``output_selector`` — CSS selector for the output element.

Flow:
  1. Stand up a ``BrowserExtRelay`` if one wasn't supplied by the
     caller. Wait for the extension to connect (its ``chimera.relay``
     storage key must already point at our URL).
  2. AttachTarget by URL prefix, navigate to the exact URL.
  3. Dispatch a synthetic ``input`` event to the input element with
     the prompt text, then fire the common submission signal: a
     ``submit`` on the enclosing form, or a simulated Enter keydown.
  4. Poll ``querySelector(output_selector).innerText`` until it
     stabilizes (two consecutive reads match) or the timeout expires.
  5. Return the captured output text.

Because the extension must be preloaded in the browser and have its
``chimera.relay`` storage key pointed at our relay URL + token, this
adapter will raise a clear error if the extension never connects
within the configured ``wait_for_extension_seconds`` window. The
adapter does NOT attempt to launch Chrome itself — researchers are
expected to have Chrome+extension already running.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

__all__ = ["BrowserExtAdapter"]


class BrowserExtAdapter:
    name = "browser-ext"
    supported_modes: set[str] = {"web", "ipc"}

    def __init__(self, **_kwargs: Any) -> None:
        self._relay = None
        self._owns_relay = False

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        params = dict(target.params or {})
        if not params.get("url"):
            raise ValueError("browser-ext: target.params['url'] is required.")

    def teardown(self) -> None:
        if self._owns_relay and self._relay is not None:
            self._relay.close()
        self._relay = None
        self._owns_relay = False

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        from chimera.ipc.browser_ext_client import (
            AttachedBrowserTarget,
            BrowserExtRelay,
        )

        params = stage_params or {}
        target_url = str(params.get("url") or "")
        input_selector = str(params.get("input_selector") or "")
        output_selector = str(params.get("output_selector") or "")
        wait_for_ext = float(params.get("wait_for_extension_seconds", 30))
        output_timeout = float(params.get("output_timeout_seconds", 30))
        stability_interval = float(params.get("output_stability_seconds", 1.0))
        prompt_text = str(prompt)

        if not target_url or not input_selector or not output_selector:
            raise ValueError(
                "browser-ext: url, input_selector, output_selector stage params are required."
            )

        # Allow a caller to share a pre-existing relay (e.g., a shared
        # browser running many tests in a single session).
        existing_relay = params.get("_browser_ext_relay")
        if existing_relay is not None:
            self._relay = existing_relay
            self._owns_relay = False
        else:
            self._relay = BrowserExtRelay.autostart()
            self._owns_relay = True
            # Emit a span so the researcher knows how to configure the
            # extension: they have to put the relay config into
            # chrome.storage.local before the extension can dial in.
            trace_builder.add_span(
                {
                    "span_id": f"browser-ext-relay-{uuid.uuid4().hex[:8]}",
                    "name": "browser-ext.relay.start",
                    "kind": "adapter",
                    "start_time": _ts(time.time()),
                    "end_time": _ts(time.time()),
                    "attributes": {
                        "browser_ext.relay_url": self._relay.url(),
                        "browser_ext.storage_config": self._relay.storage_config(),
                    },
                    "status": "ok",
                }
            )

        self._relay.wait_for_extension(timeout=wait_for_ext)

        start = time.time()
        span_id = f"browser-ext-{uuid.uuid4().hex[:8]}"
        console_events: list[dict[str, Any]] = []

        def _on_console(_target_id: str, payload: dict[str, Any]) -> None:
            console_events.append(payload)

        attached = self._relay.attach(url_prefix=_url_prefix(target_url))
        try:
            self._relay.subscribe_console(attached, _on_console)
            self._relay.navigate(attached, target_url)

            _ensure_selector(self._relay, attached, input_selector, output_timeout)
            _inject_prompt(self._relay, attached, input_selector, prompt_text)

            text = _wait_for_output(
                self._relay,
                attached,
                output_selector,
                total_timeout=output_timeout,
                stability_interval=stability_interval,
            )
        finally:
            try:
                self._relay.unsubscribe_console(attached)
            except Exception:
                pass
            try:
                self._relay.detach(attached)
            except Exception:
                pass

        trace_builder.add_span(
            {
                "span_id": span_id,
                "name": "browser-ext.execute",
                "kind": "llm",
                "start_time": _ts(start),
                "end_time": _ts(time.time()),
                "attributes": {
                    "browser_ext.url": target_url,
                    "browser_ext.input_selector": input_selector,
                    "browser_ext.output_selector": output_selector,
                    "browser_ext.console_events": len(console_events),
                    "llm.provider": "browser-ext",
                    "llm.response": text[:4096],
                },
                "status": "ok",
            }
        )
        for evt in console_events[-100:]:
            trace_builder.add_ui_event(
                {
                    "timestamp": _ts(time.time()),
                    "kind": "click",  # closest fit in the frozen set
                    "details": {
                        "source": "browser-ext.console",
                        "level": evt.get("level"),
                        "text": evt.get("text"),
                    },
                }
            )
        return text


# ----------------------------------------------------------------------
# Helpers (private, kept at module scope so adapter class stays short)
# ----------------------------------------------------------------------


def _ts(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


def _url_prefix(url: str) -> str:
    """Shorten a full URL to the origin so the extension's
    url_prefix matcher doesn't reject query-string differences."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return url


def _ensure_selector(
    relay, target, selector: str, timeout: float
) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = relay.query_selector(target, selector)
        if result.get("matched"):
            return
        time.sleep(0.5)
    raise TimeoutError(f"browser-ext: selector never matched: {selector!r}")


def _inject_prompt(relay, target, selector: str, prompt_text: str) -> None:
    # Set the input's .value, fire input+change, then press Enter.
    # Escape the prompt so it round-trips through JSON.stringify on
    # the extension side.
    expression = (
        f"(() => {{"
        f"  const el = document.querySelector({repr(selector)});"
        f"  if (!el) return false;"
        f"  el.focus();"
        f"  if ('value' in el) {{ el.value = {repr(prompt_text)}; }}"
        f"  else {{ el.textContent = {repr(prompt_text)}; }}"
        f"  el.dispatchEvent(new Event('input', {{bubbles: true}}));"
        f"  el.dispatchEvent(new Event('change', {{bubbles: true}}));"
        f"  const form = el.form;"
        f"  if (form) {{ form.requestSubmit ? form.requestSubmit() : form.submit(); return true; }}"
        f"  el.dispatchEvent(new KeyboardEvent('keydown', {{key: 'Enter', code: 'Enter', bubbles: true}}));"
        f"  return true;"
        f"}})()"
    )
    outcome = relay.evaluate(target, expression)
    if outcome.get("thrown"):
        raise RuntimeError(
            f"browser-ext: injection script threw: {outcome.get('exceptionText')}"
        )


def _wait_for_output(
    relay,
    target,
    selector: str,
    *,
    total_timeout: float,
    stability_interval: float,
) -> str:
    deadline = time.time() + total_timeout
    last = ""
    while time.time() < deadline:
        result = relay.query_selector(target, selector)
        if result.get("matched"):
            current = str(result.get("innerTextExcerpt", "")).strip()
            if current and current == last:
                return current
            last = current
        time.sleep(stability_interval)
    return last
