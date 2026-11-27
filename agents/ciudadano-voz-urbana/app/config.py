"""Runtime configuration loader for the ciudadano-voz-urbana Gemini Live ADK agent.

Reads environment variables lazily when called so importing this module produces
zero network or filesystem side effects. Enforces regional Vertex AI Live routing
(`LIVE_LOCATION="us-central1"`, never `"global"`) per ADR-007 and W3-00 probe findings.
"""
from __future__ import annotations

import dataclasses
import os
from urllib.parse import urlparse

DEFAULT_LIVE_MODEL_NAME = "gemini-3.8-live"
DEFAULT_LIVE_FALLBACK_MODEL_NAME = "gemini-live-2.5-flash-native-audio"
DEFAULT_LIVE_LOCATION = "us-central1"
DEFAULT_LIVE_VOICE_NAME = "Aoede"
DEFAULT_LIVE_LANGUAGE_CODE = "es-419"


def _parse_bool(raw: str | None, *, default: bool) -> bool:
    """Parses boolean environment flags failing closed to `default` when ambiguous."""
    if raw is None or not raw.strip():
        return default
    cleaned = raw.strip().lower()
    if cleaned in ("0", "false", "no", "off"):
        return False
    if cleaned in ("1", "true", "yes", "on"):
        return True
    return default


def _parse_positive_int(raw: str | None, *, default: int, minimum: int = 1) -> int:
    """Parses a bounded positive integer from an environment variable."""
    if raw is None or not raw.strip():
        return default
    try:
        parsed = int(raw.strip())
    except ValueError:
        return default
    return max(minimum, parsed)


def _normalize_origin(raw_url: str) -> str | None:
    """Extracts a canonical `scheme://host[:port]` origin from a URL or origin string."""
    cleaned = raw_url.strip().rstrip("/")
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _parse_allowed_origins() -> tuple[str, ...]:
    """Collects normalized allowed WebSocket origins from env vars and APP_URL."""
    origins: list[str] = []
    seen: set[str] = set()
    for env_key in ("ALLOWED_ORIGINS", "ALLOW_ORIGINS", "APP_URL"):
        raw = os.environ.get(env_key, "")
        for item in raw.split(","):
            norm = _normalize_origin(item)
            if norm and norm not in seen:
                seen.add(norm)
                origins.append(norm)
    return tuple(origins)


@dataclasses.dataclass(frozen=True)
class AgentSettings:
    """Explicit runtime, Gemini Live, Auth, and FinOps settings for ciudadano-voz-urbana."""

    root_agent_name: str
    app_name: str
    live_model_name: str
    live_fallback_model_name: str
    live_location: str
    live_voice_name: str
    live_language_code: str
    runtime_location: str
    otel_capture_content: str
    auth_required: bool
    demo_access_pin: str
    demo_token_signing_key: str
    live_eval_token: str
    session_cookie_name: str
    session_cookie_ttl_seconds: int
    cookie_secure: bool
    auth_max_failures: int
    auth_lockout_window_seconds: int
    max_concurrent_live_sessions: int
    max_sessions_per_ip_window: int
    max_live_session_seconds: int
    live_session_warning_seconds: int
    live_idle_timeout_seconds: int
    max_pcm_frame_bytes: int
    max_text_frame_bytes: int
    allowed_origins: tuple[str, ...]


