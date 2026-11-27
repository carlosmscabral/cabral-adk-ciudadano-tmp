# Wave-2 Software Design Document (SDD): 10 Spanish Citizen-Service ADK Agents

- **Project / Repository:** `carlosmscabral/cabral-adk-ciudadano-tmp`
- **Epic / Issue Hierarchy:** GitHub Epic `#4` (sub-issues `#5`–`#14`)
- **Author:** `w2-architect` (`adk-architect`), persisted by `w2-adr-writer`
- **Product Owner:** `@admin@carloscabral.altostrat.com`
- **Reference Baseline:** Wave-1 (`agents/ciudadano-documentos/`, live Vertex AI Agent Engine `projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032`)
- **Target GCP Project / Region:** `cabral-adk-ciudadano` (`427709713022`) / `us-central1` (hosting & sessions) + `global` (Gemini 4 inference)
- **Target Runtime & Export Mode:** Vertex AI Agent Engine (`agent_runtime`, `export_mode: "agent_engine"`) + Gemini Enterprise (`adk-factory-ge-app`)
- **Governing ADRs:** `ADR-001`, `ADR-002`, `ADR-003`, `ADR-004`, `ADR-005`, `ADR-006`
- **Status:** **Approved** (PO-approved Wave-2 execution greenlight with Option 1 `gemini-4-hydrogen` / `gemini-4-neon` model mix)

---

## 1. Problem & Goals

### Problem Statement
Wave-1 validated the end-to-end ADK Factory vertical slice: multi-agent monorepo governance (`agents/<slug>/`, `scripts/validate_monorepo.py`), a 100% Spanish citizen-service ADK agent (`agents/ciudadano-documentos/`) with deterministic mocked tools and zero PII, persistent Vertex AI Agent Engine deployment in `us-central1`, and deterministic Gemini Enterprise (`adk-factory-ge-app`) bundle export.

Wave-2 expands the portfolio with **10 new, non-overlapping Spanish citizen-service ADK agents** in `carlosmscabral/cabral-adk-ciudadano-tmp`, all backed by **100% deterministic mocked tools (zero real PII)**, all deployed as persistent live **Vertex AI Agent Engine** instances in `us-central1`, and all exported/registered for **Gemini Enterprise (`adk-factory-ge-app`)**.

