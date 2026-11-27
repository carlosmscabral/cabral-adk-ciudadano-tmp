"""Offline unit tests for `app/app_utils/a2a.py` and `scripts/patch_agent_engine_app_url.py`."""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import subprocess
import sys

import pytest
from a2a.server.tasks import InMemoryTaskStore
from fastapi import FastAPI
from fastapi.testclient import TestClient
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService

from app.agent import app as root_adk_app
from app.agent import root_agent
from app.app_utils.a2a import attach_a2a_routes, resolve_app_url, sanitize_app_url
from scripts.patch_agent_engine_app_url import (
    RESERVED_AGENT_ENGINE_ENV_VARS,
    build_patch_request,
    derive_agent_engine_app_url,
    main,
    parse_reasoning_engine_resource,
)
from scripts.patch_agent_engine_app_url import (
    sanitize_app_url as script_sanitize_app_url,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "patch_agent_engine_app_url.py"

SAMPLE_RESOURCE = (
    "projects/cabral-adk-ciudadano/locations/us-central1/"
    "reasoningEngines/1234567890123456789"
)
SAMPLE_NUMERIC_RESOURCE = (
    "projects/427709713022/locations/us-central1/"
    "reasoningEngines/1948074295041196032"
)
EXPECTED_NUMERIC_APP_URL = (
    "https://us-central1-aiplatform.googleapis.com/reasoningEngines/v1/"
    "projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032/api"
)
EXPECTED_NUMERIC_A2A_URL = f"{EXPECTED_NUMERIC_APP_URL}/a2a/app"


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        ("https://example.invalid", "https://example.invalid"),
        ("https://example.invalid/", "https://example.invalid"),
        ("  http://0.0.0.0:8080/  ", "http://0.0.0.0:8080"),
        ("https://example.invalid/base/path/", "https://example.invalid/base/path"),
    ],
)
def test_root_sanitize_app_url_accepts_valid_urls(raw_url: str, expected: str) -> None:
    """Verifies root and script sanitize_app_url normalize valid HTTP/HTTPS URLs identically."""
    assert sanitize_app_url(raw_url) == expected
    assert script_sanitize_app_url(raw_url) == expected


def test_root_sanitize_app_url_rejects_spaces_backslashes_control_chars_and_creds() -> None:
    """Verifies sanitize_app_url rejects untrusted schemes, spaces, backslashes, CRLF, and creds."""
    creds_url = "https://" + "demo-user" + ":" + "demo-pass" + "@" + "example.invalid"
    invalid = [
        "",
        "   ",
        "javascript:alert(1)",
        "ftp://example.invalid",
        "https://",
        creds_url,
        "https://example.invalid\r\nX-Injected: 1",
        "https://example.invalid/with space",
        "https://example.invalid\\evil",
        "https://example.invalid?q=1",
        "https://example.invalid#frag",
        "https://example.invalid:99999",
    ]
    for bad in invalid:
        with pytest.raises(ValueError):
            sanitize_app_url(bad)
        with pytest.raises(ValueError):
            script_sanitize_app_url(bad)


def test_resolve_app_url_prefers_explicit_then_env_then_agent_engine_self_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies resolve_app_url priority order and Vertex AI Agent Engine /api self-discovery."""
    for var in (
        "APP_URL",
        "GOOGLE_CLOUD_AGENT_ENGINE_ID",
        "VERTEX_AI_REASONING_ENGINE_ID",
        "GOOGLE_CLOUD_PROJECT",
        "CLOUD_ML_PROJECT_ID",
        "GCP_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
        "CLOUD_ML_REGION",
    ):
        monkeypatch.delenv(var, raising=False)

    # Local dev fallback when no runtime env vars are set
    assert resolve_app_url() == "http://0.0.0.0:8000"

    # Automatic Vertex AI Agent Engine self-discovery from numeric engine ID + project + location
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "1948074295041196032")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "427709713022")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    discovered = resolve_app_url()
    assert discovered == EXPECTED_NUMERIC_APP_URL
    assert f"{discovered}/a2a/app" == EXPECTED_NUMERIC_A2A_URL

    # Full resource path in GOOGLE_CLOUD_AGENT_ENGINE_ID also self-discovers cleanly
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", SAMPLE_RESOURCE)
    assert resolve_app_url() == derive_agent_engine_app_url(SAMPLE_RESOURCE)
    assert resolve_app_url().endswith("/reasoningEngines/1234567890123456789/api")

    # Explicit APP_URL overrides self-discovery
    monkeypatch.setenv("APP_URL", "https://override.example.invalid/")
    assert resolve_app_url() == "https://override.example.invalid"

    # Explicit function argument overrides env APP_URL
    assert resolve_app_url("https://direct.example.invalid/") == "https://direct.example.invalid"


def test_attach_a2a_routes_advertises_api_a2a_app_card_url_from_self_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies attach_a2a_routes advertises .../reasoningEngines/<id>/api/a2a/app on AgentCard."""
    for var in (
        "APP_URL",
        "GOOGLE_CLOUD_AGENT_ENGINE_ID",
        "VERTEX_AI_REASONING_ENGINE_ID",
        "GOOGLE_CLOUD_PROJECT",
        "CLOUD_ML_PROJECT_ID",
        "GCP_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
        "CLOUD_ML_REGION",
    ):
        monkeypatch.delenv(var, raising=False)

    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "1948074295041196032")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "427709713022")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")

    test_app = FastAPI()
    runner = Runner(
        app=root_adk_app,
        session_service=InMemorySessionService(),
        auto_create_session=True,
    )
    asyncio.run(
        attach_a2a_routes(
            test_app,
            agent=root_agent,
            runner=runner,
            task_store=InMemoryTaskStore(),
            rpc_path="/a2a/app",
        )
    )

    with TestClient(test_app) as client:
        resp = client.get("/a2a/app/.well-known/agent-card.json")
        assert resp.status_code == 200
        card = resp.json()

    interfaces = card.get("supportedInterfaces") or card.get("supported_interfaces") or []
    assert interfaces, "Expected non-empty supportedInterfaces on dynamic AgentCard."
    assert all(item.get("url") == EXPECTED_NUMERIC_A2A_URL for item in interfaces)
    if "url" in card:
        assert card["url"] == EXPECTED_NUMERIC_A2A_URL


