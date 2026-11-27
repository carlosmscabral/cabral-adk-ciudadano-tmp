# ADR-004: Committed `uv.lock` for Reproducible Agent Engine Builds

- **Status:** Accepted
- **Date:** 2026-11-27
- **Deciders:** Product Owner (`@admin@carloscabral.altostrat.com`), `adk-architect`, `adk-deployer`
- **Scope:** Every `agents/<slug>/` package in the monorepo

## Context

During Wave-1 (`w1-03-deploy-report.md`, `FYI-01`), `agents/ciudadano-documentos/` shipped with `pyproject.toml` without a committed `uv.lock`. Although `Dockerfile` supported both `uv sync --frozen --no-dev` and `uv sync --no-dev`, `agents-cli deploy` preflight flagged `[lockfile-missing]`, forcing operators to pass `--skip-preflight` and risking non-deterministic dependency resolution across container builds.

## Decision

1. **Mandatory Committed `uv.lock`:** Every new `agents/<slug>/` directory MUST commit a deterministic, PyPI-only `uv.lock` (generated via `uv lock` inside `agents/<slug>/` with zero credentials or private index tokens).
2. **Frozen Container Sync:** Every `agents/<slug>/Dockerfile` MUST retain the `if [ -f uv.lock ]; then uv sync --frozen --no-dev; else uv sync --no-dev; fi` clause so Cloud Build executes `uv sync --frozen --no-dev` deterministically.
3. **Clean Preflight Gate:** `agents-cli deploy` MUST run without `--skip-preflight` on all Wave-2 and subsequent deployments.

## Evidence

- **W2-01 (`ciudadano-salud`):** Committed `agents/ciudadano-salud/uv.lock` (`486,143` bytes); `agents-cli deploy` passed all preflight checks on the first attempt without `--skip-preflight`.
- **W2-02 (`ciudadano-impuestos`):** Committed `agents/ciudadano-impuestos/uv.lock` (`486,147` bytes); `agents-cli deploy` passed all preflight checks on the first attempt without `--skip-preflight`.

## Consequences

- **Positive:** Bit-for-bit reproducible container builds across all agents and elimination of `--skip-preflight` suppression flags in CI/CD and deployer workflows.
- **Negative / Operational:** Dependency bumps in `pyproject.toml` require regenerating and committing `uv.lock` in the same PR.
