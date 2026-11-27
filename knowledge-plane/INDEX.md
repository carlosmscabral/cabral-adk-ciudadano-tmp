# Knowledge Plane Index (`packs/adk`)

> **Standing Rule (PO Directive):** Always record Architecture Decision Records (ADRs) under `.factory/knowledge/decisions/` and Software Design Documents (SDDs) under `.factory/knowledge/sdd/`.

- Agent composition root: `app/agent.py` (`app/config.py`, `app/prompts.py`, `app/tools.py`)
- Unified HTTP/A2A/Playground server: `app/fast_api_app.py` (`app/app_utils/`)
- Native `agents-cli` manifest and dependencies: `agents-cli-manifest.yaml`, `pyproject.toml`, `uv.lock`
- Multi-agent monorepo convention (`agents/<slug>/`): `agents/README.md`
- Multi-agent Level-1 (L1) check runner: `scripts/validate_monorepo.py`
- Gemini Enterprise export contract: `ge_manifest.json`
- Evaluation config: `evals/eval_config.json`
- Factory overlay config: `.factory/hub-project.yaml`
- Knowledge index: `.factory/knowledge-index.yaml`
- Architecture Decision Records (`ADR-001`–`ADR-006`): `.factory/knowledge/decisions/README.md`
- Wave-2 Software Design Document (10 Citizen-Service ADK Agents, Epic `#4` / `#5`–`#14`): `.factory/knowledge/sdd/wave-2-10-agents-sdd.md`
