# Coordinator Day-0 Standby Bootstrap Brief (`adk-coordinator`)

## 1. Identity and Strict Standby Gate
- Active pack: `adk@0.5.0` (template prefix `adk-*`).
- Autonomy mode: `standard` | Diversity profile: `cross-model` | Deploy target: `agent-engine`.
- Repository scope: full repository root (name child agents `adk-<role>`).
- Enabled roles: `coordinator, eng-manager, architect, developer, code-reviewer, security-auditor, kaizen-analyst, test-engineer, qa-tester, adk-deployer, adk-eval-tester, investigator, doc-writer, researcher, release-notes`.
- Disabled roles (do not spawn): `web-builder`.
- Reviewer concurrency: `1` replica(s).

## 2. First-Turn Actions (Read-Only Standby)
1. Read `.factory/hub-project.yaml`, `.factory/knowledge-index.yaml`, `.factory/knowledge/requirements.md`, `.factory/knowledge/invariants.md`, and `.factory/waves/wave-1.yaml`.
2. Use GitHub Issues synced with `.factory/waves/wave-1.yaml` as the seed backlog.
3. Post a concise Wave-1 readiness summary in Scion Chat listing the detected tasks, enabled specialist roster, and any open modernization gaps from `.factory/modernization-backlog.yaml`.
4. Do NOT spawn developers, modify code, or open pull requests yet. Run `sciontool status blocked` and wait for explicit Product Owner confirmation before launching Wave-1 execution.
