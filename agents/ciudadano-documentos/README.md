# Asistente Ciudadano para Emisión de Documentos (`agents/ciudadano-documentos`)

Agente modular construido con Google Cloud Agent Development Kit (ADK) en formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas ciudadanas **100 % en español** sobre emisión de documentos oficiales con herramientas deterministas simuladas y cero datos personales reales (Zero-PII).

## Capacidades

- **Requisitos, tasas, plazos y vigencia (`consultar_requisitos_documento`):** cubre `DNI / Cédula de Identidad`, `Pasaporte`, `Acta de Nacimiento` y `Licencia de Conducir`.
- **Disponibilidad de citas (`consultar_disponibilidad_citas`):** consulta sedes (`Sede Central`, `Sede Norte`, `Sede Sur`) y horarios disponibles deterministas.
- **Agendamiento simulado de citas (`agendar_cita_documento`):** genera códigos deterministas `CITA-YYYYMMDD-XXXX` con rechazo activo de datos personales reales.
- **Estado de trámites (`consultar_estado_tramite`):** consulta trámites sintéticos `TRM-1001` a `TRM-1004` con validación estricta de formato `TRM-XXXX`.

## Arquitectura y superficies de servicio

- `app/agent.py` — Raíz de composición delgada (`<= 250` líneas) que exporta de forma diferida `root_agent` y `app = App(root_agent=root_agent, name="app")`, enrutando inferencia Gemini a `global` mientras conserva `us-central1` para sesiones de Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuración diferida, instrucciones en español y herramientas puras sin estado.
- `app/fast_api_app.py` y `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinámico (`/a2a/app/.well-known/agent-card.json` y `/a2a/app`) y Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contenedor sin privilegios (`USER appuser`) que ejecuta `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifiesto de exportación para Gemini Enterprise (`export_mode: "agent_engine"`).

## Verificación local (offline L1)

```bash
# Desde agents/ciudadano-documentos/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue y verificación en vivo (W1-03 / REQ-003)

### Vertex AI Agent Engine (recurso persistente)

- **Recurso:** `projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032`
- **Proyecto GCP:** `cabral-adk-ciudadano` (número de proyecto `427709713022`)
- **Región:** `us-central1` (sesiones en `VertexAiSessionService` regional; inferencia Gemini desacoplada a `global`)
- **Nombre visible (`displayName`):** `ciudadano-documentos` (persistente, sin prefijo `[CI]`)
- **Cuenta de servicio de ejecución (`effectiveIdentity`):** `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`
- **Commit fuente evaluado (`main`):** `bec11e78dd481991fc348e1dd77e9d220e3e757f`
- **Consola GCP:** [Vertex AI Agent Engine `1948074295041196032`](https://console.cloud.google.com/vertex-ai/agents/agent-engines/locations/us-central1/agent-engines/1948074295041196032?project=cabral-adk-ciudadano)

### Contrato de invocación en vivo

Todas las superficies siguientes fueron verificadas en vivo con autenticación IAM (`Authorization: Bearer $(gcloud auth print-access-token)`) y encabezado `x-goog-user-project: cabral-adk-ciudadano`:

- **ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032" \
    --mode adk \
    --app-name app \
    "¿Cuáles son los requisitos y la tasa para tramitar el pasaporte?"
  ```
- **Crear sesión (`:query` / `async_create_session`):**
  `POST https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032:query`
  con cuerpo `{"class_method": "async_create_session", "input": {"user_id": "demo-user"}}`
- **Consultar agente (`:streamQuery` / `async_stream_query`):**
  `POST https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032:streamQuery`
  con cuerpo `{"class_method": "async_stream_query", "input": {"user_id": "demo-user", "session_id": "<SESSION_ID>", "message": "¿Cuál es el estado del trámite TRM-1001?"}}`
- **A2A Agent Card:** `GET https://us-central1-aiplatform.googleapis.com/reasoningEngines/v1/projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032/api/a2a/app/.well-known/agent-card.json`
- **A2A JSON-RPC (`message/send`):** `POST https://us-central1-aiplatform.googleapis.com/reasoningEngines/v1/projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032/api/a2a/app`
- **ADK HTTP Health:** `GET https://us-central1-aiplatform.googleapis.com/reasoningEngines/v1/projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032/api/health`

### Veredicto de evaluación en vivo (`live-gcp-verified`)

Evaluación independiente ejecutada bajo la cuenta de servicio de solo lectura/invocación `adk-fac-eval@cabral-adk-ciudadano.iam.gserviceaccount.com` (perfil `cross-model`, `evals_tree_sha256: b1f440fdac8c6137070b1bf1140efb557b8a2424c5a9b81c9f4c94545bd5d225`):

