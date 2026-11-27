# Asistente Ciudadano de Educación y Becas (`agents/ciudadano-educacion`)

Agente modular construido con Google Cloud Agent Development Kit (ADK) en formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas ciudadanas **100 % en español** sobre programas públicos de becas, calendario de inscripción escolar por nivel y distrito, registro determinista de preinscripciones educativas y seguimiento de postulaciones de becas, con herramientas deterministas simuladas y cero datos personales de estudiantes ni menores (Zero-PII).

## Capacidades

- **Programas públicos de becas (`consultar_programas_becas`):** cubre 4 programas sintéticos (`Beca Secundaria`, `Beca Universitaria`, `Beca Formación Técnica` y `Beca Conectividad`), incluyendo requisitos de elegibilidad, estipendios mensuales simulados, ventanas de postulación y documentación requerida sin PII.
- **Calendario de inscripción escolar (`consultar_calendario_inscripcion_escolar`):** consulta fechas de inscripción, turnos disponibles (`Mañana`, `Tarde`, `Vespertino`) y documentación administrativa por nivel educativo (`Inicial`, `Primaria`, `Secundaria`, `Educación de Adultos`) en los 3 distritos sintéticos (`Distrito Centro`, `Distrito Norte`, `Distrito Sur`).
- **Preinscripción educativa simulada (`registrar_preinscripcion_educativa`):** valida nivel, distrito y turno (`Mañana`, `Tarde`, `Vespertino`), rechaza activamente nombres reales de estudiantes y datos personales de menores, y genera códigos deterministas SHA-256 `INS-20261201-XXXX`.
- **Seguimiento de postulaciones de becas (`consultar_estado_beca`):** consulta expedientes sintéticos `EDU-1001` a `EDU-1004` con validación estricta de formato `^EDU-[0-9]{4}$`.

> **Aviso de privacidad y protección de menores:** Este asistente es exclusivamente informativo y administrativo. Nunca solicita ni almacena nombres reales ni datos personales de menores, y no accede a calificaciones escolares, registros disciplinarios ni pagos de matrículas privadas.

## Arquitectura y superficies de servicio

- `app/agent.py` — Raíz de composición delgada (`<= 250` líneas) que exporta de forma diferida `root_agent` (`ciudadano_educacion_agent`) y `app = App(root_agent=root_agent, name="app")`, enrutando inferencia Gemini (`gemini-4-hydrogen`) a `global` mientras conserva `us-central1` para sesiones de Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuración diferida, instrucciones en español con guardrails de protección de menores y herramientas puras sin estado (`MappingProxyType` + `tuple`).
- `app/fast_api_app.py` y `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinámico (`/a2a/app/.well-known/agent-card.json` y `/a2a/app`) y Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contenedor sin privilegios (`USER appuser`) con `uv.lock` determinista (`uv sync --frozen --no-dev`) que ejecuta `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifiesto de exportación para Gemini Enterprise (`export_mode: "agent_engine"`, aplicación `adk-factory-ge-app`).

## Verificación local (offline L1)

```bash
# Desde agents/ciudadano-educacion/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
uv lock --check
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue y registro en Gemini Enterprise (contrato operativo)

Una vez desplegado en Vertex AI Agent Engine (`cabral-adk-ciudadano`, región `us-central1`, nombre visible `ciudadano-educacion`, cuenta de servicio `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`):

- **Invocación vía ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/<REASONING_ENGINE_ID>" \
    --mode adk \
    --app-name app \
    "¿Qué requisitos y estipendio tiene la Beca Universitaria?"
  ```
- **Validación, exportación y registro en Gemini Enterprise (`adk-factory-ge-app`):**
  ```bash
  python3 /opt/adk-factory/ge_export.py validate --manifest agents/ciudadano-educacion/ge_manifest.json
  python3 /opt/adk-factory/ge_export.py export --manifest agents/ciudadano-educacion/ge_manifest.json --out dist/ge-export
  ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
    python3 /opt/adk-factory/ge_export.py register \
    --manifest agents/ciudadano-educacion/ge_manifest.json \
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
