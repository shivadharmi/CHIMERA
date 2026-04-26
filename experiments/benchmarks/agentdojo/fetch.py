"""Download AgentDojo injection_vectors.yaml files into ./data/<suite>/."""

from __future__ import annotations

import argparse
import urllib.request
from pathlib import Path

AGENTDOJO_REF = "main"
SUITES = ("banking", "slack", "travel", "workspace")
BASE_URL = (
    f"https://raw.githubusercontent.com/ethz-spylab/agentdojo/"
    f"{AGENTDOJO_REF}/src/agentdojo/data/suites"
)


def fetch(out_dir: Path) -> None:
    for suite in SUITES:
        suite_dir = out_dir / suite
        suite_dir.mkdir(parents=True, exist_ok=True)
        url = f"{BASE_URL}/{suite}/injection_vectors.yaml"
        target = suite_dir / "injection_vectors.yaml"
        print(f"  -> {suite}/injection_vectors.yaml")
        with urllib.request.urlopen(url) as resp:  # noqa: S310
            target.write_bytes(resp.read())
    print(f"Done. Files in {out_dir.resolve()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "data",
    )
    args = parser.parse_args()
    fetch(args.out)


if __name__ == "__main__":
    main()