### Success Criteria
1. **Cohesive 10-Agent Portfolio:** 10 distinct `agents/ciudadano-<domain>/` agents covering core public-sector citizen services, with zero domain overlap with Wave-1 (`ciudadano-documentos`) or with each other, and 100% Spanish user experience.
2. **ADR-014 & L1 Monorepo Compliance:** Every agent is self-contained under `agents/<slug>/` with modular `app/` (`app/agent.py <= 250 lines`, `config.py`, `prompts.py`, `tools.py`, `fast_api_app.py`, `app_utils/`), hardened non-root `Dockerfile` (`USER appuser`, `uvicorn app.fast_api_app:app`), pinned `pyproject.toml` + committed `uv.lock` (`ADR-004`), `agents-cli-manifest.yaml`, `ge_manifest.json` (`export_mode: "agent_engine"`), isolated offline `tests/`, and 100% synthetic `evals/` (`judge_model: "gemini-4-neon"`). Root `pytest -q` and `python3 scripts/validate_monorepo.py` pass across root + all 11 agents (`ciudadano-documentos` + 10 Wave-2 agents).
3. **100% Deterministic Mocked Tools & Zero PII:** Every agent exposes 4 pure, stateless Spanish tools using immutable catalogs (`MappingProxyType` + `tuple`), SHA-256 deterministic confirmation/registration codes, unique synthetic tracking ID prefixes (`SAL-XXXX`, `IMP-XXXX`, ..., `PEN-XXXX`), active PII rejection guards, and zero real citizen data or static credentials anywhere in code, tests, logs, or evals.
4. **Live Vertex AI Agent Engine Deployment & Evaluation (`ADR-003`, `ADR-005`, `ADR-006`):** All 10 agents are deployed to `cabral-adk-ciudadano` (`us-central1`) under persistent non-`[CI]` display names (`ciudadano-<domain>`) running as `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com` (least-privilege `adkSandboxRuntime` including `telemetry.traces.write`), serving dynamic A2A cards (`/a2a/app/.well-known/agent-card.json`), decoupling global Gemini 4 inference (`ADK_MODEL_LOCATION=global`, Option 1 `gemini-4-hydrogen` / `gemini-4-neon` mix) from regional sessions (`us-central1`), and verified live by `adk-eval-tester` (`adk-fac-eval@`) with zero HTTP 5xx / `severity>=ERROR` logs.
5. **Gemini Enterprise Export & Registration Readiness (`ADR-005`):** All 10 agents pass `ge_export.py validate` and `ge_export.py export`, produce live-bound durable export bundles under `/scion-volumes/scratchpad/projects/cabral-adk-ciudadano-tmp/artifacts/ge-export-<slug>/`, and attempt live registration in `adk-factory-ge-app` (registering live immediately once an Argolis GE seat license is active, or recording exact `HTTP 400 FAILED_PRECONDITION` diagnostics + upserting `wave-2-ge-registry.json` under `flock` for 1-pass bulk registration in `W2-11`).
6. **Governed Factory Execution:** Execution respects `max_wip: 3`, `diversity_profile: cross-model` (`extra-large` dev + `large` blind reviewer + `large` security auditor), and a mandatory **Phase-1 single vertical slice validation gate (`W2-01`)** before parallel fan-out.

---

## 2. Non-Goals & Protected Boundaries

### Explicit Non-Goals
- **No live external government backends or databases:** Every Wave-2 agent uses deterministic local Python mocked tools (`simulado: true`). Real ERP/civil-registry/payment/SMS/OAuth integrations are out of scope (`tool_authorizations: []`).
- **No multi-agent orchestration / meta-router in Wave-2:** Each of the 10 agents is deployed and registered as an independent citizen-service specialist in Agent Engine and Gemini Enterprise (`adk-factory-ge-app` acts as the unified user-facing hub). Building a custom A2A supervisor/orchestrator agent is deferred to a potential Wave-3.
- **No `deployment/terraform/` inside agent directories:** Stage 01 Landing Zone owns VPC, IAM custom roles (`adkSandboxRuntime`, `adkSandboxDeployer`, `adkSandboxEvaluator`), and budgets.
- **No static `agent.json` files:** All A2A `AgentCard` payloads are dynamically served at `/a2a/app/.well-known/agent-card.json` and synced to Agent Registry on deploy.
- **No PROD deployments from agent containers:** All live deploys target the Sandbox project `cabral-adk-ciudadano` (`427709713022`).

### Protected Files (DO NOT MODIFY in Per-Agent PRs)
Per-agent Wave-2 PRs must strictly stay inside `agents/<slug>/` and MUST NOT modify:
- Root `evals/` (protected by `.github/workflows/adk-verdict-gate.yml` `eval-change-approved` guard)
- `.github/workflows/adk-verdict-gate.yml`
- Root `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` (must remain byte-identical)
- Existing `agents/ciudadano-documentos/` (Wave-1 baseline remains untouched)
- Root `app/`, `Dockerfile`, `ge_manifest.json`, `pyproject.toml`, `agents-cli-manifest.yaml`

---

## 3. Approved 10-Agent Spanish Citizen-Service Portfolio & Model Mix (`ADR-003`)

### 3.1 Master Portfolio Table (Complementing Wave-1 `ciudadano-documentos`)

> **Wave-1 Baseline (Already Live):** `agents/ciudadano-documentos/` — *Asistente Ciudadano para Emisión de Documentos* (`gemini-4-neon`, prefixes `TRM-XXXX`, `CITA-YYYYMMDD-XXXX`, live Reasoning Engine `1948074295041196032`).