- **Veredicto (Contract 5):** `live-gcp-verified` (**PASS**)
- **Lectura en vivo de API (`GET`):** 4/4 `HTTP 200` (Reasoning Engine, `/api/health`, `/api/list-apps`, `/api/a2a/app/.well-known/agent-card.json`)
- **Pruebas en vivo `:streamQuery` en español:** 7/7 aprobadas (0 fallos), cubriendo las 4 herramientas deterministas (`consultar_requisitos_documento`, `consultar_disponibilidad_citas`, `agendar_cita_documento`, `consultar_estado_tramite`) y guardrails de alcance/idioma/Zero-PII
- **Prueba en vivo A2A JSON-RPC (`message/send`, `TRM-1002`):** 1/1 aprobada (`HTTP 200`, `status.state: "completed"`)
- **Suite sintética `adk eval`:** 6/6 aprobadas (0 fallos, `tool_trajectory_avg_score: 1.0`)
- **Pruebas unitarias L1 (`pytest`):** 49/49 aprobadas; contrato `Dockerfile` con 0 errores
- **Escaneo automatizado Zero-PII:** 0 coincidencias (`16,986` caracteres auditados en transcripciones y artefactos)

### Estado de exportación y registro en Gemini Enterprise (`adk-factory-ge-app`)

- **Validación y paquete de exportación:** `ge_manifest.json` está vinculado al Reasoning Engine en vivo y pasa `ge_export.py validate` (`GE MANIFEST OK (agent_engine)`). El payload exportado (`ge_registration_payload.json`) fue verificado con SHA-256 `a206f37a53f1b3218030cae558167c6e1b616a6a5af5c82d0239530af456835e`.
- **Estado de registro en vivo (`ge_agent_resource: null`):** El intento en vivo `POST .../engines/adk-factory-ge-app/assistants/default_assistant/agents` (`agents:create`) fue bloqueado por la restricción de licencia de Argolis con `HTTP 400 FAILED_PRECONDITION` (`"The user cannot create an agent since an active Gemini Enterprise license is not available. Please contact your GCP administrator to allocate an active license to you."`).
- **Registro por un administrador GCP con licencia:**
  1. **CLI (`ge_export.py`, ejecutado desde la raíz del repositorio en un entorno con `/opt/adk-factory`):**
     ```bash
     python3 /opt/adk-factory/ge_export.py validate --manifest agents/ciudadano-documentos/ge_manifest.json
     python3 /opt/adk-factory/ge_export.py export --manifest agents/ciudadano-documentos/ge_manifest.json --out dist/ge-export
     ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
       python3 /opt/adk-factory/ge_export.py register \
       --manifest agents/ciudadano-documentos/ge_manifest.json \
       --quota-project cabral-adk-ciudadano
     ```
  2. **REST `curl` independiente (fuera del contenedor factory, usando `dist/ge-export/ge_registration_payload.json` y el comando `dry_run_curl` emitido en `dist/ge-export/ge_export_manifest.json`):**
     ```bash
     curl -X POST \
       -H "Authorization: Bearer $(gcloud auth print-access-token)" \
       -H "Content-Type: application/json" \
       -H "x-goog-user-project: cabral-adk-ciudadano" \
       -d @dist/ge-export/ge_registration_payload.json \
       "https://discoveryengine.googleapis.com/v1alpha/projects/cabral-adk-ciudadano/locations/global/collections/default_collection/engines/adk-factory-ge-app/assistants/default_assistant/agents"
     ```
  3. **Consola GCP:** abrir **Gemini Enterprise** -> aplicación `adk-factory-ge-app` -> **Add Agent** y vincular el recurso `projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032`.

### Seguimientos operativos no bloqueantes (W1-03)

- **Exportación OTLP de trazas (`HTTP 403` informativo):** `reasoning_engine_stderr` registró `403 Forbidden` al exportar lotes de spans OTLP en segundo plano (sin impacto en respuestas ni sesiones; Cloud Logging operó con 0 errores 5xx). Otorgar `telemetry.traces.write` (`roles/telemetry.tracesWriter`) a `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com` si se requiere exportación OTLP adicional.
- **Modelo juez de `adk eval` (`judge_model_options`):** En `evals/eval_config.json`, `final_response_match_v2` usó por defecto `gemini-2.5-flash` (`404 NOT_FOUND` en este proyecto), mientras que `tool_trajectory_avg_score` obtuvo `1.0` en los 6/6 casos. Configurar `judge_model_options` con un modelo habilitado en el proyecto (por ejemplo, `gemini-4-neon`) en un PR futuro si se desea puntuación LLM-as-judge (`evals/` se mantiene sin cambios en W1-03).
- **`APP_URL` en la Agent Card A2A:** Sin `APP_URL` definida en el contenedor, `GET .../api/a2a/app/.well-known/agent-card.json` anuncia `http://0.0.0.0:8000/a2a/app` (las llamadas directas vía proxy a `POST .../api/a2a/app` responden `HTTP 200`). Definir `APP_URL` con la URL base pública `/api` del Reasoning Engine en un futuro despliegue permitirá descubrimiento A2A externo directamente enrutable.
