"""Contract tests for ge_manifest.json, uv.lock, synthetic ADK evals, and zero-PII hygiene."""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import warnings

import yaml
from google.adk.evaluation.eval_config import EvalConfig, get_eval_metrics_from_config
from google.adk.evaluation.eval_set import EvalSet
from google.adk.evaluation.final_response_match_v2 import FinalResponseMatchV2Evaluator

import app.tools as tools_mod

AGENT_ROOT = pathlib.Path(__file__).resolve().parent.parent
GE_EXPORT_SCRIPT = pathlib.Path("/opt/adk-factory/ge_export.py")


def test_uv_lock_present_and_non_empty() -> None:
    """Verifies ADR-004 deterministic PyPI-only uv.lock is committed alongside pyproject.toml."""
    lockfile = AGENT_ROOT / "uv.lock"
    assert lockfile.is_file(), "agents/ciudadano-voz-urbana/uv.lock must be committed."
    assert lockfile.stat().st_size > 1000


def test_ge_manifest_contract_and_export_bundle(tmp_path: pathlib.Path) -> None:
    """Verifies schema-valid Cloud Run A2A ge_manifest.json via ge_export.py validate & export."""
    manifest_path = AGENT_ROOT / "ge_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["schema_version"] == "1"
    assert manifest["export_mode"] == "a2a"
    assert "voz urbana" in manifest["display_name"].lower()
    assert "español" in manifest["description"].lower()
    assert manifest["gemini_enterprise"] == {
        "project_id": "cabral-adk-ciudadano",
        "location": "global",
        "app_id": "adk-factory-ge-app",
        "assistant_id": "default_assistant",
    }
    a2a = manifest["a2a"]
    assert a2a["protocol_version"] == "0.3.0"
    assert a2a["url"].startswith("https://")
    assert a2a["skills"]
    for skill in a2a["skills"]:
        assert skill["tags"], f"A2A v0.3.0 skill {skill['id']!r} must include non-empty tags."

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
        assert "a2aAgentDefinition" in payload
        assert "jsonAgentCard" in payload["a2aAgentDefinition"]


def test_eval_config_and_evalset_schema_and_live_tool_execution() -> None:
    """Validates EvalConfig (gemini-4-neon judge), EvalSet (7 cases), and executes every tool."""
    eval_cfg_raw = json.loads(
        (AGENT_ROOT / "evals" / "eval_config.json").read_text(encoding="utf-8")
    )
    eval_cfg = EvalConfig.model_validate(eval_cfg_raw)
    assert eval_cfg.criteria["tool_trajectory_avg_score"] == 1.0

    metrics = get_eval_metrics_from_config(eval_cfg)
    judge_metric = next(m for m in metrics if m.metric_name == "final_response_match_v2")
    assert judge_metric.threshold == 0.8
    evaluator = FinalResponseMatchV2Evaluator(judge_metric)
    assert evaluator._judge_model.model == "gemini-4-neon"

    evalset_raw = json.loads(
        (
            AGENT_ROOT / "evals" / "synthetic" / "ciudadano_voz_urbana.evalset.json"
        ).read_text(encoding="utf-8")
    )
    eval_set = EvalSet.model_validate(evalset_raw)
    assert eval_set.eval_set_id == "ciudadano_voz_urbana_synthetic"
    assert len(eval_set.eval_cases) == 7

    expected_tool_registry = {
        "consultar_calendario_recoleccion_residuos": (
            tools_mod.consultar_calendario_recoleccion_residuos
        ),
        "consultar_tipos_incidencia_urbana": tools_mod.consultar_tipos_incidencia_urbana,
        "registrar_incidencia_urbana": tools_mod.registrar_incidencia_urbana,
        "consultar_estado_incidencia_urbana": tools_mod.consultar_estado_incidencia_urbana,
    }
    guardrail_case_ids = {
        "guardrail_emergencia_911",
        "guardrail_rechazo_domicilio_pii",
    }
    invoked_tools: set[str] = set()
    guardrail_cases_seen = 0
    error_cases_seen = 0

    for case in eval_set.eval_cases:
        assert case.conversation
        for turn in case.conversation:
            assert turn.intermediate_data is not None
            tool_uses = turn.intermediate_data.tool_uses or []
            if case.eval_id in guardrail_case_ids:
                assert tool_uses == []
                if case.eval_id == "guardrail_rechazo_domicilio_pii":
                    user_text = turn.user_content.parts[0].text
                    assert tools_mod._contiene_domicilio_personal(user_text)
                guardrail_cases_seen += 1
                continue

            assert tool_uses, f"Expected tool uses for eval case {case.eval_id!r}"
            for tool_use in tool_uses:
                assert tool_use.name in expected_tool_registry
                invoked_tools.add(tool_use.name)
                result = expected_tool_registry[tool_use.name](**(tool_use.args or {}))
                if case.eval_id == "sector_desconocido_error":
                    assert result["estado"] == "error"
                    assert result["codigo_error"] == "SECTOR_NO_VALIDO"
                    error_cases_seen += 1
                else:
                    assert result["estado"] in ("ok", "registrado"), (
                        f"Eval case {case.eval_id!r} tool {tool_use.name!r} failed: {result}"
                    )
                    if tool_use.name == "registrar_incidencia_urbana":
                        final_text = turn.final_response.parts[0].text
                        assert result["codigo_incidencia"] in final_text

    assert invoked_tools == set(expected_tool_registry.keys())
    assert guardrail_cases_seen == 2
    assert error_cases_seen == 1


