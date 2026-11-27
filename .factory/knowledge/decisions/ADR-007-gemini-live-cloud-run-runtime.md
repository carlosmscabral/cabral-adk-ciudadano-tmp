# ADR-007: Cloud Run All-in-One Runtime for Gemini Live (`ciudadano-voz-urbana`)

- **Status:** Accepted
- **Date:** 2026-11-27
- **Deciders:** Product Owner (`@admin@carloscabral.altostrat.com`), `w3-live-architect`, `w3-00-probe`, `w3-01-dev`
- **Scope:** Wave-3 bidirectional voice agents (`agents/ciudadano-voz-urbana/`) and opt-in Cloud Run / Live L1 validation (`scripts/validate_monorepo.py`)

## Context

Waves 1 and 2 deployed 11 request/response Spanish citizen agents to Vertex AI Agent Engine (`us-central1`) with Gemini Enterprise (`adk-factory-ge-app`) registration under `ADR-002`..`ADR-006`. Wave-3 introduces the factory's first real-time bidirectional voice agent (`ciudadano-voz-urbana`, 311 urban services in Spanish) powered by the Vertex AI Gemini Live API (`BidiGenerateContent`).

Architecture review (`w3-gemini-live-rfc.md`) and live Sandbox verification (`w3-00-sandbox-probe-report.md`) established four hard technical constraints:

1. **Browser WebSocket & Session Duration:** Standard browser `new WebSocket()` cannot attach `Authorization: Bearer <ADC>` headers required by Vertex AI Agent Engine's internal WebSocket endpoint, and Agent Engine caps live sessions at 10 minutes versus 60 minutes on Cloud Run (`--timeout 3600`).
2. **Gemini Live Regional Endpoint Requirement (`W3-00` Verified):** On Vertex AI (`cabral-adk-ciudadano`), both `gemini-3.8-live` and `gemini-live-2.5-flash-native-audio` succeed in **`us-central1`** (`361 ms` handshake / `430 ms` first audio on `gemini-3.8-live`; `210 ms` handshake / `536 ms` first audio on `gemini-live-2.5-flash-native-audio`) and **fail with `1008 Publisher model ... was not found` on `global`**. Live model routing MUST therefore stay regional (`LIVE_LOCATION="us-central1"`), separate from text/eval judge routing (`gemini-4-neon` in `evals/eval_config.json`).
3. **ADK 2.15 `Runner.run_live` Transcription Duplication Behavior (`W3-00` Verified):** During `Runner.run_live()`, ADK 2.15 emits incremental `output_transcription` deltas (`finished=False`) followed by a final consolidated event (`finished=True`) containing the full turn text. Concatenating `finished=True` onto prior partial chunks duplicates every assistant utterance.
4. **Build & Exposure IAM Split (`W3-00` Verified):** `adk-fac-deployer@` can submit Cloud Build jobs as `adk-fac-builder@` and deploy private Cloud Run services attached to `adk-fac-adk-runtime@`, but lacks direct Artifact Registry upload (`artifactregistry.repositories.uploadArtifacts`), Secret Manager admin, and `run.services.setIamPolicy`.

## Decision

1. **Cloud Run All-in-One Container Architecture (`ADR-014` Compatible):**
   - Package `agents/ciudadano-voz-urbana/` as a single hardened `python:3.12-slim-bookworm` container (`USER appuser`, read-only `/code` via `chmod -R a+rX /code`, committed PyPI-only `uv.lock`, `uvicorn app.fast_api_app:app --host 0.0.0.0 --port ${PORT:-8080}`, `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT="SPAN_AND_EVENT"`).
   - Zero Node.js or npm build stages: serve the Spanish 311 Voice Console (`app/static/{index.html,app.js,pcm-capture-worklet.js,pcm-playback-worklet.js,styles.css}`) directly from FastAPI using Vanilla ES Modules and `AudioWorklet` (16 kHz capture, 24 kHz playback with `<10 ms` ring-buffer flush on `interrupted`).
   - Preserve `app/app_utils/a2a.py` (byte-identical to root), `/health`, dynamic `/a2a/app/.well-known/agent-card.json`, `/api/reasoning_engine`, and ADK native `/run_live` (for `agents-cli eval run --mode adk_live`) alongside the browser `/ws` WebSocket endpoint and `/` SPA.

