# Asistente Ciudadano de Empleo y Capacitación (`agents/ciudadano-empleo`)

Agente modular construido con Google Cloud Agent Development Kit (ADK) en formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas ciudadanas **100 % en español** sobre cursos públicos gratuitos de capacitación laboral, requisitos del seguro de desempleo, inscripción determinista a cursos y seguimiento de expedientes laborales (`EMP-XXXX`), con herramientas deterministas simuladas y cero datos personales reales (Zero-PII).

## Capacidades

- **Catálogo de cursos de capacitación (`consultar_cursos_capacitacion`):** cubre 4 cursos gratuitos (`CUR-WEB-01` `Desarrollo Web Inicial`, `CUR-ELE-02` `Instalaciones Eléctricas Domiciliarias`, `CUR-DIG-03` `Atención al Cliente Digital`, `CUR-ADM-04` `Administración Contable Básica`) en las áreas `Tecnología`, `Oficios Técnicos`, `Servicios Digitales` y `Administración` bajo modalidades `Presencial`, `Virtual` e `Híbrida`.
- **Requisitos del seguro de desempleo (`consultar_requisitos_seguro_desempleo`):** informa aportes mínimos, montos orientativos simulados, duración y documentación sin PII para `Relación de Dependencia`, `Trabajador Temporario` y `Construcción`.
- **Inscripción simulada a cursos (`inscribir_curso_capacitacion`):** emite códigos deterministas SHA-256 `CAP-20261201-XXXX` para códigos de curso válidos con rechazo activo de currículums con datos de contacto, identificadores fiscales reales de empleadores y cuentas bancarias (CBU/IBAN).
- **Seguimiento de expedientes laborales (`consultar_estado_postulacion_laboral`):** consulta expedientes sintéticos `EMP-1001` a `EMP-1004` con validación estricta de formato `^EMP-[0-9]{4}$`.

> **Aviso de privacidad y alcance legal:** Este asistente es exclusivamente informativo y administrativo. Nunca solicita currículums con datos personales de contacto, cuentas bancarias (CBU/IBAN) ni identificadores fiscales reales de empleadores (CUIT/CUIL/RFC/RUT/NIF), ni brinda asesoramiento o patrocinio judicial en litigios laborales.

## Arquitectura y superficies de servicio

- `app/agent.py` — Raíz de composición delgada (`<= 250` líneas) que exporta de forma diferida `root_agent` (`ciudadano_empleo_agent`) y `app = App(root_agent=root_agent, name="app")`, enrutando inferencia Gemini (`gemini-4-hydrogen` por defecto según ADR-003) a `global` mientras conserva `us-central1` para sesiones de Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuración diferida, instrucciones en español con guardrails Zero-PII / no litigio laboral y herramientas puras sin estado (`MappingProxyType` + `tuple`).
- `app/fast_api_app.py` y `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinámico (`/a2a/app/.well-known/agent-card.json` y `/a2a/app`) y Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contenedor sin privilegios (`USER appuser`) con `uv.lock` determinista (`uv sync --frozen --no-dev`) que ejecuta `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifiesto de exportación para Gemini Enterprise (`export_mode: "agent_engine"`, aplicación `adk-factory-ge-app`).

## Verificación local (offline L1)

```bash
# Desde agents/ciudadano-empleo/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
uv lock --check
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue y registro en Gemini Enterprise (contrato operativo)

Una vez desplegado en Vertex AI Agent Engine (`cabral-adk-ciudadano`, región `us-central1`, nombre visible `ciudadano-empleo`, cuenta de servicio `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`):

- **Invocación vía ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/<REASONING_ENGINE_ID>" \
    --mode adk \
    --app-name app \
    "¿Qué cursos gratuitos de capacitación están disponibles en el área de Tecnología en modalidad Virtual?"
  ```
- **Validación, exportación y registro en Gemini Enterprise (`adk-factory-ge-app`):**
  ```bash
  python3 /opt/adk-factory/ge_export.py validate --manifest agents/ciudadano-empleo/ge_manifest.json
  python3 /opt/adk-factory/ge_export.py export --manifest agents/ciudadano-empleo/ge_manifest.json --out dist/ge-export
  ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
    python3 /opt/adk-factory/ge_export.py register \
    --manifest agents/ciudadano-empleo/ge_manifest.json \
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
