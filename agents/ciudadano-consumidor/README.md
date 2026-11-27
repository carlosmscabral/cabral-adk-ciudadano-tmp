# Asistente Ciudadano de Defensa del Consumidor (`agents/ciudadano-consumidor`)

Agente modular construido con Google Cloud Agent Development Kit (ADK) en formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas ciudadanas **100 % en español** sobre derechos del consumidor, requisitos de mediación administrativa gratuita, registro determinista de reclamos y seguimiento de expedientes, con herramientas deterministas simuladas y cero datos personales, bancarios ni facturas reales (Zero-PII).

## Capacidades

- **Derechos del consumidor (`consultar_derechos_consumidor`):** orienta sobre plazos legales simulados, derecho de retracto y evidencia recomendada en 4 categorías (`Garantía Legal y Reparaciones`, `Facturación Indebida y Servicios`, `Telecomunicaciones e Internet` y `Comercio Electrónico y Retracto`).
- **Requisitos de mediación gratuita (`consultar_requisitos_mediacion`):** detalla pasos de conciliación administrativa, gratuidad para el consumidor, documentación sin PII sugerida y plazos estimados por tipo de conflicto.
- **Registro determinista de reclamos (`registrar_reclamo_consumidor`):** valida categoría, rubro del comercio, resumen sintético y referencia ciudadana (`CIUDADANO-DEMO`), escaneando PII, tarjetas bancarias y números de factura reales en todos los campos y generando códigos deterministas SHA-256 `REC-20261201-XXXX`.
- **Seguimiento de expedientes (`consultar_estado_reclamo`):** consulta expedientes sintéticos `CON-1001` a `CON-1004` con validación estricta de formato `^CON-[0-9]{4}$`.

> **Aviso de alcance legal y privacidad:** Este asistente brinda orientación demostrativa sobre defensa del consumidor y **no reemplaza patrocinio letrado ni brinda representación judicial vinculante**. Nunca solicita ni almacena números de tarjetas bancarias, facturas reales con PII ni datos de contacto personales.

## Arquitectura y superficies de servicio

- `app/agent.py` — Raíz de composición delgada (`<= 250` líneas) que exporta de forma diferida `root_agent` (`ciudadano_consumidor_agent`) y `app = App(root_agent=root_agent, name="app")`, enrutando inferencia Gemini (`gemini-4-hydrogen` por defecto según ADR-003) a `global` mientras conserva `us-central1` para sesiones de Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuración diferida, instrucciones en español con guardrails de privacidad/alcance legal y herramientas puras sin estado (`MappingProxyType` + `tuple`).
- `app/fast_api_app.py` y `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinámico (`/a2a/app/.well-known/agent-card.json` y `/a2a/app`) y Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contenedor sin privilegios (`USER appuser`) con `uv.lock` determinista (`uv sync --frozen --no-dev`) que ejecuta `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifiesto de exportación para Gemini Enterprise (`export_mode: "agent_engine"`, aplicación `adk-factory-ge-app`).

## Verificación local (offline L1)

```bash
# Desde agents/ciudadano-consumidor/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
uv lock --check
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue y registro en Gemini Enterprise (contrato operativo)

Una vez desplegado en Vertex AI Agent Engine (`cabral-adk-ciudadano`, región `us-central1`, nombre visible `ciudadano-consumidor`, cuenta de servicio `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`):

- **Invocación vía ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/<REASONING_ENGINE_ID>" \
    --mode adk \
    --app-name app \
    "¿Cuáles son mis derechos de retracto en Comercio Electrónico y Retracto?"
  ```
- **Validación, exportación y registro en Gemini Enterprise (`adk-factory-ge-app`):**
  ```bash
  python3 /opt/adk-factory/ge_export.py validate --manifest agents/ciudadano-consumidor/ge_manifest.json
  python3 /opt/adk-factory/ge_export.py export --manifest agents/ciudadano-consumidor/ge_manifest.json --out dist/ge-export
  ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
    python3 /opt/adk-factory/ge_export.py register \
    --manifest agents/ciudadano-consumidor/ge_manifest.json \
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
