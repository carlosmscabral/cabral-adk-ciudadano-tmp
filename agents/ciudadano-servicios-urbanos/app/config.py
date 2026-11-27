"""Runtime configuration loader for the ciudadano-servicios-urbanos ADK agent.

Reads environment variables lazily when called so importing this module
produces zero network or filesystem side effects. Decouples global Gemini
inference (`model_location`) from regional Agent Engine hosting (`runtime_location`).
"""
from __future__ import annotations

import dataclasses
import os


@dataclasses.dataclass(frozen=True)
class AgentSettings:
    """Holds explicit runtime settings with safe defaults for offline tests."""

    root_agent_name: str
    app_name: str
    model_name: str
    model_location: str
    runtime_location: str
    otel_capture_content: str


def load_settings() -> AgentSettings:
    """Loads environment configuration lazily at runtime."""
    runtime_location = (
        os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_LOCATION")
        or os.environ.get("GOOGLE_CLOUD_LOCATION")
        or "us-central1"
    )
    return AgentSettings(
        # Keep aligned with create_params.root_agent_name in agents-cli-manifest.yaml.
        root_agent_name=os.environ.get(
            "ADK_ROOT_AGENT_NAME", "ciudadano_servicios_urbanos_agent"
        ),
        # Keep equal to agent_directory ("app") so /apps/app, /a2a/app, and adk eval app match.
        app_name=os.environ.get("ADK_APP_NAME", "app"),
        # Real Vertex AI global publisher model ID (ADR-003 default for ciudadano-servicios-urbanos).
        model_name=os.environ.get("ADK_MODEL_NAME", "gemini-4-hydrogen"),
        # Routed to Gemini client_kwargs so regional VertexAiSessionService stays intact (HC-02 F14).
        model_location=os.environ.get("ADK_MODEL_LOCATION", "global"),
        runtime_location=runtime_location,
        otel_capture_content=os.environ.get(
            "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
            "SPAN_AND_EVENT",
        ),
    )
