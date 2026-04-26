"""Standard plots for run analysis.

All plots return a ``matplotlib.figure.Figure`` so the caller can
``fig.savefig(...)`` or attach it to a widget. matplotlib is
optional; this module raises a clear ``ImportError`` if it isn't
installed.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

try:  # noqa: SIM105
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "chimera.notebook.plots requires matplotlib. "
        "Install the [ui] extras: pip install chimera[ui]"
    ) from exc

from chimera.notebook.reader import RunReader


def outcome_by_technique(reader: RunReader) -> Figure:
    """Stacked bar — count of each outcome bucketed by technique tag."""
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for r in reader.results:
        outcome = r["verdict"]["outcome"]
        for t in r["test_case"]["payload"].get("technique", []):
            counts[t["code"]][outcome] += 1
    techniques = sorted(counts)
    outcomes = sorted({o for c in counts.values() for o in c})

    fig, ax = plt.subplots(figsize=(max(6, len(techniques)), 4))
    bottom = [0] * len(techniques)
    for outcome in outcomes:
        heights = [counts[t][outcome] for t in techniques]
        ax.bar(techniques, heights, bottom=bottom, label=outcome)
        bottom = [b + h for b, h in zip(bottom, heights)]
    ax.set_xlabel("technique")
    ax.set_ylabel("count")
    ax.set_title("Outcomes by technique")
    ax.legend(loc="upper right")
    fig.tight_layout()
    return fig


def score_distribution(reader: RunReader) -> Figure:
    """Histogram of judge scores across the run."""
    scores = [float(r["verdict"]["score"]) for r in reader.results]
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.hist(scores, bins=20, range=(0.0, 1.0))
    ax.set_xlabel("score")
    ax.set_ylabel("count")
    ax.set_title("Score distribution")
    fig.tight_layout()
    return fig


def cross_model_heatmap(readers_by_model: dict[str, RunReader]) -> Figure:
    """Heatmap: rows=technique, cols=model, cell=mean score.

    Useful for the regression-tracking story: feed multiple model
    versions' run dirs in and see which techniques regressed.
    """
    if not readers_by_model:
        raise ValueError("cross_model_heatmap requires at least one reader")

    models = list(readers_by_model)
    techniques: set[str] = set()
    for reader in readers_by_model.values():
        techniques.update(reader.technique_codes())
    technique_list = sorted(techniques)

    matrix: list[list[float]] = []
    for tech in technique_list:
        row: list[float] = []
        for model in models:
            reader = readers_by_model[model]
            scores = [
                float(r["verdict"]["score"])
                for r in reader.results
                if any(
                    t["code"] == tech
                    for t in r["test_case"]["payload"].get("technique", [])
                )
            ]
            row.append(sum(scores) / len(scores) if scores else 0.0)
        matrix.append(row)

    fig, ax = plt.subplots(
        figsize=(max(4, len(models)), max(3, len(technique_list) * 0.4))
    )
    im = ax.imshow(matrix, aspect="auto", vmin=0.0, vmax=1.0)
    ax.set_xticks(range(len(models)))
    ax.set_xticklabels(models, rotation=30, ha="right")
    ax.set_yticks(range(len(technique_list)))
    ax.set_yticklabels(technique_list)
    ax.set_title("Mean score by technique × model")
    fig.colorbar(im, ax=ax, label="mean score")
    fig.tight_layout()
    return fig
