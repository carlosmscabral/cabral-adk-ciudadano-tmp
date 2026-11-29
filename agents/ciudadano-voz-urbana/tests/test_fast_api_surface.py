"""Offline tests for FastAPI surfaces: /health, SPA, /static/*, dynamic A2A, Playground."""
from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient

from app.app_utils.a2a import resolve_app_url, sanitize_app_url

AGENT_ROOT = pathlib.Path(__file__).resolve().parent.parent
TEST_EVAL_TOKEN = "surface-eval-token-unit-test"


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        (
            "https://ciudadano-voz-urbana.example.invalid",
            "https://ciudadano-voz-urbana.example.invalid",
        ),
        (
            "https://ciudadano-voz-urbana.example.invalid/",
            "https://ciudadano-voz-urbana.example.invalid",
        ),
        ("  http://0.0.0.0:8080/  ", "http://0.0.0.0:8080"),
        (
            "https://ciudadano-voz-urbana.example.invalid/base/",
            "https://ciudadano-voz-urbana.example.invalid/base",
        ),
    ],
)
def test_sanitize_app_url_accepts_valid_http_and_https(raw_url: str, expected: str) -> None:
    """Verifies valid HTTP/HTTPS APP_URL values normalize cleanly."""
    assert sanitize_app_url(raw_url) == expected


def test_sanitize_app_url_rejects_untrusted_inputs() -> None:
    """Verifies non-HTTP schemes, credentials, CRLF, spaces, queries, and fragments fail."""
    url_with_creds = "https://" + "demo-user" + ":" + "demo-pass" + "@" + "voz.example.invalid"
    for bad in (
        "",
        "   ",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://",
        url_with_creds,
        "https://voz.example.invalid\r\nX-Injected: true",
        "https://voz.example.invalid/with space",
        "https://voz.example.invalid\\evil",
        "https://voz.example.invalid?foo=bar",
        "https://voz.example.invalid#frag",
        "https://voz.example.invalid:99999",
    ):
        with pytest.raises(ValueError):
            sanitize_app_url(bad)


def test_fast_api_spa_static_assets_health_a2a_and_reasoning_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercises /, /static/*, /health, dynamic A2A v0.3 card, and Reasoning Engine validation."""
    monkeypatch.setenv("APP_URL", "https://ciudadano-voz-urbana.example.invalid/")
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("LIVE_EVAL_TOKEN", TEST_EVAL_TOKEN)
    monkeypatch.setenv("DEMO_TOKEN_SIGNING_KEY", "surface-signing-key-32bytes-unit")

    import app.fast_api_app as fast_api_mod

    # Remove any prior /a2a/ routes from earlier tests in the same process so APP_URL binds cleanly.
    fast_api_mod.app.router.routes[:] = [
        route
        for route in fast_api_mod.app.router.routes
        if not str(getattr(route, "path", "")).startswith("/a2a/")
    ]
    fast_api_mod.app.state.runner = None
    fast_api_mod.app.state.a2a_routes_attached = False
    auth_headers = {"Authorization": "Bearer " + TEST_EVAL_TOKEN}

    with TestClient(fast_api_mod.app) as client:
        # Public /health
        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json() == {"status": "ok"}

        # Public Spanish 311 Voice Console SPA at /
        spa_resp = client.get("/")
        assert spa_resp.status_code == 200
        assert "Zero-PII" in spa_resp.text
        assert "pin-overlay" in spa_resp.text
        assert spa_resp.headers.get("x-content-type-options") == "nosniff"
        assert spa_resp.headers.get("x-frame-options") == "DENY"

        # All 4 Vanilla JS / CSS / AudioWorklet assets served under /static/
        for asset in (
            "app.js",
            "styles.css",
            "pcm-capture-worklet.js",
            "pcm-playback-worklet.js",
        ):
            r = client.get(f"/static/{asset}")
            assert r.status_code == 200, f"Missing static asset: {asset}"

        # Verify app.js implements finished=true replace, barge-in flush, and WebKit/Safari
        # AudioWorklet compatibility (muted GainNode + AudioContext.resume) without innerHTML.
        app_js = client.get("/static/app.js").text
        assert "innerHTML" not in app_js
        assert 'type: "flush"' in app_js
        assert "applyTranscriptUpdate" in app_js
        assert "createGain()" in app_js
        assert "gain.value = 0" in app_js
        assert "captureCtx.destination" in app_js
        assert "captureCtx.resume()" in app_js
        assert "playbackCtx.resume()" in app_js

        # Verify dynamic A2A AgentCard with v0.3 compat (authenticated)
        card_resp = client.get("/a2a/app/.well-known/agent-card.json", headers=auth_headers)
        assert card_resp.status_code == 200
        card = card_resp.json()
        assert card["name"] == "ciudadano_voz_urbana_agent"
        assert "español" in card["description"].lower()

        interfaces = card.get("supportedInterfaces") or card.get("supported_interfaces") or []
        versions = {
            item.get("protocolVersion") or item.get("protocol_version")
            for item in interfaces
        }
        assert "0.3" in versions
        assert any(
            item.get("url") == "https://ciudadano-voz-urbana.example.invalid/a2a/app"
            for item in interfaces
        )

        # Reasoning Engine validation (authenticated)
        assert (
            client.post(
                "/api/reasoning_engine",
                json={"class_method": "nonexistent_method", "input": {}},
                headers=auth_headers,
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/reasoning_engine",
                content="{bad-json",
                headers={**auth_headers, "content-type": "application/json"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/reasoning_engine",
                json={"input": {}},
                headers=auth_headers,
            ).status_code
            == 400
        )

    # Second lifespan cycle must not duplicate A2A routes.
    route_count = len(fast_api_mod.app.routes)
    with TestClient(fast_api_mod.app) as client2:
        assert client2.get("/health").status_code == 200
    assert len(fast_api_mod.app.routes) == route_count


def test_no_static_agent_json_terraform_or_node_artifacts() -> None:
    """Verifies ADR-014 & ADR-007 absence of agent.json, deployment/terraform/, and Node/npm."""
    assert not (AGENT_ROOT / "deployment" / "terraform").exists()
    assert list(AGENT_ROOT.rglob("agent.json")) == []
    for forbidden in ("package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml"):
        assert list(AGENT_ROOT.rglob(forbidden)) == []


def test_resolve_app_url_default_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifies resolve_app_url honors APP_URL override and falls back cleanly offline."""
    for var in (
        "APP_URL",
        "GOOGLE_CLOUD_AGENT_ENGINE_ID",
        "VERTEX_AI_REASONING_ENGINE_ID",
    ):
        monkeypatch.delenv(var, raising=False)
    assert resolve_app_url() == "http://0.0.0.0:8000"
    monkeypatch.setenv("APP_URL", "https://voz.example.invalid/")
    assert resolve_app_url() == "https://voz.example.invalid"
