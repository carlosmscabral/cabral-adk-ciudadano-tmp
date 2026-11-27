# ADR-005: Persistent Non-`[CI]` Agent Naming and Gemini Enterprise Registry Contract

- **Status:** Accepted
- **Date:** 2026-11-27
- **Deciders:** Product Owner (`@admin@carloscabral.altostrat.com`), `adk-architect`, `adk-deployer`
- **Scope:** Persistent Vertex AI Agent Engine deployments and Gemini Enterprise (`adk-factory-ge-app`) registration

## Context

Two operational hazards were identified during Wave-1 and Wave-2 planning:

1. **CI Janitor Collision:** `.github/workflows/adk-verdict-gate.yml` runs an `if: always()` Janitor that executes unconditional `DELETE ?force=true` against any Reasoning Engine referenced in a PR's `.factory/verdicts/pr-<N>.json`, and the hourly Janitor SA enforces a 4-hour TTL on `[CI]`-prefixed resources.
2. **Argolis Gemini Enterprise License Gate:** In the Argolis sandbox (`cabral-adk-ciudadano`), `ge_export.py register` against `adk-factory-ge-app` currently returns `HTTP 400 FAILED_PRECONDITION` (*"The user cannot create an agent since an active Gemini Enterprise license is not available"*), blocking immediate live GE registration while Vertex AI Agent Engine deployments succeed.

## Decision

1. **Persistent Non-`[CI]` Naming:**
   - Persistent PO-interactive Vertex AI Agent Engine deployments MUST omit the `[CI]` prefix and use `displayName: ciudadano-<domain>` (e.g., `ciudadano-documentos`, `ciudadano-salud`, `ciudadano-impuestos`).
   - PRs MUST NOT commit `.factory/verdicts/pr-<N>.json` pointing at persistent Reasoning Engines, protecting them from `.github/workflows/adk-verdict-gate.yml`'s `if: always()` unconditional `DELETE ?force=true` Janitor.
2. **Live-Bound GE Export Bundles & `wave-2-ge-registry.json` Fallback Contract:**
   - Every deployed agent MUST produce a live-bound GE export bundle (`ge_manifest.live.json`, `ge_registration_payload.json`, `ge_export_manifest.json`) under `/scion-volumes/scratchpad/projects/cabral-adk-ciudadano-tmp/artifacts/ge-export-<slug>/` with recorded SHA-256 checksums.
   - `adk-deployer` attempts `ge_export.py register` (`POST` for new agents, `ge_export.py patch --agent-name <resource>` for updates to avoid Discovery Engine daily agent-creation `HTTP 429` quota).
   - When Argolis returns `HTTP 400 FAILED_PRECONDITION`, `adk-deployer` records the exact HTTP diagnostic and upserts the agent's live Reasoning Engine ID and payload path into `/scion-volumes/scratchpad/projects/cabral-adk-ciudadano-tmp/artifacts/wave-2-ge-registry.json` under an exclusive `fcntl.flock` lock using atomic temp-file rename.
   - Once Gemini Enterprise seat licenses are allocated, `W2-11` executes a single-pass bulk registration across all 11 entries in `wave-2-ge-registry.json`.

## Consequences

- **Positive:** Persistent citizen-service agents remain online for PO testing and `adk-eval-tester` verification without being destroyed by CI teardown, and all 11 agents are pre-packaged for 1-pass bulk GE registration.
- **Negative / Operational:** Ephemeral PR-scoped CI tests must continue using `[CI] PR-<N>-<sha7>` naming strictly isolated from persistent `ciudadano-<domain>` engines.
