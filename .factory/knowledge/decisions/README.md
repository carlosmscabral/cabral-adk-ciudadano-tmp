# Architecture Decisions Index (`cabral-adk-ciudadano-tmp`)

## Pre-Existing Repository Decision Documents
- None detected during Day-0 scan.

## Decisions Captured During Onboarding
- **ADR-001 (accepted) — Multi-agent ADK monorepo under agents/<slug>/:** Host multiple independent ADK agents under agents/<slug>/ inside one repository governed by a single Scion ADK factory.
- **ADR-002 (accepted) — Vertex AI Agent Engine as default runtime and Gemini Enterprise export mode:** Standardize all factory-produced ADK agents on export_mode=agent_engine on Vertex AI Agent Engine (us-central1) with native GE adkAgentDefinition registration.
