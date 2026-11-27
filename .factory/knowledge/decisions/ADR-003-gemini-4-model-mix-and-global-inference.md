# ADR-003: Gemini 4 Model Mix and Decoupled Global Inference

- **Status:** Accepted
- **Date:** 2026-11-27
- **Deciders:** Product Owner (`@admin@carloscabral.altostrat.com`), `adk-architect`
- **Scope:** All ADK agents under `agents/<slug>/` and `evals/eval_config.json`

## Context

Wave-1 (`ciudadano-documentos`) proved that `google-adk` 2.15.x on Vertex AI Agent Engine (`us-central1`) must decouple Gemini model inference from regional session hosting (`VertexAiSessionService` in `us-central1`). In addition, Wave-2 scales the portfolio from 1 to 11 Spanish citizen-service agents with varying reasoning complexity, latency, and cost profiles.

Legacy Gemini 2.x models (such as `gemini-2.5-flash`) are superseded by the Gemini 4 generation (`gemini-4-hydrogen` and `gemini-4-neon`), which are served via the Vertex AI `global` publisher endpoint.

## Decision

1. **Standardize on Gemini 4 Generation (Ban Legacy Models):**
   - All ADK agents MUST use Gemini 4 models (`gemini-4-hydrogen` or `gemini-4-neon`). Legacy models (e.g., `gemini-2.5-flash`) are explicitly banned.
2. **Decouple Global Inference from Regional Sessions:**
   - Keep `GOOGLE_CLOUD_LOCATION="us-central1"` for `VertexAiSessionService` and Agent Engine hosting (`runtime_location`).
   - Route Gemini LLM calls to `ADK_MODEL_LOCATION="global"` (`model_location`) by passing `client_kwargs={"location": cfg.model_location}` to `Gemini(model=cfg.model_name, ...)` in `app/agent.py`.
3. **PO-Approved Model Mix (Option 1):**
   - **`gemini-4-hydrogen`** (fast, high-volume informational, scheduling, and 311 citizen agents):
     - `ciudadano-educacion`
     - `ciudadano-vivienda`
     - `ciudadano-empleo`
     - `ciudadano-servicios-urbanos`
     - `ciudadano-consumidor`
     - `ciudadano-movilidad` (PO override from `neon` to `hydrogen`)
   - **`gemini-4-neon`** (complex, regulatory, or sensitive domains + evaluation judge):
     - `ciudadano-documentos` (Wave-1)
     - `ciudadano-salud`
     - `ciudadano-impuestos`
     - `ciudadano-asistencia-social`
     - `ciudadano-pensiones`
     - Mandatory `judge_model` in every `evals/eval_config.json`
4. **Zero-Code Environment Variable Overrides:**
   - Every `app/config.py` MUST expose `ADK_MODEL_NAME` (and `ADK_MODEL` where supported) and `ADK_MODEL_LOCATION` environment variable overrides so any agent's model or endpoint location can be switched at deploy/runtime with zero code changes.

## Consequences

- **Positive:** Balances cost and latency on high-volume informational/311 agents (`gemini-4-hydrogen`) while preserving highest reasoning quality on regulatory/sensitive domains and LLM-as-judge evaluations (`gemini-4-neon`). Regional `VertexAiSessionService` in `us-central1` remains unaffected by `global` inference routing.
- **Negative / Operational:** Deployments of `ciudadano-educacion` or any future model-mix adjustments rely on setting `ADK_MODEL_NAME` at deploy time if the in-repo default was committed prior to the override, or updating the default in `app/config.py`.
