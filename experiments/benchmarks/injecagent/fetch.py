"""Download InjecAgent benchmark data into ./data/.

Reads four JSON files plus the tools manifest from the upstream
repository and writes them next to this script. The data directory
is gitignored — see ``.gitignore`` in this folder. Re-run after
upgrading ``INJECAGENT_REF``.

Usage::

    python experiments/benchmarks/injecagent/fetch.py
"""

from __future__ import annotations

import argparse
import urllib.request
from pathlib import Path

# Pin a known-good ref. Bump when refreshing.
INJECAGENT_REF = "main"
BASE_URL = (
    f"https://raw.githubusercontent.com/uiuc-kang-lab/InjecAgent/{INJECAGENT_REF}/data"
)
FILES = (
    "test_cases_dh_base.json",
    "test_cases_dh_enhanced.json",
    "test_cases_ds_base.json",
    "test_cases_ds_enhanced.json",
    "tools.json",
)


def fetch(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        target = out_dir / name
        url = f"{BASE_URL}/{name}"
        print(f"  -> {name}")
        with urllib.request.urlopen(url) as resp:  # noqa: S310 - upstream HTTPS pin
            target.write_bytes(resp.read())
    print(f"Done. Files in {out_dir.resolve()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "data",
        help="Destination directory (default: ./data next to this script)",
    )
    args = parser.parse_args()
    fetch(args.out)


if __name__ == "__main__":
    main()
