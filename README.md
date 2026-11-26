# Starter ADK Agent (`packs/adk` — Native `google-agents-cli` Layout)

Modular Google Cloud Agent Development Kit (ADK) repository following the native `google-agents-cli` (`adk_python`) contract (ADR-014) with the `gcp-fde-factories` governance overlay.

## Layout

- `app/agent.py` — Thin composition root exporting `root_agent` and `app = App(root_agent=root_agent, name="app")`.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Isolated configuration, prompts, and deterministic tools.
- `app/fast_api_app.py` & `app/app_utils/` — Unified FastAPI entrypoint serving ADK HTTP (`/apps/app/...`, `/run_sse`), dynamic A2A (`/a2a/app/.well-known/agent-card.json` and `/a2a/app`), and Agent Engine Playground routes (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `agents-cli-manifest.yaml` & `pyproject.toml` — Native `google-agents-cli` metadata and pinned dependencies.
- `Dockerfile` — Non-root (`USER appuser`) container running `uvicorn app.fast_api_app:app`.
- `agents/<slug>/` — Independent modular ADK agents following the same native `google-agents-cli` ADR-014 layout with `export_mode: "agent_engine"` (see [agents/README.md](agents/README.md)).
- `scripts/validate_monorepo.py` — Multi-agent Level-1 (L1) contract validator verifying the root scaffold, every `agents/<slug>/` directory, Dockerfile non-root contracts, `ge_manifest.json` schemas, AI instruction parity, and isolated per-agent `pytest` suites.
- `.factory/`, `.github/workflows/adk-verdict-gate.yml`, `evals/`, `ge_manifest.json` — Factory governance, anti-forgery Verdict Gate, and Gemini Enterprise export contract.

## Local Verification

```bash
python3 -m compileall -q app tests scripts
python3 -m py_compile app/agent.py app/fast_api_app.py
pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
python3 scripts/validate_monorepo.py
```
