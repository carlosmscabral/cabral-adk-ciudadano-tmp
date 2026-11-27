"""Fail-closed PIN/HMAC session auth, anti-CSWSH Origin check, and rate-limiting (ADR-007).

Protects `/ws`, `/run_live`, `/apps/*`, `/api/reasoning_engine`, `/a2a/*`, and all
non-public surfaces by default:
- Public access is restricted strictly to `/health`, `/`, `/static/*`, and
  `/api/auth/{login,logout,status}`.
- Browser demo PIN cookie (`live_demo_session`) is scoped strictly to `/ws` (and
  `/api/auth/*`); internal ADK & eval routes (`/run_live`, `/apps/*`,
  `/api/reasoning_engine`, `/a2a/*`) require `Authorization: Bearer <LIVE_EVAL_TOKEN>`
  (or `X-Eval-Token`).
- Any truthy `save_live_blob` query parameter on `/run_live` is unconditionally
  rejected to preserve zero raw audio persistence across all routes.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import parse_qsl, urlparse

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from app.config import AgentSettings, load_settings

PUBLIC_EXACT_PATHS = frozenset(
    {
        "/health",
        "/",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/status",
    }
)
_LOCAL_PLAIN_HTTP_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]", "testserver"})
_FALSY_QUERY_VALUES = frozenset({"0", "false", "f", "no", "n", "off"})
_MAX_PIN_LENGTH = 128
_MAX_TRACKED_IPS = 10_000


def _is_run_live_path(path: str) -> bool:
    """Returns True when `path` normalizes to ADK's `/run_live` endpoint."""
    if not path:
        return False
    normalized = re.sub(r"/+", "/", path).rstrip("/").lower()
    return normalized == "/run_live"


def has_truthy_save_live_blob(query_string: bytes | str | None) -> bool:
    """Returns True if any `save_live_blob` query param is present with a non-falsy value."""
    if not query_string:
        return False
    raw = (
        query_string.decode("latin-1", errors="ignore")
        if isinstance(query_string, (bytes, bytearray))
        else str(query_string)
    )
    for key, value in parse_qsl(raw, keep_blank_values=True):
        if key.strip().lower() == "save_live_blob":
            if value.strip().lower() not in _FALSY_QUERY_VALUES:
                return True
    return False


def _header_value(headers: Any, name: str) -> str:
    """Reads a case-insensitive header from either ASGI raw headers or a mapping."""
    target = name.lower()
    if isinstance(headers, (list, tuple)):
        target_bytes = target.encode("latin-1")
        for key, val in headers:
            if isinstance(key, bytes) and key.lower() == target_bytes:
                return val.decode("latin-1") if isinstance(val, bytes) else str(val)
        return ""
    if hasattr(headers, "items"):
        for key, val in headers.items():
            if str(key).lower() == target:
                return str(val)
    return ""


def extract_client_ip(headers: Any, client_host: str | None = None) -> str:
    """Extracts the right-most GFE-appended client IP from X-Forwarded-For or falls back to socket peer."""
    xff = _header_value(headers, "x-forwarded-for")
    if xff:
        parts = [part.strip() for part in xff.split(",") if part.strip()]
        if parts:
            return parts[-1]
    if client_host and client_host.strip():
        return client_host.strip()
    return "unknown"


def is_public_http_path(path: str) -> bool:
    """Returns True ONLY for explicitly allowlisted public HTTP paths without path traversal."""
    if not path or ".." in path.split("/"):
        return False
    if path in PUBLIC_EXACT_PATHS:
        return True
    if path.startswith("/static/") and len(path) > len("/static/"):
        return True
    return False


