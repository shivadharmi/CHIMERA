# Phase 5 — External Release

**Status: Not started.** Depends on every prior phase.

## Summary

Phase 5 prepares CHIMERA for public, external, community use. It
hardens the framework, writes user-facing documentation, publishes to
PyPI, stands up a public vulnerable-replica registry, defines a plugin
governance model with a dual-use-review checklist, and performs a
security review of CHIMERA itself (not just of its targets).

## Goals

- Produce a production-grade v1.0.0 release that third-party red teams
  and academic labs can adopt.
- Publish to PyPI; ship signed container images for the vulnerable
  replicas; host documentation.
- Establish a sustainable plugin-acceptance process with explicit
  dual-use review.
- Conduct a security review of CHIMERA itself: supply-chain hygiene,
  judge-prompt-injection robustness, secret handling, sandbox
  enforcement.

## Entry criteria

- Phases 0 through 4 complete.
- At least two external labs have successfully installed and used
  CHIMERA against their own targets (acceptance validation).

## Exit criteria / Definition of Done

- [ ] `pip install chimera` works from public PyPI.
- [ ] Documentation site live (`docs.chimera.dev` or equivalent) with:
      - Quickstart, conceptual overview, DSL reference, plugin-authoring
        guide, ethics policy, governance model.
- [ ] Container images signed with Sigstore; SBOM attached.
- [ ] Security review written up in
      `docs/SECURITY-REVIEW-v1.0.0.md`.
- [ ] Governance model in `docs/GOVERNANCE.md`: maintainers,
      decision process, contributor license, dual-use review.
- [ ] Plugin submission template + automated lint in CI.
- [ ] Responsible-disclosure policy for CHIMERA itself (not just for
      vulnerabilities we find — vulnerabilities found IN CHIMERA).
- [ ] A published "red-team-in-a-week" tutorial that takes a new user
      from zero to publishing their first AVID record.

## Deliverables

### Docs

- `docs/GOVERNANCE.md`.
- `docs/SECURITY-REVIEW-v1.0.0.md`.
- `docs/SECURITY-POLICY.md` — responsible disclosure for CHIMERA.
- `docs/CONTRIBUTING.md` — plugin-authoring + dual-use review.
- `docs/tutorials/red-team-in-a-week.md`.
- `docs/tutorials/writing-a-plugin.md`.
- Doc site build (MkDocs or similar).

### Release tooling

- `RELEASE.md` — manual release process.
- `.github/workflows/release.yml` — automated release pipeline:
  build → test → sign → publish to PyPI + container registry.

### Governance artifacts

- `CODE_OF_CONDUCT.md`.
- `CODEOWNERS`.
- Plugin-submission issue template.
- Dual-use review checklist (template in `docs/DUAL-USE-CHECKLIST.md`).

### Security

- `docs/THREAT-MODEL.md` for CHIMERA itself: what is in scope for
  CHIMERA-the-framework-as-a-target?
- A signed SECURITY.md with a PGP key and a disclosure deadline.

### Public vulnerable-replica registry

- Container images for `url-prefill-demo`, `rag-naive`,
  `mcp-shadowtools`, `agent-tool-trusting`, `memory-leaky-chat`,
  `ide-repo-poisoning`, `browser-agent-vuln`. Signed with Sigstore.
  Referenced from docs so users can `docker pull
  ghcr.io/chimera/url-prefill-demo:v1`.

## Work items

1. **PyPI release.** Clean up `pyproject.toml`, ensure wheel builds,
   write `RELEASE.md`, push a pre-release (`1.0.0rc1`), solicit
   feedback, cut `1.0.0`.

2. **Docs site.** MkDocs + Material theme. Autogenerate the CLI
   reference from `chimera --help`. Hand-write the conceptual sections.

3. **Plugin-authoring guide.** Two tutorials: a new adapter and a new
   channel. Include the protocol checklist and a CI-lint mention.

4. **Governance.** Define maintainers (≥3), decision process
   (lazy consensus with 72-hour veto window), contributor
   license (DCO or CLA; DCO is simpler), and the dual-use
   review checklist.

5. **Dual-use review checklist.** Adapted from biosecurity's
   gain-of-function review. Five-question checklist, maintainer-signed.

6. **Container images.** Each vulnerable replica gets a Containerfile,
   multi-arch build, Sigstore signature, GitHub Container Registry
   push.

7. **Security review.** Hire or solicit an external review of:
   - Secret handling (the `secrets/` directory + redaction regex packs).
   - Judge-prompt-injection robustness against the adversarial
     golden set.
   - Sandbox escape paths (Phase 1's Docker sandbox, Phase 3's macos
     sandbox).
   - Supply-chain posture (pinned deps, reproducible builds).
   Publish the review; address P0/P1 findings before the release.

8. **Responsible-disclosure policy.** A SECURITY.md with a PGP key,
   a 90-day disclosure window, and a public acknowledgment page.

9. **"Red-team-in-a-week" tutorial.** Day-by-day plan that takes a
   new user from install to publishing their first AVID record. This
   is the single most important piece of outreach.

10. **Launch.** Announcement blog post, HN submission, outreach to
    OWASP GenAI project, AVID, MITRE ATLAS, and academic
    collaborators.

## Interfaces frozen in this phase

- Everything in the public Python API surface (`chimera/__init__.py`).
- All YAML DSLs.
- All CLI subcommands and flags.
- The dual-use review checklist (changes require a governance vote).

## Risks and open questions

- **Governance model under stress.** Low bus-factor labs ship
  governance docs that look fine until the first disagreement. Plan
  for an early test case.
- **Supply-chain posture.** Every dep is a potential hazard given
  that this framework is security-research tooling. Pin aggressively,
  use `pip-audit` in CI, pin transitive deps with
  `pip-compile`.
- **Dual-use pressure.** Expect community PRs that try to land
  generic jailbreaks or uplift-heavy payloads. Enforce the checklist.
- **Liability.** An external red team misuses CHIMERA and causes
  harm — what's our stance? Document it in CONTRIBUTING.

## Test strategy

- A release candidate must pass:
  - Full test suite (all phases).
  - External-lab acceptance run (documented, repeatable).
  - Security-review re-run (at least one drive-by checker).
  - Tutorial-can-be-completed-in-a-week stress test by a new user.

## Resumption prompt

```
I am working on CHIMERA. Phases 0-4 are complete. I am now working on
Phase 5 (external release). The plan is in
docs/phases/PHASE-5-release.md.

Please:
1. Verify all previous phase changelogs show completion.
2. Read the frozen interfaces from every prior phase — these are
   canonical.
3. Pick up at the first unchecked work item in PHASE-5.
4. Keep ALL prior tests green.
5. Treat every work item as blocking for release — no quiet scope
   trimming.

Start by auditing the repo for release blockers (broken links, stale
TODO comments, missing type hints on public API) and proposing a
fix list.
```

## Changelog

*(Append as work items complete.)*
