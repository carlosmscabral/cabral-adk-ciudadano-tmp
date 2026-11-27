"""Deterministic contract & behavioral tests for `.github/workflows/adk-verdict-gate.yml`.

Verifies KZ-2026-11-27-02 hardening requirements completely offline:
1. Valid YAML structure, triggers (`pull_request` + `workflow_dispatch`), and dual-job split
   (`l1-monorepo-offline-gate` and `verify-adk-verdict-and-ge-export`).
2. Always-green L1 offline gate scrubs GCP credentials and runs `scripts/validate_monorepo.py`,
   root `pytest tests/ -q`, and `AGENTS.md`/`CLAUDE.md`/`GEMINI.md` parity.
3. L2 Verdict Gate covers `agents/` in path triggers and PII/secret scans, skips cleanly when
   `.factory/verdicts/pr-<N>.json` is absent on pre-deploy Gate-A PRs, and strictly fails closed
   when a verdict is present or when `workflow_dispatch` / `verdict-gate` label is used.
4. All anti-forgery provenance flags remain intact (`pr_number`, `commit_sha`,
   `expected_evaluator_sa`, `evals_tree_sha256`, live readback).
5. Mandatory live `GET` `[CI]` prefix / `factory_ci=true` Janitor teardown guard executes
   before any `DELETE` call — verified both structurally and behaviorally via mocked `curl`.
6. Zero hardcoded secrets, tokens, or real PII inside the workflow file.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import stat
import subprocess
from typing import Any

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "adk-verdict-gate.yml"

SECRET_AND_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("google_oauth_token", re.compile(r"\bya29\.[0-9A-Za-z\-_]+\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[0-9A-Za-z]{20,}\b")),
    ("bearer_literal", re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}")),
    ("cpf", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")),
    ("credit_card", re.compile(r"\b(?:\d{4}[- ]?){3}\d{4}\b")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
)


def _load_workflow() -> dict[str, Any]:
    """Loads `.github/workflows/adk-verdict-gate.yml` using `yaml.safe_load`."""
    raw = WORKFLOW_PATH.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw)
    assert isinstance(parsed, dict), "Workflow YAML must parse to a mapping."
    return parsed


def _get_step(job: dict[str, Any], name_substring: str) -> dict[str, Any]:
    """Returns the first step in `job` whose name contains `name_substring`."""
    for step in job.get("steps", []):
        if isinstance(step, dict) and name_substring in str(step.get("name", "")):
            return step
    raise AssertionError(f"Step matching {name_substring!r} not found in job.")


def _write_mock_curl(
    bin_dir: pathlib.Path,
    log_file: pathlib.Path,
    responses: dict[str, tuple[int, str]],
) -> pathlib.Path:
    """Writes an executable fake `curl` script recording every HTTP method and URL."""
    responses_file = bin_dir / "curl_responses.json"
    responses_file.write_text(
        json.dumps({k: {"status": v[0], "body": v[1]} for k, v in responses.items()}),
        encoding="utf-8",
    )
    curl_path = bin_dir / "curl"
    curl_path.write_text(
        "#!/usr/bin/env python3\n"
        "import json, pathlib, sys\n"
        "args = sys.argv[1:]\n"
        "method = 'GET'\n"
        "url = ''\n"
        "i = 0\n"
        "while i < len(args):\n"
        "    if args[i] == '-X' and i + 1 < len(args):\n"
        "        method = args[i + 1]\n"
        "        i += 2\n"
        "    elif args[i] == '-H' and i + 1 < len(args):\n"
        "        i += 2\n"
        "    elif args[i].startswith('http://') or args[i].startswith('https://'):\n"
        "        url = args[i]\n"
        "        i += 1\n"
        "    else:\n"
        "        i += 1\n"
        f"with pathlib.Path({str(log_file)!r}).open('a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps({'method': method, 'url': url}) + '\\n')\n"
        f"table = json.loads(pathlib.Path({str(responses_file)!r}).read_text(encoding='utf-8'))\n"
        "entry = table.get(f'{method} {url}')\n"
        "if entry is None:\n"
        "    sys.exit(22)\n"
        "if entry['status'] >= 400:\n"
        "    sys.exit(22)\n"
        "sys.stdout.write(entry['body'])\n",
        encoding="utf-8",
    )
    curl_path.chmod(curl_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return curl_path


# ---------------------------------------------------------------------------
# Structural & Security Contract Tests
# ---------------------------------------------------------------------------


def test_workflow_yaml_structure_triggers_and_dual_jobs() -> None:
    """Verifies valid YAML syntax, triggers, and L1/L2 job split."""
    wf = _load_workflow()
    triggers = wf.get("on", wf.get(True))
    assert isinstance(triggers, dict)
    assert "pull_request" in triggers
    assert "workflow_dispatch" in triggers

    jobs = wf.get("jobs")
    assert isinstance(jobs, dict)
    assert "l1-monorepo-offline-gate" in jobs
    assert "verify-adk-verdict-and-ge-export" in jobs


def test_l1_monorepo_offline_gate_contract() -> None:
    """Verifies L1 gate scrubs GCP credentials and checks parity, monorepo validator, and pytest."""
    wf = _load_workflow()
    l1_job = wf["jobs"]["l1-monorepo-offline-gate"]
    job_env = l1_job.get("env", {})
    assert job_env.get("GOOGLE_APPLICATION_CREDENTIALS") == "/dev/null"
    assert job_env.get("GCE_METADATA_HOST") == "127.0.0.1:1"

    all_runs = "\n".join(str(step.get("run", "")) for step in l1_job.get("steps", []))
    assert "cmp -s AGENTS.md CLAUDE.md" in all_runs
    assert "cmp -s AGENTS.md GEMINI.md" in all_runs
    assert "scripts/validate_monorepo.py" in all_runs
    assert "pytest tests/ -q" in all_runs


def test_l2_gate_monorepo_scope_and_anti_forgery_preserved() -> None:
    """Verifies agents/ path triggers, agents/ PII scan, and all anti-forgery provenance checks."""
    wf = _load_workflow()
    l2_job = wf["jobs"]["verify-adk-verdict-and-ge-export"]

    eval_step = _get_step(l2_job, "Block unapproved evals/ edits")
    eval_run = str(eval_step["run"])
    assert "agents/[^/]+/)?evals/" in eval_run
    assert "agents/[^/]+/)?(app/|agent/|Dockerfile$)" in eval_run
    assert "eval-change-approved" in eval_run

    pii_step = _get_step(l2_job, "Scan evals/ and ge_manifest.json")
    pii_run = str(pii_step["run"])
    assert 'pathlib.Path("agents")' in pii_run
    assert 'ag / "evals"' in pii_run
    assert 'ag / "ge_manifest.json"' in pii_run

    verify_step = _get_step(l2_job, "Validate GE export bundle and verify PR Verdict")
    verify_run = str(verify_step["run"])
    for required_fragment in (
        ":(exclude).factory/verdicts/",
        "ge_export.py validate --manifest ge_manifest.json",
        "ge_export.py export --manifest ge_manifest.json",
        "/opt/gcp-fde/verify-verdict.py",
        "--expected-pack adk",
        "--expected-pr-number",
        "--expected-commit",
        "--evals-dir evals",
        "--sandbox-project",
        "--expected-evaluator-sa",
        "--require-live",
    ):
        assert required_fragment in verify_run, f"Missing anti-forgery fragment: {required_fragment}"


def test_janitor_teardown_has_live_get_ci_guard_before_every_delete() -> None:
    """Verifies every `-X DELETE` in Janitor teardown is preceded by a live GET `[CI]`/factory_ci guard."""
    wf = _load_workflow()
    l2_job = wf["jobs"]["verify-adk-verdict-and-ge-export"]
    teardown = _get_step(l2_job, "Delete ephemeral [CI]")

    assert "always()" in str(teardown.get("if", ""))
    script = str(teardown["run"])
    assert "SKIPPED DELETE: persistent non-[CI] resource" in script
    assert '"[CI]"*' in script
    assert "factory_ci" in script

    # Verify bash syntax of the teardown script directly.
    proc = subprocess.run(["bash", "-n"], input=script, text=True, capture_output=True, check=False)
    assert proc.returncode == 0, f"Invalid bash syntax in teardown step: {proc.stderr}"

    # Verify every `-X DELETE` occurrence comes after a live GET `.displayName` or `.labels.factory_ci`.
    delete_positions = [m.start() for m in re.finditer(r"-X\s+DELETE", script)]
    assert len(delete_positions) == 3, f"Expected 3 guarded DELETE calls (RE, Cloud Run, GE), got {len(delete_positions)}"
    prev_pos = 0
    for pos in delete_positions:
        segment = script[prev_pos:pos]
        assert "curl -fsS" in segment, "Missing live GET curl before DELETE."
        assert (
            ".displayName" in segment or ".labels.factory_ci" in segment
        ), "Missing displayName / factory_ci guard before DELETE."
        prev_pos = pos


def test_workflow_contains_no_secrets_tokens_or_real_pii() -> None:
    """Verifies `.github/workflows/adk-verdict-gate.yml` contains zero hardcoded secrets or PII."""
    raw = WORKFLOW_PATH.read_text(encoding="utf-8")
    for name, pattern in SECRET_AND_PII_PATTERNS:
        match = pattern.search(raw)
        assert match is None, f"Blocked pattern {name!r} found in workflow: {match.group(0)!r}"


# ---------------------------------------------------------------------------
# Behavioral Execution Tests (Pre-Deploy Gate-A Skip & Janitor Live-GET Guard)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("event_name", "labels", "create_verdict", "runtime_image", "expect_rc", "expect_run_l2"),
    [
        # Pre-deploy Gate-A PR without verdict file -> skips cleanly with exit 0.
        ("pull_request", "", False, "", 0, "false"),
        # Normal PR with unrelated label -> skips cleanly with exit 0.
        ("pull_request", "kaizen,enhancement", False, "", 0, "false"),
        # PR with verdict-gate label but missing verdict file -> fails closed.
        ("pull_request", "verdict-gate", False, "us-docker.pkg.dev/p/r/img@sha256:abc", 1, None),
        # workflow_dispatch without verdict file -> fails closed.
        ("workflow_dispatch", "", False, "us-docker.pkg.dev/p/r/img@sha256:abc", 1, None),
        # Verdict file present without pinned image digest -> fails closed.
        ("pull_request", "", True, "us-docker.pkg.dev/p/r/img:latest", 1, None),
        # Verdict file present with pinned image digest -> runs full L2 verification.
        ("pull_request", "", True, "us-docker.pkg.dev/p/r/img@sha256:deadbeef", 0, "true"),
    ],
)
def test_l2_verdict_trigger_behavior(
    tmp_path: pathlib.Path,
    event_name: str,
    labels: str,
    create_verdict: bool,
    runtime_image: str,
    expect_rc: int,
    expect_run_l2: str | None,
) -> None:
    """Executes the workflow's L2 trigger step directly to verify fail-closed & clean-skip paths."""
    wf = _load_workflow()
    step = _get_step(wf["jobs"]["verify-adk-verdict-and-ge-export"], "Fail closed if pinned runtime image")
    script = str(step["run"])

    verdict_file = tmp_path / "pr-42.json"
    if create_verdict:
        verdict_file.write_text('{"verdict": "live-gcp-verified"}\n', encoding="utf-8")
    github_env_file = tmp_path / "github_env"
    github_env_file.write_text("", encoding="utf-8")

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GITHUB_EVENT_NAME": event_name,
        "GITHUB_ENV": str(github_env_file),
        "PR_LABELS": labels,
        "VERDICT_FILE": str(verdict_file),
        "ADK_RUNTIME_IMAGE": runtime_image,
    }
    proc = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == expect_rc, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    if expect_run_l2 is not None:
        env_text = github_env_file.read_text(encoding="utf-8")
        assert f"RUN_L2_GATE={expect_run_l2}" in env_text