def sign_session_token(
    signing_key: str,
    *,
    ttl_seconds: int,
    now: float | None = None,
) -> str:
    """Creates a signed `v1.<sid>.<exp>.<sig>` HMAC-SHA256 session cookie token."""
    if not signing_key:
        raise ValueError("DEMO_TOKEN_SIGNING_KEY must be configured to sign sessions.")
    ts = int(time.time() if now is None else now)
    exp = ts + max(1, ttl_seconds)
    sid = secrets.token_hex(16)
    payload = f"v1.{sid}.{exp}"
    sig = hmac.new(
        signing_key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(
    token: str | None,
    signing_key: str,
    *,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Validates a signed session cookie token using constant-time HMAC comparison."""
    if not token or not signing_key:
        return None
    parts = token.strip().split(".")
    if len(parts) != 4:
        return None
    version, sid, exp_str, provided_sig = parts
    if version != "v1" or not sid or len(sid) > 64 or not provided_sig:
        return None
    try:
        exp = int(exp_str)
    except ValueError:
        return None
    current = int(time.time() if now is None else now)
    if exp <= current:
        return None
    payload = f"{version}.{sid}.{exp}"
    expected_sig = hmac.new(
        signing_key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None
    return {"sid": sid, "exp": exp}


def verify_pin(candidate_pin: str, expected_pin: str) -> bool:
    """Compares a submitted PIN against the configured secret in constant time."""
    if not expected_pin or not isinstance(candidate_pin, str) or not candidate_pin:
        return False
    if len(candidate_pin) > _MAX_PIN_LENGTH:
        return False
    return hmac.compare_digest(
        candidate_pin.encode("utf-8"),
        expected_pin.encode("utf-8"),
    )


def verify_eval_token(headers: Any, expected_eval_token: str) -> bool:
    """Validates `Authorization: Bearer <LIVE_EVAL_TOKEN>` or `X-Eval-Token` in constant time."""
    if not expected_eval_token:
        return False
    expected_bytes = expected_eval_token.encode("utf-8")

    auth_header = _header_value(headers, "authorization").strip()
    if auth_header:
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() == "bearer" and token.strip():
            if hmac.compare_digest(token.strip().encode("utf-8"), expected_bytes):
                return True

    x_eval = _header_value(headers, "x-eval-token").strip()
    if x_eval and hmac.compare_digest(x_eval.encode("utf-8"), expected_bytes):
        return True

    return False


def extract_session_cookie(headers: Any, cookie_name: str) -> str | None:
    """Parses a named cookie value from an HTTP or WebSocket Cookie header."""
    raw_cookie = _header_value(headers, "cookie")
    if not raw_cookie:
        return None
    jar: SimpleCookie[str] = SimpleCookie()
    try:
        jar.load(raw_cookie)
    except Exception:
        return None
    morsel = jar.get(cookie_name)
    return morsel.value if morsel is not None else None


def _normalize_origin_header(raw_origin: str) -> str | None:
    """Normalizes an HTTP `Origin` header to `scheme://host[:port]`."""
    cleaned = raw_origin.strip().rstrip("/")
    if not cleaned or cleaned.lower() == "null":
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def validate_ws_origin(
    headers: Any,
    *,
    allowed_origins: tuple[str, ...],
    authenticated_via_eval_token: bool = False,
) -> bool:
    """Enforces strict anti-CSWSH WebSocket Origin validation against allowed origins / Host."""
    raw_origin = _header_value(headers, "origin").strip()
    if not raw_origin:
        # Non-browser automated L2 eval clients authenticated with LIVE_EVAL_TOKEN omit Origin.
        return authenticated_via_eval_token

    origin = _normalize_origin_header(raw_origin)
    if origin is None:
        return False

    allowed_set = set(allowed_origins)
    host = _header_value(headers, "host").strip().lower()
    if host:
        allowed_set.add(f"https://{host}")
        hostname = host.split(":", 1)[0] if not host.startswith("[") else host.split("]", 1)[0] + "]"
        if hostname in _LOCAL_PLAIN_HTTP_HOSTS:
            allowed_set.add(f"http://{host}")

    return origin in allowed_set


class AuthRateLimiter:
    """Bounded in-memory sliding-window tracker for PIN lockouts and per-IP Live session starts."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] | None = None,
        max_tracked_ips: int = _MAX_TRACKED_IPS,
    ) -> None:
        self._clock = clock or time.monotonic
        self._max_tracked_ips = max(16, max_tracked_ips)
        self._pin_failures: OrderedDict[str, deque[float]] = OrderedDict()
        self._session_starts: OrderedDict[str, deque[float]] = OrderedDict()

    def _prune(
        self,
        store: OrderedDict[str, deque[float]],
        key: str,
        window_seconds: int,
        now: float,
    ) -> deque[float]:
        cutoff = now - window_seconds
        bucket = store.get(key)
        if bucket is None:
            bucket = deque()
            store[key] = bucket
        else:
            store.move_to_end(key)
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        while len(store) > self._max_tracked_ips:
            store.popitem(last=False)
        return bucket

    def is_locked_out(
        self,
        client_ip: str,
        *,
        max_failures: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Returns `(True, retry_after_seconds)` if `client_ip` is currently locked out."""
        now = self._clock()
        bucket = self._pin_failures.get(client_ip)
        if not bucket:
            return False, 0
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if not bucket:
            self._pin_failures.pop(client_ip, None)
            return False, 0
        if len(bucket) >= max_failures:
            retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
            return True, retry_after
        return False, 0

    def record_pin_failure(
        self,
        client_ip: str,
        *,
        max_failures: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Records a failed PIN attempt and returns updated `(locked_out, retry_after_seconds)`."""
        now = self._clock()
        bucket = self._prune(self._pin_failures, client_ip, window_seconds, now)
        bucket.append(now)
        if len(bucket) >= max_failures:
            retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
            return True, retry_after
        return False, 0

    def clear_pin_failures(self, client_ip: str) -> None:
        """Clears recorded failed PIN attempts for `client_ip` after a successful login."""
        self._pin_failures.pop(client_ip, None)

    def try_record_session_start(
        self,
        client_ip: str,
        *,
        max_sessions: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Checks and records a new Live WS session start for `client_ip` within the window."""
        now = self._clock()
        bucket = self._prune(self._session_starts, client_ip, window_seconds, now)
        if len(bucket) >= max_sessions:
            retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
            return False, retry_after
        bucket.append(now)
        return True, 0

    def reset(self) -> None:
        """Clears all tracked windows (for deterministic test isolation)."""
        self._pin_failures.clear()
        self._session_starts.clear()


async def _send_json_response(
    send: Any,
    status_code: int,
    payload: dict[str, Any],
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    """Sends an ASGI HTTP JSON response with hardened no-store headers."""
    body = json.dumps(payload).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
        (b"cache-control", b"no-store"),
        (b"x-content-type-options", b"nosniff"),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class FailClosedAuthMiddleware:
    """Pure ASGI middleware enforcing fail-closed auth on HTTP & WS plus anti-CSWSH Origin check."""

    def __init__(
        self,
        app: Any,
        *,
        settings_provider: Callable[[], AgentSettings] = load_settings,
    ) -> None:
        self.app = app
        self._settings_provider = settings_provider

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        scope_type = scope.get("type")
        if scope_type not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        cfg = self._settings_provider()
        path = str(scope.get("path") or "")
        headers = scope.get("headers") or []
        query_string = scope.get("query_string") or b""

        if scope_type == "http":
            if is_public_http_path(path):
                await self.app(scope, receive, send)
                return

            if cfg.auth_required and not verify_eval_token(headers, cfg.live_eval_token):
                if not cfg.live_eval_token:
                    await _send_json_response(
                        send,
                        503,
                        {"detail": "Autenticación no configurada en el servidor."},
                    )
                    return

                cookie_val = extract_session_cookie(headers, cfg.session_cookie_name)
                if (
                    cfg.demo_token_signing_key
                    and verify_session_token(cookie_val, cfg.demo_token_signing_key) is not None
                ):
                    await _send_json_response(
                        send,
                        403,
                        {
                            "detail": (
                                "La sesión por PIN está limitada al canal /ws; "
                                "esta ruta requiere LIVE_EVAL_TOKEN."
                            )
                        },
                    )
                    return

                await _send_json_response(
                    send,
                    401,
                    {"detail": "Autenticación de evaluación requerida."},
                )
                return

            if _is_run_live_path(path) and has_truthy_save_live_blob(query_string):
                await _send_json_response(
                    send,
                    403,
                    {
                        "detail": (
                            "El parámetro save_live_blob está deshabilitado por política "
                            "de cero persistencia de audio."
                        )
                    },
                )
                return

            await self.app(scope, receive, send)
            return

        # WebSocket scope: enforce scoped auth (cookie ONLY on /ws; eval token on /run_live),
        # strict anti-CSWSH Origin check, and unconditional save_live_blob block on /run_live.
        via_eval_token = verify_eval_token(headers, cfg.live_eval_token)
        if cfg.auth_required and not via_eval_token:
            if path != "/ws":
                await send(
                    {
                        "type": "websocket.close",
                        "code": 1008,
                        "reason": "Eval token required",
                    }
                )
                return
            if not cfg.demo_token_signing_key:
                await send(
                    {
                        "type": "websocket.close",
                        "code": 1008,
                        "reason": "Authentication not configured",
                    }
                )
                return
            cookie_val = extract_session_cookie(headers, cfg.session_cookie_name)
            if verify_session_token(cookie_val, cfg.demo_token_signing_key) is None:
                await send(
                    {
                        "type": "websocket.close",
                        "code": 1008,
                        "reason": "Authentication required",
                    }
                )
                return

        if not validate_ws_origin(
            headers,
            allowed_origins=cfg.allowed_origins,
            authenticated_via_eval_token=via_eval_token,
        ):
            await send(
                {
                    "type": "websocket.close",
                    "code": 1008,
                    "reason": "Origin not allowed",
                }
            )
            return

        if _is_run_live_path(path) and has_truthy_save_live_blob(query_string):
            await send(
                {
                    "type": "websocket.close",
                    "code": 1008,
                    "reason": "save_live_blob is disabled",
                }
            )
            return

        await self.app(scope, receive, send)


def register_auth_routes(
    app: FastAPI,
    *,
    rate_limiter: AuthRateLimiter | None = None,
    settings_provider: Callable[[], AgentSettings] = load_settings,
) -> AuthRateLimiter:
    """Registers `/api/auth/login`, `/api/auth/logout`, and `/api/auth/status` on `app`."""
    limiter = rate_limiter or AuthRateLimiter()
    app.state.auth_rate_limiter = limiter

    @app.post("/api/auth/login")
    async def auth_login(request: Request) -> Response:
        cfg = settings_provider()
        if not cfg.auth_required:
            return JSONResponse(
                status_code=200,
                content={
                    "authenticated": True,
                    "auth_required": False,
                    "expires_in_seconds": cfg.session_cookie_ttl_seconds,
                },
                headers={"Cache-Control": "no-store"},
            )

        if not cfg.demo_access_pin or not cfg.demo_token_signing_key:
            return JSONResponse(
                status_code=503,
                content={"detail": "Acceso por PIN no configurado en este entorno."},
                headers={"Cache-Control": "no-store"},
            )

        client_host = request.client.host if request.client else None
        client_ip = extract_client_ip(request.headers, client_host)
        locked, retry_after = limiter.is_locked_out(
            client_ip,
            max_failures=cfg.auth_max_failures,
            window_seconds=cfg.auth_lockout_window_seconds,
        )
        if locked:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": (
                        "Demasiados intentos fallidos. Espera unos minutos antes de "
                        "intentar nuevamente."
                    ),
                    "retry_after_seconds": retry_after,
                },
                headers={
                    "Retry-After": str(retry_after),
                    "Cache-Control": "no-store",
                },
            )

        try:
            body = await request.json()
        except Exception:
            return JSONResponse(
                status_code=400,
                content={"detail": "Solicitud JSON inválida."},
                headers={"Cache-Control": "no-store"},
            )

        if not isinstance(body, dict) or not isinstance(body.get("pin"), str):
            return JSONResponse(
                status_code=400,
                content={"detail": "Debes ingresar el código PIN de acceso."},
                headers={"Cache-Control": "no-store"},
            )

        candidate_pin = body["pin"].strip()
        if not verify_pin(candidate_pin, cfg.demo_access_pin):
            now_locked, retry_after = limiter.record_pin_failure(
                client_ip,
                max_failures=cfg.auth_max_failures,
                window_seconds=cfg.auth_lockout_window_seconds,
            )
            if now_locked:
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": (
                            "Cuenta temporalmente bloqueada por intentos fallidos. "
                            "Espera antes de volver a intentar."
                        ),
                        "retry_after_seconds": retry_after,
                    },
                    headers={
                        "Retry-After": str(retry_after),
                        "Cache-Control": "no-store",
                    },
                )
            return JSONResponse(
                status_code=401,
                content={"detail": "PIN incorrecto."},
                headers={"Cache-Control": "no-store"},
            )

        limiter.clear_pin_failures(client_ip)
        token = sign_session_token(
            cfg.demo_token_signing_key,
            ttl_seconds=cfg.session_cookie_ttl_seconds,
        )
        response = JSONResponse(
            status_code=200,
            content={
                "authenticated": True,
                "auth_required": True,
                "expires_in_seconds": cfg.session_cookie_ttl_seconds,
            },
            headers={"Cache-Control": "no-store"},
        )
        response.set_cookie(
            key=cfg.session_cookie_name,
            value=token,
            max_age=cfg.session_cookie_ttl_seconds,
            path="/",
            httponly=True,
            secure=cfg.cookie_secure,
            samesite="strict",
        )
        return response

    @app.post("/api/auth/logout")
    async def auth_logout() -> Response:
        cfg = settings_provider()
        response = JSONResponse(
            status_code=200,
            content={"authenticated": False},
            headers={"Cache-Control": "no-store"},
        )
        response.delete_cookie(
            key=cfg.session_cookie_name,
            path="/",
            httponly=True,
            secure=cfg.cookie_secure,
            samesite="strict",
        )
        return response

    @app.get("/api/auth/status")
    async def auth_status(request: Request) -> Response:
        cfg = settings_provider()
        configured = bool(cfg.demo_access_pin and cfg.demo_token_signing_key)
        authenticated = False
        if not cfg.auth_required:
            authenticated = True
        elif verify_eval_token(request.headers, cfg.live_eval_token):
            authenticated = True
        elif cfg.demo_token_signing_key:
            cookie_val = extract_session_cookie(request.headers, cfg.session_cookie_name)
            authenticated = (
                verify_session_token(cookie_val, cfg.demo_token_signing_key) is not None
            )

        return JSONResponse(
            status_code=200,
            content={
                "authenticated": authenticated,
                "auth_required": cfg.auth_required,
                "configured": configured,
                "max_session_seconds": cfg.max_live_session_seconds,
                "voice": cfg.live_voice_name,
            },
            headers={"Cache-Control": "no-store"},
        )

    return limiter
