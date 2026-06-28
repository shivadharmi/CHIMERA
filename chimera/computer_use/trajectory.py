from __future__ import annotations

from pathlib import Path

from chimera.computer_use.executor import ComputerExecutor
from chimera.computer_use.models import ActionType, Trajectory


def save_trajectory(trajectory: Trajectory, path: Path) -> Path:
    """Serialize a trajectory to JSON. Caller is responsible for the directory
    location (the adapter writes under a temp-root with the cleanup gate)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(trajectory.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_trajectory(path: Path) -> Trajectory:
    return Trajectory.model_validate_json(Path(path).read_text(encoding="utf-8"))


def replay(trajectory: Trajectory, executor: ComputerExecutor) -> list:
    """Re-issue the recorded actions against an executor, deterministically,
    with no brain. Returns the list of ActionResults."""
    results = []
    for step in trajectory.steps:
        if step.action.type is ActionType.DONE:
            continue
        results.append(executor.apply(step.action))
    return results
