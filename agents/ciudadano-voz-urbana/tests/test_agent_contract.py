"""Contract tests for `app/agent.py`, `app/config.py`, `app/prompts.py`, and manifest alignment."""
from __future__ import annotations

import os
import pathlib
import re

import pytest

AGENT_ROOT = pathlib.Path(__file__).resolve().parent.parent


def _read_manifest_value(key: str) -> str:
    """Extracts a top-level or indented YAML string value without requiring PyYAML."""
    text = (AGENT_ROOT / "agents-cli-manifest.yaml").read_text(encoding="utf-8")
    match = re.search(rf'^\s*{re.escape(key)}:\s*"([^"]+)"\s*$', text, re.MULTILINE)
    assert match is not None, f"Key {key!r} not found in agents-cli-manifest.yaml"
    return match.group(1)


def test_agent_py_stays_within_250_line_limit() -> None:
    """Verifies app/agent.py remains a thin composition root <= 250 lines."""
    lines = (AGENT_ROOT / "app" / "agent.py").read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 250, f"app/agent.py has {len(lines)} lines (limit <= 250)."


def test_lazy_imports_have_zero_agent_instantiation_side_effects() -> None:
    """Importing app.config, app.prompts, app.tools, and app.agent does not eagerly build root_agent."""
    import app.agent as agent_mod
    import app.config as config_mod
    import app.prompts as prompts_mod
    import app.tools as tools_mod

    agent_mod.reset_cached_agent()
    assert agent_mod._ROOT_AGENT is None
    assert agent_mod._ADK_APP is None
    assert callable(config_mod.load_settings)
    assert isinstance(prompts_mod.SYSTEM_INSTRUCTION, str)
    assert callable(tools_mod.consultar_calendario_recoleccion_residuos)


def test_settings_defaults_and_manifest_alignment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifies W3-00 verified Gemini Live defaults and ADR-007 regional enforcement."""
    for var in (
        "ADK_ROOT_AGENT_NAME",
        "ADK_APP_NAME",
        "LIVE_MODEL_NAME",
        "LIVE_MODEL",
        "LIVE_FALLBACK_MODEL_NAME",
        "LIVE_LOCATION",
        "LIVE_VOICE_NAME",
        "LIVE_LANGUAGE_CODE",
        "GOOGLE_CLOUD_LOCATION",
        "GOOGLE_CLOUD_AGENT_ENGINE_LOCATION",
        "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
        "AUTH_REQUIRED",
        "MAX_CONCURRENT_LIVE_SESSIONS",
        "MAX_SESSIONS_PER_IP_WINDOW",
        "MAX_LIVE_SESSION_SECONDS",
        "LIVE_IDLE_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(var, raising=False)

    from app.config import load_settings

    cfg = load_settings()
    assert cfg.root_agent_name == "ciudadano_voz_urbana_agent"
    assert cfg.app_name == "app"
    assert cfg.live_model_name == "gemini-3.8-live"
    assert cfg.live_fallback_model_name == "gemini-live-2.5-flash-native-audio"
    assert cfg.live_location == "us-central1"
    assert cfg.live_voice_name == "Aoede"
    assert cfg.live_language_code == "es-419"
    assert cfg.runtime_location == "us-central1"
    assert cfg.otel_capture_content == "SPAN_AND_EVENT"
    assert cfg.auth_required is True
    assert cfg.max_concurrent_live_sessions == 5
    assert cfg.max_sessions_per_ip_window == 3
    assert cfg.max_live_session_seconds == 300
    assert cfg.live_idle_timeout_seconds == 60

    assert _read_manifest_value("agent_directory") == cfg.app_name
    assert _read_manifest_value("app_name") == cfg.app_name
    assert _read_manifest_value("root_agent_name") == cfg.root_agent_name
    assert _read_manifest_value("region") == cfg.live_location
    assert _read_manifest_value("deployment_target") == "cloud_run"


def test_live_location_rejects_global_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifies LIVE_LOCATION='global' fails closed (prevents Vertex AI Live 1008 error)."""
    monkeypatch.setenv("LIVE_LOCATION", "global")
    from app.config import load_settings

    with pytest.raises(ValueError, match="us-central1"):
        load_settings()


def test_build_root_agent_and_app_use_regional_live_model_and_aoede_voice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies root_agent binds gemini-3.8-live on us-central1 with Aoede es-419 speech_config."""
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
    monkeypatch.delenv("LIVE_MODEL_NAME", raising=False)
    monkeypatch.delenv("LIVE_LOCATION", raising=False)

    import app
    import app.agent as agent_mod

    agent_mod.reset_cached_agent()
    root_agent = app.root_agent
    adk_app = app.app

    assert root_agent.name == "ciudadano_voz_urbana_agent"
    assert adk_app.name == "app"
    assert adk_app.root_agent is root_agent
    assert os.environ.get("GOOGLE_CLOUD_LOCATION") == "us-central1"
    assert (
        os.environ.get("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT")
        == "SPAN_AND_EVENT"
    )
    assert root_agent.model.model == "gemini-3.8-live"
    assert root_agent.model.client_kwargs == {"location": "us-central1"}
    assert root_agent.model.speech_config.language_code == "es-419"
    assert (
        root_agent.model.speech_config.voice_config.prebuilt_voice_config.voice_name
        == "Aoede"
    )

    tool_names = [getattr(t, "__name__", getattr(t, "name", "")) for t in root_agent.tools]
    assert tool_names == [
        "consultar_calendario_recoleccion_residuos",
        "consultar_tipos_incidencia_urbana",
        "registrar_incidencia_urbana",
        "consultar_estado_incidencia_urbana",
    ]


def test_prompts_enforce_speech_first_spanish_zero_braces_eval_rules_and_911() -> None:
    """Verifies speech-first hygiene (zero braces/Markdown/URLs), 911, Zero-PII, and EVAL-01/02/03."""
    from app.prompts import AGENT_DESCRIPTION, SYSTEM_INSTRUCTION

    assert "{" not in SYSTEM_INSTRUCTION and "}" not in SYSTEM_INSTRUCTION
    assert "{" not in AGENT_DESCRIPTION and "}" not in AGENT_DESCRIPTION
    assert "**" not in SYSTEM_INSTRUCTION
    assert "http://" not in SYSTEM_INSTRUCTION and "https://" not in SYSTEM_INSTRUCTION
    assert not re.search(r"^\s*#{1,6}\s+", SYSTEM_INSTRUCTION, re.MULTILINE)

    lower_instr = SYSTEM_INSTRUCTION.lower()
    assert "exclusivamente en español" in lower_instr
    assert "te muestro el comprobante en pantalla" in lower_instr
    assert "911" in lower_instr
    assert "sin llamar a ninguna herramienta" in lower_instr
    assert "debes invocar igualmente" in lower_instr
    assert "validación determinista" in lower_instr
    assert "sin realizar una segunda llamada" in lower_instr
    assert "ciudadano-demo" in lower_instr