def test_janitor_guard_refuses_to_delete_persistent_citizen_resources(tmp_path: pathlib.Path) -> None:
    """Executes teardown step with mocked curl and proves persistent ADR-005 resources are NEVER deleted."""
    wf = _load_workflow()
    teardown = _get_step(wf["jobs"]["verify-adk-verdict-and-ge-export"], "Delete ephemeral [CI]")
    script = str(teardown["run"])

    re_res = "projects/cabral-adk-ciudadano/locations/us-central1/reasoningEngines/1948074295041196032"
    ge_res = (
        "projects/cabral-adk-ciudadano/locations/global/collections/default_collection/"
        "engines/adk-factory-ge-app/assistants/default_assistant/agents/1000000000000000001"
    )
    verdict_file = tmp_path / "verdict.json"
    verdict_file.write_text(
        json.dumps({"ephemeral_app_name": re_res, "ge_agent_resource": ge_res}),
        encoding="utf-8",
    )

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log_file = tmp_path / "curl.log"
    _write_mock_curl(
        bin_dir,
        log_file,
        {
            f"GET https://us-central1-aiplatform.googleapis.com/v1beta1/{re_res}": (
                200,
                json.dumps({"name": re_res, "displayName": "ciudadano-documentos"}),
            ),
            f"GET https://discoveryengine.googleapis.com/v1alpha/{ge_res}": (
                200,
                json.dumps({"name": ge_res, "displayName": "Asistente Ciudadano para Documentos"}),
            ),
        },
    )

    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "VERDICT_FILE": str(verdict_file),
        "JANITOR_TOKEN": "synthetic-test-token",
        "SANDBOX_PROJECT": "cabral-adk-ciudadano",
        "REUSE_GE_AGENT": "",
    }
    proc = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "SKIPPED DELETE: persistent non-[CI] resource ReasoningEngine" in proc.stdout
    assert "SKIPPED DELETE: persistent non-[CI] resource GE agent" in proc.stdout

    calls = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    assert len(calls) == 2
    assert all(call["method"] == "GET" for call in calls), f"Unexpected DELETE call: {calls}"


