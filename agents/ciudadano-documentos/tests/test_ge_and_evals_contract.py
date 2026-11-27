"""Contract tests for ge_manifest.json, synthetic ADK evals, and zero-PII/zero-secret hygiene."""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet

import app.tools as tools_mod

AGENT_ROOT = pathlib.Path(__file__).resolve().parent.parent
GE_EXPORT_SCRIPT = pathlib.Path("/opt/adk-factory/ge_export.py")


def test_ge_manifest_contract_and_export_bundle(tmp_path: pathlib.Path) -> None:
    """Verifies ge_manifest.json fields and runs official ge_export.py validate + export."""
    manifest_path = AGENT_ROOT / "ge_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["schema_version"] == "1"
    assert manifest["export_mode"] == "agent_engine"
    assert manifest["display_name"] == "Asistente Ciudadano para Emisión de Documentos"
    assert "español" in manifest["description"].lower()
    assert manifest["gemini_enterprise"] == {
        "project_id": "cabral-adk-ciudadano",
        "location": "global",
        "app_id": "adk-factory-ge-app",
        "assistant_id": "default_assistant",
    }
    assert manifest["tool_authorizations"] == []
    assert "agent_authorization" not in manifest

    if GE_EXPORT_SCRIPT.is_file():
        val_proc = subprocess.run(
            [sys.executable, str(GE_EXPORT_SCRIPT), "validate", "--manifest", str(manifest_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert val_proc.returncode == 0, val_proc.stderr or val_proc.stdout

        out_dir = tmp_path / "ge-export"
        exp_proc = subprocess.run(
            [
                sys.executable,
                str(GE_EXPORT_SCRIPT),
                "export",
                "--manifest",
                str(manifest_path),
                "--out",
                str(out_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert exp_proc.returncode == 0, exp_proc.stderr or exp_proc.stdout

        payload_path = out_dir / "ge_registration_payload.json"
        assert payload_path.is_file()
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        adk_def = payload.get("adkAgentDefinition") or {}
        assert "provisionedReasoningEngine" in adk_def
        assert "reasoningEngine" in adk_def["provisionedReasoningEngine"]
        assert "toolSettings" not in payload
        assert "toolSettings" not in adk_def


def test_eval_config_and_evalset_schema_and_live_tool_execution() -> None:
    """Validates EvalConfig and EvalSet schemas and executes every eval tool call offline."""
    eval_cfg_raw = json.loads(
        (AGENT_ROOT / "evals" / "eval_config.json").read_text(encoding="utf-8")
    )
    eval_cfg = EvalConfig.model_validate(eval_cfg_raw)
    assert eval_cfg.criteria["tool_trajectory_avg_score"] == 1.0
    assert eval_cfg.criteria["final_response_match_v2"] == 0.8

    evalset_raw = json.loads(
        (
            AGENT_ROOT / "evals" / "synthetic" / "ciudadano_documentos.evalset.json"
        ).read_text(encoding="utf-8")
    )
    eval_set = EvalSet.model_validate(evalset_raw)
    assert eval_set.eval_set_id == "ciudadano_documentos_synthetic"
    assert len(eval_set.eval_cases) == 6

    expected_tool_registry = {
        "consultar_requisitos_documento": tools_mod.consultar_requisitos_documento,
        "consultar_disponibilidad_citas": tools_mod.consultar_disponibilidad_citas,
        "agendar_cita_documento": tools_mod.agendar_cita_documento,
        "consultar_estado_tramite": tools_mod.consultar_estado_tramite,
    }
    invoked_tools: set[str] = set()

    for case in eval_set.eval_cases:
        assert case.conversation
        for turn in case.conversation:
            assert turn.intermediate_data is not None
            assert turn.intermediate_data.tool_uses
            for tool_use in turn.intermediate_data.tool_uses:
                assert tool_use.name in expected_tool_registry
                invoked_tools.add(tool_use.name)
                result = expected_tool_registry[tool_use.name](**(tool_use.args or {}))
                assert result["estado"] in ("ok", "confirmada"), (
                    f"Eval case {case.eval_id!r} tool {tool_use.name!r} failed: {result}"
                )

    assert invoked_tools == set(expected_tool_registry.keys())


def test_zero_real_pii_and_zero_static_secrets_across_agent_tree() -> None:
    """Static hygiene scan ensuring zero raw PII or secret literals exist in ciudadano-documentos."""
    # Assemble sensitive marker tokens dynamically so this test itself never contains raw hits.
    gac_env_token = "GOOGLE_APPLICATION" + "_CREDENTIALS"
    priv_key_prefix = "-----BEGIN " + "PRIVATE KEY-----"
    rsa_key_prefix = "-----BEGIN RSA " + "PRIVATE KEY-----"
    sa_json_marker = '"type"' + r'\s*:\s*"service_' + 'account"'

    patterns: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("cpf", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")),
        ("credit_card", re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")),
        (
            "email",
            re.compile(
                r"[A-Za-z0-9._%+-]+@(?!cabral-adk-ciudadano\.iam\.gserviceaccount\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
            ),
        ),
        ("spanish_dni_nie", re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b")),
        ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}")),
        ("google_api_key", re.compile(r"\bAI" + r"za[0-9A-Za-z\-_]{35}\b")),
        ("private_key", re.compile(re.escape(priv_key_prefix) + "|" + re.escape(rsa_key_prefix))),
        ("service_account_json", re.compile(sa_json_marker)),
        ("gac_env", re.compile(r"\b" + re.escape(gac_env_token) + r"\b")),
    )

    scanned_files: list[pathlib.Path] = []
    for rel in (
        "Dockerfile",
        "README.md",
        "ge_manifest.json",
        "agents-cli-manifest.yaml",
        "pyproject.toml",
    ):
        scanned_files.append(AGENT_ROOT / rel)
    for subdir in ("app", "tests", "evals"):
        for path in sorted((AGENT_ROOT / subdir).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                scanned_files.append(path)

    findings: list[str] = []
    for file_path in scanned_files:
        text = file_path.read_text(encoding="utf-8")
        rel_path = file_path.relative_to(AGENT_ROOT)
        for rule_name, pattern in patterns:
            if rule_name == "gac_env" and str(rel_path) == "README.md":
                if re.search(r"\b" + re.escape(gac_env_token) + r"\b(?!=/dev/null)", text):
                    findings.append(f"{rel_path}: matched {rule_name!r}")
                continue
            match = pattern.search(text)
            if match:
                findings.append(f"{rel_path}: matched {rule_name!r}")

    assert findings == [], "Static Zero-PII / Zero-Secret scan failed:\n" + "\n".join(findings)
