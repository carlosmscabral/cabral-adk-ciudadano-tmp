# Asistente Ciudadano de Impuestos y Tributos (`agents/ciudadano-impuestos`)

Agente modular construido con Google Cloud Agent Development Kit (ADK) en formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas ciudadanas **100 % en español** sobre calendario tributario municipal, simulación determinista de liquidaciones y cuotas, requisitos de exenciones y seguimiento de expedientes fiscales, con herramientas deterministas simuladas y cero datos personales ni fiscales reales (Zero-PII).

## Capacidades

- **Calendario tributario municipal (`consultar_calendario_tributario`):** cubre los 4 tributos ciudadanos (`Impuesto Predial / Inmobiliario`, `Patente Automotor`, `Tasa Comercial Municipal` y `Contribución de Servicios Generales`), incluyendo fechas de vencimiento, descuentos simulados por pago anticipado y canales habilitados.
- **Simulador determinista de liquidación y cuotas (`simular_liquidacion_tributo`):** calcula importes simulados orientativos para bases imponibles acotadas (`1..10,000,000` USD) y planes de `1`, `3`, `6` o `12` cuotas, generando códigos deterministas SHA-256 `PLAN-20261201-XXXX` con rechazo activo de datos personales y fiscales reales.
- **Requisitos de exenciones tributarias (`consultar_requisitos_exencion`):** detalla criterios de elegibilidad, porcentajes simulados y documentación presencial para `Adulto Mayor`, `Persona con Discapacidad`, `Vivienda Única` y `Microemprendimiento`.
- **Seguimiento de expedientes fiscales (`consultar_estado_expediente_fiscal`):** consulta expedientes sintéticos `IMP-1001` a `IMP-1004` con validación estricta de formato `^IMP-[0-9]{4}$`.

> **Aviso tributario y de seguridad:** Todas las liquidaciones, alícuotas, descuentos y planes generados son **simulados y orientativos** (no vinculantes). Este asistente nunca solicita tarjetas bancarias, claves fiscales ni identificadores tributarios reales (CUIT/RFC/RUT/NIF), ni procesa pagos o declaraciones juradas oficiales.

## Arquitectura y superficies de servicio

- `app/agent.py` — Raíz de composición delgada (`<= 250` líneas) que exporta de forma diferida `root_agent` (`ciudadano_impuestos_agent`) y `app = App(root_agent=root_agent, name="app")`, enrutando inferencia Gemini (`gemini-4-neon`) a `global` mientras conserva `us-central1` para sesiones de Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuración diferida, instrucciones en español con guardrails fiscales Zero-PII y herramientas puras sin estado (`MappingProxyType` + `tuple`).
- `app/fast_api_app.py` y `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinámico (`/a2a/app/.well-known/agent-card.json` y `/a2a/app`) y Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contenedor sin privilegios (`USER appuser`) con `uv.lock` determinista (`uv sync --frozen --no-dev`) que ejecuta `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifiesto de exportación para Gemini Enterprise (`export_mode: "agent_engine"`, aplicación `adk-factory-ge-app`).

## Verificación local (offline L1)

```bash
# Desde agents/ciudadano-impuestos/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
uv lock --check
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue y registro en Gemini Enterprise (contrato operativo)

Una vez desplegado en Vertex AI Agent Engine (`cabral-adk-ciudadano`, región `us-central1`, nombre visible `ciudadano-impuestos`, cuenta de servicio `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`):

- **Invocación vía ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/<REASONING_ENGINE_ID>" \
    --mode adk \
    --app-name app \
    "¿Cuáles son las fechas de vencimiento y descuentos por pago anticipado del Impuesto Predial?"
  ```
- **Validación, exportación y registro en Gemini Enterprise (`adk-factory-ge-app`):**
  ```bash
  python3 /opt/adk-factory/ge_export.py validate --manifest agents/ciudadano-impuestos/ge_manifest.json
  python3 /opt/adk-factory/ge_export.py export --manifest agents/ciudadano-impuestos/ge_manifest.json --out dist/ge-export
  ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
    python3 /opt/adk-factory/ge_export.py register \
    --manifest agents/ciudadano-impuestos/ge_manifest.json \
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
