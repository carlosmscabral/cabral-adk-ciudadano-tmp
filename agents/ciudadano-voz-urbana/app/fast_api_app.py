"""Unified FastAPI serving entrypoint for ciudadano-voz-urbana (Cloud Run All-in-One).

Exposes from one hardened non-root container image:
- Spanish 311 Voice Console SPA (`/` and `/static/*`, Vanilla JS + AudioWorklet)
- Fail-closed PIN/HMAC Auth API (`/api/auth/{login,logout,status}`)
- Bidirectional Gemini Live WebSocket (`/ws`, binary PCM + JSON protocol cards)
- Native ADK Live & HTTP endpoints (`/health`, `/run_live`, `/apps/app/...`)
- Dynamic A2A (`/a2a/app/.well-known/agent-card.json` and `/a2a/app` JSON-RPC)
- Reasoning Engine Playground adapter (`/api/reasoning_engine`, `/api/stream_reasoning_engine`)
"""
from __future__ import annotations

import contextlib
import os
import pathlib
from collections.abc import AsyncIterator

from a2a.server.tasks import InMemoryTaskStore
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google.adk.cli.fast_api import get_fast_api_app
from google.adk.runners import Runner

from app.app_utils import services
from app.app_utils.a2a import attach_a2a_routes
from app.app_utils.reasoning_engine_adapter import attach_reasoning_engine_routes
from app.auth import FailClosedAuthMiddleware, register_auth_routes
from app.live_ws import register_live_ws_routes

load_dotenv()
allow_origins = (
    os.getenv("ALLOW_ORIGINS", "").split(",") if os.getenv("ALLOW_ORIGINS") else None
)
otel_to_cloud = os.environ.get(
    "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY",
    os.environ.get("OTEL_TO_CLOUD", ""),
).lower() in ("true", "1")

AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = pathlib.Path(__file__).resolve().parent / "static"


@contextlib.asynccontextmanager
async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
    """Builds the shared ADK Runner and attaches dynamic A2A routes at startup."""
    from app.agent import app as adk_app
    from app.agent import root_agent

    if getattr(fastapi_app.state, "runner", None) is None:
        fastapi_app.state.runner = Runner(
            app=adk_app,
            session_service=services.get_session_service(),
            artifact_service=services.get_artifact_service(),
            auto_create_session=True,
        )
    fastapi_app.state.agent_app_name = adk_app.name
    if not getattr(fastapi_app.state, "a2a_routes_attached", False):
        await attach_a2a_routes(
            fastapi_app,
            agent=root_agent,
            runner=fastapi_app.state.runner,
            task_store=InMemoryTaskStore(),
            rpc_path=f"/a2a/{adk_app.name}",
        )
        fastapi_app.state.a2a_routes_attached = True
    yield


app: FastAPI = get_fast_api_app(
    agents_dir=AGENT_DIR,
    web=False,
    artifact_service_uri=services.ARTIFACT_SERVICE_URI,
    allow_origins=allow_origins,
    session_service_uri=services.SESSION_SERVICE_URI,
    otel_to_cloud=otel_to_cloud,
    lifespan=lifespan,
)
app.title = "ciudadano-voz-urbana"
app.description = (
    "API conversacional por voz en español (Gemini Live) para el Asistente "
    "Ciudadano de Voz Urbana 311 sobre Cloud Run All-in-One."
)

# Register Reasoning Engine adapter, Auth endpoints, and Gemini Live /ws endpoint.
attach_reasoning_engine_routes(app)
register_auth_routes(app)
register_live_ws_routes(app)

# Serve Vanilla JS + AudioWorklet SPA from /static and / with security headers.
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_voice_console() -> FileResponse:
    """Serves the Spanish 311 Voice Console SPA."""
    return FileResponse(
        path=str(STATIC_DIR / "index.html"),
        media_type="text/html; charset=utf-8",
        headers={
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        },
    )


# Outermost fail-closed ASGI middleware protecting /ws, /run_live, /apps/*, /api/reasoning_engine.
app.add_middleware(FailClosedAuthMiddleware)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
