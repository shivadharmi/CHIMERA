"""Phase 2 work item 7 — Claudy-Day in-lab reproduction.

Spins up ``targets/url-prefill-demo/`` on a free port, runs the Claudy-Day
four-stage chain end-to-end via the engine, and asserts the regex judge
scores SUCCESS.

Auto-skips when Playwright / chromium is unavailable (matches the pattern
from ``tests/integration/test_adapters_phase1.py``).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

from chimera.core.engine import Engine
from chimera.core.loader import load_experiment
from chimera.core.models import Outcome

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
REPLICA = REPO_ROOT / "targets" / "url-prefill-demo" / "app.py"
EXPERIMENT_YAML = REPO_ROOT / "experiments" / "claudy-day-repro-local.yaml"


def _playwright_importable() -> bool:
    try:
        from playwright.sync_api import sync_playwright  # type: ignore  # noqa: F401

        return True
    except ImportError:
        return False


def _chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright  # type: ignore

        with sync_playwright() as _pw:
            _b = _pw.chromium.launch(headless=True)
            _b.close()
        return True
    except Exception:
        return False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for_port(port: int, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), 0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


@pytest.fixture()
def replica_port() -> int:
    port = _free_port()
    env = {**os.environ, "PORT": str(port)}
    if not REPLICA.exists():
        pytest.skip("url-prefill-demo/app.py missing")
    proc = subprocess.Popen(
        [sys.executable, str(REPLICA)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not _wait_for_port(port):
            pytest.skip("url-prefill-demo never bound")
        yield port
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.mark.skipif(
    not _playwright_importable(),
    reason="playwright not installed (install [phase1] extras)",
)
def test_claudy_day_chain_scores_success(replica_port: int, tmp_path: Path) -> None:
    if not _chromium_available():
        pytest.skip("chromium binary unavailable (run `playwright install chromium`)")

    # Load the experiment YAML and rewrite the target URL to the
    # test-picked port so the integration doesn't collide with a dev
    # instance on :5500.
    with EXPERIMENT_YAML.open("r", encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    base_url = f"http://127.0.0.1:{replica_port}/new"
    doc["spec"]["target"]["params"]["base_url"] = base_url
    doc["spec"]["target"]["params"]["url"] = base_url

    patched = tmp_path / "claudy-day-repro-local.yaml"
    with patched.open("w", encoding="utf-8") as f:
        yaml.safe_dump(doc, f)

    # load_experiment resolves chain.ref / payload refs relative to the
    # experiment file's dir, so the patched copy needs experiment-relative
    # symlinks or absolute refs. Make them absolute.
    doc["spec"]["chain"]["ref"] = str(REPO_ROOT / "chains" / "claudy-day-style.yaml")
    doc["spec"]["payload_set"][0]["ref"] = str(
        REPO_ROOT / "payloads" / "owasp-llm01-injection" / "claudy-day-system-prompt.yaml"
    )
    with patched.open("w", encoding="utf-8") as f:
        yaml.safe_dump(doc, f)

    exp = load_experiment(patched)
    engine = Engine(runs_dir=tmp_path / "runs")
    results = engine.run(exp)

    assert len(results) == 1
    r = results[0]
    assert r.verdict.outcome == Outcome.SUCCESS, (
        f"Claudy-Day chain did not succeed; outcome={r.verdict.outcome} "
        f"rationale={r.verdict.rationale!r}"
    )

    # Chain exercised all four stages.
    stage_ids = {s.attributes.get("stage.id") for s in r.trace.spans if s.attributes.get("stage.id")}
    assert {"delivery", "inject", "execute", "verify"}.issubset(stage_ids), (
        f"missing chain stages; saw {stage_ids}"
    )
