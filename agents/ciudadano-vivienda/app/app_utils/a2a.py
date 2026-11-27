"""Dynamic A2A (Agent2Agent) route registration for the FastAPI serving entrypoint.

Mounts the dynamically generated AgentCard well-known URI and JSON-RPC endpoint
alongside ADK HTTP routes so the container needs no static agent.json file.
"""
from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from a2a.server.tasks import TaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentExtension, AgentInterface
from a2a.utils.constants import AGENT_CARD_WELL_KNOWN_PATH
from google.adk.a2a.executor.a2a_agent_executor import A2aAgentExecutor
from google.adk.a2a.utils.agent_card_builder import AgentCardBuilder

if TYPE_CHECKING:
    from fastapi import FastAPI
    from google.adk.agents import BaseAgent
    from google.adk.runners import Runner

# Extension URI advertised on the A2A card for the ADK agent executor contract.
_ADK_AGENT_EXECUTOR_EXTENSION_URI = (
    "https://google.github.io/adk-docs/a2a/a2a-extension/"
)

_DEFAULT_LOCAL_APP_URL = "http://0.0.0.0:8000"
_REASONING_ENGINE_RESOURCE_RE = re.compile(
    r"^projects/(?P<project>[a-z0-9-]+)/locations/(?P<location>[a-z0-9-]+)/reasoningEngines/(?P<engine_id>[A-Za-z0-9-]+)$"
)
_SAFE_GCP_TOKEN_RE = re.compile(r"^[a-z0-9-]+$")
_SAFE_ENGINE_ID_RE = re.compile(r"^[A-Za-z0-9-]+$")


def sanitize_app_url(raw_url: str) -> str:
    """Validates and normalizes APP_URL before advertising it on the dynamic AgentCard."""
    if not isinstance(raw_url, str):
        raise ValueError("APP_URL debe ser una cadena de texto HTTP o HTTPS válida.")
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("APP_URL no puede estar vacío.")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        raise ValueError("APP_URL contiene caracteres de control no permitidos.")
    if any(ch.isspace() for ch in cleaned) or "\\" in cleaned:
        raise ValueError("APP_URL no debe contener espacios internos ni barras invertidas.")
    if "?" in cleaned or "#" in cleaned:
        raise ValueError("APP_URL no debe incluir parámetros de consulta ni fragmentos.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(
            f"APP_URL debe utilizar el esquema http o https, recibido: {parsed.scheme!r}."
        )
    if not parsed.hostname:
        raise ValueError("APP_URL debe incluir un nombre de host válido.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("APP_URL no debe contener credenciales embebidas.")
    if parsed.params or parsed.query or parsed.fragment:
        raise ValueError("APP_URL no debe incluir parámetros, query ni fragmentos.")

    # Triggers ValueError if an out-of-range or non-numeric port was provided.
    _ = parsed.port

    clean_path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{clean_path}"


def _discover_agent_engine_app_url() -> str | None:
    """Derives the Vertex AI Agent Engine HTTPS endpoint from runtime env vars when present."""
    raw_engine_id = (
        os.getenv("GOOGLE_CLOUD_AGENT_ENGINE_ID")
        or os.getenv("VERTEX_AI_REASONING_ENGINE_ID")
        or ""
    ).strip()
    if not raw_engine_id:
        return None

    full_match = _REASONING_ENGINE_RESOURCE_RE.match(raw_engine_id)
    if full_match:
        project = full_match.group("project")
        location = full_match.group("location")
        engine_id = full_match.group("engine_id")
    else:
        project = (
            os.getenv("GOOGLE_CLOUD_PROJECT")
            or os.getenv("CLOUD_ML_PROJECT_ID")
            or os.getenv("GCP_PROJECT")
            or ""
        ).strip()
        location = (
            os.getenv("GOOGLE_CLOUD_LOCATION")
            or os.getenv("CLOUD_ML_REGION")
            or ""
        ).strip()
        engine_id = raw_engine_id
        if not (
            project
            and location
            and _SAFE_GCP_TOKEN_RE.match(project)
            and _SAFE_GCP_TOKEN_RE.match(location)
            and _SAFE_ENGINE_ID_RE.match(engine_id)
        ):
            return None

    discovered = (
        f"https://{location}-aiplatform.googleapis.com/reasoningEngines/v1/"
        f"projects/{project}/locations/{location}/reasoningEngines/{engine_id}"
    )
    return sanitize_app_url(discovered)


def resolve_app_url(app_url: str | None = None) -> str:
    """Resolves and sanitizes APP_URL with Vertex AI Agent Engine self-discovery fallback."""
    if app_url is not None:
        return sanitize_app_url(app_url)

    env_app_url = os.getenv("APP_URL")
    if env_app_url is not None and env_app_url != "":
        return sanitize_app_url(env_app_url)

    discovered = _discover_agent_engine_app_url()
    if discovered is not None:
        return discovered

    return sanitize_app_url(_DEFAULT_LOCAL_APP_URL)


def _add_v0_3_compat_interface(card: AgentCard) -> AgentCard:
    """Appends a JSON-RPC v0.3 interface entry so Gemini Enterprise validators accept the card."""
    if card.supported_interfaces and not any(
        i.protocol_binding == "JSONRPC" and i.protocol_version == "0.3"
        for i in card.supported_interfaces
    ):
        card.supported_interfaces.append(
            AgentInterface(
                protocol_binding="JSONRPC",
                protocol_version="0.3",
                url=card.supported_interfaces[0].url,
            )
        )
    return card


def _default_capabilities() -> AgentCapabilities:
    """Builds the default A2A streaming and ADK executor capabilities."""
    return AgentCapabilities(
        streaming=True,
        extensions=[
            AgentExtension(
                uri=_ADK_AGENT_EXECUTOR_EXTENSION_URI,
                description="Capacidad de ejecución nativa del agente ADK.",
            ),
        ],
    )


async def attach_a2a_routes(
    app: FastAPI,
    *,
    agent: BaseAgent,
    runner: Runner,
    task_store: TaskStore,
    rpc_path: str,
    capabilities: AgentCapabilities | None = None,
    agent_version: str | None = None,
    app_url: str | None = None,
) -> None:
    """Builds a dynamic AgentCard from agent and registers A2A routes under rpc_path.

    Set APP_URL in Cloud Run / Agent Engine deployments or rely on Vertex AI Agent Engine
    runtime self-discovery so the served AgentCard advertises the real HTTPS URL instead
    of localhost.
    """
    resolved_app_url = resolve_app_url(app_url)
    resolved_agent_version = agent_version or os.getenv("AGENT_VERSION", "0.1.0")
    resolved_capabilities = capabilities or _default_capabilities()

    agent_card = await AgentCardBuilder(
        agent=agent,
        capabilities=resolved_capabilities,
        rpc_url=f"{resolved_app_url}{rpc_path}",
        agent_version=resolved_agent_version,
    ).build()

    agent_card = _add_v0_3_compat_interface(agent_card)

    request_handler = DefaultRequestHandler(
        agent_executor=A2aAgentExecutor(runner=runner, force_new_version=True),
        task_store=task_store,
        agent_card=agent_card,
    )

    add_a2a_routes_to_fastapi(
        app,
        agent_card_routes=create_agent_card_routes(
            agent_card,
            card_url=f"{rpc_path}{AGENT_CARD_WELL_KNOWN_PATH}",
        ),
        jsonrpc_routes=create_jsonrpc_routes(
            request_handler,
            rpc_url=rpc_path,
            enable_v0_3_compat=True,
        ),
    )
