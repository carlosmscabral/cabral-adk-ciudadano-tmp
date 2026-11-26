# Asistente Ciudadano de Salud Pública (`agents/ciudadano-salud`)

Agente modular construido con Google Cloud Agent Development Kit (ADK) en formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas ciudadanas **100 % en español** sobre centros de salud públicos, especialidades médicas, campañas de vacunación, reserva determinista de turnos médicos y seguimiento de derivaciones, con herramientas deterministas simuladas y cero datos personales ni clínicos reales (Zero-PII).

## Capacidades

- **Centros de salud y especialidades (`consultar_especialidades_centros_salud`):** cubre 3 centros públicos sintéticos (`Centro de Salud Central`, `Clínica Municipal Norte`, `Hospital Vecinal Sur`) y 4 especialidades (`Medicina General`, `Pediatría`, `Odontología`, `Cardiología`), incluyendo horarios de atención, requisitos sin PII y disponibilidad determinista de turnos (`2026-12-01` a `2026-12-03`).
- **Campañas públicas de vacunación (`consultar_campanas_vacunacion`):** consulta campañas activas (`Influenza Estacional`, `Tétanos y Difteria`, `Vacunación Infantil`, `COVID-19 Refuerzo`), grupos objetivo, vigencias y puntos de atención sin turno previo.
- **Agendamiento simulado de turnos médicos (`agendar_turno_medico`):** genera códigos deterministas SHA-256 `TSAL-YYYYMMDD-XXXX` sobre la ventana fija `2026-12-01..2026-12-03` con rechazo activo de datos personales reales.
- **Estado de derivaciones médicas (`consultar_estado_derivacion`):** consulta derivaciones sintéticas `SAL-1001` a `SAL-1004` con validación estricta de formato `^SAL-[0-9]{4}$`.

> **Aviso de seguridad clínica:** Este asistente es exclusivamente informativo y administrativo. Nunca emite diagnósticos médicos, recetas ni triaje de urgencias. Ante una emergencia médica, llame de inmediato al `911` o al `107`.

## Arquitectura y superficies de servicio

- `app/agent.py` — Raíz de composición delgada (`<= 250` líneas) que exporta de forma diferida `root_agent` (`ciudadano_salud_agent`) y `app = App(root_agent=root_agent, name="app")`, enrutando inferencia Gemini (`gemini-4-neon`) a `global` mientras conserva `us-central1` para sesiones de Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuración diferida, instrucciones en español con guardrails de seguridad clínica y herramientas puras sin estado (`MappingProxyType` + `tuple`).
- `app/fast_api_app.py` y `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinámico (`/a2a/app/.well-known/agent-card.json` y `/a2a/app`) y Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contenedor sin privilegios (`USER appuser`) con `uv.lock` determinista (`uv sync --frozen --no-dev`) que ejecuta `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifiesto de exportación para Gemini Enterprise (`export_mode: "agent_engine"`, aplicación `adk-factory-ge-app`).

## Verificación local (offline L1)

```bash
# Desde agents/ciudadano-salud/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
uv lock --check
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue y registro en Gemini Enterprise (contrato operativo)

Una vez desplegado en Vertex AI Agent Engine (`cabral-adk-ciudadano`, región `us-central1`, nombre visible `ciudadano-salud`, cuenta de servicio `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`):

- **Invocación vía ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/<REASONING_ENGINE_ID>" \
    --mode adk \
    --app-name app \
    "¿Qué centros de salud públicos ofrecen Cardiología y qué horarios tienen?"
  ```
- **Validación, exportación y registro en Gemini Enterprise (`adk-factory-ge-app`):**
  ```bash
  python3 /opt/adk-factory/ge_export.py validate --manifest agents/ciudadano-salud/ge_manifest.json
  python3 /opt/adk-factory/ge_export.py export --manifest agents/ciudadano-salud/ge_manifest.json --out dist/ge-export
  ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
    python3 /opt/adk-factory/ge_export.py register \
    --manifest agents/ciudadano-salud/ge_manifest.json \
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