2. **Verified Live Model, Voice & Ephemeral Audio Contract:**
   - Default to `LIVE_MODEL_NAME="gemini-3.8-live"`, `LIVE_LOCATION="us-central1"`, `LIVE_VOICE_NAME="Aoede"` (`es-419`), and `LIVE_FALLBACK_MODEL_NAME="gemini-live-2.5-flash-native-audio"` (zero-code-change GA fallback via env override).
   - Fail closed if `LIVE_LOCATION` is set to `"global"`.
   - Do not pass `enable_affective_dialog` or `proactive_audio=False` (unsupported on `gemini-3.8-live`); enable `SessionResumptionConfig()` and hardcode `save_live_blob=False` (ADK 2.15 replacement for deprecated `save_live_audio`) so zero raw audio is ever persisted.
   - Both `app/live_ws.py` and `app/static/app.js` MUST replace/finalize the active turn transcript bubble when `finished=True` rather than appending onto streamed partial deltas.

3. **Fail-Closed PIN/HMAC Auth, Anti-CSWSH, FinOps Guardrails & IAP Contingency:**
   - Store zero secrets in Git or Docker images; inject `DEMO_ACCESS_PIN`, `DEMO_TOKEN_SIGNING_KEY`, and `LIVE_EVAL_TOKEN` exclusively from GCP Secret Manager (`ciudadano-voz-urbana-{pin,signing-key,eval-token}`) with per-secret `roles/secretmanager.secretAccessor` granted to `adk-fac-adk-runtime@`.
   - Enforce a pure ASGI fail-closed authentication middleware protecting `/ws`, `/run_live`, `/apps/*`, `/api/reasoning_engine`, and all non-public routes. Public access is restricted strictly to `/health`, `/`, `/static/*`, and `/api/auth/{login,logout,status}`.
   - Verify `DEMO_ACCESS_PIN` with `hmac.compare_digest`, enforce per-client lockout (`5` failures / `10` min using right-most trusted `X-Forwarded-For`), issue signed HMAC-SHA256 cookies (`HttpOnly; Secure; SameSite=Strict`), accept `Authorization: Bearer <LIVE_EVAL_TOKEN>` (and `X-Eval-Token`) for automated L2 `adk-eval-tester`, and enforce strict WebSocket `Origin` validation (anti-CSWSH, closing with `1008`).
   - Enforce FinOps caps in `app/live_ws.py`: `MAX_CONCURRENT_LIVE_SESSIONS=5`, `MAX_LIVE_SESSION_SECONDS=300` (with 30s warning), `LIVE_IDLE_TIMEOUT_SECONDS=60`, and bounded PCM/text frame sizes.
   - Keep the exact same container compatible with Public PIN (`allUsers` / `--no-invoker-iam-check`), Cloud Run IAP (`--iap`, matching `adk-fac-iap-proxy`), and `gcloud run services proxy` as an operator-controlled exposure gate when Argolis Org Policy restricts `allUsers`.

4. **Build-Then-Deploy Pipeline (`adk-fac-builder@`):**
   - Build images with `gcloud builds submit` running as `adk-fac-builder@` into `us-central1-docker.pkg.dev/cabral-adk-ciudadano/adk-fac-images/ciudadano-voz-urbana:<sha>`, then deploy via `agents-cli deploy --deployment-target cloud_run --image=... --service-account=adk-fac-adk-runtime@... --timeout 3600 --min-instances 0 --max-instances 2 --concurrency 10`.

5. **Opt-In Live/Cloud-Run Profile in `scripts/validate_monorepo.py`:**
   - Agents declaring `deployment_target: "cloud_run"` and `live_bidi: true` in `agents-cli-manifest.yaml` opt into Live/Cloud-Run L1 validation (`app/live_ws.py`, `app/auth.py`, `app/static/*`, zero Node/npm artifacts, `a2a.py` parity, regional `LIVE_LOCATION`, `save_live_blob=False` / `save_live_audio=False`, speech-first prompt hygiene, and WebSocket L1 tests) and may use `export_mode: "a2a"` in `ge_manifest.json` (still validated via `ge_export.py validate`).
   - All 12 existing targets (`root` + 11 Agent Engine agents) retain strict `ADR-002` `export_mode == "agent_engine"` enforcement untouched.

## Consequences

- **Positive:** Low-latency bidirectional Spanish 311 voice with `<10 ms` barge-in, live protocol cards, fail-closed public demo protection, zero audio persistence, zero Node/npm supply-chain bloat, and zero regressions across the 11 existing Agent Engine agents.
- **Negative / Operational:** Operator provisions the 3 Secret Manager secrets with least-privilege per-secret IAM bindings and applies the 1-command exposure gate (`PUBLIC_PIN_OK` vs `--iap` vs `gcloud run services proxy`) prior to live browser demos.