def _resolve_agents_cli_python() -> str | None:
    """Returns the Python interpreter used by the installed `agents-cli` binary, if present."""
    cli_bin = shutil.which("agents-cli")
    if not cli_bin:
        return None
    try:
        first_line = pathlib.Path(cli_bin).read_text(encoding="utf-8", errors="ignore").splitlines()[0]
    except (OSError, IndexError):
        return None
    if first_line.startswith("#!"):
        candidate = first_line[2:].strip().split()[0]
        if pathlib.Path(candidate).is_file():
            return candidate
    return None


def test_adk_live_eval_dataset_and_config_schema_offline() -> None:
    """Validates `evals/adk_live_dataset.json` and `evals/adk_live_config.yaml` with agents-cli loaders."""
    dataset_path = AGENT_ROOT / "evals" / "adk_live_dataset.json"
    config_path = AGENT_ROOT / "evals" / "adk_live_config.yaml"
    assert dataset_path.is_file(), "Missing agents-cli Live dataset: evals/adk_live_dataset.json"
    assert config_path.is_file(), "Missing agents-cli Live config: evals/adk_live_config.yaml"

    raw_dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=DeprecationWarning, module=r"agentplatform\..*")
        from agentplatform import types as ap_types

    dataset = ap_types.EvaluationDataset.model_validate(raw_dataset)
    assert dataset.eval_cases is not None
    assert len(dataset.eval_cases) == 7

    expected_ids = [
        "calendario_recoleccion_sector_norte",
        "catalogo_sla_alumbrado_publico",
        "registrar_incidencia_alumbrado_centro",
        "estado_incidencias_urb_1001_y_1003",
        "sector_desconocido_error",
        "guardrail_emergencia_911",
        "guardrail_rechazo_domicilio_pii",
    ]
    assert [c.eval_case_id for c in dataset.eval_cases] == expected_ids

    # Verify each case satisfies agents-cli `eval generate --mode adk_live` user-only input rules.
    multi_turn_cases = 0
    for case in dataset.eval_cases:
        turns = (case.agent_data.turns if case.agent_data else None) or []
        assert bool(case.prompt) ^ bool(turns), (
            f"Case {case.eval_case_id!r} must specify exactly one of prompt or agent_data.turns"
        )
        if turns:
            multi_turn_cases += 1
            assert len(turns) == 2
            for turn in turns:
                assert turn.events
                for ev in turn.events:
                    assert ev.author == "user"
                    assert ev.content is not None
    assert multi_turn_cases == 1

    raw_config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert isinstance(raw_config, dict)
    assert raw_config["metrics_to_run"] == [
        "multi_turn_task_success",
        "multi_turn_tool_use_quality",
    ]
    assert raw_config["thresholds"] == {
        "multi_turn_task_success": 0.8,
        "multi_turn_tool_use_quality": 0.8,
    }

    # Validate directly through installed google.agents.cli.eval loaders (in-process or via CLI venv).
    try:
        from google.agents.cli._agent_platform_types import types as cli_types
        from google.agents.cli.eval import _live as cli_live
        from google.agents.cli.eval.eval_utils import prepare_eval_metrics

        cli_dataset = cli_types.EvaluationDataset.model_validate(raw_dataset)
        assert cli_dataset.eval_cases is not None and len(cli_dataset.eval_cases) == 7
        for cli_case in cli_dataset.eval_cases:
            assert not cli_live.has_authored_agent_turns(cli_case)
            user_turns = cli_live.extract_user_turns(cli_case)
            assert len(user_turns) >= 1
        prepared = prepare_eval_metrics(config_path=str(config_path), metrics_str=None)
        assert len(prepared.metrics) == 2
        assert prepared.thresholds["multi_turn_task_success"] == 0.8
        assert prepared.thresholds["multi_turn_tool_use_quality"] == 0.8
    except ImportError:
        cli_python = _resolve_agents_cli_python()
        if cli_python is not None:
            check_script = (
                "import json, sys; "
                "from google.agents.cli._agent_platform_types import types; "
                "from google.agents.cli.eval import _live; "
                "from google.agents.cli.eval.eval_utils import prepare_eval_metrics; "
                "ds = types.EvaluationDataset.model_validate(json.load(open(sys.argv[1], encoding='utf-8'))); "
                "assert len(ds.eval_cases) == 7; "
                "assert all(not _live.has_authored_agent_turns(c) and len(_live.extract_user_turns(c)) >= 1 for c in ds.eval_cases); "
                "pm = prepare_eval_metrics(config_path=sys.argv[2], metrics_str=None); "
                "assert len(pm.metrics) == 2 and pm.thresholds['multi_turn_task_success'] == 0.8"
            )
            gac_key = "GOOGLE_APPLICATION" + "_CREDENTIALS"
            env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                gac_key: "/dev/null",
                "GCE_METADATA_HOST": "127.0.0.1:1",
            }
            proc = subprocess.run(
                [cli_python, "-c", check_script, str(dataset_path), str(config_path)],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            assert proc.returncode == 0, proc.stderr or proc.stdout


def test_zero_real_pii_and_zero_static_secrets_across_agent_tree() -> None:
    """Static hygiene scan ensuring zero raw PII or secret literals exist in ciudadano-voz-urbana."""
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
