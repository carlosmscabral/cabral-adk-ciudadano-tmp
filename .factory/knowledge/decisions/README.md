# Architecture Decisions Index (`cabral-adk-ciudadano-tmp`)

> **Standing Rule (PO Directive):** Always record all Architecture Decision Records (ADRs) under `.factory/knowledge/decisions/` and all Software Design Documents (SDDs) under `.factory/knowledge/sdd/`, and register them in `.factory/knowledge-index.yaml` and `knowledge-plane/INDEX.md`.

## Pre-Existing Repository Decision Documents
- None detected during Day-0 scan.

## Decisions Captured During Onboarding & Wave-1
- **ADR-001 (accepted) — Multi-agent ADK monorepo under `agents/<slug>/`:** Host multiple independent ADK agents under `agents/<slug>/` inside one repository governed by a single Scion ADK factory.
- **ADR-002 (accepted) — Vertex AI Agent Engine as default runtime and Gemini Enterprise export mode:** Standardize all factory-produced ADK agents on `export_mode=agent_engine` on Vertex AI Agent Engine (`us-central1`) with native GE `adkAgentDefinition` registration.

## Wave-2 Architecture Decisions
- **[ADR-003 (accepted) — Gemini 4 Model Mix and Decoupled Global Inference](./ADR-003-gemini-4-model-mix-and-global-inference.md):** Standardizes all ADK agents on Gemini 4 (`ADK_MODEL_LOCATION="global"` decoupled from regional `us-central1` sessions), bans legacy models, establishes the PO-approved `gemini-4-hydrogen` / `gemini-4-neon` mix (and `gemini-4-neon` as mandatory `judge_model`), and preserves env-var overrides (`ADK_MODEL_NAME`, `ADK_MODEL_LOCATION`).
- **[ADR-004 (accepted) — Committed `uv.lock` for Reproducible Agent Engine Builds](./ADR-004-committed-uv-lock-reproducible-builds.md):** Mandates committing a deterministic PyPI-only `uv.lock` in every `agents/<slug>/` alongside `Dockerfile`'s `uv sync --frozen --no-dev` branch, eliminating `[lockfile-missing]` preflight warnings and `--skip-preflight`.
- **[ADR-005 (accepted) — Persistent Non-`[CI]` Agent Naming and Gemini Enterprise Registry Contract](./ADR-005-persistent-non-ci-naming-and-ge-registry.md):** Requires persistent PO-interactive Agent Engines to omit `[CI]` (`ciudadano-<domain>`) and never commit `.factory/verdicts/pr-<N>.json` pointing at them, and standardizes live-bound GE export bundles + `flock`-protected `wave-2-ge-registry.json` for Argolis `HTTP 400 FAILED_PRECONDITION` fallback and 1-pass bulk registration.
- **[ADR-006 (accepted) — Least-Privilege Runtime Service Account and OTLP Trace Export](./ADR-006-least-privilege-runtime-sa-and-otlp-traces.md):** Documents Stage 01 custom role `adkSandboxRuntime` on `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`, including `telemetry.traces.write` for `https://telemetry.googleapis.com/v1/traces` OTLP span export with zero lifecycle or IAM write permissions.
