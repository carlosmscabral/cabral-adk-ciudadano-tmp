"""Thin ADK composition root lazily exporting root_agent and app (<= 250 lines).

Configures the Vertex AI Gemini Live model (`gemini-3.8-live` on regional
`us-central1`, voice `Aoede` / `es-419`) with 4 pure deterministic Spanish 311
tools and zero import-time SDK or network side effects (ADR-007 / ADR-014).
"""
from __future__ import annotations

import os
from typing import Any

from .config import load_settings
from .prompts import AGENT_DESCRIPTION, SYSTEM_INSTRUCTION
from .tools import (
    consultar_calendario_recoleccion_residuos,
    consultar_estado_incidencia_urbana,
    consultar_tipos_incidencia_urbana,
    registrar_incidencia_urbana,
)

_ROOT_AGENT: Any | None = None
_ADK_APP: Any | None = None


def build_root_agent() -> Any:
    """Applies runtime configuration and constructs the Gemini Live ADK root Agent."""
    cfg = load_settings()
    # Keep GOOGLE_CLOUD_LOCATION regional (us-central1) for both Live API and sessions.
    os.environ.setdefault("GOOGLE_CLOUD_LOCATION", cfg.runtime_location)
    os.environ.setdefault(
        "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
        cfg.otel_capture_content,
    )

    from google.adk.agents import Agent  # type: ignore[import-not-found]
    from google.adk.models import Gemini  # type: ignore[import-not-found]
    from google.genai import types  # type: ignore[import-not-found]

    use_api_key = bool(
        os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    )
    use_vertex = (
        os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower()
        in ("1", "true", "yes")
    )
    # Vertex AI Gemini Live requires a regional location (us-central1); never global (ADR-007).
    client_kwargs: dict[str, Any] | None = (
        {"location": cfg.live_location} if (use_vertex or not use_api_key) else None
    )

    speech_config = types.SpeechConfig(
        voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                voice_name=cfg.live_voice_name
            )
        ),
        language_code=cfg.live_language_code,
    )

    return Agent(
        name=cfg.root_agent_name,
        description=AGENT_DESCRIPTION,
        model=Gemini(
            model=cfg.live_model_name,
            client_kwargs=client_kwargs,
            speech_config=speech_config,
            retry_options=types.HttpRetryOptions(attempts=3),
        ),
        instruction=SYSTEM_INSTRUCTION,
        tools=[
            consultar_calendario_recoleccion_residuos,
            consultar_tipos_incidencia_urbana,
            registrar_incidencia_urbana,
            consultar_estado_incidencia_urbana,
        ],
    )


def build_app(root_agent: Any | None = None) -> Any:
    """Wraps root_agent in an ADK App whose name matches the agent directory."""
    cfg = load_settings()
    resolved_agent = root_agent if root_agent is not None else build_root_agent()

    from google.adk.apps import App  # type: ignore[import-not-found]

    return App(
        root_agent=resolved_agent,
        name=cfg.app_name,
    )


def reset_cached_agent() -> None:
    """Clears cached lazy singletons for deterministic unit test isolation."""
    global _ROOT_AGENT, _ADK_APP
    _ROOT_AGENT = None
    _ADK_APP = None


def __getattr__(name: str) -> Any:
    """Constructs root_agent and app on first access to prevent import-time SDK side effects."""
    global _ROOT_AGENT, _ADK_APP
    if name == "root_agent":
        if _ROOT_AGENT is None:
            _ROOT_AGENT = build_root_agent()
        return _ROOT_AGENT
    if name == "app":
        if _ADK_APP is None:
            if _ROOT_AGENT is None:
                _ROOT_AGENT = build_root_agent()
            _ADK_APP = build_app(_ROOT_AGENT)
        return _ADK_APP
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
