# Asistente Ciudadano de Vivienda y Catastro (`agents/ciudadano-vivienda`)

Agente modular construido con Google Cloud Agent Development Kit (ADK) en formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas ciudadanas **100 % en español** sobre programas públicos de vivienda social y subsidio de alquiler, requisitos de permisos municipales de obra, solicitud determinista de certificados catastrales y seguimiento de expedientes, con herramientas deterministas simuladas y cero datos personales ni patrimoniales reales (Zero-PII).

## Capacidades

- **Programas públicos de vivienda (`consultar_programas_vivienda`):** cubre 4 modalidades (`Primera Vivienda Social`, `Subsidio de Alquiler Joven`, `Mejoramiento Habitacional`, `Regularización Dominial`), incluyendo requisitos de elegibilidad, topes simulados y pasos de postulación sin PII.
- **Permisos municipales de obra (`consultar_requisitos_permiso_obra`):** consulta planos requeridos, tasas municipales simuladas y plazos de aprobación para `Obra Menor`, `Ampliación Residencial`, `Demolición Parcial` y `Habilitación de Obra Nueva`.
- **Solicitud determinista de certificados catastrales (`solicitar_certificado_catastral`):** cubre 4 zonas catastrales sintéticas (`Zona Catastral Centro`, `Zona Catastral Norte`, `Zona Catastral Sur`, `Zona Periurbana`) y 3 tipos de certificado (`Valuación Fiscal`, `Límites y Mensura`, `Uso de Suelo`), generando códigos deterministas SHA-256 `SOLV-20261201-XXXX` con rechazo activo de domicilios reales, escrituras y PII.
- **Seguimiento de expedientes de vivienda y catastro (`consultar_estado_solicitud_vivienda`):** consulta expedientes sintéticos `VIV-1001` a `VIV-1004` con validación estricta de formato `^VIV-[0-9]{4}$`.

> **Aviso de privacidad y alcance:** Este asistente es exclusivamente informativo y administrativo. Nunca solicita domicilios reales, números de escrituras ni datos bancarios hipotecarios, y no media litigios privados entre propietarios e inquilinos.

## Arquitectura y superficies de servicio

- `app/agent.py` — Raíz de composición delgada (`<= 250` líneas) que exporta de forma diferida `root_agent` (`ciudadano_vivienda_agent`) y `app = App(root_agent=root_agent, name="app")`, enrutando inferencia Gemini (`gemini-4-hydrogen`) a `global` mientras conserva `us-central1` para sesiones de Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuración diferida, instrucciones en español con guardrails de privacidad inmobiliaria y herramientas puras sin estado (`MappingProxyType` + `tuple`).
- `app/fast_api_app.py` y `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinámico (`/a2a/app/.well-known/agent-card.json` y `/a2a/app`) y Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contenedor sin privilegios (`USER appuser`) con `uv.lock` determinista (`uv sync --frozen --no-dev`) que ejecuta `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifiesto de exportación para Gemini Enterprise (`export_mode: "agent_engine"`, aplicación `adk-factory-ge-app`).

## Verificación local (offline L1)

```bash
# Desde agents/ciudadano-vivienda/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
uv lock --check
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue y registro en Gemini Enterprise (contrato operativo)

Una vez desplegado en Vertex AI Agent Engine (`cabral-adk-ciudadano`, región `us-central1`, nombre visible `ciudadano-vivienda`, cuenta de servicio `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`):

- **Invocación vía ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/<REASONING_ENGINE_ID>" \
    --mode adk \
    --app-name app \
    "¿Cuáles son los requisitos y el tope simulado del Subsidio de Alquiler Joven?"
  ```
- **Validación, exportación y registro en Gemini Enterprise (`adk-factory-ge-app`):**
  ```bash
  python3 /opt/adk-factory/ge_export.py validate --manifest agents/ciudadano-vivienda/ge_manifest.json
  python3 /opt/adk-factory/ge_export.py export --manifest agents/ciudadano-vivienda/ge_manifest.json --out dist/ge-export
  ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
    python3 /opt/adk-factory/ge_export.py register \
    --manifest agents/ciudadano-vivienda/ge_manifest.json \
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
