# Mestre Churrasqueiro — Assistente de Churrasco (`agents/mestre-churrasco`)

Agente modular construído com Google Cloud Agent Development Kit (ADK) no formato nativo `google-agents-cli` (`adk_python`, ADR-014) para atender consultas **100 % em português do Brasil (`pt-BR`)** sobre planejamento de churrasco: lista de compras simulada, guia de cortes e pontos de brasa, cronograma passo a passo da brasa com segurança contra incêndio e sugestões de acompanhamentos e harmonização, com ferramentas deterministas puras e política estrita Zero-PII.

## Capacidades

- **Calculadora de lista de compras (`calcular_lista_churrasco`):** estima de forma determinista quantidades de carnes (kg), carvão (kg), sal grosso, gelo, pão de alho, acompanhamentos e bebidas com base em `adultos` (`1..100`), `criancas` (`0..50`), `duracao_horas` (`2..12`) e `perfil` (`tradicional`, `premium`, `economico`, `misto_vegetariano`).
- **Guia de cortes e pontos (`consultar_cortes_e_pontos`):** catálogo e ficha técnica de brasa para 10 cortes/itens (`picanha`, `costela`, `fraldinha`, `maminha`, `alcatra`, `linguica_toscana`, `coracao_frango`, `pao_de_alho`, `queijo_coalho`, `legumes_grelhados`) com temperatura interna, ponto recomendado, sal/tempero, altura da grelha, tempo de brasa e descanso.
- **Cronograma determinista de brasa (`montar_cronograma_brasa`):** monta etapas horárias de preparo da brasa e grelha para horários suportados (`11:00`, `12:00`, `13:00`, `17:00`, `18:00`, `19:00`), gerando código SHA-256 `CHUR-20261201-XXXX` com referência sintética (`DEMO-ANFITRIAO`), lembretes de segurança com fogo e bloqueio ativo de dados pessoais reais.
- **Acompanhamentos e harmonização (`consultar_acompanhamentos_e_harmonizacao`):** sugere acompanhamentos clássicos (`farofa`, `vinagrete`, `maionese`, `arroz_carreteiro`, `pao_de_alho`, `salada_verde`) e opções de bebidas com e sem álcool por perfil, sempre acompanhadas de aviso de consumo responsável.

> **Aviso de privacidade (Zero-PII) e segurança com fogo:** Todas as quantidades e cronogramas são estimativas simuladas e orientativas. Nunca compartilhe CPF, telefone, e-mail, endereço residencial, cartão ou chave PIX. Em caso de queimadura grave, vazamento de gás ou incêndio, ligue imediatamente para **193 (Corpo de Bombeiros)** ou **192 (SAMU)**.

## Arquitetura e superfícies de serviço

- `app/agent.py` — Raiz de composição delgada (`<= 250` linhas) que exporta de forma preguiçosa `root_agent` (`mestre_churrasco_agent`) e `app = App(root_agent=root_agent, name="app")`, roteando inferência Gemini (`gemini-4-neon`) para `global` enquanto mantém `us-central1` para sessões do Vertex AI Agent Engine.
- `app/config.py`, `app/prompts.py`, `app/tools.py` — Configuração lazy, instruções em português do Brasil com guardrails Zero-PII/emergência de fogo e regras `EVAL-01`/`02`/`03`, e ferramentas puras imutáveis (`MappingProxyType` + `tuple`).
- `app/fast_api_app.py` e `app/app_utils/` — Servidor FastAPI unificado para ADK HTTP (`/health`, `/apps/app`, `/run_sse`), A2A dinâmico (`/a2a/app/.well-known/agent-card.json` com autodescoberta `/api` no Agent Engine) e Agent Engine Playground (`/api/reasoning_engine`, `/api/stream_reasoning_engine`).
- `Dockerfile` — Contêiner sem privilégios (`USER appuser`, `/code` somente leitura pertencente a `root` via `chmod -R a+rX /code`) com `uv.lock` determinista executando `uvicorn app.fast_api_app:app`.
- `ge_manifest.json` — Manifesto de exportação para Gemini Enterprise (`export_mode: "agent_engine"`, aplicação `adk-factory-ge-app`).

## Verificação local (offline L1)

```bash
# A partir de agents/mestre-churrasco/:
python3 -m compileall -q app tests
python3 -m py_compile app/agent.py app/fast_api_app.py
uv lock --check
GOOGLE_APPLICATION_CREDENTIALS=/dev/null GCE_METADATA_HOST=127.0.0.1:1 uv run --frozen pytest -q -W error::pytest.PytestConfigWarning
python3 /opt/adk-factory/ge_export.py validate --manifest ge_manifest.json
```

## Despliegue e registro no Gemini Enterprise (contrato operacional)

Após implantar no Vertex AI Agent Engine (`cabral-adk-ciudadano`, região `us-central1`, nome visível `mestre-churrasco`, conta de serviço `adk-fac-adk-runtime@cabral-adk-ciudadano.iam.gserviceaccount.com`):

- **Invocação via ADK CLI (`agents-cli run`):**
  ```bash
  agents-cli run \
    --url "https://us-central1-aiplatform.googleapis.com/v1/projects/427709713022/locations/us-central1/reasoningEngines/<REASONING_ENGINE_ID>" \
    --mode adk \
    --app-name app \
    "Calcule a lista de compras para um churrasco tradicional de 12 adultos, 3 crianças e 5 horas."
  ```
- **Validação, exportação e registro no Gemini Enterprise (`adk-factory-ge-app`):**
  ```bash
  python3 /opt/adk-factory/ge_export.py validate --manifest agents/mestre-churrasco/ge_manifest.json
  python3 /opt/adk-factory/ge_export.py export --manifest agents/mestre-churrasco/ge_manifest.json --out dist/ge-export
  ADK_DEPLOYER_OAUTH_TOKEN="$(gcloud auth print-access-token)" \
    python3 /opt/adk-factory/ge_export.py register \
    --manifest agents/mestre-churrasco/ge_manifest.json \
    --quota-project cabral-adk-ciudadano
  ```
- **REST `curl` direto usando o pacote exportado:**
  ```bash
  curl -X POST \
    -H "Authorization: Bearer $(gcloud auth print-access-token)" \
    -H "Content-Type: application/json" \
    -H "x-goog-user-project: cabral-adk-ciudadano" \
    -d @dist/ge-export/ge_registration_payload.json \
    "https://discoveryengine.googleapis.com/v1alpha/projects/cabral-adk-ciudadano/locations/global/collections/default_collection/engines/adk-factory-ge-app/assistants/default_assistant/agents"
  ```
