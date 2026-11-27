# `ciudadano-voz-urbana` — Asistente Ciudadano de Voz Urbana 311 (Gemini Live / Cloud Run All-in-One)

Agente ADK modular en español con audio bidireccional en tiempo real (**Vertex AI Gemini Live API**), *barge-in* instantáneo (`<10 ms`), transcripción en vivo sin duplicados y tarjetas de protocolo 311 servidas desde un único contenedor endurecido en **Cloud Run (`us-central1`)** conforme a `ADR-007` y `ADR-014`.

## Arquitectura y Configuración Verificada (`ADR-007`)

- **Modelo Live primario:** `LIVE_MODEL_NAME=gemini-3.8-live` en `LIVE_LOCATION=us-central1` (nunca `global`, que retorna `1008`).
- **Fallback GA sin cambios de código:** `LIVE_FALLBACK_MODEL_NAME=gemini-live-2.5-flash-native-audio` (`us-central1`).
- **Voz e idioma:** `LIVE_VOICE_NAME=Aoede` (`es-419`).
- **Audio 100% efímero:** `save_live_blob=False` (cero persistencia de audio).
- **Zero Node.js / npm:** Consola SPA en Vanilla JS + `AudioWorklet` (`16 kHz` captura / `24 kHz` reproducción) bajo `app/static/`.
- **Seguridad fail-closed (`app/auth.py`):**
  - Rutas públicas exclusivamente `/health`, `/`, `/static/*` y `/api/auth/{login,logout,status}`.
  - Middleware ASGI fail-closed protegiendo `/ws`, `/run_live`, `/apps/*` y `/api/reasoning_engine`.
  - Verificación de `DEMO_ACCESS_PIN` en tiempo constante (`hmac.compare_digest`), cookie `HttpOnly; Secure; SameSite=Strict` firmada con HMAC-SHA256 (`DEMO_TOKEN_SIGNING_KEY`), lockout anti-fuerza-bruta (`5` fallos / `10` min), soporte `Authorization: Bearer <LIVE_EVAL_TOKEN>` / `X-Eval-Token` para L2 eval, y validación anti-CSWSH de `Origin` en WebSocket.
- **Límites FinOps (`app/live_ws.py`):** máximo `5` sesiones concurrentes, tope rígido de `300s` por llamada (aviso a los `30s`), timeout por inactividad de `60s` y límite de tamaño de tramas PCM.
- **Política Zero-PII y Emergencias 911:** 4 herramientas deterministas puras (`app/tools.py`) con rechazo activo de PII y domicilios particulares, y derivación inmediata al `911` sin invocar herramientas.

## Verificación Offline (Level 1)

```bash
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 \
  uv run --frozen pytest -q -W error::pytest.PytestConfigWarning

python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Build & Deploy en Cloud Run (`us-central1`)

Construir vía `adk-fac-builder@cabral-adk-ciudadano.iam.gserviceaccount.com` y desplegar adjuntando `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com` con los 3 secretos provisionados en GCP Secret Manager (`ciudadano-voz-urbana-pin`, `ciudadano-voz-urbana-signing-key`, `ciudadano-voz-urbana-eval-token`). Nunca colocar secretos ni credenciales en el repositorio.
