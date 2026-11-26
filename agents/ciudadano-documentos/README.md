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
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 python3 -m pytest -q
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```
