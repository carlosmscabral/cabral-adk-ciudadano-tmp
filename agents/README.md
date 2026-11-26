# Multi-Agent ADK Monorepo Convention (`agents/<slug>/`)

This repository hosts multiple independent Google Cloud Agent Development Kit (ADK) Python agents under `agents/<slug>/` (ADR-001) while preserving the root native `google-agents-cli` (`adk_python`) ADR-014 scaffold for repository-level governance and tooling compatibility.

## Slug Naming Convention

- Each independent agent lives in its own directory under `agents/<slug>/` (for example, `agents/ciudadano-documentos/`).
- Use lowercase kebab-case slugs matching `^[a-z0-9]+(?:-[a-z0-9]+)*$`.
- Non-directory files (such as `agents/README.md`) and hidden directories (prefixed with `.`) are ignored by agent discovery.

## Required ADR-014 Agent Layout

Every `agents/<slug>/` directory must be self-contained and conform to the native `google-agents-cli` (`adk_python`) container contract:

```text
agents/<slug>/
├── app/
│   ├── __init__.py
│   ├── agent.py              # <= 250 lines; lazily exports root_agent and app = App(root_agent=root_agent, name="app")
│   ├── config.py             # Lazy runtime settings loader (zero import-time side effects)
│   ├── prompts.py            # System instructions and prompt constants
│   ├── tools.py              # Deterministic tool implementations (mocked when no live backend exists)
│   ├── fast_api_app.py       # Unified ADK HTTP, dynamic A2A, and Agent Engine Playground server
│   └── app_utils/            # A2A, services, and reasoning engine adapter helpers
├── Dockerfile                # Non-root final `USER appuser`, runs `uvicorn app.fast_api_app:app`, zero static credentials
├── pyproject.toml            # Pinned runtime and dev dependencies (`pythonpath = "."`, `testpaths = ["tests"]`)
├── agents-cli-manifest.yaml  # Native `google-agents-cli` manifest aligned with `app/config.py`
├── ge_manifest.json          # Schema-valid Gemini Enterprise manifest (`export_mode: "agent_engine"`)
├── tests/                    # Isolated offline unit tests (executed with `cwd=agents/<slug>` and clean `PYTHONPATH`)
└── evals/                    # 100% synthetic ADK evaluation sets (zero real PII)
```

## Hard Contract Rules

1. **Modular `app/` & Line Limit:** `app/agent.py` must remain a thin composition root of **at most 250 lines**, lazily exporting `root_agent` and `app = App(root_agent=root_agent, name="app")`. Prompts, configuration, and tools must live in `app/prompts.py`, `app/config.py`, and `app/tools.py`.
2. **Non-Root Container (`Dockerfile`):**
   - Final `FROM` stage must end with the literal non-root instruction `USER appuser` (never `root`, `0`, or a variable).
   - Final stage `CMD` or `ENTRYPOINT` must invoke `uvicorn app.fast_api_app:app`.
   - Zero static credentials, embedded GCP service account keys, or `GOOGLE_APPLICATION_CREDENTIALS` paths.
   - Omit `deployment/terraform/` inside agent directories (Stage 01 Landing Zone owns VPC and IAM).
3. **Vertex AI Agent Engine & Gemini Enterprise (`ge_manifest.json`):**
   - Per ADR-002, every `agents/<slug>/ge_manifest.json` must use `"export_mode": "agent_engine"` and pass `python3 /opt/adk-factory/ge_export.py validate --manifest agents/<slug>/ge_manifest.json`.
4. **Isolated Tests & Synthetic Evals:**
   - Each agent's `tests/` suite must pass offline with scrubbed credentials (`pytest -q` run in an isolated subprocess with `cwd=agents/<slug>` and clean `PYTHONPATH` so multiple `app` packages never collide in `sys.modules`).
   - All fixtures, logs, tests, and `evals/` must use **100% synthetic data** with **zero real citizen PII** and **zero static credentials**.
5. **AI Instruction Parity:**
   - Root `AGENTS.md`, `CLAUDE.md`, and `GEMINI.md` must remain byte-identical.

## Running Multi-Agent Level-1 (L1) Verification

From the repository root:

```bash
# Run root + all discovered agents/<slug>/ contract checks and isolated test suites
python3 scripts/validate_monorepo.py

# Run root pytest (includes live monorepo contract tests and validator unit tests)
pytest -q

# Compile check across root app, tests, and scripts
python3 -m compileall -q app tests scripts
python3 -m py_compile app/agent.py app/fast_api_app.py

# Validate a specific Gemini Enterprise manifest directly
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```
