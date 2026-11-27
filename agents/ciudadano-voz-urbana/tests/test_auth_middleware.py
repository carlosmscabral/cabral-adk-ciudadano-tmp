"""Offline L1 tests for fail-closed PIN/HMAC auth middleware, lockout, and anti-CSWSH Origin check."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.auth import (
    AuthRateLimiter,
    extract_client_ip,
    has_truthy_save_live_blob,
    is_public_http_path,
    sign_session_token,
    validate_ws_origin,
    verify_pin,
    verify_session_token,
)

TEST_PIN = "VOZ-311-DEMO"
TEST_SIGNING_KEY = "unit-test-hmac-signing-key-32bytes"
TEST_EVAL_TOKEN = "eval-token-unit-test-only"


def _configure_auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sets deterministic offline auth secrets via env vars (zero hardcoded prod creds)."""
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("DEMO_ACCESS_PIN", TEST_PIN)
    monkeypatch.setenv("DEMO_TOKEN_SIGNING_KEY", TEST_SIGNING_KEY)
    monkeypatch.setenv("LIVE_EVAL_TOKEN", TEST_EVAL_TOKEN)
    monkeypatch.setenv("DEMO_COOKIE_SECURE", "true")
    monkeypatch.setenv("AUTH_MAX_FAILURES", "5")
    monkeypatch.setenv("AUTH_LOCKOUT_WINDOW_SECONDS", "600")


def test_public_allowlist_and_path_traversal_blocked() -> None:
    """Verifies only explicitly allowlisted paths are public and path traversal is denied."""
    assert is_public_http_path("/health") is True
    assert is_public_http_path("/") is True
    assert is_public_http_path("/static/app.js") is True
    assert is_public_http_path("/api/auth/login") is True
    assert is_public_http_path("/api/auth/logout") is True
    assert is_public_http_path("/api/auth/status") is True

    for protected in (
        "/ws",
        "/run_live",
        "/apps/app",
        "/list-apps",
        "/api/reasoning_engine",
        "/a2a/app/.well-known/agent-card.json",
        "/static/../apps/app",
        "/static/",
    ):
        assert is_public_http_path(protected) is False


def test_extract_client_ip_uses_rightmost_xff_against_spoofing() -> None:
    """Verifies right-most X-Forwarded-For IP (Cloud Run GFE) is chosen over spoofed left entries."""
    headers = {"X-Forwarded-For": "1.2.3.4, 198.51.100.77"}
    assert extract_client_ip(headers, "10.0.0.1") == "198.51.100.77"
    assert extract_client_ip({}, "10.0.0.2") == "10.0.0.2"


def test_hmac_session_cookie_sign_verify_and_expiry() -> None:
    """Verifies signed cookie HMAC integrity, tamper detection, and expiration."""
    token = sign_session_token(TEST_SIGNING_KEY, ttl_seconds=600, now=1000.0)
    assert verify_session_token(token, TEST_SIGNING_KEY, now=1200.0) is not None
    assert verify_session_token(token, TEST_SIGNING_KEY, now=1601.0) is None
    assert verify_session_token(token + "a", TEST_SIGNING_KEY, now=1200.0) is None
    assert verify_session_token(token, "wrong-key", now=1200.0) is None
    assert verify_pin(TEST_PIN, TEST_PIN) is True
    assert verify_pin("wrong", TEST_PIN) is False
    assert verify_pin("", "") is False


def test_ws_origin_validation_anti_cswsh() -> None:
    """Verifies anti-CSWSH WebSocket Origin enforcement for browsers and eval clients."""
    same_origin_headers = {"host": "voz.example.invalid", "origin": "https://voz.example.invalid"}
    assert validate_ws_origin(same_origin_headers, allowed_origins=()) is True

    evil_headers = {"host": "voz.example.invalid", "origin": "https://evil.example.invalid"}
    assert validate_ws_origin(evil_headers, allowed_origins=()) is False

    # Missing Origin is rejected for browser/cookie sessions, allowed ONLY for eval token clients.
    no_origin = {"host": "voz.example.invalid"}
    assert validate_ws_origin(no_origin, allowed_origins=(), authenticated_via_eval_token=False) is False
    assert validate_ws_origin(no_origin, allowed_origins=(), authenticated_via_eval_token=True) is True

    # Localhost allows http:// for gcloud run services proxy and TestClient.
    local_headers = {"host": "localhost:8080", "origin": "http://localhost:8080"}
    assert validate_ws_origin(local_headers, allowed_origins=()) is True


