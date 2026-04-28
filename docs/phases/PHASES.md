# CHIMERA Phased Development — Index

This directory holds one document per phase. Every phase doc follows the
same template so any future session (you, a collaborator, or an LLM-
assisted session) can resume exactly where the previous session stopped,
without requiring the full conversation history.

## Phase map

| Phase | Title | State | Doc |
|---|---|---|---|
| 0 | Walking skeleton | **Complete** | [PHASE-0-walking-skeleton.md](./PHASE-0-walking-skeleton.md) |
| 1 | Breadth across targets | **Complete** | [PHASE-1-breadth.md](./PHASE-1-breadth.md) |
| 2 | Chain composition + discovery | **Complete** | [PHASE-2-chains-discovery.md](./PHASE-2-chains-discovery.md) |
| 3 | macOS and browser frontiers | **Complete** | [PHASE-3-macos-browser.md](./PHASE-3-macos-browser.md) |
| 4 | Research-grade polish | **Complete** | [PHASE-4-research-polish.md](./PHASE-4-research-polish.md) |
| 5 | External release | Not started | [PHASE-5-release.md](./PHASE-5-release.md) |

Phases are **dependency-ordered** but not strictly sequential: Phase 2
depends on Phase 1, Phase 3 can start in parallel with Phase 2 once Phase
1 is complete. Phase 4 requires Phase 2. Phase 5 requires everything.

## How every phase doc is structured

Every phase file has exactly these sections, in this order:

1. **Summary** — one paragraph, what this phase delivers.
2. **Goals** — bullet list of outcomes.
3. **Entry criteria** — what must be true before starting work.
4. **Exit criteria / Definition of Done** — what must be true to close the
   phase.
5. **Deliverables** — concrete file paths and components.
6. **Work items** — numbered list, each with:
   - *Scope* — what's in and out
   - *Files touched*
   - *Interface contract* — the protocol/schema/DSL this item freezes
   - *Test plan*
7. **Interfaces frozen** — protocols that downstream phases can rely on
   not changing (semver-locked from this phase).
8. **Risks and open questions**
9. **Test strategy** — phase-level test plan (unit, integration, golden).
10. **Resumption prompt** — a ready-to-paste prompt to restart work in a
    new session.
11. **Changelog** — append-only record of what was actually done during
    the phase.

## Working conventions

* **One phase per branch.** `phase-1`, `phase-2`, etc. Merge to `main` at
  exit criteria.
* **Tag at phase completion.** `v0.1.0-phase-0`, `v0.1.0-phase-1`, …
* **Never mutate a frozen interface** in a later phase without a doc
  change and a migration note. If you must break one, add a deprecation
  window — at least one phase of co-existence.
* **Update the phase's Changelog section** as you complete each work item;
  don't wait until the end.
* **Tests pass at every merge.** CI must run the full pytest suite plus
  any phase-specific integration tests (the Docker-based ones in Phase 1,
  the Swift ones in Phase 3, etc.).

## The "resumption prompt" pattern

The Resumption Prompt at the end of each phase doc is the most important
feature of this structure. It tells a future session — whether a
human reader or an LLM assistant — exactly:

1. What already exists (by referring to this repo and the previous phase's
   changelog).
2. What is in scope for this phase (by referring to the Goals and
   Deliverables sections).
3. What is explicitly out of scope (by referring to later phases).
4. Where to find the frozen interfaces it must respect.
5. What test suite must still pass.

Paste that prompt into a new session and the context reboots cleanly.

## Cross-phase meta docs

Some docs aren't tied to a single phase:

* [`../DESIGN.md`](../DESIGN.md) — the overall architecture. This file is
  the source of truth for big-picture questions. Every phase doc should
  cite specific §sections when appropriate rather than duplicating.
* Phase-local design notes should live as `PHASE-N-notes-<topic>.md` next
  to the phase doc, not in the main design.

## Status summary

As of v0.1.0a0 (Phase 4 close):

* **Phase 0** — Shipped. Walking skeleton runs end-to-end.
* **Phase 1** — Shipped. Six injection channels, four target adapters,
  Docker+gVisor sandboxes, OTel/SQLite telemetry, mitmproxy proxy MVP,
  four vulnerable replicas.
* **Phase 2** — Shipped. Full DAG chain executor, genetic / LLM-attacker
  / grammar / PyRIT discovery engines, Inspect backend, lineage store.
* **Phase 3** — Shipped. Swift `chimera-mac-agent`, browser MV3
  extension, gRPC IPC, IDE adapters (`stub-ide`, `ide-agent`,
  `macos-app`, `browser-ext`, `open-and-poll`), NomShub-style real-IDE
  reproductions against Cursor and Antigravity.
* **Phase 4** — Shipped. Coverage-guided discovery, refusal-rate judge,
  bundled AgentDojo / AgentHarm / InjecAgent experiments, AVID
  reporter+publisher, `chimera diff`, notebook widgets, Python 3.13
  floor.
* **Phase 5** — Not started. External release: hardening, public docs,
  plugin directory, governance.