def test_janitor_guard_fails_safe_on_get_error(tmp_path: pathlib.Path) -> None:
    """Proves a failed/404 live GET readback never falls through to DELETE."""
    wf = _load_workflow()
    teardown = _get_step(wf["jobs"]["verify-adk-verdict-and-ge-export"], "Delete ephemeral [CI]")
    script = str(teardown["run"])

    re_res = "projects/cabral-adk-ciudadano/locations/us-central1/reasoningEngines/9999999999"
    verdict_file = tmp_path / "verdict.json"
    verdict_file.write_text(json.dumps({"ephemeral_app_name": re_res}), encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log_file = tmp_path / "curl.log"
    _write_mock_curl(
        bin_dir,
        log_file,
        {f"GET https://us-central1-aiplatform.googleapis.com/v1beta1/{re_res}": (404, "{}")},
    )

    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "VERDICT_FILE": str(verdict_file),
        "JANITOR_TOKEN": "synthetic-test-token",
        "SANDBOX_PROJECT": "cabral-adk-ciudadano",
        "REUSE_GE_AGENT": "",
    }
    proc = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "SKIPPED DELETE: persistent non-[CI] resource" in proc.stdout
    calls = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    assert calls == [
        {"method": "GET", "url": f"https://us-central1-aiplatform.googleapis.com/v1beta1/{re_res}"}
    ]