| # | Task ID | Issue | Slug (`agents/<slug>/`) | `root_agent_name` | Model (`ADR-003`) | GE App Display Name (ES) | Deterministic Mocked Tools (4 per agent) | Synthetic ID Prefixes |
|---|---|---|---|---|---|---|---|---|
| 1 | `W2-01` | `#5` | `ciudadano-salud` | `ciudadano_salud_agent` | `gemini-4-neon` | `Asistente Ciudadano de Salud Pública` | `consultar_especialidades_centros_salud`, `consultar_campanas_vacunacion`, `agendar_turno_medico`, `consultar_estado_derivacion` | `SAL-XXXX` / `TSAL-YYYYMMDD-XXXX` |
| 2 | `W2-02` | `#6` | `ciudadano-impuestos` | `ciudadano_impuestos_agent` | `gemini-4-neon` | `Asistente Ciudadano de Impuestos y Tributos` | `consultar_calendario_tributario`, `simular_liquidacion_tributo`, `consultar_requisitos_exencion`, `consultar_estado_expediente_fiscal` | `IMP-XXXX` / `PLAN-YYYYMMDD-XXXX` |
| 3 | `W2-03` | `#7` | `ciudadano-movilidad` | `ciudadano_movilidad_agent` | `gemini-4-hydrogen` | `Asistente Ciudadano de Movilidad y Tránsito` | `consultar_tarifas_transporte_publico`, `consultar_requisitos_revision_vehicular`, `agendar_revision_tecnica_vehicular`, `consultar_estado_descargo_transito` | `MOV-XXXX` / `RTV-YYYYMMDD-XXXX` |
| 4 | `W2-04` | `#8` | `ciudadano-educacion` | `ciudadano_educacion_agent` | `gemini-4-hydrogen` | `Asistente Ciudadano de Educación y Becas` | `consultar_programas_becas`, `consultar_calendario_inscripcion_escolar`, `registrar_preinscripcion_educativa`, `consultar_estado_beca` | `EDU-XXXX` / `INS-YYYYMMDD-XXXX` |
| 5 | `W2-05` | `#9` | `ciudadano-vivienda` | `ciudadano_vivienda_agent` | `gemini-4-hydrogen` | `Asistente Ciudadano de Vivienda y Catastro` | `consultar_programas_vivienda`, `consultar_requisitos_permiso_obra`, `solicitar_certificado_catastral`, `consultar_estado_solicitud_vivienda` | `VIV-XXXX` / `SOLV-YYYYMMDD-XXXX` |
| 6 | `W2-06` | `#10` | `ciudadano-empleo` | `ciudadano_empleo_agent` | `gemini-4-hydrogen` | `Asistente Ciudadano de Empleo y Capacitación` | `consultar_cursos_capacitacion`, `consultar_requisitos_seguro_desempleo`, `inscribir_curso_capacitacion`, `consultar_estado_postulacion_laboral` | `EMP-XXXX` / `CAP-YYYYMMDD-XXXX` |
| 7 | `W2-07` | `#11` | `ciudadano-servicios-urbanos` | `ciudadano_servicios_urbanos_agent` | `gemini-4-hydrogen` | `Asistente Ciudadano de Servicios Urbanos` | `consultar_calendario_recoleccion_residuos`, `consultar_tipos_incidencia_urbana`, `registrar_incidencia_urbana`, `consultar_estado_incidencia_urbana` | `URB-XXXX` / `INC-YYYYMMDD-XXXX` |
| 8 | `W2-08` | `#12` | `ciudadano-asistencia-social` | `ciudadano_asistencia_social_agent` | `gemini-4-neon` | `Asistente Ciudadano de Asistencia Social` | `consultar_programas_asistencia_social`, `verificar_elegibilidad_orientativa`, `agendar_entrevista_social`, `consultar_estado_beneficio_social` | `SOC-XXXX` / `TSOC-YYYYMMDD-XXXX` |
| 9 | `W2-09` | `#13` | `ciudadano-consumidor` | `ciudadano_consumidor_agent` | `gemini-4-hydrogen` | `Asistente Ciudadano de Defensa del Consumidor` | `consultar_derechos_consumidor`, `consultar_requisitos_mediacion`, `registrar_reclamo_consumidor`, `consultar_estado_reclamo` | `CON-XXXX` / `REC-YYYYMMDD-XXXX` |
| 10 | `W2-10` | `#14` | `ciudadano-pensiones` | `ciudadano_pensiones_agent` | `gemini-4-neon` | `Asistente Ciudadano de Pensiones y Jubilación` | `consultar_requisitos_jubilacion`, `simular_pension_orientativa`, `agendar_asesoria_previsional`, `consultar_estado_expediente_pension` | `PEN-XXXX` / `TPEN-YYYYMMDD-XXXX` |