def test_fail_closed_when_secrets_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifies server returns 503 (never degrades to open) when secrets are unset."""
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.delenv("DEMO_ACCESS_PIN", raising=False)
    monkeypatch.delenv("DEMO_TOKEN_SIGNING_KEY", raising=False)
    monkeypatch.delenv("LIVE_EVAL_TOKEN", raising=False)

    import app.fast_api_app as fast_api_mod

    fast_api_mod.app.state.auth_rate_limiter.reset()
    with TestClient(fast_api_mod.app) as client:
        assert client.get("/health").status_code == 200
        status = client.get("/api/auth/status")
        assert status.status_code == 200
        assert status.json()["authenticated"] is False
        assert status.json()["configured"] is False

        login = client.post("/api/auth/login", json={"pin": "anything"})
        assert login.status_code == 503

        protected = client.post(
            "/api/reasoning_engine",
            json={"class_method": "query", "input": {}},
        )
        assert protected.status_code == 503

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}):
                pass
        assert exc_info.value.code == 1008


def test_login_cookie_attributes_protected_routes_logout_and_eval_bearer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies login cookie flags, protected HTTP/WS routes, logout, and Bearer/X-Eval-Token."""
    _configure_auth_env(monkeypatch)
    import app.fast_api_app as fast_api_mod

    fast_api_mod.app.state.auth_rate_limiter.reset()
    with TestClient(fast_api_mod.app, base_url="https://testserver") as client:
        # Public endpoints stay reachable without auth.
        assert client.get("/health").status_code == 200
        assert client.get("/").status_code == 200
        assert client.get("/static/app.js").status_code == 200

        # Protected endpoints fail closed with 401/1008 when unauthenticated.
        assert client.get("/apps/app").status_code == 401
        assert client.post("/api/reasoning_engine", json={}).status_code == 401
        with pytest.raises(WebSocketDisconnect) as ws_exc:
            with client.websocket_connect("/ws", headers={"Origin": "https://testserver"}):
                pass
        assert ws_exc.value.code == 1008
        with pytest.raises(WebSocketDisconnect) as run_live_exc:
            with client.websocket_connect("/run_live", headers={"Origin": "https://testserver"}):
                pass
        assert run_live_exc.value.code == 1008

        # Login with correct PIN sets HttpOnly; Secure; SameSite=Strict cookie.
        login = client.post("/api/auth/login", json={"pin": TEST_PIN})
        assert login.status_code == 200
        assert login.json()["authenticated"] is True
        set_cookie = login.headers.get("set-cookie", "")
        assert "live_demo_session=" in set_cookie
        assert "httponly" in set_cookie.lower()
        assert "secure" in set_cookie.lower()
        assert "samesite=strict" in set_cookie.lower()

        # Status confirms authenticated and NEVER leaks secrets.
        status_resp = client.get("/api/auth/status")
        assert status_resp.status_code == 200
        raw_status = status_resp.text
        assert status_resp.json()["authenticated"] is True
        assert TEST_PIN not in raw_status
        assert TEST_SIGNING_KEY not in raw_status
        assert TEST_EVAL_TOKEN not in raw_status

        # Browser demo PIN cookie IS accepted on /ws (with valid same-origin header).
        login_cookie = client.cookies.get("live_demo_session")
        assert login_cookie
        demo_ws_headers = {
            "Cookie": f"live_demo_session={login_cookie}",
            "Origin": "https://testserver",
        }

        class _ImmediateEmptyRunner:
            async def run_live(self, **_kwargs: object):
                if False:
                    yield None

        prev_runner = getattr(fast_api_mod.app.state, "runner", None)
        fast_api_mod.app.state.runner = _ImmediateEmptyRunner()
        try:
            with client.websocket_connect("/ws", headers=demo_ws_headers) as ws:
                ready = ws.receive_json()
                assert ready["type"] == "session_ready"
        finally:
            fast_api_mod.app.state.runner = prev_runner

        # Browser demo PIN cookie is scoped strictly to /ws & /api/auth/* —
        # internal ADK & eval routes MUST reject demo cookie auth (403 / WS 1008).
        assert client.get("/apps/app").status_code == 403
        assert (
            client.post(
                "/api/reasoning_engine",
                json={"class_method": "nonexistent_method", "input": {}},
            ).status_code
            == 403
        )
        assert client.get("/a2a/app/.well-known/agent-card.json").status_code == 403
        with pytest.raises(WebSocketDisconnect) as run_live_cookie_exc:
            with client.websocket_connect(
                "/run_live?app_name=app&user_id=u&session_id=s",
                headers=demo_ws_headers,
            ):
                pass
        assert run_live_cookie_exc.value.code == 1008
        assert run_live_cookie_exc.value.reason == "Eval token required"

        # Logout clears cookie and re-locks protected endpoints with 401.
        logout = client.post("/api/auth/logout")
        assert logout.status_code == 200
        assert client.get("/api/auth/status").json()["authenticated"] is False
        assert client.post("/api/reasoning_engine", json={}).status_code == 401

        # Automated L2 eval client works with Authorization: Bearer <LIVE_EVAL_TOKEN>.
        bearer_headers = {"Authorization": "Bearer " + TEST_EVAL_TOKEN}
        re_bearer = client.post(
            "/api/reasoning_engine",
            json={"class_method": "nonexistent_method", "input": {}},
            headers=bearer_headers,
        )
        assert re_bearer.status_code == 404
        a2a_bearer = client.get(
            "/a2a/app/.well-known/agent-card.json",
            headers=bearer_headers,
        )
        assert a2a_bearer.status_code == 200
        apps_bearer = client.get(
            "/apps/app/users/eval-cli-user/sessions",
            headers=bearer_headers,
        )
        assert apps_bearer.status_code == 200

        # Also supports X-Eval-Token header for RFC compatibility.
        re_xeval = client.post(
            "/api/reasoning_engine",
            json={"class_method": "nonexistent_method", "input": {}},
            headers={"X-Eval-Token": TEST_EVAL_TOKEN},
        )
        assert re_xeval.status_code == 404