def test_janitor_guard_deletes_verified_ci_ephemeral_resources(tmp_path: pathlib.Path) -> None:
    """Proves `[CI]`-prefixed ReasoningEngine and GE agent resources ARE deleted after live GET."""
    wf = _load_workflow()
    teardown = _get_step(wf["jobs"]["verify-adk-verdict-and-ge-export"], "Delete ephemeral [CI]")
    script = str(teardown["run"])

    re_res = "projects/cabral-adk-ciudadano/locations/us-central1/reasoningEngines/1111111111"
    ge_res = (
        "projects/cabral-adk-ciudadano/locations/global/collections/default_collection/"
        "engines/adk-factory-ge-app/assistants/default_assistant/agents/2222222222"
    )
    verdict_file = tmp_path / "verdict.json"
    verdict_file.write_text(
        json.dumps({"ephemeral_app_name": re_res, "ge_agent_resource": ge_res}),
        encoding="utf-8",
    )

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log_file = tmp_path / "curl.log"
    _write_mock_curl(
        bin_dir,
        log_file,
        {
            f"GET https://us-central1-aiplatform.googleapis.com/v1beta1/{re_res}": (
                200,
                json.dumps({"name": re_res, "displayName": "[CI] PR-42-abc1234"}),
            ),
            f"DELETE https://us-central1-aiplatform.googleapis.com/v1beta1/{re_res}?force=true": (
                200,
                "{}",
            ),
            f"GET https://discoveryengine.googleapis.com/v1alpha/{ge_res}": (
                200,
                json.dumps({"name": ge_res, "displayName": "[CI] PR-42-abc1234"}),
            ),
            f"DELETE https://discoveryengine.googleapis.com/v1alpha/{ge_res}": (200, "{}"),
        },
    )

    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "VERDICT_FILE": str(verdict_file),
        "JANITOR_TOKEN": "synthetic-test-token",
        "SANDBOX_PROJECT": "cabral-adk-ciudadano",
        "REUSE_GE_AGENT": "",
    }
    proc = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "SKIPPED DELETE" not in proc.stdout

    calls = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    assert calls == [
        {"method": "GET", "url": f"https://us-central1-aiplatform.googleapis.com/v1beta1/{re_res}"},
        {
            "method": "DELETE",
            "url": f"https://us-central1-aiplatform.googleapis.com/v1beta1/{re_res}?force=true",
        },
        {"method": "GET", "url": f"https://discoveryengine.googleapis.com/v1alpha/{ge_res}"},
        {"method": "DELETE", "url": f"https://discoveryengine.googleapis.com/v1alpha/{ge_res}"},
    ]