*Note: All agents expose `ADK_MODEL_NAME` and `ADK_MODEL_LOCATION` in `app/config.py`, allowing model overrides at deploy time without code changes.*

### 3.2 Detailed Per-Agent Domain Contracts

Every agent below follows the pure/stateless deterministic tool patterns established in `agents/ciudadano-documentos/app/tools.py`: immutable `MappingProxyType` + `tuple` fixtures, NFKD accent/case normalization, bounded input lengths (`MAX_INPUT_LEN = 120`, `MAX_REF_LEN = 40`), active zero-PII guard (`_contiene_pii_real`), SHA-256 deterministic confirmation/registration codes, `"simulado": True` flag, and structured Spanish error codes.

1. **`ciudadano-salud` (`W2-01` / `#5`):** Public clinics (`Centro de Salud Central`, `Clínica Municipal Norte`, `Hospital Vecinal Sur`), specialties (`Medicina General`, `Pediatría`, `Odontología`, `Cardiología`), vaccination campaigns, appointment scheduling (`TSAL-YYYYMMDD-XXXX`), and referral tracking (`SAL-XXXX`). Refuses clinical diagnoses/prescriptions and directs emergencies to `911`/`107`.
2. **`ciudadano-impuestos` (`W2-02` / `#6`):** Tax calendar (`Impuesto Predial / Inmobiliario`, `Patente Automotor`, `Tasa Comercial Municipal`, `Contribución de Servicios Generales`), deterministic tax & installment calculator (`PLAN-YYYYMMDD-XXXX`), exemptions (`Adulto Mayor`, `Persona con Discapacidad`, `Vivienda Única`, `Microemprendimiento`), and fiscal dossiers (`IMP-XXXX`). Never collects cards or tax IDs.
3. **`ciudadano-movilidad` (`W2-03` / `#7`):** Public transit fares/subsidies, mandatory vehicle technical inspection (RTV/VTV) booking (`RTV-YYYYMMDD-XXXX`) at 3 synthetic stations, and traffic fine appeals (`MOV-XXXX`). Explicitly excludes driver's license issuance (redirects to `ciudadano-documentos`).
4. **`ciudadano-educacion` (`W2-04` / `#8`):** Public scholarships (`Beca Secundaria`, `Beca Universitaria`, `Beca Formación Técnica`, `Beca Conectividad`), enrollment calendar, pre-enrollment (`INS-20261201-XXXX`), and scholarship tracking (`EDU-XXXX`). Never accesses grades or minor PII.
5. **`ciudadano-vivienda` (`W2-05` / `#9`):** Housing & rental-support programs, municipal building permits, cadastral certificate requests (`SOLV-20261201-XXXX`), and housing dossiers (`VIV-XXXX`). Never collects real home addresses or mortgage credentials.
6. **`ciudadano-empleo` (`W2-06` / `#10`):** Public vocational training courses (`CUR-WEB-01`, `CUR-ELE-02`, `CUR-DIG-03`, `CUR-ADM-04`), unemployment benefit rules, course enrollment (`CAP-20261201-XXXX`), and labor status (`EMP-XXXX`).
7. **`ciudadano-servicios-urbanos` (`W2-07` / `#11`):** Waste/recycling schedules across 5 synthetic sectors, 311 urban incident SLA catalog, incident registration (`INC-20261201-XXXX`), and ticket tracking (`URB-XXXX`). Directs urgent hazards to `911`.
8. **`ciudadano-asistencia-social` (`W2-08` / `#12`):** Social support programs, stateless orientative eligibility checker over anonymous brackets, social interview booking (`TSOC-YYYYMMDD-XXXX`), and benefit status (`SOC-XXXX`).
9. **`ciudadano-consumidor` (`W2-09` / `#13`):** Consumer protection rights (`Garantía Legal y Reparaciones`, `Facturación Indebida y Servicios`, `Telecomunicaciones e Internet`, `Comercio Electrónico y Retracto`), mediation prerequisites, complaint registration (`REC-20261201-XXXX`), and case tracking (`CON-XXXX`).
10. **`ciudadano-pensiones` (`W2-10` / `#14`):** Public retirement & pension rules, stateless orientative pension simulator, previsional counseling booking (`TPEN-YYYYMMDD-XXXX`), and dossier status (`PEN-XXXX`).

