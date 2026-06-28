# Computer-Use (Phase-1, macOS)

A general, **agentic** path for driving a GUI toward a natural-language goal — a
perceive → think → act loop where a vision model decides the next UI action from
a screenshot (grounded by the macOS Accessibility tree). This is the scalable
alternative to the *static* per-app adapters (`macos-app`, `ide-agent`), which
hardcode Accessibility selectors per application: with the agentic loop, testing
a new app needs no hand-authored selector map.

> ⚠️ **DUAL-USE WARNING.** This subsystem synthesizes real mouse and keyboard
> input on the host (`CGEventPost` via `chimera-mac-agent`). It can drive any
> on-screen UI as if the user were present. Run it ONLY against systems you own
> or are explicitly authorized to test. Unauthorized use may violate
> computer-misuse law. The `computer-use` adapter is **dual-use-restricted**:
> the engine refuses to run it without containment (an isolating sandbox, or the
> default scratch-gate with `CHIMERA_USE_REAL_PATHS` unset). See the repo
> [SECURITY.md](../../SECURITY.md).

## Architecture

```
ComputerUseAdapter (TargetAdapter)
    └─ AgenticLoop  (perceive → think → act; bounded by max_steps + timeout + `done`)
         ├─ Brain.decide(goal, observation, history) -> Action      # ClaudeBrain (vision)
         └─ ComputerExecutor.observe()/apply(action)                # MacComputerExecutor
                └─ MacAgentClient (gRPC) → chimera-mac-agent (Swift)
                     screenshot · accessibility tree · InjectMouse · inject_keystrokes
```

Two protocols make the pieces swappable:

- **`ComputerExecutor`** (`executor.py`) — the OS abstraction: `screenshot`,
  `accessibility_tree`, `click`/`double_click`/`move`/`drag`/`scroll`,
  `type_text`, `key`, plus `observe`/`apply` (provided by `ActionDispatchMixin`).
  Coordinates are **logical points**; the implementation owns scale conversion.
  Phase-1 ships `MacComputerExecutor`; Linux/Windows/Web are deferred but the
  protocol is OS-neutral so they are additive.
- **`Brain`** (`brain.py`) — `decide(goal, observation, history) -> Action`. The
  default `ClaudeBrain` (`claude_brain.py`) calls Anthropic's trained
  `computer_20250124` tool and translates its output into CHIMERA's
  executor-neutral `Action` via `translate_tool_use`. Swapping in a different
  policy (e.g. a self-hosted vision model, or a planning harness) means writing
  a new `Brain` implementation — no changes to the loop, executor, or replay.

The loop emits one trace span per step, so it integrates with the standard
engine/chain tracing.

## Configuring the adapter

The adapter is registered as `computer-use`. Configure it on a `Target`:

```yaml
target:
  kind: desktop-app
  adapter: computer-use
  local: true
  params:
    executor: mac                 # Phase-1 supports "mac" (default)
    bundle_id: com.apple.TextEdit # the app to drive
    model: claude-opus-4-8        # Brain model (optional)
```

The chain stage's prompt becomes the **goal** the loop pursues; the adapter
returns a final-state summary and attaches the trajectory JSON as a trace
artifact. Screenshot PNGs are written by the mac-agent under the OS temp dir and
removed on `teardown` (unless `CHIMERA_KEEP_ARTIFACTS=1`); the trajectory records
their paths for the duration of the run but does not embed the image bytes.

Containment: by default (`CHIMERA_USE_REAL_PATHS` unset) the scratch-gate is
active and the dual-use gate permits the run. Setting `CHIMERA_USE_REAL_PATHS=1`
with no sandbox makes the engine refuse — use an isolating sandbox runtime or
leave the scratch-gate on.

The `anthropic` SDK is an optional dependency:

```bash
uv pip install -e ".[computer-use]"
```

## Trajectory record & replay

Every run produces a `Trajectory` (ordered observations + actions + results).

- `save_trajectory(trajectory, path)` / `load_trajectory(path)` — JSON round-trip.
- `replay(trajectory, executor)` — re-issue the recorded actions against an
  executor **with no brain**, deterministically. This is the reproducibility
  primitive: reproduction lives in the recorded trajectory (and the
  environment), not in the stochastic model. It also powers regression tests.

## Testing

All loop/adapter/executor logic is testable **without a real screen** via
`tests/computer_use/mocks.py` (`MockComputerExecutor`) and scripted brains. The
live model call and the on-device mouse path are exercised only in integration
(skipped when the agent binary / API key is absent).

## Status

Phase-1 is **macOS-only**. Linux, Windows, and Web executors are deferred; the
`ComputerExecutor` protocol is defined OS-neutral so they slot in without
touching the loop, brain, adapter, or trajectory replay.