@pytest.mark.parametrize(
    ("labels", "expect_delete"),
    [
        ({"factory_ci": "true"}, True),
        ({"factory_ci": "false"}, False),
        ({}, False),
    ],
)
def test_janitor_guard_cloud_run_factory_ci_label(
    tmp_path: pathlib.Path,
    labels: dict[str, str],
    expect_delete: bool,
) -> None:
    """Proves Cloud Run v2 services are deleted only when live GET confirms `factory_ci=true`."""
    wf = _load_workflow()
    teardown = _get_step(wf["jobs"]["verify-adk-verdict-and-ge-export"], "Delete ephemeral [CI]")
    script = str(teardown["run"])

    cr_res = "projects/cabral-adk-ciudadano/locations/us-central1/services/ci-pr-42-svc"
    verdict_file = tmp_path / "verdict.json"
    verdict_file.write_text(json.dumps({"ephemeral_app_name": cr_res}), encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log_file = tmp_path / "curl.log"
    _write_mock_curl(
        bin_dir,
        log_file,
        {
            f"GET https://run.googleapis.com/v2/{cr_res}": (
                200,
                json.dumps({"name": cr_res, "labels": labels}),
            ),
            f"DELETE https://run.googleapis.com/v2/{cr_res}": (200, "{}"),
        },
    )

    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "VERDICT_FILE": str(verdict_file),
        "JANITOR_TOKEN": "synthetic-test-token",
        "SANDBOX_PROJECT": "cabral-adk-ciudadano",
        "REUSE_GE_AGENT": "",
    }
    proc = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    calls = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    methods = [c["method"] for c in calls]
    if expect_delete:
        assert methods == ["GET", "DELETE"]
    else:
        assert methods == ["GET"]
        assert "SKIPPED DELETE: persistent non-[CI] resource Cloud Run service" in proc.stdout
