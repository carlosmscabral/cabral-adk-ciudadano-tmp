"""Offline unit tests for `app/app_utils/a2a.py` and `scripts/patch_agent_engine_app_url.py`."""
from __future__ import annotations

import json

import pytest

from app.app_utils.a2a import resolve_app_url, sanitize_app_url
from scripts.patch_agent_engine_app_url import (
    RESERVED_AGENT_ENGINE_ENV_VARS,
    build_patch_request,
    derive_agent_engine_app_url,
    main,
    parse_reasoning_engine_resource,
)

SAMPLE_RESOURCE = (
    "projects/cabral-adk-ciudadano/locations/us-central1/"
    "reasoningEngines/1234567890123456789"
)
SAMPLE_NUMERIC_RESOURCE = (
    "projects/427709713022/locations/us-central1/"
    "reasoningEngines/1948074295041196032"
)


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
    """Verifies root sanitize_app_url normalizes valid HTTP/HTTPS URLs."""
    assert sanitize_app_url(raw_url) == expected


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


def test_resolve_app_url_prefers_explicit_then_env_then_agent_engine_self_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies resolve_app_url priority order and Vertex AI Agent Engine self-discovery."""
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
    expected_discovered = (
        "https://us-central1-aiplatform.googleapis.com/reasoningEngines/v1/"
        "projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032"
    )
    assert resolve_app_url() == expected_discovered

    # Full resource path in GOOGLE_CLOUD_AGENT_ENGINE_ID also self-discovers cleanly
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", SAMPLE_RESOURCE)
    assert resolve_app_url() == derive_agent_engine_app_url(SAMPLE_RESOURCE)

    # Explicit APP_URL overrides self-discovery
    monkeypatch.setenv("APP_URL", "https://override.example.invalid/")
    assert resolve_app_url() == "https://override.example.invalid"

    # Explicit function argument overrides env APP_URL
    assert resolve_app_url("https://direct.example.invalid/") == "https://direct.example.invalid"


def test_parse_and_derive_agent_engine_app_url() -> None:
    """Verifies resource parser and canonical HTTPS URL derivation."""
    assert parse_reasoning_engine_resource(SAMPLE_NUMERIC_RESOURCE) == (
        "427709713022",
        "us-central1",
        "1948074295041196032",
    )
    assert derive_agent_engine_app_url(SAMPLE_NUMERIC_RESOURCE) == (
        "https://us-central1-aiplatform.googleapis.com/reasoningEngines/v1/"
        "projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032"
    )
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
    assert set(req["stripped_reserved_env_vars"]) == set(RESERVED_AGENT_ENGINE_ENV_VARS)

    env_list = req["body"]["spec"]["deploymentSpec"]["env"]
    env_map = {item["name"]: item["value"] for item in env_list}
    assert "GOOGLE_CLOUD_PROJECT" not in env_map
    assert "GOOGLE_CLOUD_QUOTA_PROJECT" not in env_map
    assert env_map["ADK_MODEL_LOCATION"] == "global"
    assert env_map["OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"] == "SPAN_AND_EVENT"
    assert env_map["APP_URL"] == req["app_url"]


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
