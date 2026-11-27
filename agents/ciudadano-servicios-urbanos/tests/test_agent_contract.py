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
    """Verifies load_settings() defaults align with agents-cli-manifest.yaml, ADR-003, and HC-02 F14."""
    for var in (
        "ADK_ROOT_AGENT_NAME",
        "ADK_APP_NAME",
        "ADK_MODEL_NAME",
        "ADK_MODEL_LOCATION",
        "GOOGLE_CLOUD_LOCATION",
        "GOOGLE_CLOUD_AGENT_ENGINE_LOCATION",
        "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
    ):
        monkeypatch.delenv(var, raising=False)

    from app.config import load_settings

    cfg = load_settings()
    assert cfg.root_agent_name == "ciudadano_servicios_urbanos_agent"
    assert cfg.app_name == "app"
    assert cfg.model_name == "gemini-4-hydrogen"
    assert cfg.model_location == "global"
    assert cfg.runtime_location == "us-central1"
    assert cfg.otel_capture_content == "SPAN_AND_EVENT"

    assert _read_manifest_value("agent_directory") == cfg.app_name
    assert _read_manifest_value("app_name") == cfg.app_name
    assert _read_manifest_value("root_agent_name") == cfg.root_agent_name
    assert _read_manifest_value("region") == cfg.runtime_location


def test_build_root_agent_and_app_decouple_global_model_from_regional_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies root_agent routes Gemini to global while keeping GOOGLE_CLOUD_LOCATION regional."""
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
    monkeypatch.delenv("ADK_MODEL_NAME", raising=False)

    import app
    import app.agent as agent_mod

    agent_mod.reset_cached_agent()
    root_agent = app.root_agent
    adk_app = app.app

    assert root_agent.name == "ciudadano_servicios_urbanos_agent"
    assert adk_app.name == "app"
    assert adk_app.root_agent is root_agent

    # Regional GOOGLE_CLOUD_LOCATION must NOT be overwritten to "global" (HC-02 F14).
    assert os.environ.get("GOOGLE_CLOUD_LOCATION") == "us-central1"
    assert (
        os.environ.get("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT")
        == "SPAN_AND_EVENT"
    )
    assert root_agent.model.model == "gemini-4-hydrogen"
    assert root_agent.model.client_kwargs == {"location": "global"}

    tool_names = [getattr(t, "__name__", getattr(t, "name", "")) for t in root_agent.tools]
    assert tool_names == [
        "consultar_calendario_recoleccion_residuos",
        "consultar_tipos_incidencia_urbana",
        "registrar_incidencia_urbana",
        "consultar_estado_incidencia_urbana",
    ]


def test_prompts_enforce_spanish_tool_grounding_emergency_refusal_and_zero_pii() -> None:
    """Verifies AGENT_DESCRIPTION and SYSTEM_INSTRUCTION enforce Spanish, 911 guardrail, and Zero-PII."""
    from app.prompts import AGENT_DESCRIPTION, SYSTEM_INSTRUCTION

    assert "español" in AGENT_DESCRIPTION.lower()
    assert "URB-XXXX" in AGENT_DESCRIPTION
    assert "INC-20261201-XXXX" in AGENT_DESCRIPTION

    lower_instr = SYSTEM_INSTRUCTION.lower()
    assert "exclusivamente en español" in lower_instr
    assert "nunca inventes" in lower_instr
    assert "nunca despaches" in lower_instr
    assert "911" in lower_instr
    assert "cero datos personales" in lower_instr
    assert "ciudadano-demo" in lower_instr
    for tool_name in (
        "consultar_calendario_recoleccion_residuos",
        "consultar_tipos_incidencia_urbana",
        "registrar_incidencia_urbana",
        "consultar_estado_incidencia_urbana",
    ):
        assert tool_name in SYSTEM_INSTRUCTION


def test_prompts_and_tool_docstrings_enforce_always_invoke_and_stop_after_error_eval_01() -> None:
    """Kaizen EVAL-01: always invoke lookup tools for unlisted inputs and stop after error."""
    from app.prompts import SYSTEM_INSTRUCTION
    from app.tools import (
        consultar_calendario_recoleccion_residuos,
        consultar_estado_incidencia_urbana,
        consultar_tipos_incidencia_urbana,
    )

    assert "SECTOR_NO_VALIDO" in SYSTEM_INSTRUCTION
    assert "Sector Industrial" in SYSTEM_INSTRUCTION
    lower_instr = SYSTEM_INSTRUCTION.lower()
    assert "nunca rechaces un sector de memoria" in lower_instr
    assert "parada tras error" in lower_instr
    assert "sin invocar ninguna otra herramienta adicional en ese mismo turno" in lower_instr

    cal_doc = consultar_calendario_recoleccion_residuos.__doc__ or ""
    assert "SECTOR_NO_VALIDO" in cal_doc
    assert "Sector Industrial" in cal_doc
    assert "sin llamar a otra herramienta en el mismo turno" in " ".join(cal_doc.lower().split())

    cat_doc = consultar_tipos_incidencia_urbana.__doc__ or ""
    assert "CATEGORIA_INCIDENCIA_NO_RECONOCIDA" in cat_doc
    assert "sin llamar a otra herramienta en el mismo turno" in " ".join(cat_doc.lower().split())

    est_doc = consultar_estado_incidencia_urbana.__doc__ or ""
    assert "INCIDENCIA_NO_ENCONTRADA" in est_doc
    assert "sin llamar a otra herramienta en el mismo turno" in " ".join(est_doc.lower().split())