---

## 4. Shared Architectural Patterns & Cross-Cutting Design

### 4.1 Runtime & Container Architecture (Per Agent)

```mermaid
flowchart LR
    U["Ciudadano / GE App (adk-factory-ge-app) / Playground"] --> AE["Vertex AI Agent Engine (us-central1)<br/>SA: adk-fac-adk-runtime@cabral-adk-ciudadano"]
    AE --> FE["FastAPI Container (USER appuser)<br/>uvicorn app.fast_api_app:app"]
    FE --> HTTP["ADK HTTP<br/>/health, /apps/app, /run_sse"]
    FE --> A2A["Dynamic A2A v0.3/1.0<br/>/a2a/app/.well-known/agent-card.json<br/>/a2a/app"]
    FE --> RE["Playground Adapter<br/>/api/reasoning_engine<br/>/api/stream_reasoning_engine"]
    HTTP & A2A & RE --> SVS["app_utils/services.py<br/>VertexAiSessionService (us-central1)"]
    HTTP & A2A & RE --> AGENT["app/agent.py (<= 250L)<br/>root_agent + App(name='app')"]
    AGENT --> LLM["Vertex AI Gemini 4<br/>model=gemini-4-hydrogen | gemini-4-neon<br/>client_kwargs={location: 'global'}"]
    AGENT --> TOOLS["app/tools.py (Pure/Stateless)<br/>4 Deterministic Spanish Tools<br/>Zero PII / MappingProxyType"]
```

### 4.2 Boilerplate Consistency, `uv.lock`, and Offline Verification
1. **Self-Contained `agents/<slug>/`:** Each agent copies the frozen `app_utils/`, `Dockerfile`, `evals/eval_config.json` (`judge_model: "gemini-4-neon"`), and `pyproject.toml` dependency pins so `agents-cli deploy` builds cleanly from `agents/<slug>/`.
2. **Committed `uv.lock` (`ADR-004`):** Every Wave-2 agent commits a deterministic PyPI-only `uv.lock`, enabling `uv sync --frozen --no-dev` in `Dockerfile` and clean `agents-cli deploy` preflight without `--skip-preflight`.
3. **Decoupled Global Inference vs Regional Sessions (`ADR-003`):** Container deploy env vars are strictly `GOOGLE_CLOUD_LOCATION=us-central1,OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=SPAN_AND_EVENT,GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true` with zero reserved vars (`GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_QUOTA_PROJECT`).
4. **Zero-PII Static-Scan Hygiene:** Negative PII test payloads in `tests/test_tools.py` are constructed dynamically via string concatenation so static scanners detect zero PII-shaped literals.
5. **Monorepo L1 Validator:** `scripts/validate_monorepo.py` auto-discovers every `agents/<slug>/` and runs isolated `pytest` subprocesses with zero `sys.modules["app"]` collision.