def test_save_live_blob_query_parser_and_run_live_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies ?save_live_blob=true (or any truthy value) is rejected on /run_live even with Bearer."""
    assert has_truthy_save_live_blob(b"") is False
    assert has_truthy_save_live_blob(b"app_name=app&modalities=AUDIO") is False
    assert has_truthy_save_live_blob(b"save_live_blob=false") is False
    assert has_truthy_save_live_blob(b"save_live_blob=0") is False
    assert has_truthy_save_live_blob(b"save_live_blob=no&save_live_blob=off") is False

    for truthy_qs in (
        b"save_live_blob=true",
        b"save_live_blob=1",
        b"save_live_blob=yes",
        b"save_live_blob=on",
        b"SAVE_LIVE_BLOB=True",
        b"save_live_blob=",
        b"save_live_blob=false&save_live_blob=true",
    ):
        assert has_truthy_save_live_blob(truthy_qs) is True

    _configure_auth_env(monkeypatch)
    import app.fast_api_app as fast_api_mod

    fast_api_mod.app.state.auth_rate_limiter.reset()
    bearer_headers = {"Authorization": "Bearer " + TEST_EVAL_TOKEN}
    with TestClient(fast_api_mod.app, base_url="https://testserver") as client:
        # WebSocket /run_live with truthy save_live_blob is rejected even with valid Bearer token.
        for bad_path in (
            "/run_live?app_name=app&user_id=u&session_id=s&save_live_blob=true",
            "/run_live?app_name=app&save_live_blob=1",
            "/run_live?save_live_blob=false&save_live_blob=true",
            "wss://testserver//run_live?save_live_blob=true",
        ):
            with pytest.raises(WebSocketDisconnect) as blob_ws_exc:
                with client.websocket_connect(bad_path, headers=bearer_headers):
                    pass
            assert blob_ws_exc.value.code == 1008
            assert blob_ws_exc.value.reason == "save_live_blob is disabled"

        # HTTP probe on /run_live?save_live_blob=true also fails closed with HTTP 403.
        http_blob = client.get(
            "/run_live?app_name=app&save_live_blob=true",
            headers=bearer_headers,
        )
        assert http_blob.status_code == 403

        # Even when AUTH_REQUIRED=false (local dev), save_live_blob=true remains blocked.
        monkeypatch.setenv("AUTH_REQUIRED", "false")
        assert client.get("/run_live?save_live_blob=true").status_code == 403
        with pytest.raises(WebSocketDisconnect) as dev_blob_exc:
            with client.websocket_connect(
                "/run_live?save_live_blob=true",
                headers={"Origin": "https://testserver"},
            ):
                pass
        assert dev_blob_exc.value.code == 1008
        assert dev_blob_exc.value.reason == "save_live_blob is disabled"


def test_pin_lockout_enforces_5_failures_per_10_minutes_with_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies brute-force PIN lockout returns 429 with Retry-After after 5 failures."""
    _configure_auth_env(monkeypatch)
    import app.fast_api_app as fast_api_mod

    now = [1000.0]
    fast_api_mod.app.state.auth_rate_limiter._clock = lambda: now[0]
    fast_api_mod.app.state.auth_rate_limiter.reset()

    with TestClient(fast_api_mod.app, base_url="https://testserver") as client:
        ip_headers = {"X-Forwarded-For": "203.0.113.50"}
        for attempt in range(4):
            resp = client.post("/api/auth/login", json={"pin": f"bad-{attempt}"}, headers=ip_headers)
            assert resp.status_code == 401

        # 5th failure triggers lockout (429 + Retry-After).
        fifth = client.post("/api/auth/login", json={"pin": "bad-4"}, headers=ip_headers)
        assert fifth.status_code == 429
        assert int(fifth.headers["retry-after"]) > 0

        # Even correct PIN is blocked while locked out.
        blocked = client.post("/api/auth/login", json={"pin": TEST_PIN}, headers=ip_headers)
        assert blocked.status_code == 429

        # Different client IP is not locked out.
        other_ip = client.post(
            "/api/auth/login",
            json={"pin": TEST_PIN},
            headers={"X-Forwarded-For": "203.0.113.99"},
        )
        assert other_ip.status_code == 200

        # After 10-minute window expires, original IP can log in again.
        now[0] += 601.0
        recovered = client.post("/api/auth/login", json={"pin": TEST_PIN}, headers=ip_headers)
        assert recovered.status_code == 200

    # Restore monotonic clock on shared app state.
    fast_api_mod.app.state.auth_rate_limiter = AuthRateLimiter()
