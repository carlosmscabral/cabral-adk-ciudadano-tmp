# Verifiable Invariants (`cabral-adk-ciudadano-tmp`)

Code reviewers and security auditors enforce every rule below on every pull request.

## Hard Invariants
- Every ADK agent entrypoint app/agent.py stays <= 250 lines with modular separation across config.py, prompts.py, tools.py, and fast_api_app.py.
- Every agent Dockerfile ends with a non-root USER (appuser) and runs uvicorn app.fast_api_app:app without static credentials.
- Zero real citizen PII (real CPF, DNI, passport numbers, emails, or addresses) in code, logs, unit tests, or evals; use synthetic test IDs only (e.g. TRM-1001).
- All user-facing replies of ciudadano-documentos (including errors and clarifying questions) are strictly in Spanish, and all fees/requirements/statuses come exclusively from deterministic tool outputs.
- All PRs must pass pytest, Dockerfile contract validation, and ge_export.py validate without modifying security-auditor guardrails.

## Not Verifiable in Sandbox (Human Verification Required)
- Live external government civil-registry APIs and payment gateways
- Production Gemini Enterprise customer OAuth consent screen and corporate IdP federation
- Customer private VPC peering and on-premises firewall rules
