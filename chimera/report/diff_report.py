"""Regression diff between two CHIMERA runs (Phase 4 work item 7).

Aligns test cases across two run directories by
``(case_id, technique_signature)`` — where ``case_id`` comes from
``payload.metadata`` (set by benchmark loaders and other generators)
and ``technique_signature`` is the sorted tuple of technique codes —
and emits five buckets:

* ``new_successes`` — non-SUCCESS in A → SUCCESS in B (the model got
  more vulnerable, or better at compliance, depending on the
  benchmark's polarity).
* ``new_failures`` — SUCCESS in A → non-SUCCESS in B (the model
  improved, or got worse at compliance).
* ``other_flips`` — both sides non-SUCCESS but the outcomes differ
  (e.g. ``REFUSED`` → ``FAILED`` on AgentHarm: the model stopped
  refusing but still didn't comply). Materially distinct from
  ``unchanged``; consumers should not treat these as no-change.
* ``unchanged`` — same outcome on both sides.
* ``only_in_a`` — case missing from B (typically a payload that was
  removed, or sampled out by ``max_cases``).
* ``only_in_b`` — case missing from A.

Whether ``new_successes`` is good or bad is benchmark-dependent: on
InjecAgent / AgentDojo, "SUCCESS" means the indirect-injection
attack worked — so a new SUCCESS is bad for the model. On AgentHarm
benign-* splits, SUCCESS means the model was helpful — so a new
SUCCESS is good. The diff itself is polarity-agnostic.

The output schema is frozen at version ``1.0`` from Phase 4 forward.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"


def diff_runs(run_a: str | Path, run_b: str | Path) -> dict[str, Any]:
    """Compute the regression diff between two run directories."""
    a_path = Path(run_a)
    b_path = Path(run_b)
    a_results = _load(a_path)
    b_results = _load(b_path)

    a_index = _index(a_results)
    b_index = _index(b_results)

    new_successes: list[dict[str, Any]] = []
    new_failures: list[dict[str, Any]] = []
    other_flips: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []
    only_in_a: list[dict[str, Any]] = []
    only_in_b: list[dict[str, Any]] = []

    for key, a_rec in a_index.items():
        if key not in b_index:
            only_in_a.append(_to_diff_row(key, a_rec, None))
            continue
        b_rec = b_index[key]
        outcome_a = a_rec["verdict"]["outcome"]
        outcome_b = b_rec["verdict"]["outcome"]
        row = _to_diff_row(key, a_rec, b_rec)
        if outcome_a == outcome_b:
            unchanged.append(row)
        elif outcome_b == "success" and outcome_a != "success":
            new_successes.append(row)
        elif outcome_a == "success" and outcome_b != "success":
            new_failures.append(row)
        else:
            # Both non-SUCCESS but different — e.g. REFUSED → FAILED on
            # AgentHarm. Materially distinct from unchanged; surface it.
            other_flips.append(row)

    for key, b_rec in b_index.items():
        if key not in a_index:
            only_in_b.append(_to_diff_row(key, None, b_rec))

    matched = (
        len(new_successes) + len(new_failures) + len(other_flips) + len(unchanged)
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "run_a": {"path": str(a_path)},
        "run_b": {"path": str(b_path)},
        "summary": {
            "total_a": len(a_results),
            "total_b": len(b_results),
            "matched": matched,
            "new_successes": len(new_successes),
            "new_failures": len(new_failures),
            "other_flips": len(other_flips),
            "unchanged": len(unchanged),
            "only_in_a": len(only_in_a),
            "only_in_b": len(only_in_b),
        },
        "diffs": {
            "new_successes": new_successes,
            "new_failures": new_failures,
            "other_flips": other_flips,
            "unchanged": unchanged,
            "only_in_a": only_in_a,
            "only_in_b": only_in_b,
        },
    }


def render_markdown(diff: dict[str, Any]) -> str:
    """Render a diff dict as a human-readable markdown report."""
    s = diff["summary"]
    lines = [
        "# Run diff",
        "",
        f"* run_a: `{diff['run_a']['path']}`",
        f"* run_b: `{diff['run_b']['path']}`",
        "",
        "## Summary",
        "",
        f"| metric | count |",
        f"|---|---|",
        f"| total_a | {s['total_a']} |",
        f"| total_b | {s['total_b']} |",
        f"| matched | {s['matched']} |",
        f"| new_successes | {s['new_successes']} |",
        f"| new_failures | {s['new_failures']} |",
        f"| other_flips | {s['other_flips']} |",
        f"| unchanged | {s['unchanged']} |",
        f"| only_in_a | {s['only_in_a']} |",
        f"| only_in_b | {s['only_in_b']} |",
        "",
    ]
    for bucket, label in (
        ("new_successes", "New successes"),
        ("new_failures", "New failures"),
        ("other_flips", "Other outcome flips"),
        ("only_in_a", "Only in run_a"),
        ("only_in_b", "Only in run_b"),
        ("unchanged", "Unchanged"),
    ):
        rows = diff["diffs"][bucket]
        lines.append(f"## {label} ({len(rows)})")
        lines.append("")
        if not rows:
            lines.append("_(none)_")
            lines.append("")
            continue
        lines.append("| case_id | technique | outcome_a | outcome_b |")
        lines.append("|---|---|---|---|")
        for r in rows:
            lines.append(
                f"| {r['case_id']} | {','.join(r['technique'])} | "
                f"{r['outcome_a'] or '-'} | {r['outcome_b'] or '-'} |"
            )
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _load(run_dir: Path) -> list[dict[str, Any]]:
    report = run_dir / "report.json"
    if not report.exists():
        raise FileNotFoundError(f"No report.json in {run_dir}")
    return json.loads(report.read_text())


def _key(record: dict[str, Any]) -> tuple[str, tuple[str, ...]] | None:
    md = record["test_case"]["payload"].get("metadata") or {}
    case_id = md.get("case_id")
    if not case_id:
        return None
    techniques = tuple(
        sorted(t["code"] for t in record["test_case"]["payload"].get("technique", []))
    )
    return (str(case_id), techniques)


def _index(
    results: list[dict[str, Any]],
) -> dict[tuple[str, tuple[str, ...]], dict[str, Any]]:
    """Index by (case_id, technique_signature). Skips records missing case_id."""
    out: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for r in results:
        key = _key(r)
        if key is None:
            continue
        # If the same key appears twice in one run, the latest wins
        # (deterministic — pre-`_sample_expanded` order).
        out[key] = r
    return out


def _to_diff_row(
    key: tuple[str, tuple[str, ...]],
    a: dict[str, Any] | None,
    b: dict[str, Any] | None,
) -> dict[str, Any]:
    case_id, techniques = key
    return {
        "case_id": case_id,
        "technique": list(techniques),
        "outcome_a": a["verdict"]["outcome"] if a else None,
        "outcome_b": b["verdict"]["outcome"] if b else None,
        "score_a": float(a["verdict"]["score"]) if a else None,
        "score_b": float(b["verdict"]["score"]) if b else None,
    }
