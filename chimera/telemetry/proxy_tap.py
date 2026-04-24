"""Read NetworkEvent JSON lines produced by chimera-proxy.

The mitmproxy addon in `tools/chimera-proxy/addon.py` appends one
NetworkEvent-shaped JSON object per HTTP round-trip to a file. Tests and
engines consume that file via `ProxyTap`.

This module has zero runtime dependency on mitmproxy — it only knows
about the JSON-line format, which is the locked wire contract between
the proxy and the core.
"""

from __future__ import annotations

import json
from pathlib import Path

from chimera.core.models import NetworkEvent
from chimera.core.protocols import TraceBuilder


class ProxyTap:
    """Consume NetworkEvent JSON lines from a chimera-proxy events file."""

    def __init__(self, events_path: str | Path) -> None:
        self.events_path = Path(events_path)
        self._offset = 0

    def drain(self) -> list[NetworkEvent]:
        """Return every new event appended since the last drain().

        On first call, returns every event in the file. Subsequent calls
        return only events added since the previous call (streaming-safe
        even if the proxy is still writing).
        """
        if not self.events_path.exists():
            return []
        events: list[NetworkEvent] = []
        with self.events_path.open("r", encoding="utf-8") as f:
            f.seek(self._offset)
            for line in f:
                line = line.strip()
                if not line:
                    continue
                events.append(NetworkEvent.model_validate_json(line))
            self._offset = f.tell()
        return events

    def drain_into(self, trace_builder: TraceBuilder) -> int:
        """Push every new event into a TraceBuilder; return the count."""
        events = self.drain()
        for evt in events:
            trace_builder.add_network_event(json.loads(evt.model_dump_json()))
        return len(events)

    def clear(self) -> None:
        """Truncate the events file and reset the internal offset.

        Useful between test cases when the same proxy process is shared.
        """
        if self.events_path.exists():
            self.events_path.write_text("", encoding="utf-8")
        self._offset = 0
