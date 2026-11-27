# Asistente Ciudadano de Asistencia Social (`agents/ciudadano-asistencia-social`)

Agente modular construido con Google Cloud Agent Development Kit (ADK) en formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas ciudadanas **100 % en español** sobre programas públicos de asistencia social, verificación anónima orientativa de elegibilidad, agendamiento determinista de entrevistas sociales y seguimiento de beneficios, con herramientas deterministas simuladas y política estricta Zero-PII.

## Capacidades

- **Catálogo de programas sociales (`consultar_programas_asistencia_social`):** cubre 4 programas públicos (`Asignación Familiar Solidaria`, `Apoyo Integral al Adulto Mayor`, `Certificado y Apoyo por Discapacidad`, `Asistencia Habitacional de Emergencia`), montos orientativos simulados, renovación, documentación presencial sin PII y disponibilidad determinista de entrevistas (`2026-12-01` a `2026-12-03`) en 3 centros comunitarios (`Centro Comunitario Central`, `Centro Comunitario Norte`, `Centro Comunitario Sur`).
- **Verificación orientativa anónima de elegibilidad (`verificar_elegibilidad_orientativa`):** evalúa elegibilidad no vinculante por tramos anónimos (`bajo`, `medio_bajo`, `medio`, `alto`), integrantes del hogar (`1..15`, rechazando booleanos) y grupo prioritario (`ninguno`, `adulto_mayor`, `discapacidad`, `familia_monoparental`, `emergencia`) sin recopilar datos personales.
- **Agendamiento simulado de entrevistas sociales (`agendar_entrevista_social`):** genera códigos deterministas SHA-256 `TSOC-YYYYMMDD-XXXX` sobre la ventana fija `2026-12-01..2026-12-03` con rechazo activo de datos personales, clínicos y bancarios reales.
- **Estado de beneficios sociales (`consultar_estado_beneficio_social`):** consulta expedientes sintéticos `SOC-1001` a `SOC-1004` con validación estricta de formato `^SOC-[0-9]{4}$`.

> **Aviso de privacidad y alcance orientativo:** Este asistente prohíbe estrictamente solicitar o almacenar historias clínicas, DNI reales, cuentas bancarias o nombres de menores. Toda verificación de elegibilidad es estrictamente orientativa y no vinculante hasta su evaluación presencial por un trabajador social.

## Arquitectura y superficies de servicio

- `app/agent.py` — Raíz de composición delgada (`<= 250` líneas) que exporta de forma diferida `root_agent` (`ciudadano_asistencia_social_agent`) y `app = App(root_agent=root_agent, name="app")`, enrutando inferencia Gemini (`gemini-4-neon`) a `global` mientras conserva `us-central1` para sesiones de Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuración diferida, instrucciones en español con guardrails Zero-PII y herramientas puras sin estado (`MappingProxyType` + `tuple`).
- `app/fast_api_app.py` y `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinámico (`/a2a/app/.well-known/agent-card.json` y `/a2a/app`) y Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contenedor sin privilegios (`USER appuser`) con `uv.lock` determinista (`uv sync --frozen --no-dev`) que ejecuta `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifiesto de exportación para Gemini Enterprise (`export_mode: "agent_engine"`, aplicación `adk-factory-ge-app`).

## Verificación local (offline L1)

```bash
# Desde agents/ciudadano-asistencia-social/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
uv lock --check
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue y registro en Gemini Enterprise (contrato operativo)

Una vez desplegado en Vertex AI Agent Engine (`cabral-adk-ciudadano`, región `us-central1`, nombre visible `ciudadano-asistencia-social`, cuenta de servicio `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`):

- **Invocación vía ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/<REASONING_ENGINE_ID>" \
    --mode adk \
    --app-name app \
    "¿Qué programas públicos de asistencia social existen y cómo funciona la Asignación Familiar Solidaria?"
  ```
- **Validación, exportación y registro en Gemini Enterprise (`adk-factory-ge-app`):**
  ```bash
  python3 /opt/adk-factory/ge_export.py validate --manifest agents/ciudadano-asistencia-social/ge_manifest.json
  python3 /opt/adk-factory/ge_export.py export --manifest agents/ciudadano-asistencia-social/ge_manifest.json --out dist/ge-export
  ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
    python3 /opt/adk-factory/ge_export.py register \
    --manifest agents/ciudadano-asistencia-social/ge_manifest.json \
    --quota-project cabral-adk-ciudadano
  ```
- **REST `curl` directo usando el paquete exportado:**
  ```bash
  curl -X POST \
    -H "Authorization: Bearer $(gcloud auth print-access-token)" \
    -H "Content-Type: application/json" \
    -H "x-goog-user-project: cabral-adk-ciudadano" \
    -d @dist/ge-export/ge_registration_payload.json \
    "https://discoveryengine.googleapis.com/v1alpha/projects/cabral-adk-ciudadano/locations/global/collections/default_collection/engines/adk-factory-ge-app/assistants/default_assistant/agents"
  ```
