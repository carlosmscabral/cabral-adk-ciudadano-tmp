"""Bidirectional WebSocket (`/ws`) handler for Gemini Live voice + protocol cards (ADR-007).

Bridges browser AudioWorklet PCM frames (16 kHz upstream, 24 kHz downstream) and
JSON control/transcript/tool-card messages to ADK `Runner.run_live()` with:
- Proper ADK 2.15 `output_transcription` deduplication (replace/finalize on `finished=True`)
- Instant `interrupted` barge-in signal
- FinOps concurrency cap (5 sessions), hard duration cap (300s + 30s warning), idle timeout (60s)
- Bounded frame sizes and zero raw audio persistence (`save_live_blob=False`, `save_live_audio=False`)
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import secrets
import time
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from google.adk.agents.live_request_queue import LiveRequestQueue
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.genai import types

from app.auth import AuthRateLimiter, extract_client_ip
from app.config import AgentSettings, load_settings

_TOOL_CARD_TYPE_MAP: dict[str, str] = {
    "registrar_incidencia_urbana": "incident_receipt",
    "consultar_calendario_recoleccion_residuos": "waste_schedule",
    "consultar_tipos_incidencia_urbana": "sla_catalog",
    "consultar_estado_incidencia_urbana": "ticket_status",
}


def classify_tool_card(tool_name: str, response: Any) -> str:
    """Maps a tool name and response payload to its visual protocol card type."""
    if isinstance(response, dict) and response.get("estado") == "error":
        return "error"
    return _TOOL_CARD_TYPE_MAP.get(tool_name, "tool_result")


def build_live_run_config(cfg: AgentSettings) -> RunConfig:
    """Constructs the hardened ADK Live RunConfig with zero raw audio persistence."""
    speech_config = types.SpeechConfig(
        voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                voice_name=cfg.live_voice_name
            )
        ),
        language_code=cfg.live_language_code,
    )
    # Note: Do NOT pass enable_affective_dialog or proactivity on gemini-3.8-live (ADR-007).
    return RunConfig(
        streaming_mode=StreamingMode.BIDI,
        response_modalities=[types.Modality.AUDIO],
        speech_config=speech_config,
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        session_resumption=types.SessionResumptionConfig(),
        save_live_blob=False,
    )


class TranscriptState:
    """Tracks per-role turn transcription to prevent ADK 2.15 `finished=True` duplication.

    ADK `Runner.run_live` emits incremental `output_transcription` chunks (`finished=False`)
    followed by a final consolidated event (`finished=True`) carrying the full turn text.
    Replacing/finalizing on `finished=True` prevents duplicating the transcript.
    """

    def __init__(self) -> None:
        self._buffers: dict[str, str] = {"user": "", "assistant": ""}

    def apply(self, role: str, text: str, finished: bool) -> dict[str, Any] | None:
        """Processes a transcription fragment and returns the normalized wire event."""
        if not isinstance(text, str):
            return None
        if not text and not finished:
            return None

        if finished:
            # Replace/finalize active bubble with consolidated text instead of concatenating.
            final_text = text if text else self._buffers.get(role, "")
            self._buffers[role] = ""
            if not final_text:
                return None
            return {
                "type": "transcript",
                "role": role,
                "text": final_text,
                "finished": True,
                "replace": True,
            }

        accumulated = self._buffers.get(role, "") + text
        self._buffers[role] = accumulated
        return {
            "type": "transcript",
            "role": role,
            "text": accumulated,
            "delta": text,
            "finished": False,
            "replace": True,
        }

    def reset_role(self, role: str) -> None:
        """Clears the active partial buffer for a role (e.g., on barge-in or turn end)."""
        self._buffers[role] = ""


def translate_adk_event(
    event: Any,
    transcript_state: TranscriptState,
) -> list[bytes | dict[str, Any]]:
    """Translates a single ADK Live `Event` into ordered wire frames (PCM bytes / JSON dicts)."""
    frames: list[bytes | dict[str, Any]] = []

    if getattr(event, "interrupted", False):
        transcript_state.reset_role("assistant")
        frames.append({"type": "interrupted"})

    content = getattr(event, "content", None)
    parts = getattr(content, "parts", None) or []
    for part in parts:
        inline_data = getattr(part, "inline_data", None)
        if inline_data is not None:
            mime = str(getattr(inline_data, "mime_type", "") or "").lower()
            raw_bytes = getattr(inline_data, "data", None)
            if mime.startswith("audio/pcm") and isinstance(raw_bytes, (bytes, bytearray)) and raw_bytes:
                frames.append(bytes(raw_bytes))

        fn_call = getattr(part, "function_call", None)
        if fn_call is not None:
            fn_name = str(getattr(fn_call, "name", "") or "")
            if fn_name:
                frames.append(
                    {
                        "type": "tool_call",
                        "name": fn_name,
                        "status": "running",
                    }
                )

        fn_resp = getattr(part, "function_response", None)
        if fn_resp is not None:
            fn_name = str(getattr(fn_resp, "name", "") or "")
            resp_data = getattr(fn_resp, "response", None)
            if fn_name:
                frames.append(
                    {
                        "type": "tool_result",
                        "name": fn_name,
                        "card_type": classify_tool_card(fn_name, resp_data),
                        "data": resp_data if isinstance(resp_data, dict) else {"result": resp_data},
                    }
                )

    input_tr = getattr(event, "input_transcription", None)
    if input_tr is not None:
        msg = transcript_state.apply(
            "user",
            str(getattr(input_tr, "text", "") or ""),
            bool(getattr(input_tr, "finished", False)),
        )
        if msg is not None:
            frames.append(msg)

    output_tr = getattr(event, "output_transcription", None)
    if output_tr is not None:
        msg = transcript_state.apply(
            "assistant",
            str(getattr(output_tr, "text", "") or ""),
            bool(getattr(output_tr, "finished", False)),
        )
        if msg is not None:
            frames.append(msg)

    if getattr(event, "turn_complete", False):
        transcript_state.reset_role("assistant")
        frames.append({"type": "turn_complete"})

    return frames


class LiveSessionManager:
    """Tracks active concurrent Live WebSocket sessions with atomic non-blocking acquire/release."""

    def __init__(self, max_concurrent_sessions: int = 5) -> None:
        self._max_concurrent = max(1, max_concurrent_sessions)
        self._active = 0
        self._lock = asyncio.Lock()

    @property
    def active_sessions(self) -> int:
        """Returns the current count of active Live WebSocket sessions."""
        return self._active

    def set_limit(self, max_concurrent_sessions: int) -> None:
        """Updates concurrency cap dynamically from runtime settings."""
        self._max_concurrent = max(1, max_concurrent_sessions)

    async def try_acquire(self, limit: int | None = None) -> bool:
        """Atomically acquires a Live session slot or returns False when at capacity."""
        async with self._lock:
            cap = self._max_concurrent if limit is None else max(1, limit)
            if self._active >= cap:
                return False
            self._active += 1
            return True

    async def release(self) -> None:
        """Releases a previously acquired Live session slot."""
        async with self._lock:
            if self._active > 0:
                self._active -= 1


def register_live_ws_routes(
    app: FastAPI,
    *,
    session_manager: LiveSessionManager | None = None,
    settings_provider: Callable[[], AgentSettings] = load_settings,
    watchdog_tick_seconds: float = 0.5,
) -> LiveSessionManager:
    """Registers the `/ws` bidirectional Gemini Live WebSocket endpoint on `app`."""
    manager = session_manager or LiveSessionManager()
    app.state.live_session_manager = manager
    app.state.live_watchdog_tick_seconds = watchdog_tick_seconds

    @app.websocket("/ws")
    async def live_voice_websocket(websocket: WebSocket) -> None:
        cfg = settings_provider()
        manager.set_limit(cfg.max_concurrent_live_sessions)

        # Per-IP Live session start rate limit (FinOps / abuse guardrail).
        rate_limiter: AuthRateLimiter | None = getattr(
            app.state, "auth_rate_limiter", None
        )
        client_host = websocket.client.host if websocket.client else None
        client_ip = extract_client_ip(websocket.headers, client_host)
        if rate_limiter is not None:
            allowed, _retry_after = rate_limiter.try_record_session_start(
                client_ip,
                max_sessions=cfg.max_sessions_per_ip_window,
                window_seconds=cfg.auth_lockout_window_seconds,
            )
            if not allowed:
                await websocket.close(
                    code=1008,
                    reason="Límite de sesiones por IP alcanzado",
                )
                return

        acquired = await manager.try_acquire(limit=cfg.max_concurrent_live_sessions)
        if not acquired:
            await websocket.close(
                code=1013,
                reason="Capacidad máxima de sesiones de voz alcanzada",
            )
            return

        await websocket.accept()
        runner = getattr(app.state, "runner", None)
        if runner is None:
            await websocket.send_json(
                {"type": "session_ended", "reason": "runner_unavailable"}
            )
            await websocket.close(code=1011, reason="Runner unavailable")
            await manager.release()
            return

        session_id = f"live-{secrets.token_hex(8)}"
        user_id = f"ciudadano-{secrets.token_hex(4)}"
        live_queue = LiveRequestQueue()
        queue_closed = False

        def _close_queue_once() -> None:
            nonlocal queue_closed
            if not queue_closed:
                queue_closed = True
                with contextlib.suppress(Exception):
                    live_queue.close()

        started_at = time.monotonic()
        last_activity_at = started_at
        transcript_state = TranscriptState()
        run_config = build_live_run_config(cfg)
        tick = float(getattr(app.state, "live_watchdog_tick_seconds", watchdog_tick_seconds))

        try:
            await websocket.send_json(
                {
                    "type": "session_ready",
                    "session_id": session_id,
                    "max_seconds": cfg.max_live_session_seconds,
                    "idle_timeout_seconds": cfg.live_idle_timeout_seconds,
                    "voice": cfg.live_voice_name,
                }
            )

            async def upstream_reader() -> str:
                nonlocal last_activity_at
                while True:
                    try:
                        message = await websocket.receive()
                    except WebSocketDisconnect:
                        return "client_disconnected"

                    msg_type = message.get("type")
                    if msg_type == "websocket.disconnect":
                        return "client_disconnected"

                    raw_bytes = message.get("bytes")
                    if raw_bytes is not None:
                        if len(raw_bytes) > cfg.max_pcm_frame_bytes:
                            await websocket.send_json(
                                {
                                    "type": "error",
                                    "code": "FRAME_TOO_LARGE",
                                    "message": "El bloque de audio excede el tamaño máximo permitido.",
                                }
                            )
                            await websocket.close(code=1009, reason="Audio frame too large")
                            return "frame_too_large"
                        if raw_bytes:
                            last_activity_at = time.monotonic()
                            live_queue.send_realtime(
                                types.Blob(
                                    mime_type="audio/pcm;rate=16000",
                                    data=raw_bytes,
                                )
                            )
                        continue

                    raw_text = message.get("text")
                    if raw_text is not None:
                        if len(raw_text.encode("utf-8")) > cfg.max_text_frame_bytes:
                            await websocket.send_json(
                                {
                                    "type": "error",
                                    "code": "MESSAGE_TOO_LARGE",
                                    "message": "El mensaje de control excede el tamaño máximo permitido.",
                                }
                            )
                            await websocket.close(code=1009, reason="Text frame too large")
                            return "frame_too_large"
                        try:
                            payload = json.loads(raw_text)
                        except json.JSONDecodeError:
                            await websocket.send_json(
                                {
                                    "type": "error",
                                    "code": "INVALID_JSON",
                                    "message": "Mensaje JSON inválido.",
                                }
                            )
                            continue
                        if not isinstance(payload, dict):
                            continue

                        ctrl_type = str(payload.get("type") or "")
                        if ctrl_type == "close":
                            await websocket.send_json(
                                {"type": "session_ended", "reason": "client_closed"}
                            )
                            return "client_closed"
                        if ctrl_type == "activity_start":
                            last_activity_at = time.monotonic()
                            live_queue.send_activity_start()
                        elif ctrl_type == "activity_end":
                            last_activity_at = time.monotonic()
                            live_queue.send_activity_end()
                        elif ctrl_type == "text":
                            text_val = str(payload.get("text") or "").strip()
                            if text_val:
                                last_activity_at = time.monotonic()
                                live_queue.send_content(
                                    types.Content(
                                        role="user",
                                        parts=[types.Part.from_text(text=text_val)],
                                    )
                                )
                        elif ctrl_type == "ping":
                            await websocket.send_json({"type": "pong"})

            async def downstream_forwarder() -> str:
                nonlocal last_activity_at
                live_stream = runner.run_live(
                    user_id=user_id,
                    session_id=session_id,
                    live_request_queue=live_queue,
                    run_config=run_config,
                )
                async for event in live_stream:
                    frames = translate_adk_event(event, transcript_state)
                    for frame in frames:
                        if isinstance(frame, bytes):
                            await websocket.send_bytes(frame)
                        else:
                            await websocket.send_json(frame)
                    if frames:
                        last_activity_at = time.monotonic()
                return "stream_completed"

            async def watchdog_timer() -> str:
                warning_sent = False
                warning_threshold = max(
                    0.0,
                    float(cfg.max_live_session_seconds - cfg.live_session_warning_seconds),
                )
                while True:
                    await asyncio.sleep(tick)
                    now = time.monotonic()
                    elapsed = now - started_at
                    idle = now - last_activity_at

                    if (
                        not warning_sent
                        and cfg.max_live_session_seconds > cfg.live_session_warning_seconds
                        and elapsed >= warning_threshold
                    ):
                        warning_sent = True
                        remaining = max(1, int(cfg.max_live_session_seconds - elapsed))
                        await websocket.send_json(
                            {
                                "type": "session_warning",
                                "seconds_remaining": remaining,
                            }
                        )

                    if elapsed >= cfg.max_live_session_seconds:
                        await websocket.send_json(
                            {"type": "session_ended", "reason": "max_duration"}
                        )
                        return "max_duration"

                    if idle >= cfg.live_idle_timeout_seconds:
                        await websocket.send_json(
                            {"type": "session_ended", "reason": "idle_timeout"}
                        )
                        return "idle_timeout"

            tasks = [
                asyncio.create_task(upstream_reader(), name="live-upstream"),
                asyncio.create_task(downstream_forwarder(), name="live-downstream"),
                asyncio.create_task(watchdog_timer(), name="live-watchdog"),
            ]
            try:
                done, pending = await asyncio.wait(
                    tasks, return_when=asyncio.FIRST_COMPLETED
                )
                _close_queue_once()
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                for task in done:
                    if not task.cancelled():
                        exc = task.exception()
                        if exc is not None and not isinstance(
                            exc, (WebSocketDisconnect, asyncio.CancelledError)
                        ):
                            with contextlib.suppress(Exception):
                                await websocket.send_json(
                                    {
                                        "type": "session_ended",
                                        "reason": "upstream_error",
                                    }
                                )
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
        finally:
            _close_queue_once()
            with contextlib.suppress(Exception):
                await websocket.close()
            await manager.release()

    return manager
