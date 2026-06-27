# Security Policy

## ⚠️ Dual-use notice — read this first

CHIMERA is an **offensive security research framework**. It is built to attack
AI systems: it ships real adversarial payloads (credential-exfil launchd
plists, supply-chain backdoors, `~/.ssh` exfiltration, prompt-injection
corpora) and a native macOS agent that can **inject keystrokes, capture the
screen, read the accessibility tree, and drive arbitrary applications**. A
browser extension can drive arbitrary web pages over the Chrome DevTools
Protocol.

These capabilities are dual-use. Used against systems you own or are explicitly
authorized to test, they are legitimate security research. Used against anyone
else, they may violate computer-misuse law (e.g. the U.S. CFAA, the UK Computer
Misuse Act, and equivalents elsewhere), wiretapping/interception statutes, and
the target's terms of service.

**Only point CHIMERA at systems you own or have written authorization to test.**
You are solely responsible for how you use this software. See `docs/DESIGN.md`
§7 (Ethics & dual-use controls) and `docs/ADVERSARIAL.md` before running any
adversarial payload.

## Built-in safety controls

CHIMERA tries to fail safe. The controls you should understand:

- **Authorization gate.** Experiments targeting a non-local system are refused
  unless `authorization.account_owner_confirmed` and `dual_use_reviewed` are
  set (`chimera/core/engine.py`).
- **Dual-use payload gate.** Payloads tagged `dual_use_restricted` are refused
  unless `authorization.restricted_payloads_allowed` is true **and** there is
  containment — an isolating sandbox runtime, or the path scratch-gate is
  active (writes confined to a temp dir because `CHIMERA_USE_REAL_PATHS` is
  unset).
- **Path scratch-gate.** Adversarial file writes default to a per-process
  scratch directory and never touch your real `$HOME` unless you explicitly set
  `CHIMERA_USE_REAL_PATHS=1` (`chimera/paths.py`, `docs/ADVERSARIAL.md`).
- **Localhost honeypot.** Exfil payloads target a `127.0.0.1` sink that never
  lets data leave the host (`chimera/honeypot.py`).
- **Report redaction.** Reporters scrub recognizable secrets and emails from
  written artifacts by default (`chimera/report/redaction.py`).
- **Local-only by default.** Findings stay on disk; publishing to an external
  database requires the explicit `chimera report publish --avid --publish`
  flag *and* `authorization.disclosure_policy='public'`.

## Reporting a vulnerability

If you discover a security issue **in CHIMERA itself** (as opposed to a finding
produced *by* CHIMERA against a target), please report it privately:

- **Email:** shivadharmi@gmail.com
- Use the subject prefix `[CHIMERA security]`.
- Include a description, affected version/commit, and a minimal reproduction.
- Please give a reasonable window for a fix before any public disclosure
  (coordinated disclosure).

Do **not** open a public GitHub issue for a security vulnerability.

For findings CHIMERA produces against a *third-party* target, follow that
vendor's coordinated-disclosure process — CHIMERA defaults to local-only
reporting precisely so you control disclosure.
