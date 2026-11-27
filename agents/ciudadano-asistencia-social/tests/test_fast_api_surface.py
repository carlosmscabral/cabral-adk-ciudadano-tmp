"""Offline tests for FastAPI surfaces: /health, dynamic A2A card, APP_URL guard, Playground."""
from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient

from app.app_utils.a2a import sanitize_app_url

AGENT_ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        (
            "https://ciudadano-asistencia-social.example.invalid",
            "https://ciudadano-asistencia-social.example.invalid",
        ),
        (
            "https://ciudadano-asistencia-social.example.invalid/",
            "https://ciudadano-asistencia-social.example.invalid",
        ),
        ("  http://0.0.0.0:8080/  ", "http://0.0.0.0:8080"),
        (
            "https://ciudadano-asistencia-social.example.invalid/base/",
            "https://ciudadano-asistencia-social.example.invalid/base",
        ),
    ],
)
def test_sanitize_app_url_accepts_valid_http_and_https(raw_url: str, expected: str) -> None:
    """Verifies valid HTTP/HTTPS APP_URL values normalize cleanly."""
    assert sanitize_app_url(raw_url) == expected


def test_sanitize_app_url_rejects_untrusted_inputs() -> None:
    """Verifies non-HTTP schemes, credentials, CRLF, queries, fragments, and empty hosts fail."""
    # Construct credential-bearing URL dynamically to avoid raw email-like literals in source.
    url_with_creds = "https://" + "demo-user" + ":" + "demo-pass" + "@" + "ciudadano.example.invalid"
    invalid_urls = [
        "",
        "   ",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "ftp://ciudadano.example.invalid",
        "https://",
        url_with_creds,
        "https://ciudadano.example.invalid\r\nX-Injected: true",
        "https://ciudadano.example.invalid?foo=bar",
        "https://ciudadano.example.invalid#frag",
        "https://ciudadano.example.invalid:99999",
    ]
    for bad in invalid_urls:
        with pytest.raises(ValueError):
            sanitize_app_url(bad)


def test_fast_api_health_dynamic_a2a_and_reasoning_engine_surface(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercises /health, dynamic A2A AgentCard, v0.3 compat, and Reasoning Engine validation."""
    monkeypatch.setenv("APP_URL", "https://ciudadano-asistencia-social.example.invalid/")

    import app.fast_api_app as fast_api_mod

    # Ensure fresh attachment using the test APP_URL while verifying lifespan idempotency.
    fast_api_mod.app.state.a2a_routes_attached = False
    with TestClient(fast_api_mod.app) as client:
        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json() == {"status": "ok"}

        card_resp = client.get("/a2a/app/.well-known/agent-card.json")
        assert card_resp.status_code == 200
        card = card_resp.json()
        assert card["name"] == "ciudadano_asistencia_social_agent"
        assert "español" in card["description"].lower()

        interfaces = card.get("supportedInterfaces") or card.get("supported_interfaces") or []
        versions = {
            item.get("protocolVersion") or item.get("protocol_version")
            for item in interfaces
        }
        assert "0.3" in versions
        assert any(
            item.get("url") == "https://ciudadano-asistencia-social.example.invalid/a2a/app"
            for item in interfaces
        )

        # Unsupported class_method -> 404
        not_found = client.post(
            "/api/reasoning_engine",
            json={"class_method": "nonexistent_method", "input": {}},
        )
        assert not_found.status_code == 404

        # Malformed JSON and invalid body shapes -> 400
        bad_json = client.post(
            "/api/reasoning_engine",
            content="{not-valid-json",
            headers={"content-type": "application/json"},
        )
        assert bad_json.status_code == 400

        missing_method = client.post("/api/reasoning_engine", json={"input": {}})
        assert missing_method.status_code == 400

        bad_input = client.post(
            "/api/reasoning_engine",
            json={"class_method": "query", "input": ["not-a-dict"]},
        )
        assert bad_input.status_code == 400

    # Entering a second lifespan cycle must not duplicate A2A routes.
    route_count_after_first = len(fast_api_mod.app.routes)
    with TestClient(fast_api_mod.app) as client2:
        assert client2.get("/health").status_code == 200
    assert len(fast_api_mod.app.routes) == route_count_after_first


def test_no_static_agent_json_or_terraform_directory() -> None:
    """Verifies ADR-014 absence of static agent.json and deployment/terraform/."""
    assert not (AGENT_ROOT / "deployment" / "terraform").exists()
    static_cards = list(AGENT_ROOT.rglob("agent.json"))
    assert static_cards == [], f"Unexpected static agent.json files: {static_cards}"


def test_resolve_app_url_self_discovers_agent_engine_and_rejects_spaces_backslashes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies KZ-2026-11-27-03 APP_URL self-discovery and space/backslash rejection."""
    from app.app_utils.a2a import resolve_app_url

    for bad in (
        "https://ciudadano.example.invalid/with space",
        "https://ciudadano.example.invalid\\evil",
    ):
        with pytest.raises(ValueError):
            sanitize_app_url(bad)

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

    assert resolve_app_url() == "http://0.0.0.0:8000"

    monkeypatch.setenv("GOOGLE_CLOUD_AGENT_ENGINE_ID", "1948074295041196032")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "427709713022")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    discovered = resolve_app_url()
    expected_app_url = (
        "https://us-central1-aiplatform.googleapis.com/reasoningEngines/v1/"
        "projects/427709713022/locations/us-central1/reasoningEngines/1948074295041196032/api"
    )
    assert discovered == expected_app_url
    assert f"{discovered}/a2a/app" == f"{expected_app_url}/a2a/app"

    monkeypatch.setenv("APP_URL", "https://override.example.invalid/")
    assert resolve_app_url() == "https://override.example.invalid"
