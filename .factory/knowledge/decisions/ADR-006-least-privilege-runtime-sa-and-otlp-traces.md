# ADR-006: Least-Privilege Runtime Service Account and OTLP Trace Export (`telemetry.traces.write`)

- **Status:** Accepted
- **Date:** 2026-11-27
- **Deciders:** Product Owner (`@admin@carloscabral.altostrat.com`), `adk-investigator`, `adk-deployer`
- **Scope:** Stage 01 runtime IAM (`adkSandboxRuntime`) and ADK container telemetry (`cabral-adk-ciudadano`)

## Context

In Wave-1 (`ciudadano-documentos`, `1948074295041196032`) and W2-01 (`ciudadano-salud`, `6455614572085641216`), `reasoning_engine_stderr` logged non-fatal `Failed to export spans batch code: 403, reason: Forbidden` entries during background OpenTelemetry span export, even though `adkSandboxRuntime` already held `cloudtrace.traces.patch`, `logging.logEntries.create`, and `monitoring.timeSeries.create`.

A read-only root-cause investigation (`otlp-403-investigation.md`) established that:
- With `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true`, `app/fast_api_app.py` passes `otel_to_cloud=True` to `get_fast_api_app()`, wiring `OTLPSpanExporter`, `OTLPMetricExporter`, and `OTLPLogExporter` to `https://telemetry.googleapis.com/v1/{traces,metrics,logs}` rather than legacy `cloudtrace.googleapis.com`.
- While `/v1/logs` and `/v1/metrics` use `logging.logEntries.create` and `monitoring.timeSeries.create` (`200 OK`), `/v1/traces` enforces **`telemetry.traces.write`** rather than `cloudtrace.traces.patch`.
- `telemetry.googleapis.com` is enabled on `cabral-adk-ciudadano`, and `x-goog-user-project` / `serviceusage.services.use` are not required because `GOOGLE_CLOUD_QUOTA_PROJECT` is unset in Agent Engine containers and same-project SA quota bills to `cabral-adk-ciudadano`.

## Decision

1. **Dedicated Least-Privilege Runtime SA & Custom Role:**
   - All ADK Agent Engine instances run as `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com` bound to Stage 01 custom role `projects/cabral-adk-ciudadano/roles/adkSandboxRuntime` with zero lifecycle or IAM write permissions.
   - `adkSandboxRuntime` grants:
     - `aiplatform.sessions.*`, `aiplatform.sessionEvents.*`, `aiplatform.memories.*`
     - `logging.logEntries.create` (Cloud Logging + OTLP `/v1/logs`)
     - `monitoring.timeSeries.create` (Cloud Monitoring + OTLP `/v1/metrics`)
     - `cloudtrace.traces.patch` (legacy Cloud Trace v2)
     - **`telemetry.traces.write`** (OTLP `https://telemetry.googleapis.com/v1/traces`)
2. **Telemetry Env Contract:**
   - Deployments set `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=SPAN_AND_EVENT` and `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true`, and never pass reserved `GOOGLE_CLOUD_PROJECT` or `GOOGLE_CLOUD_QUOTA_PROJECT`.

## Evidence

- **W2-02 (`ciudadano-impuestos`, `8949201390765342720`):** After the PO added `telemetry.traces.write` to `adkSandboxRuntime`, live Cloud Logging verification confirmed **0 HTTP 5xx, 0 `severity>=ERROR`, and 0 OTLP span export `403 Forbidden` entries** in `reasoning_engine_stderr` with zero container code changes.

## Consequences

- **Positive:** Full OTLP trace, metric, and log export to Google Cloud Telemetry (`telemetry.googleapis.com`) under strict least-privilege IAM with zero broad predefined roles (`roles/editor`, `roles/aiplatform.user`, etc.).
- **Negative / Operational:** Any new Sandbox project provisioned via Stage 01 Landing Zone must include `telemetry.traces.write` in `adkSandboxRuntime` and `telemetry.googleapis.com` in enabled APIs.
