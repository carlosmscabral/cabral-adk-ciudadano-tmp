# Requirements and Scope (`cabral-adk-ciudadano-tmp`)

## Mission
Build, verify, and deploy multiple modular Google ADK Python agents in a multi-agent monorepo (agents/<slug>/), targeting Vertex AI Agent Engine by default and exposing each agent to Gemini Enterprise via validated ge_manifest.json bundles.

## Explicit Non-Goals
- Do not integrate with live government APIs, real payment gateways, or document OCR/storage backends during mocked-tool waves.
- Do not bypass evals/, security-auditor, or Dockerfile non-root checks.
- Do not store real citizen PII or static GCP JSON keys in the repository or runtime logs.

## Functional Requirements
### REQ-001: Multi-agent ADK monorepo layout under agents/<slug>/
- Acceptance criterion: Each ADK agent lives under agents/<slug>/ with native google-agents-cli ADR-014 layout (app/, Dockerfile with USER appuser, pyproject.toml, ge_manifest.json with export_mode=agent_engine, tests/, evals/).
- Acceptance criterion: Root pytest and validation checks verify both the root scaffold and every agents/<slug>/ directory.

### REQ-002: Spanish citizen document issuance ADK agent (mocked tools)
- Acceptance criterion: agents/ciudadano-documentos/ implements an ADK agent 100% in Spanish covering DNI/Cedula, Pasaporte, Acta de Nacimiento, and Licencia de Conducir.
- Acceptance criterion: Deterministic mocked tools cover requirements/fees/timelines lookup, appointment slot check and booking with mock confirmation code, and procedure status lookup by synthetic TRM-XXXX ID.
- Acceptance criterion: Unit tests and synthetic ADK evals pass offline with zero real PII.

### REQ-003: Vertex AI Agent Engine deployment and Gemini Enterprise export/registration
- Acceptance criterion: agents/ciudadano-documentos/ge_manifest.json uses export_mode=agent_engine targeting project cabral-adk-ciudadano and GE app_id adk-factory-ge-app, passing ge_export.py validate and export.
- Acceptance criterion: adk-deployer deploys the agent to Vertex AI Agent Engine in cabral-adk-ciudadano (us-central1) and adk-eval-tester verifies live queries.
- Acceptance criterion: adk-deployer registers the deployed Agent Engine into the live Gemini Enterprise app adk-factory-ge-app via Discovery Engine v1alpha (or records exact API diagnostics alongside verified export bundle if blocked by Argolis billing license).
