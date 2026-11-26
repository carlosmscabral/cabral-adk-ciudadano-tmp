"""Live monorepo contract checks and unit tests for `scripts/validate_monorepo.py`."""
from __future__ import annotations

import json
import os
import pathlib
from typing import Any

import pytest

from scripts.validate_monorepo import (
    AI_INSTRUCTION_FILES,
    DEFAULT_GE_EXPORT_SCRIPT,
    MAX_AGENT_PY_LINES,
    NESTED_VALIDATE_ENV,
    discover_agent_targets,
    main,
    validate_ai_instruction_parity,
    validate_dockerfile,
    validate_ge_manifest,
    validate_monorepo,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

COMPLIANT_DOCKERFILE = """\
FROM python:3.12-slim-bookworm
WORKDIR /code
COPY pyproject.toml agents-cli-manifest.yaml ge_manifest.json ./
COPY app/ ./app/
RUN useradd --uid 1000 --create-home appuser
USER appuser
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.fast_api_app:app --host 0.0.0.0 --port ${PORT:-8080}"]
"""

COMPLIANT_GE_MANIFEST: dict[str, Any] = {
    "schema_version": "1",
    "export_mode": "agent_engine",
    "display_name": "Synthetic Test ADK Agent",
    "description": "Synthetic offline test agent for multi-agent monorepo L1 validation.",
    "gemini_enterprise": {
        "project_id": "cabral-adk-ciudadano",
        "location": "global",
        "app_id": "adk-factory-ge-app",
        "assistant_id": "default_assistant",
    },
    "agent_engine": {
        "reasoning_engine_resource": (
            "projects/cabral-adk-ciudadano/locations/us-central1/"
            "reasoningEngines/0000000000000000000"
        )
    },
    "tool_authorizations": [],
}

COMPLIANT_A2A_MANIFEST: dict[str, Any] = {
    "schema_version": "1",
    "export_mode": "a2a",
    "display_name": "Synthetic A2A ADK Agent",
    "description": "Synthetic offline A2A test agent manifest for validation tests.",
    "gemini_enterprise": {
        "project_id": "cabral-adk-ciudadano",
        "location": "global",
        "app_id": "adk-factory-ge-app",
        "assistant_id": "default_assistant",
    },
    "a2a": {
        "url": "https://example.invalid/a2a/app",
        "protocol_version": "0.3.0",
        "version": "0.1.0",
        "streaming": True,
        "default_input_modes": ["text/plain"],
        "default_output_modes": ["text/plain"],
        "skills": [
            {
                "id": "synthetic-check",
                "name": "Synthetic Check",
                "description": "Deterministic synthetic skill.",
                "tags": ["synthetic"],
            }
        ],
    },
    "tool_authorizations": [],
}


def _write_agent_layout(
    base_dir: pathlib.Path,
    *,
    token: str = "root",
    agent_py_lines: int = 10,
    dockerfile_content: str = COMPLIANT_DOCKERFILE,
    ge_manifest: dict[str, Any] | None = None,
    test_should_pass: bool = True,
    include_tests: bool = True,
) -> None:
    """Creates a synthetic ADR-014 ADK agent layout under `base_dir`."""
    (base_dir / "app" / "app_utils").mkdir(parents=True, exist_ok=True)
    (base_dir / "tests").mkdir(parents=True, exist_ok=True)
    (base_dir / "evals" / "synthetic").mkdir(parents=True, exist_ok=True)

    (base_dir / "app" / "__init__.py").write_text("", encoding="utf-8")
    (base_dir / "app" / "app_utils" / "__init__.py").write_text("", encoding="utf-8")
    (base_dir / "app" / "config.py").write_text(
        f'AGENT_TOKEN = "{token}"\n', encoding="utf-8"
    )
    (base_dir / "app" / "prompts.py").write_text(
        'SYSTEM_INSTRUCTION = "Synthetic agent instruction."\n', encoding="utf-8"
    )
    (base_dir / "app" / "tools.py").write_text(
        f'def whoami() -> str:\n    return "{token}"\n', encoding="utf-8"
    )
    (base_dir / "app" / "fast_api_app.py").write_text(
        "app = object()\n", encoding="utf-8"
    )

    body_lines = [
        "from __future__ import annotations",
        "from .tools import whoami",
        "root_agent = whoami",
        "app = whoami",
    ]
    while len(body_lines) < agent_py_lines:
        body_lines.append("# padding line")
    (base_dir / "app" / "agent.py").write_text(
        "\n".join(body_lines[:agent_py_lines]) + "\n", encoding="utf-8"
    )

    (base_dir / "pyproject.toml").write_text(
        '[project]\nname = "synthetic-agent"\nversion = "0.1.0"\n'
        '[tool.pytest.ini_options]\npythonpath = "."\ntestpaths = ["tests"]\n',
        encoding="utf-8",
    )
    (base_dir / "agents-cli-manifest.yaml").write_text(
        'name: "synthetic-agent"\nagent_directory: "app"\nbase_template: "adk_python"\n',
        encoding="utf-8",
    )
    (base_dir / "Dockerfile").write_text(dockerfile_content, encoding="utf-8")
    manifest_payload = ge_manifest if ge_manifest is not None else COMPLIANT_GE_MANIFEST
    (base_dir / "ge_manifest.json").write_text(
        json.dumps(manifest_payload, indent=2) + "\n", encoding="utf-8"
    )
    (base_dir / "evals" / "eval_config.json").write_text("{}\n", encoding="utf-8")

    if include_tests:
        assertion = f'assert whoami() == "{token}"' if test_should_pass else "assert False"
        (base_dir / "tests" / "test_synthetic.py").write_text(
            f"from app.tools import whoami\n\ndef test_agent_identity() -> None:\n    {assertion}\n",
            encoding="utf-8",
        )


def _create_synthetic_monorepo(
    tmp_path: pathlib.Path,
    *,
    agent_slugs: tuple[str, ...] = ("alpha-agent",),
) -> pathlib.Path:
    """Creates a compliant synthetic monorepo with root scaffold and optional `agents/<slug>/`."""
    _write_agent_layout(tmp_path, token="root")
    shared_ai_doc = "# Shared AI Instructions\n"
    for filename in AI_INSTRUCTION_FILES:
        (tmp_path / filename).write_text(shared_ai_doc, encoding="utf-8")

    agents_dir = tmp_path / "agents"
    agents_dir.mkdir(exist_ok=True)
    (agents_dir / "README.md").write_text("# Agents\n", encoding="utf-8")
    (agents_dir / ".hidden-dir").mkdir(exist_ok=True)

    for slug in agent_slugs:
        _write_agent_layout(agents_dir / slug, token=slug)
    return tmp_path


# ---------------------------------------------------------------------------
# Live Repository Contract Tests
# ---------------------------------------------------------------------------


def test_live_repository_passes_monorepo_l1_contract() -> None:
    """Validates the live repository (root + all discovered agents/<slug>/ without recursion)."""
    run_agent_pytest = os.environ.get(NESTED_VALIDATE_ENV) != "1"
    report = validate_monorepo(
        REPO_ROOT,
        run_root_pytest=False,
        run_agent_pytest=run_agent_pytest,
    )
    assert report.ok, "Live monorepo L1 contract failed:\n" + "\n".join(report.errors)
    assert "root" in report.targets_checked
    assert (REPO_ROOT / "agents" / "README.md").is_file()


# ---------------------------------------------------------------------------
# Unit Tests (Synthetic Monorepo Layouts via tmp_path)
# ---------------------------------------------------------------------------


def test_compliant_multi_agent_monorepo_passes_without_sys_modules_collision(
    tmp_path: pathlib.Path,
) -> None:
    """Verifies two independent agents with distinct `app.tools` pass in isolated subprocesses."""
    repo = _create_synthetic_monorepo(
        tmp_path, agent_slugs=("alpha-agent", "beta-agent")
    )
    targets = discover_agent_targets(repo)
    assert [t.name for t in targets] == [
        "root",
        "agents/alpha-agent",
        "agents/beta-agent",
    ]

    report = validate_monorepo(repo, run_root_pytest=True, run_agent_pytest=True)
    assert report.ok, f"Unexpected errors: {report.errors}"


def test_invalid_agent_slug_fails(tmp_path: pathlib.Path) -> None:
    """Verifies non-kebab-case directory names under agents/ are rejected."""
    repo = _create_synthetic_monorepo(tmp_path, agent_slugs=("Bad_Slug",))
    report = validate_monorepo(repo, run_root_pytest=False, run_agent_pytest=False)
    assert not report.ok
    assert any("Invalid agent slug 'Bad_Slug'" in err for err in report.errors)


def test_missing_required_file_or_dir_fails(tmp_path: pathlib.Path) -> None:
    """Verifies missing required ADR-014 files or directories cause clean failures."""
    repo = _create_synthetic_monorepo(tmp_path, agent_slugs=("alpha-agent",))
    (repo / "agents" / "alpha-agent" / "app" / "prompts.py").unlink()
    (repo / "agents" / "alpha-agent" / "evals" / "eval_config.json").unlink()
    (repo / "agents" / "alpha-agent" / "evals" / "synthetic").rmdir()
    (repo / "agents" / "alpha-agent" / "evals").rmdir()

    report = validate_monorepo(repo, run_root_pytest=False, run_agent_pytest=False)
    assert not report.ok
    joined = "\n".join(report.errors)
    assert "Missing required file: app/prompts.py" in joined
    assert "Missing required directory: evals/" in joined


def test_agent_py_line_limit_boundary(tmp_path: pathlib.Path) -> None:
    """Verifies app/agent.py passes at exactly 250 lines and fails at 251 lines."""
    repo = _create_synthetic_monorepo(tmp_path, agent_slugs=("exact-limit", "over-limit"))
    _write_agent_layout(
        repo / "agents" / "exact-limit",
        token="exact-limit",
        agent_py_lines=MAX_AGENT_PY_LINES,
    )
    _write_agent_layout(
        repo / "agents" / "over-limit",
        token="over-limit",
        agent_py_lines=MAX_AGENT_PY_LINES + 1,
    )

    report = validate_monorepo(repo, run_root_pytest=False, run_agent_pytest=False)
    assert not report.ok
    assert any("agents/over-limit" in e and "251 lines" in e for e in report.errors)
    assert not any("agents/exact-limit" in e for e in report.errors)


@pytest.mark.parametrize(
    ("dockerfile_text", "expected_fragment"),
    [
        (
            "FROM python:3.12-slim\nUSER root\nCMD [\"uvicorn\", \"app.fast_api_app:app\"]\n",
            "non-root USER 'appuser'",
        ),
        (
            "FROM python:3.12-slim\nUSER 0\nCMD [\"uvicorn\", \"app.fast_api_app:app\"]\n",
            "non-root USER 'appuser'",
        ),
        (
            "FROM python:3.12-slim\nUSER $RUNTIME_USER\nCMD [\"uvicorn\", \"app.fast_api_app:app\"]\n",
            "must be literal 'appuser'",
        ),
        (
            "FROM python:3.12-slim\nUSER nobody\nCMD [\"uvicorn\", \"app.fast_api_app:app\"]\n",
            "USER 'appuser'",
        ),
        (
            "FROM python:3.12-slim\nUSER appuser\nCMD [\"python\", \"-m\", \"http.server\"]\n",
            "uvicorn app.fast_api_app:app",
        ),
        (
            "FROM python:3.12-slim\nENV GOOGLE_APPLICATION_CREDENTIALS=/secrets/sa.json\nUSER appuser\nCMD [\"uvicorn\", \"app.fast_api_app:app\"]\n",
            "google_application_credentials",
        ),
        (
            "FROM python:3.12-slim\nCOPY sa-key.json /code/sa-key.json\nUSER appuser\nCMD [\"uvicorn\", \"app.fast_api_app:app\"]\n",
            "copied_credential_json",
        ),
        (
            "FROM python:3.12-slim\nRUN echo '{\"type\": \"service_account\"}'\nUSER appuser\nCMD [\"uvicorn\", \"app.fast_api_app:app\"]\n",
            "embedded_service_account_json",
        ),
    ],
)
def test_dockerfile_contract_rejects_violations(
    tmp_path: pathlib.Path,
    dockerfile_text: str,
    expected_fragment: str,
) -> None:
    """Verifies Dockerfile contract rejects root/non-appuser, wrong CMD, and static credentials."""
    df = tmp_path / "Dockerfile"
    df.write_text(dockerfile_text, encoding="utf-8")
    errors = validate_dockerfile(df)
    assert errors, "Expected Dockerfile validation errors"
    assert any(expected_fragment in err for err in errors), errors


def test_dockerfile_contract_accepts_multistage_with_exec_form_uvicorn(
    tmp_path: pathlib.Path,
) -> None:
    """Verifies multi-stage Dockerfile ending with `USER appuser` and exec-form uvicorn passes."""
    df = tmp_path / "Dockerfile"
    df.write_text(
        "FROM python:3.12-slim AS builder\n"
        "USER root\n"
        "RUN echo building\n"
        "FROM python:3.12-slim\n"
        "USER appuser\n"
        'CMD ["uvicorn", "app.fast_api_app:app", "--host", "0.0.0.0", "--port", "8080"]\n',
        encoding="utf-8",
    )
    assert validate_dockerfile(df) == []


def test_ge_manifest_rejects_non_agent_engine_for_sub_agent(tmp_path: pathlib.Path) -> None:
    """Verifies agents/<slug>/ge_manifest.json must enforce export_mode == 'agent_engine'."""
    repo = _create_synthetic_monorepo(tmp_path, agent_slugs=("a2a-agent",))
    (repo / "agents" / "a2a-agent" / "ge_manifest.json").write_text(
        json.dumps(COMPLIANT_A2A_MANIFEST, indent=2) + "\n", encoding="utf-8"
    )

    report = validate_monorepo(repo, run_root_pytest=False, run_agent_pytest=False)
    assert not report.ok
    assert any("export_mode='agent_engine'" in err for err in report.errors)


def test_ge_manifest_rejects_invalid_schema_and_supports_builtin_fallback(
    tmp_path: pathlib.Path,
) -> None:
    """Verifies invalid ge_manifest fails both with ge_export.py and with built-in fallback."""
    bad_manifest = tmp_path / "bad_ge_manifest.json"
    bad_manifest.write_text(
        json.dumps({"schema_version": "1", "export_mode": "agent_engine"}),
        encoding="utf-8",
    )
    missing_script = tmp_path / "nonexistent_ge_export.py"

    # Built-in fallback must fail closed on invalid manifest.
    errs_fallback, warns_fallback = validate_ge_manifest(
        bad_manifest,
        require_agent_engine=True,
        ge_export_script=missing_script,
    )
    assert errs_fallback
    assert warns_fallback

    # Built-in fallback passes valid manifest with a warning unless script is required.
    good_manifest = tmp_path / "good_ge_manifest.json"
    good_manifest.write_text(json.dumps(COMPLIANT_GE_MANIFEST), encoding="utf-8")
    errs_ok, warns_ok = validate_ge_manifest(
        good_manifest,
        require_agent_engine=True,
        ge_export_script=missing_script,
    )
    assert errs_ok == []
    assert len(warns_ok) == 1

    # Explicit --require-ge-export-script fails when ge_export.py is missing.
    errs_req, _ = validate_ge_manifest(
        good_manifest,
        require_agent_engine=True,
        ge_export_script=missing_script,
        require_ge_export_script=True,
    )
    assert any("Required ge_export.py script not found" in e for e in errs_req)

    # When official /opt/adk-factory/ge_export.py is installed, verify it also rejects bad manifest.
    if DEFAULT_GE_EXPORT_SCRIPT.is_file():
        errs_official, _ = validate_ge_manifest(
            bad_manifest,
            require_agent_engine=True,
            ge_export_script=DEFAULT_GE_EXPORT_SCRIPT,
        )
        assert errs_official


def test_failing_agent_pytest_and_empty_tests_fail(tmp_path: pathlib.Path) -> None:
    """Verifies failing tests and zero-test suites in agents/<slug>/ fail validation."""
    repo = _create_synthetic_monorepo(tmp_path, agent_slugs=("broken-agent", "empty-agent"))
    _write_agent_layout(
        repo / "agents" / "broken-agent",
        token="broken-agent",
        test_should_pass=False,
    )
    (repo / "agents" / "empty-agent" / "tests" / "test_synthetic.py").unlink()

    report = validate_monorepo(repo, run_root_pytest=False, run_agent_pytest=True)
    assert not report.ok
    assert any("agents/broken-agent" in e and "pytest failed" in e for e in report.errors)
    assert any("agents/empty-agent" in e and "pytest failed" in e for e in report.errors)


def test_ai_instruction_parity_detects_divergence_and_missing(tmp_path: pathlib.Path) -> None:
    """Verifies diverged or missing AGENTS.md / CLAUDE.md / GEMINI.md fail parity check."""
    repo = _create_synthetic_monorepo(tmp_path, agent_slugs=())
    assert validate_ai_instruction_parity(repo) == []

    (repo / "CLAUDE.md").write_text("# Diverged\n", encoding="utf-8")
    errs = validate_ai_instruction_parity(repo)
    assert any("CLAUDE.md" in e and "diverges" in e for e in errs)

    (repo / "GEMINI.md").unlink()
    errs_missing = validate_ai_instruction_parity(repo)
    assert any("GEMINI.md" in e and "missing" in e for e in errs_missing)


def test_cli_main_exit_codes_and_json_output(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verifies CLI main() returns 0 on compliant monorepo and 1 on violation."""
    repo = _create_synthetic_monorepo(tmp_path, agent_slugs=("alpha-agent",))
    rc_ok = main(["--repo-root", str(repo), "--json"])
    assert rc_ok == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["targets_checked"] == ["root", "agents/alpha-agent"]

    (repo / "GEMINI.md").write_text("# Out of sync\n", encoding="utf-8")
    rc_fail = main(["--repo-root", str(repo), "--skip-root-pytest", "--skip-agent-pytest"])
    assert rc_fail == 1
    assert "MONOREPO L1 ERROR" in capsys.readouterr().err
