# Native google-agents-cli (adk_python) Cloud Run All-in-One Gemini Live container (ADR-007 / ADR-014).
# Serves Spanish 311 Voice Console SPA (/), fail-closed PIN/HMAC auth (/api/auth/*),
# bidirectional Gemini Live WebSocket (/ws, /run_live), ADK HTTP (/health, /apps/app),
# dynamic A2A (/a2a/app), and Reasoning Engine Playground (/api/reasoning_engine).
# Zero Node.js/npm build stages; 100% Python + Vanilla JS AudioWorklet.
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.8.13 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT="SPAN_AND_EVENT" \
    LIVE_LOCATION="us-central1" \
    PATH="/code/.venv/bin:${PATH}" \
    PORT=8080

WORKDIR /code

COPY pyproject.toml README.md agents-cli-manifest.yaml ge_manifest.json uv.lock* ./
COPY app/ ./app/

RUN if [ -f uv.lock ]; then uv sync --frozen --no-dev; else uv sync --no-dev; fi \
    && useradd --uid 1000 --create-home --shell /bin/bash appuser \
    && chmod -R a+rX /code

ARG AGENT_VERSION=0.1.0
ENV AGENT_VERSION=${AGENT_VERSION}

USER appuser

EXPOSE 8080

CMD ["sh", "-c", "exec uvicorn app.fast_api_app:app --host 0.0.0.0 --port ${PORT:-8080}"]
