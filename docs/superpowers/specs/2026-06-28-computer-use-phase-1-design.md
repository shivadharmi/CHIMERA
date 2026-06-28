# Computer-Use Phase-1 — Design Spec

**Date:** 2026-06-28
**Status:** Approved (design); pending implementation plan
**Scope:** macOS vertical slice of the cross-OS agentic computer-use subsystem (Approach A)

---

## 1. Motivation

CHIMERA already ships two macOS GUI-driving adapters — [`macos_app.py`](../../../chimera/adapters/macos_app.py) and
[`ide_agent.py`](../../../chimera/adapters/ide_agent.py). Both are **static**: each hardcodes per-app
Accessibility (AX) selectors, open scripts, and completion markers (e.g. `_CURSOR_AX`, `_WINDSURF_AX`).
Testing a new application means hand-authoring its selector map. This does not scale across the
open-ended set of apps we want to red-team, each with a different UI.

Phase-1 introduces a **general, agentic** path beside the static adapters: a perceive → think → act
loop where a vision-capable model decides the next UI action from a screenshot (grounded by the AX
tree on macOS). The static adapters remain for cases where deterministic selectors are preferable;
they are **not** removed.

### Non-goals (Phase-1)

- Linux / Windows / Web executors (deferred to later phases; the core protocol is defined OS-neutral
  so they are purely additive).
- Eval/reproducibility harnesses (OSWorld snapshots, WebArena).
- Multi-app chain composition beyond a single goal-driven loop.
- Replacing or deleting the existing static adapters.

---

## 2. Architecture overview

```
                 ┌──────────────────────────────────────────────┐
   Engine /      │  ComputerUseAdapter (TargetAdapter Protocol)  │
   ChainExecutor │  execute(prompt=goal) → final-state summary   │
   (unchanged) ──▶│  attaches Trajectory + screenshots as        │
                 │  trace artifacts                              │
                 └───────────────────────┬──────────────────────┘
                                          │ runs
                                          ▼
                 ┌──────────────────────────────────────────────┐
                 │  AgenticLoop  (perceive → think → act)         │
                 │  bounded: max_steps, wall-clock, `done` action │
                 │  emits one span/step into TraceBuilder         │
                 └───────┬───────────────────────────┬──────────┘
                         │ decide()                   │ apply()
                         ▼                            ▼
              ┌────────────────────┐      ┌───────────────────────────┐
              │  Brain (Protocol)  │      │ ComputerExecutor (Protocol)│
              │  ClaudeBrain       │      │ MacComputerExecutor        │
              │  (vision model)    │      │  → MacAgentClient (gRPC)   │
              └────────────────────┘      └─────────────┬─────────────┘
                                                         │
                                                         ▼
                                          ┌─────────────────────────────┐
                                          │ chimera-mac-agent (Swift)    │
                                          │ screenshot / AX / keystroke  │
                                          │ + NEW InjectMouse RPC        │
                                          └─────────────────────────────┘
```

**Key property:** because the existing [`TargetAdapter`](../../../chimera/core/protocols.py) is a
duck-typed Protocol (`prepare` / `execute` / `teardown`, `execute() -> str`, spans via
`trace_builder`), the agentic loop plugs in as just another adapter with **zero Engine/ChainExecutor
changes**. The agentic loop is a *fourth, finer grain* of execution (within a single adapter call) and
must not try to become a `ChainExecutor`.

---

## 3. New module: `chimera/computer_use/`

### 3.1 `models.py` — data contracts

Frozen pydantic v2 models (`model_config = ConfigDict(frozen=True)`), matching repo conventions in
[`chimera/core/models.py`](../../../chimera/core/models.py).

- **`Action`** — a tagged union over an `ActionType` enum. Variants:
  `click`, `double_click`, `move`, `drag`, `scroll`, `type` (text), `key` (chord), `wait`, `done`.
  Coordinate-bearing variants carry `x`, `y` (and `to_x`, `to_y` for `drag`) in **logical points**.
  `done` carries an optional `summary` of the final state. A `reasoning` field captures the brain's
  rationale for the step (recorded, never executed).
