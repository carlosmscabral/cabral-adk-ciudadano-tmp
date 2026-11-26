---
name: cabral-adk-ciudadano-tmp-repo-conventions
description: Repository commands, Git Flow rules, and absorbed conventions for cabral-adk-ciudadano-tmp.
---

# Repository Conventions (`cabral-adk-ciudadano-tmp`)

## 1. Canonical Repository Commands
- Lint command: `python3 -m py_compile app/agent.py app/fast_api_app.py`
- Test command: `pytest -q`
- Build command: `python3 -m compileall -q app tests`
- E2E command: `python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json`
- source: https://github.com/GoogleCloudPlatform/scion

## 2. Git Flow and Absorbed Rules
- Base branch: `main`
- Branch naming pattern: `feat/<issue>-<slug>`
- Commit convention: `conventional-commits`
- CI platform: `github-actions` (PR template: `none`)
- Pre-existing AI coding files preserved in place: `AGENTS.md, CLAUDE.md, GEMINI.md`
- Keep every ADK agent modular under agents/<slug>/ following native google-agents-cli adk_python layout (app/agent.py <= 250 lines, non-root USER appuser Dockerfile running uvicorn app.fast_api_app:app).
- Target Vertex AI Agent Engine (export_mode=agent_engine) as the default runtime and Gemini Enterprise registration path for every new ADK agent.
- Use deterministic mocked tools when no live external backend exists; never invent factual fees, timelines, or status codes outside tool responses.
- Keep zero real PII and zero static credentials in code, logs, fixtures, or evals.
- source: https://github.com/scion-frontiers/agent-team
