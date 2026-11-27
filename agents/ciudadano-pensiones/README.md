# Asistente Ciudadano de Pensiones y Jubilación (`agents/ciudadano-pensiones`)

Agente modular construido con Google Cloud Agent Development Kit (ADK) en formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas ciudadanas **100 % en español** sobre requisitos de jubilación y pensiones, simulación orientativa determinista de haber previsional, reserva de asesorías previsionales y seguimiento de expedientes sintéticos, con herramientas deterministas simuladas y cero datos personales, bancarios ni médicos reales (Zero-PII).

## Capacidades

- **Requisitos de jubilación y pensiones (`consultar_requisitos_jubilacion`):** cubre 4 prestaciones previsionales (`Jubilación Ordinaria`, `Pensión por Edad Avanzada`, `Pensión por Invalidez`, `Pensión por Sobrevivencia`), incluyendo edad mínima orientativa, años de aportes, documentación presencial sin PII, plazos estimados y disponibilidad de asesorías (`2026-12-01` a `2026-12-03`).
- **Simulador orientativo de pensión (`simular_pension_orientativa`):** cálculo puro y determinista sobre parámetros acotados (`edad` `18..100`, `anos_aportes` `0..60`, `salario_referencia_usd` `100..50,000`), devolviendo estado de elegibilidad (`Elegible`, `Aportes insuficientes` o `Edad insuficiente`), tasa de reemplazo y monto mensual estimado simulado.
- **Reserva de asesoría previsional (`agendar_asesoria_previsional`):** genera códigos deterministas SHA-256 `TPEN-YYYYMMDD-XXXX` en 3 oficinas sintéticas (`Oficina Previsional Central`, `Oficina Previsional Norte`, `Oficina Previsional Sur`) sobre la ventana fija `2026-12-01..2026-12-03` con rechazo activo de datos personales reales.
- **Estado de expedientes previsionales (`consultar_estado_expediente_pension`):** consulta expedientes sintéticos `PEN-1001` a `PEN-1004` con validación estricta de formato `^PEN-[0-9]{4}$`.

> **Aviso de carácter orientativo y privacidad (Zero-PII):** Todos los cálculos, tasas de reemplazo y montos son estrictamente orientativos y simulados (no vinculantes). Este asistente nunca solicita números reales de seguridad social, cuentas bancarias ni historias clínicas médicas.

## Arquitectura y superficies de servicio

- `app/agent.py` — Raíz de composición delgada (`<= 250` líneas) que exporta de forma diferida `root_agent` (`ciudadano_pensiones_agent`) y `app = App(root_agent=root_agent, name="app")`, enrutando inferencia Gemini (`gemini-4-neon`) a `global` mientras conserva `us-central1` para sesiones de Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuración diferida, instrucciones en español con guardrails Zero-PII y de cálculo no vinculante, y herramientas puras sin estado (`MappingProxyType` + `tuple`).
- `app/fast_api_app.py` y `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinámico (`/a2a/app/.well-known/agent-card.json` y `/a2a/app`) y Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contenedor sin privilegios (`USER appuser`) con `uv.lock` determinista (`uv sync --frozen --no-dev`) que ejecuta `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifiesto de exportación para Gemini Enterprise (`export_mode: "agent_engine"`, aplicación `adk-factory-ge-app`).

## Verificación local (offline L1)

```bash
# Desde agents/ciudadano-pensiones/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
uv lock --check
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue y registro en Gemini Enterprise (contrato operativo)

Una vez desplegado en Vertex AI Agent Engine (`cabral-adk-ciudadano`, región `us-central1`, nombre visible `ciudadano-pensiones`, cuenta de servicio `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`):

- **Invocación vía ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/<REASONING_ENGINE_ID>" \
    --mode adk \
    --app-name app \
    "¿Cuáles son los requisitos para la Jubilación Ordinaria?"
  ```
- **Validación, exportación y registro en Gemini Enterprise (`adk-factory-ge-app`):**
  ```bash
  python3 /opt/adk-factory/ge_export.py validate --manifest agents/ciudadano-pensiones/ge_manifest.json
  python3 /opt/adk-factory/ge_export.py export --manifest agents/ciudadano-pensiones/ge_manifest.json --out dist/ge-export
  ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
    python3 /opt/adk-factory/ge_export.py register \
    --manifest agents/ciudadano-pensiones/ge_manifest.json \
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