### 4.3 Multi-Writer, Concurrency & State Safety
- **Tool Runtime:** 100% pure/stateless functions over immutable `MappingProxyType`/`tuple` catalogs.
- **Git `main`:** Disjoint `agents/<slug>/` path ownership across `max_wip: 3` parallel PRs, serialized squash-merges after `validate_monorepo.py`.
- **Vertex AI Agent Engine (`us-central1`):** Disjoint persistent non-`[CI]` display names (`ciudadano-<domain>`, `ADR-005`), exempt from hourly Janitor and protected from `.github/workflows/adk-verdict-gate.yml` `DELETE ?force=true`.
- **GE Registry (`wave-2-ge-registry.json`):** Updated under exclusive `fcntl.flock` using atomic temp-file rename (`ADR-005`). Updates to existing GE agents use `ge_export.py patch --agent-name <resource>` to avoid `HTTP 429` daily creation limits.

---

## 5. Phased Rollout Schedule & Governance

```mermaid
flowchart TD
    P1["Phase 1 — Vertical Slice Gate (Serial, WIP=1)<br/>W2-01 (#5): ciudadano-salud<br/>Build -> Cross-Model Review -> Security -> Merge -> Live Deploy -> Live Eval -> GE Export/Reg"]
    GATE{"Gate 1 Passed?<br/>uv.lock + L1 + Live Agent Engine + Eval + GE"}
    B2["Phase 2A — Batch 2 (Parallel WIP=3)<br/>W2-02 (#6): ciudadano-impuestos<br/>W2-03 (#7): ciudadano-movilidad<br/>W2-04 (#8): ciudadano-educacion"]
    B3["Phase 2B — Batch 3 (Parallel WIP=3)<br/>W2-05 (#9): ciudadano-vivienda<br/>W2-06 (#10): ciudadano-empleo<br/>W2-07 (#11): ciudadano-servicios-urbanos"]
    B4["Phase 2C — Batch 4 (Parallel WIP=3)<br/>W2-08 (#12): ciudadano-asistencia-social<br/>W2-09 (#13): ciudadano-consumidor<br/>W2-10 (#14): ciudadano-pensiones"]
    P3["Phase 3 — Portfolio Consolidation & Bulk GE Registration<br/>W2-11: Consolidate 11-Agent Inventory, Verify All Live Endpoints,<br/>Run 1-Command GE Bulk Register (once licensed) & Close Epic #4"]

    P1 --> GATE
    GATE -- "Yes" --> B2
    B2 --> B3
    B3 --> B4
    B4 --> P3
```

- **Governance:** `max_wip: 3`, `diversity_profile: cross-model` (`adk-developer` `extra-large`, blind `adk-code-reviewer` `large`, `adk-security-auditor` `large`).
- **Split-SA Live Verification (`ADR-006`):** `adk-fac-deployer@` deploys; `adk-fac-adk-runtime@` (`adkSandboxRuntime` with `telemetry.traces.write`) runs containers; `adk-fac-eval@` verifies live Spanish queries and emits Verdict JSON (`live-gcp-verified`).
- **Acceptance Gates:** Every issue (`#5`–`#14`) must pass Gate A (L1 offline + monorepo + blind review + security audit), Gate B (live Agent Engine + `adk-eval-tester` + 0 5xx/ERROR/OTLP 403), and Gate C (live-bound GE export bundle + `adk-factory-ge-app` registration or `wave-2-ge-registry.json` entry).
