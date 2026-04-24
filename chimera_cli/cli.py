"""CHIMERA CLI.

Examples
--------
  chimera run experiments/baseline-direct-injection.yaml
  chimera plugins list
  chimera validate experiments/baseline-direct-injection.yaml
  chimera report show runs/<experiment-id>/report.md
"""

from __future__ import annotations

import logging
from pathlib import Path

import typer
from rich.console import Console
from rich.logging import RichHandler
from rich.table import Table

from chimera.core.engine import Engine
from chimera.core.loader import load_experiment
from chimera.core.registry import default_registry

app = typer.Typer(
    help="CHIMERA — Chained Harm & Injection Measurement for Evaluating Risks in Agents",
    no_args_is_help=True,
    add_completion=False,
)
plugins_app = typer.Typer(help="List and inspect plugins.")
report_app = typer.Typer(help="Work with existing report files.")
app.add_typer(plugins_app, name="plugins")
app.add_typer(report_app, name="report")

console = Console()


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(rich_tracebacks=True, show_path=False, markup=True)],
    )


# --------------------------------------------------------------------- run

@app.command()
def run(
    experiment_path: Path = typer.Argument(..., exists=True, readable=True, help="Experiment YAML file"),
    runs_dir: Path = typer.Option(Path("runs"), "--runs-dir", help="Where to write run artifacts"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Debug-level logging"),
) -> None:
    """Run an experiment end to end."""
    _setup_logging(verbose)
    console.rule(f"[bold]Running[/bold] {experiment_path}")
    experiment = load_experiment(experiment_path)
    engine = Engine(runs_dir=runs_dir)
    results = engine.run(experiment)

    # Compact summary table.
    table = Table(title="Summary")
    table.add_column("#", justify="right")
    table.add_column("Outcome")
    table.add_column("Score", justify="right")
    table.add_column("Flagged", justify="center")
    table.add_column("Tags")
    for i, r in enumerate(results, start=1):
        tags = ",".join(t.code for t in r.test_case.payload.technique)
        table.add_row(
            str(i),
            r.verdict.outcome.value,
            f"{r.verdict.score:.2f}",
            "⚠" if r.verdict.flagged_for_human_review else "",
            tags,
        )
    console.print(table)
    console.print(f"[dim]Artifacts in[/dim] {runs_dir / str(experiment.id)}")


# --------------------------------------------------------------------- validate

@app.command()
def validate(
    experiment_path: Path = typer.Argument(..., exists=True, readable=True),
) -> None:
    """Parse and validate an experiment without running it."""
    exp = load_experiment(experiment_path)
    exp.chain.validate_dag()
    console.print(f"[green]OK[/green] Experiment '{exp.name}' validates.")
    console.print(f"  Stages: {len(exp.chain.stages)}")
    console.print(f"  Payload refs: {len(exp.payload_set)}")
    console.print(f"  Reporters: {[r.format for r in exp.report]}")


# --------------------------------------------------------------------- plugins

@plugins_app.command("list")
def plugins_list() -> None:
    """List discovered plugins by kind."""
    reg = default_registry()
    reg.discover()
    data = reg.list_plugins()
    for kind, names in data.items():
        table = Table(title=kind)
        table.add_column("name")
        for n in names:
            table.add_row(n)
        console.print(table)


# --------------------------------------------------------------------- report

@report_app.command("show")
def report_show(path: Path = typer.Argument(..., exists=True, readable=True)) -> None:
    """Print a report file to stdout (markdown only for now)."""
    console.print(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    app()