def test_parse_and_derive_agent_engine_app_url() -> None:
    """Verifies resource parser and canonical HTTPS /api URL derivation."""
    assert parse_reasoning_engine_resource(SAMPLE_NUMERIC_RESOURCE) == (
        "427709713022",
        "us-central1",
        "1948074295041196032",
    )
    derived = derive_agent_engine_app_url(SAMPLE_NUMERIC_RESOURCE)
    assert derived == EXPECTED_NUMERIC_APP_URL
    assert f"{derived}/a2a/app" == EXPECTED_NUMERIC_A2A_URL
    for bad in ("", "projects/only", "projects/BAD_UPPER/locations/us-central1/reasoningEngines/1"):
        with pytest.raises(ValueError):
            parse_reasoning_engine_resource(bad)


def test_build_patch_request_strips_reserved_env_vars_and_preserves_custom_env() -> None:
    """Verifies patch payload preserves non-reserved vars and strips reserved GCP project vars."""
    existing_env = [
        {"name": "GOOGLE_CLOUD_PROJECT", "value": "cabral-adk-ciudadano"},
        {"name": "GOOGLE_CLOUD_QUOTA_PROJECT", "value": "cabral-adk-ciudadano"},
        {"name": "ADK_MODEL_LOCATION", "value": "global"},
        {"name": "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "value": "SPAN_AND_EVENT"},
        {"name": "APP_URL", "value": "http://0.0.0.0:8000"},
    ]
    req = build_patch_request(SAMPLE_NUMERIC_RESOURCE, existing_env=existing_env)

    assert req["method"] == "PATCH"
    assert req["update_mask"] == "spec.deploymentSpec.env"
    assert req["url"] == (
        "https://us-central1-aiplatform.googleapis.com/v1beta1/"
        f"{SAMPLE_NUMERIC_RESOURCE}?updateMask=spec.deploymentSpec.env"
    )
    assert req["app_url"] == EXPECTED_NUMERIC_APP_URL
    assert set(req["stripped_reserved_env_vars"]) == set(RESERVED_AGENT_ENGINE_ENV_VARS)

    env_list = req["body"]["spec"]["deploymentSpec"]["env"]
    env_map = {item["name"]: item["value"] for item in env_list}
    assert "GOOGLE_CLOUD_PROJECT" not in env_map
    assert "GOOGLE_CLOUD_QUOTA_PROJECT" not in env_map
    assert env_map["ADK_MODEL_LOCATION"] == "global"
    assert env_map["OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"] == "SPAN_AND_EVENT"
    assert env_map["APP_URL"] == EXPECTED_NUMERIC_APP_URL


def test_cli_dry_run_supports_single_and_multi_resource_without_network(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verifies CLI --dry-run builds valid JSON patch requests offline with zero network calls."""
    existing = json.dumps(
        [
            {"name": "GOOGLE_CLOUD_PROJECT", "value": "cabral-adk-ciudadano"},
            {"name": "ADK_MODEL_LOCATION", "value": "global"},
        ]
    )
    rc = main(
        [
            "--resource",
            SAMPLE_NUMERIC_RESOURCE,
            "--existing-env-json",
            existing,
            "--dry-run",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["request"]["app_url"] == EXPECTED_NUMERIC_APP_URL
    env_names = {
        e["name"] for e in payload["request"]["body"]["spec"]["deploymentSpec"]["env"]
    }
    assert env_names == {"ADK_MODEL_LOCATION", "APP_URL"}

    # Rejects --app-url with multiple resources
    rc_bad = main(
        [
            "--resource",
            SAMPLE_RESOURCE,
            "--resource",
            SAMPLE_NUMERIC_RESOURCE,
            "--app-url",
            "https://example.invalid",
        ]
    )
    assert rc_bad == 1


def test_cli_standalone_subprocess_without_pythonpath(tmp_path: pathlib.Path) -> None:
    """Verifies REQ-02: direct CLI execution succeeds with PYTHONPATH stripped and from any cwd."""
    clean_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}

    help_proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--help"],
        cwd=tmp_path,
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_proc.returncode == 0, f"--help failed: {help_proc.stderr}"
    assert "--resource" in help_proc.stdout
    assert "--dry-run" in help_proc.stdout

    dry_run_proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--resource",
            SAMPLE_NUMERIC_RESOURCE,
            "--dry-run",
        ],
        cwd=tmp_path,
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry_run_proc.returncode == 0, f"--dry-run failed: {dry_run_proc.stderr}"
    payload = json.loads(dry_run_proc.stdout)
    assert payload["dry_run"] is True
    assert payload["request"]["app_url"] == EXPECTED_NUMERIC_APP_URL
    env_map = {
        item["name"]: item["value"]
        for item in payload["request"]["body"]["spec"]["deploymentSpec"]["env"]
    }
    assert env_map["APP_URL"] == EXPECTED_NUMERIC_APP_URL
    assert f"{env_map['APP_URL']}/a2a/app" == EXPECTED_NUMERIC_A2A_URL