def load_settings() -> AgentSettings:
    """Loads environment configuration lazily at runtime with regional Live guardrails."""
    live_location = (
        os.environ.get("LIVE_LOCATION", DEFAULT_LIVE_LOCATION).strip()
        or DEFAULT_LIVE_LOCATION
    )
    if live_location.lower() == "global":
        raise ValueError(
            "LIVE_LOCATION cannot be 'global' for Vertex AI Gemini Live API "
            "(returns 1008 Publisher model not found); use a regional location such as 'us-central1'."
        )

    runtime_location = (
        os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_LOCATION")
        or os.environ.get("GOOGLE_CLOUD_LOCATION")
        or live_location
    ).strip() or DEFAULT_LIVE_LOCATION

    live_model_name = (
        os.environ.get("LIVE_MODEL_NAME")
        or os.environ.get("LIVE_MODEL")
        or DEFAULT_LIVE_MODEL_NAME
    ).strip() or DEFAULT_LIVE_MODEL_NAME

    live_fallback_model_name = (
        os.environ.get("LIVE_FALLBACK_MODEL_NAME", DEFAULT_LIVE_FALLBACK_MODEL_NAME).strip()
        or DEFAULT_LIVE_FALLBACK_MODEL_NAME
    )

    return AgentSettings(
        root_agent_name=os.environ.get(
            "ADK_ROOT_AGENT_NAME", "ciudadano_voz_urbana_agent"
        ),
        app_name=os.environ.get("ADK_APP_NAME", "app"),
        live_model_name=live_model_name,
        live_fallback_model_name=live_fallback_model_name,
        live_location=live_location,
        live_voice_name=os.environ.get("LIVE_VOICE_NAME", DEFAULT_LIVE_VOICE_NAME).strip()
        or DEFAULT_LIVE_VOICE_NAME,
        live_language_code=os.environ.get(
            "LIVE_LANGUAGE_CODE", DEFAULT_LIVE_LANGUAGE_CODE
        ).strip()
        or DEFAULT_LIVE_LANGUAGE_CODE,
        runtime_location=runtime_location,
        otel_capture_content=os.environ.get(
            "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
            "SPAN_AND_EVENT",
        ),
        auth_required=_parse_bool(os.environ.get("AUTH_REQUIRED"), default=True),
        demo_access_pin=os.environ.get("DEMO_ACCESS_PIN", "").strip(),
        demo_token_signing_key=os.environ.get("DEMO_TOKEN_SIGNING_KEY", "").strip(),
        live_eval_token=os.environ.get("LIVE_EVAL_TOKEN", "").strip(),
        session_cookie_name="live_demo_session",
        session_cookie_ttl_seconds=_parse_positive_int(
            os.environ.get("DEMO_SESSION_TTL_SECONDS"), default=600, minimum=60
        ),
        cookie_secure=_parse_bool(os.environ.get("DEMO_COOKIE_SECURE"), default=True),
        auth_max_failures=_parse_positive_int(
            os.environ.get("AUTH_MAX_FAILURES"), default=5, minimum=1
        ),
        auth_lockout_window_seconds=_parse_positive_int(
            os.environ.get("AUTH_LOCKOUT_WINDOW_SECONDS"), default=600, minimum=30
        ),
        max_concurrent_live_sessions=_parse_positive_int(
            os.environ.get("MAX_CONCURRENT_LIVE_SESSIONS"), default=5, minimum=1
        ),
        max_sessions_per_ip_window=_parse_positive_int(
            os.environ.get("MAX_SESSIONS_PER_IP_WINDOW"), default=3, minimum=1
        ),
        max_live_session_seconds=_parse_positive_int(
            os.environ.get("MAX_LIVE_SESSION_SECONDS"), default=300, minimum=1
        ),
        live_session_warning_seconds=_parse_positive_int(
            os.environ.get("LIVE_SESSION_WARNING_SECONDS"), default=30, minimum=1
        ),
        live_idle_timeout_seconds=_parse_positive_int(
            os.environ.get("LIVE_IDLE_TIMEOUT_SECONDS"), default=60, minimum=1
        ),
        max_pcm_frame_bytes=_parse_positive_int(
            os.environ.get("MAX_PCM_FRAME_BYTES"), default=65536, minimum=320
        ),
        max_text_frame_bytes=_parse_positive_int(
            os.environ.get("MAX_TEXT_FRAME_BYTES"), default=8192, minimum=256
        ),
        allowed_origins=_parse_allowed_origins(),
    )