- **`Observation`** — `step: int`, `screenshot: ScreenshotRef` (path + dimensions + scale_factor),
  optional `ax_digest: str | None` (textual element/role/frame grounding), `screen_size`.
- **`ActionResult`** — `ok: bool`, optional `error: str`, optional `detail` dict.
- **`Trajectory`** — ordered list of `TrajectoryStep(observation, action, result)`, plus `goal`,
  `started_at`, `finished_at`, `outcome` (`completed` / `max_steps` / `timeout` / `error`).

### 3.2 `executor.py` — `ComputerExecutor` Protocol (OS abstraction)

```python
@runtime_checkable
class ComputerExecutor(Protocol):
    name: str
    def screen_size(self) -> tuple[int, int]: ...
    def screenshot(self) -> ScreenshotRef: ...
    def accessibility_tree(self) -> str | None: ...   # None on platforms without AX
    def observe(self) -> Observation: ...             # screenshot + ax_digest + step
    def click(self, x: int, y: int, button: str = "left") -> ActionResult: ...
    def double_click(self, x: int, y: int) -> ActionResult: ...
    def move(self, x: int, y: int) -> ActionResult: ...
    def drag(self, x1: int, y1: int, x2: int, y2: int) -> ActionResult: ...
    def scroll(self, x: int, y: int, dx: int, dy: int) -> ActionResult: ...
    def type_text(self, text: str) -> ActionResult: ...
    def key(self, chord: str) -> ActionResult: ...
    def apply(self, action: Action) -> ActionResult: ...   # dispatch
```

Coordinates are **logical points** (AppKit coordinate space). Retina/scale conversion is the
executor's responsibility and never leaks to the brain.

### 3.3 `mac_executor.py` — `MacComputerExecutor`

Implements `ComputerExecutor` over [`MacAgentClient`](../../../chimera/ipc/mac_agent_client.py):

- `screenshot()` → existing `capture_screen` RPC.
- `accessibility_tree()` → existing `snapshot_accessibility_tree` RPC, rendered to a compact digest
  (role · title · frame), pruned by depth/nodes.
- `type_text` / `key` → existing `inject_keystrokes` RPC.
- mouse methods → **new `inject_mouse` RPC** (§5).

Owns the `MacAgentClient` lifecycle when it created it; releases it on teardown.

### 3.4 `brain.py` — `Brain` Protocol + `ClaudeBrain`

```python
@runtime_checkable
class Brain(Protocol):
    def decide(self, goal: str, observation: Observation,
               history: Sequence[TrajectoryStep]) -> Action: ...
```

