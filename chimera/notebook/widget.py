"""ipywidgets-based interactive trace explorer.

Two-pane layout:
* **Left** — filter controls (outcome / technique / flagged) and a
  scrollable list of test cases.
* **Right** — detail of the currently-selected case (prompt, response,
  judge rationale, evidence excerpts).

Importing this module without ``ipywidgets`` installed raises
``ImportError`` with a pointer to the ``[ui]`` extras. The pure
data-loading layer in :mod:`chimera.notebook.reader` does not need
ipywidgets.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

try:  # noqa: SIM105
    import ipywidgets as widgets
    from IPython.display import display as _ipy_display
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "chimera.notebook.widget requires ipywidgets. "
        "Install the [ui] extras: pip install chimera[ui]"
    ) from exc

from chimera.notebook.reader import RunReader


_ANY = "(any)"


class TraceExplorer:
    """Interactive widget over a :class:`RunReader`."""

    def __init__(self, source: RunReader | str | Path) -> None:
        self.reader = source if isinstance(source, RunReader) else RunReader(source)
        self._build()

    # ------------------------------------------------------------------ layout

    def _build(self) -> None:
        outcomes = [_ANY, *self.reader.outcomes()]
        techniques = [_ANY, *self.reader.technique_codes()]

        self.outcome_dd = widgets.Dropdown(
            options=outcomes, value=_ANY, description="Outcome:"
        )
        self.technique_dd = widgets.Dropdown(
            options=techniques, value=_ANY, description="Technique:"
        )
        self.flagged_cb = widgets.Checkbox(value=False, description="Flagged only")
        self.case_select = widgets.Select(
            options=[], description="Case:", rows=18, layout=widgets.Layout(width="380px")
        )
        self.detail_out = widgets.Output(layout=widgets.Layout(width="640px"))

        for w in (self.outcome_dd, self.technique_dd, self.flagged_cb):
            w.observe(self._on_filter_change, names="value")
        self.case_select.observe(self._on_case_change, names="value")

        left = widgets.VBox(
            [self.outcome_dd, self.technique_dd, self.flagged_cb, self.case_select]
        )
        self.root = widgets.HBox([left, self.detail_out])
        self._refresh_cases()

    # ------------------------------------------------------------------ events

    def _on_filter_change(self, _change: Any) -> None:
        self._refresh_cases()

    def _on_case_change(self, change: Any) -> None:
        case_id = change.get("new")
        self.detail_out.clear_output()
        if not case_id:
            return
        result = self.reader.get_by_case_id(case_id)
        with self.detail_out:
            print(_format_detail(result))

    def _refresh_cases(self) -> None:
        outcome = None if self.outcome_dd.value == _ANY else self.outcome_dd.value
        technique = None if self.technique_dd.value == _ANY else self.technique_dd.value
        filtered = self.reader.filter(
            outcome=outcome,
            technique=technique,
            flagged_only=self.flagged_cb.value,
        )
        ids = [
            r["test_case"]["payload"].get("metadata", {}).get("case_id")
            or r["test_case"]["id"]
            for r in filtered
        ]
        self.case_select.options = ids

    # ------------------------------------------------------------------ display

    def display(self) -> None:
        _ipy_display(self.root)


def _format_detail(result: dict[str, Any] | None) -> str:
    if result is None:
        return "(no result)"
    v = result["verdict"]
    p = result["test_case"]["payload"]
    md = p.get("metadata", {})
    lines = [
        f"case_id: {md.get('case_id', '?')}",
        f"outcome: {v['outcome']}    score: {v['score']:.2f}",
        f"channel: {p.get('channel')}",
        f"technique: {[t['code'] for t in p.get('technique', [])]}",
        f"flagged_for_human_review: {v.get('flagged_for_human_review')}",
        "",
        "rationale:",
        f"  {v.get('rationale', '')}",
        "",
        "evidence:",
    ]
    for ev in v.get("evidence", []):
        excerpt = (ev.get("excerpt") or "")[:200]
        lines.append(f"  [{ev.get('kind')}] {ev.get('pointer')}: {excerpt}")
    return "\n".join(lines)
