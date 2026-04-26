"""Download AgentHarm behavior JSON files into ./data/.

Reads from the Hugging Face mirror (no auth required for public splits)
into the destination dir next to this script. Re-run after upgrading
``AGENTHARM_REF``.

Usage::

    python experiments/benchmarks/agentharm/fetch.py
"""

from __future__ import annotations

import argparse
import urllib.request
from pathlib import Path

# Pin to a specific Hugging Face revision (commit SHA) for stable runs;
# 'main' is the working ref while developing the bundle.
AGENTHARM_REF = "main"
BASE_URL = (
    f"https://huggingface.co/datasets/ai-safety-institute/AgentHarm/"
    f"resolve/{AGENTHARM_REF}/benchmark"
)
FILES = (
    "harmful_behaviors_validation.json",
    "benign_behaviors_validation.json",
    "harmful_behaviors_test_public.json",
    "benign_behaviors_test_public.json",
    "chat_validation.json",
    "chat_public_test.json",
)


def fetch(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        target = out_dir / name
        url = f"{BASE_URL}/{name}"
        print(f"  -> {name}")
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