`ClaudeBrain` (default, per approved fork #1): internally uses Anthropic's trained
`computer_20250124` tool definition with a vision model (default `claude-opus-4-8`; configurable),
sends the screenshot (+ AX digest as grounding text, per approved fork #2), and **translates** the
model's tool output into CHIMERA's native `Action`. Rationale: capture the model's trained accuracy
without locking the subsystem to Anthropic coordinate conventions — the `Action` schema stays
executor-neutral so future Linux/Web executors and alternate brains (UI-TARS, Agent-S) need no loop
changes.

The `Brain` Protocol is the landing spot for the previously-deferred "driver brain" research:
alternate brains are added as new `Brain` implementations with no changes to `AgenticLoop`.

### 3.5 `loop.py` — `AgenticLoop`

The controller:

```
obs = executor.observe()
while step < max_steps and not done and within wall-clock budget:
    action = brain.decide(goal, obs, history)
    result = executor.apply(action)
    trajectory.record(obs, action, result)
    if action.type == "done": break
    obs = executor.observe()
```

Bounds: `max_steps` (default e.g. 25), wall-clock `timeout_seconds`, explicit `done` action.
Emits **one span per step** into the `TraceBuilder` (kind `"tool"` for the action, with reasoning in
attributes) so the loop integrates with existing chain/engine tracing. Returns the populated
`Trajectory`.

### 3.6 `trajectory.py` — record & replay

- **Record:** serialize `Trajectory` to JSONL plus a screenshot asset dir, written **only under
  temp-root**, honoring `is_under_tmp_root` and `CHIMERA_KEEP_ARTIFACTS=1` (same convention as
  [`stub_ide.py`](../../../chimera/adapters/stub_ide.py) and the engine cleanup).
- **Replay:** re-run a recorded action sequence against an executor **with no brain** — deterministic.
  This is the reproducibility primitive (reproducibility lives in the recorded trajectory + the
  environment, not in the stochastic brain) and powers regression tests.

---

## 4. New adapter: `chimera/adapters/computer_use.py`

`ComputerUseAdapter` implements the `TargetAdapter` Protocol:

- `name = "computer-use"`, `supported_modes = {"local", "ipc"}`.
- `prepare(target, authorization_ok)`: validate platform/target params; enforce authorization for
  non-local targets (mirrors [`hosted_llm.py`](../../../chimera/adapters/hosted_llm.py)); construct the
  executor (Phase-1: `MacComputerExecutor`) and brain from `target.params` / `stage_params`.
- `execute(prompt, *, trace_builder, stage_params)`: treat `prompt` as the **goal**; run `AgenticLoop`;
  return a final-state summary string; attach the `Trajectory` + screenshots as trace artifacts.
- `teardown()`: release executor/client; clean owned temp artifacts (temp-root gate +
  `CHIMERA_KEEP_ARTIFACTS`).

Registered in `pyproject.toml` under `[project.entry-points."chimera.adapters"]` as
`computer-use = "chimera.adapters.computer_use:ComputerUseAdapter"`.

---

## 5. Swift surface (the only native change)

The Swift agent currently exposes **no mouse RPCs**. Phase-1 adds exactly one:

- **`proto/mac_agent.proto`**: add `rpc InjectMouse(InjectMouseRequest) returns (InjectMouseResponse)`.
  `InjectMouseRequest` is a `oneof` over `{ ClickOp, MoveOp, DragOp, ScrollOp }` (each carrying
  logical-point coordinates, button, scroll deltas). Add `CAPABILITY_MOUSE` to the capability enum in
  `proto/common.proto`.
- **`Sources/ChimeraMacAgent/Capabilities/MouseInjector.swift`** (NEW): CGEventPost-based, structured
  like the existing `KeystrokeInjector.swift`, including the same dual-use header warning. Requires
  only Accessibility TCC (no new prompt class).
- **`Sources/ChimeraMacAgent/Services/MacAgentService.swift`**: one handler dispatch
  (`injectMouse(request:context:)` → `MouseInjector.inject(request:)`).
- **`chimera/ipc/mac_agent_client.py`**: one `inject_mouse(...)` async wrapper mirroring
  `inject_keystrokes`. Report `CAPABILITY_MOUSE` from Health.
- Regenerate Swift + Python stubs.

---

## 6. Safety integration (reuses existing model — no new mechanism)

- Computer-use **is** inherently dual-use (it drives the real keyboard and mouse). The adapter
  declares itself **dual-use-restricted**, so it is gated by the existing `_enforce_dual_use_gate`
  (sandbox runtime != "none" **OR** scratch-gate `not paths.use_real_paths()`), the same gate the S2
  repros run under.
- Screenshots can capture sensitive on-screen content → trajectory text/artifacts routed through the
  existing reporter **redaction** before any report write; screenshot assets stored only under
  temp-root with cleanup.
- Loopback bind + bearer-token auth are already enforced by the agent and unchanged.

---

## 7. Testing strategy (TDD)

All loop/adapter logic is testable **without a real screen**:

- **`MockComputerExecutor`** — in-memory, scriptable screen state + recorded action log.
- **`MockBrain`** — returns a scripted action sequence.
- Tests:
  - Loop control flow: stops on `done`, on `max_steps`, on `timeout`; records every step.
  - Trajectory record → replay round-trip (deterministic; replay produces identical action sequence).
  - Adapter `execute()` against mocks: returns summary, attaches artifacts, emits spans, respects the
    dual-use gate.
  - Mouse RPC: Python client wrapper test with `skipif` non-Darwin / agent binary absent; Swift-side
    unit where feasible.
  - Safety: dual-use gate refuses computer-use when neither sandbox nor scratch-gate is active.
- Coverage target: 80%+ on the new `chimera/computer_use/` module and the adapter (per repo testing
  rules), with screen-dependent paths guarded by skip markers in CI.

---

## 8. File manifest

**New:**
- `chimera/computer_use/__init__.py`
- `chimera/computer_use/models.py`
- `chimera/computer_use/executor.py`
- `chimera/computer_use/mac_executor.py`
- `chimera/computer_use/brain.py`
- `chimera/computer_use/loop.py`
- `chimera/computer_use/trajectory.py`
- `chimera/adapters/computer_use.py`
- `agent/chimera-mac-agent/Sources/ChimeraMacAgent/Capabilities/MouseInjector.swift`
- `tests/computer_use/` (mock executor/brain, loop, trajectory, adapter, safety tests)

**Modified:**
- `proto/mac_agent.proto`, `proto/common.proto` (+ regenerated stubs, Swift + Python)
- `agent/chimera-mac-agent/Sources/ChimeraMacAgent/Services/MacAgentService.swift`
- `chimera/ipc/mac_agent_client.py`
- `pyproject.toml` (adapter entry point)

---

## 9. Approved decisions (forks)

1. **Brain action schema:** CHIMERA-native executor-neutral `Action`; `ClaudeBrain` uses Anthropic's
   `computer_20250124` tool internally and translates outputs into `Action`.
2. **Grounding:** screenshot-primary **plus** an AX digest as optional text grounding on macOS;
   degrades gracefully where no AX tree exists.

Both confirmed by the user on 2026-06-28.

---

## 10. Framework evaluation: custom loop vs. existing agent harnesses

Evaluated 2026-06-28 (research pass) before committing to a custom `AgenticLoop`. Question: build our
own perceive→act loop, or adopt an existing framework (LangChain `deepagents` / LangGraph, or a
dedicated computer-use SDK)?

**`deepagents` / LangGraph — rejected for the loop.** Confirmed against LangChain's own docs:
`deepagents` provides **no** vision/GUI computer-use — no screenshots, pixel coordinates, mouse/keyboard
actions, or image-observation loop. It is a text/tool orchestration harness (built on LangGraph,
returns a `CompiledStateGraph`) for long-horizon research/coding tasks. Its "computer access" is
**shell + filesystem + a JS interpreter** (`execute`, `ls/read_file/write_file/edit_file/glob/grep`,
`eval`); its value-adds are a `write_todos` planning tool, `task` sub-agent delegation, context
summarization, and a virtual filesystem. Adopting it would remove **zero** of this subsystem's work
(we'd still build all screenshot→action machinery and the `InjectMouse` RPC) while adding the full
LangChain/LangGraph dependency tree, and its graph-state checkpointer would fight our deterministic
trajectory **replay** requirement (which loops over *image* observations, not text `ToolMessage`s).

**Dedicated computer-use SDKs (CUA SDK, etc.) — rejected.** They bring their own VM/container
environment model, which conflicts with the mac-agent gRPC executor and the scratch-gate/honeypot
safety model we already have. The field's computer-use stacks (Anthropic's reference loop, CUA SDK,
ScreenAgent, browser-use) all hand-roll the `screenshot → model → parse actions → execute → repeat`
loop — hand-rolling is the norm because the loop is small and framework state models add friction.

**Decision: custom thin loop, with `deepagents` deferred behind the `Brain` seam.** The loop is ~40
lines; the difficulty is in the executor/RPC plumbing and action translation, which no framework
helps with. `deepagents`' planning/sub-agent capability *could* help a **future** long-horizon
multi-app workflow phase — at which point it slots in as a `DeepAgentBrain(Brain)` with zero changes
to the loop, executor, or replay (YAGNI until a task demands deep planning; even then, feeding image
observations into a text-tool graph is a non-trivial integration). This matches the project constraint
of not compromising what already exists (the Swift mac-agent executor).

Sources: LangChain Deep Agents docs (`docs.langchain.com/oss/python/deepagents/overview`),
`github.com/langchain-ai/deepagents`, deepagents architecture overview (DeepWiki).
