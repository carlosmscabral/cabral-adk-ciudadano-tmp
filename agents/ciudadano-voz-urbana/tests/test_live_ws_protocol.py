"""Offline L1 WebSocket protocol tests for `/ws` using a mocked/fake ADK `Runner.run_live`."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.adk.agents.run_config import StreamingMode
from starlette.websockets import WebSocketDisconnect

from app.auth import sign_session_token
from app.config import load_settings
from app.live_ws import TranscriptState, build_live_run_config

TEST_PIN = "VOZ-311-DEMO"
TEST_SIGNING_KEY = "ws-unit-test-hmac-signing-key-32b"
TEST_EVAL_TOKEN = "ws-eval-token-unit-test"


def _set_ws_env(monkeypatch: pytest.MonkeyPatch, **overrides: str) -> None:
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("DEMO_ACCESS_PIN", TEST_PIN)
    monkeypatch.setenv("DEMO_TOKEN_SIGNING_KEY", TEST_SIGNING_KEY)
    monkeypatch.setenv("LIVE_EVAL_TOKEN", TEST_EVAL_TOKEN)
    monkeypatch.setenv("MAX_CONCURRENT_LIVE_SESSIONS", "5")
    monkeypatch.setenv("MAX_SESSIONS_PER_IP_WINDOW", "20")
    monkeypatch.setenv("MAX_LIVE_SESSION_SECONDS", "300")
    monkeypatch.setenv("LIVE_SESSION_WARNING_SECONDS", "30")
    monkeypatch.setenv("LIVE_IDLE_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("MAX_PCM_FRAME_BYTES", "65536")
    for key, val in overrides.items():
        monkeypatch.setenv(key, val)


def _cookie_headers(origin: str = "https://testserver") -> dict[str, str]:
    token = sign_session_token(TEST_SIGNING_KEY, ttl_seconds=600)
    return {
        "Cookie": f"live_demo_session={token}",
        "Origin": origin,
    }


def _make_fake_event(
    *,
    pcm_bytes: bytes | None = None,
    input_text: str | None = None,
    input_finished: bool = False,
    output_text: str | None = None,
    output_finished: bool = False,
    function_call_name: str | None = None,
    function_response: tuple[str, dict[str, Any]] | None = None,
    interrupted: bool = False,
    turn_complete: bool = False,
) -> Any:
    """Constructs a lightweight duck-typed ADK Live Event for offline tests."""
    parts: list[Any] = []
    if pcm_bytes is not None:
        parts.append(
            SimpleNamespace(
                inline_data=SimpleNamespace(mime_type="audio/pcm;rate=24000", data=pcm_bytes),
                function_call=None,
                function_response=None,
            )
        )
    if function_call_name is not None:
        parts.append(
            SimpleNamespace(
                inline_data=None,
                function_call=SimpleNamespace(name=function_call_name),
                function_response=None,
            )
        )
    if function_response is not None:
        fn_name, payload = function_response
        parts.append(
            SimpleNamespace(
                inline_data=None,
                function_call=None,
                function_response=SimpleNamespace(name=fn_name, response=payload),
            )
        )

    return SimpleNamespace(
        content=SimpleNamespace(parts=parts) if parts else None,
        input_transcription=(
            SimpleNamespace(text=input_text, finished=input_finished)
            if input_text is not None
            else None
        ),
        output_transcription=(
            SimpleNamespace(text=output_text, finished=output_finished)
            if output_text is not None
            else None
        ),
        interrupted=interrupted,
        turn_complete=turn_complete,
    )


class FakeLiveRunner:
    """Deterministic offline stand-in for ADK `Runner.run_live`."""

    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.received_queues: list[Any] = []
        self.received_run_configs: list[Any] = []

    async def run_live(
        self,
        *,
        user_id: str | None = None,
        session_id: str | None = None,
        live_request_queue: Any,
        run_config: Any = None,
        session: Any = None,
    ) -> AsyncGenerator[Any, None]:
        self.received_queues.append(live_request_queue)
        self.received_run_configs.append(run_config)
        async for event in self._handler(live_request_queue):
            yield event


def test_build_live_run_config_enforces_zero_audio_persistence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies RunConfig disables audio/blob persistence and avoids unsupported 3.8 flags."""
    _set_ws_env(monkeypatch)
    cfg = load_settings()
    rc = build_live_run_config(cfg)
    assert rc.streaming_mode == StreamingMode.BIDI
    assert rc.save_live_blob is False
    assert rc.enable_affective_dialog is None
    assert rc.proactivity is None
    assert rc.session_resumption is not None
    assert rc.speech_config.language_code == "es-419"
    assert rc.speech_config.voice_config.prebuilt_voice_config.voice_name == "Aoede"


def test_transcript_state_deduplicates_adk_finished_true_event() -> None:
    """Verifies W3-00 fix: finished=True replaces partial chunks without concatenating duplicates."""
    ts = TranscriptState()
    m1 = ts.apply("assistant", "Hola, ", False)
    m2 = ts.apply("assistant", "te escucho.", False)
    m3 = ts.apply("assistant", "Hola, te escucho.", True)

    assert m1 is not None and m1["text"] == "Hola, " and m1["finished"] is False
    assert m2 is not None and m2["text"] == "Hola, te escucho." and m2["finished"] is False
    assert m3 is not None and m3["text"] == "Hola, te escucho." and m3["finished"] is True
    assert m3["replace"] is True
    # Must NOT duplicate into "Hola, te escucho.Hola, te escucho."
    assert m3["text"].count("Hola, te escucho.") == 1


def test_ws_pcm_framing_transcript_dedup_barge_in_and_protocol_cards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercises full /ws protocol: PCM upstream/downstream, transcript dedup, barge-in, tool cards."""
    _set_ws_env(monkeypatch)
    import app.fast_api_app as fast_api_mod

    received_blobs: list[Any] = []

    async def fake_stream(queue: Any) -> AsyncGenerator[Any, None]:
        req = await queue.get()
        received_blobs.append(req.blob)
        # Emit partial chunks + consolidated finished=True (ADK 2.15 behavior)
        yield _make_fake_event(output_text="Registré tu ", output_finished=False)
        yield _make_fake_event(output_text="reporte.", output_finished=False)
        yield _make_fake_event(output_text="Registré tu reporte.", output_finished=True)
        # Emit 24kHz PCM audio chunk
        yield _make_fake_event(pcm_bytes=b"\x01\x02\x03\x04" * 8)
        # Emit tool_call and tool_result protocol card (INC-20261201-FD0C)
        yield _make_fake_event(function_call_name="registrar_incidencia_urbana")
        yield _make_fake_event(
            function_response=(
                "registrar_incidencia_urbana",
                {
                    "estado": "registrado",
                    "codigo_incidencia": "INC-20261201-FD0C",
                    "categoria": "Alumbrado Público",
                    "sector": "Sector Centro",
                    "simulado": True,
                },
            )
        )
        # Emit barge-in interrupted + turn_complete
        yield _make_fake_event(interrupted=True)
        yield _make_fake_event(turn_complete=True)

    fast_api_mod.app.state.runner = FakeLiveRunner(fake_stream)
    fast_api_mod.app.state.auth_rate_limiter.reset()

    with TestClient(fast_api_mod.app, base_url="https://testserver") as client:
        with client.websocket_connect("/ws", headers=_cookie_headers()) as ws:
            ready = ws.receive_json()
            assert ready["type"] == "session_ready"
            assert ready["max_seconds"] == 300
            assert ready["voice"] == "Aoede"

            # Send 16kHz PCM audio chunk upstream
            ws.send_bytes(b"\x00\x01" * 160)

            t1 = ws.receive_json()
            t2 = ws.receive_json()
            t3 = ws.receive_json()
            assert t1["type"] == "transcript" and t1["finished"] is False
            assert t2["type"] == "transcript" and t2["finished"] is False
            assert t3["type"] == "transcript" and t3["finished"] is True
            assert t3["text"] == "Registré tu reporte."
            assert t3["text"].count("Registré tu reporte.") == 1

            audio_out = ws.receive_bytes()
            assert audio_out == b"\x01\x02\x03\x04" * 8

            tc = ws.receive_json()
            assert tc == {
                "type": "tool_call",
                "name": "registrar_incidencia_urbana",
                "status": "running",
            }
            tr = ws.receive_json()
            assert tr["type"] == "tool_result"
            assert tr["card_type"] == "incident_receipt"
            assert tr["data"]["codigo_incidencia"] == "INC-20261201-FD0C"

            barge = ws.receive_json()
            assert barge == {"type": "interrupted"}
            done = ws.receive_json()
            assert done == {"type": "turn_complete"}

    assert len(received_blobs) == 1
    assert received_blobs[0].mime_type == "audio/pcm;rate=16000"
    assert len(received_blobs[0].data) == 320
    assert fast_api_mod.app.state.live_session_manager.active_sessions == 0


def test_ws_rejects_evil_origin_missing_origin_and_oversized_pcm_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies anti-CSWSH Origin check, Bearer eval bypass without Origin, and PCM size cap."""
    _set_ws_env(monkeypatch, MAX_PCM_FRAME_BYTES="512")
    import app.fast_api_app as fast_api_mod

    async def idle_stream(_queue: Any) -> AsyncGenerator[Any, None]:
        await asyncio.sleep(5)
        if False:
            yield None

    fast_api_mod.app.state.runner = FakeLiveRunner(idle_stream)
    fast_api_mod.app.state.auth_rate_limiter.reset()

    with TestClient(fast_api_mod.app, base_url="https://testserver") as client:
        # Cross-site Origin rejected with 1008.
        with pytest.raises(WebSocketDisconnect) as bad_origin:
            with client.websocket_connect(
                "/ws", headers=_cookie_headers(origin="https://attacker.invalid")
            ):
                pass
        assert bad_origin.value.code == 1008

        # Cookie auth without Origin rejected with 1008.
        token = sign_session_token(TEST_SIGNING_KEY, ttl_seconds=600)
        with pytest.raises(WebSocketDisconnect) as missing_origin:
            with client.websocket_connect("/ws", headers={"Cookie": f"live_demo_session={token}"}):
                pass
        assert missing_origin.value.code == 1008

        # Automated L2 eval client with Bearer token (no Origin) connects and hits PCM cap cleanly.
        with client.websocket_connect(
            "/ws", headers={"Authorization": "Bearer " + TEST_EVAL_TOKEN}
        ) as ws:
            assert ws.receive_json()["type"] == "session_ready"
            ws.send_bytes(b"\x00" * 1024)
            err = ws.receive_json()
            assert err["type"] == "error"
            assert err["code"] == "FRAME_TOO_LARGE"


def test_ws_concurrency_cap_and_per_ip_session_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies max concurrent sessions returns 1013 and per-IP window limit returns 1008."""
    _set_ws_env(
        monkeypatch,
        MAX_CONCURRENT_LIVE_SESSIONS="1",
        MAX_SESSIONS_PER_IP_WINDOW="5",
    )
    import app.fast_api_app as fast_api_mod

    async def hold_stream(_queue: Any) -> AsyncGenerator[Any, None]:
        await asyncio.sleep(5)
        if False:
            yield None

    fast_api_mod.app.state.runner = FakeLiveRunner(hold_stream)
    fast_api_mod.app.state.auth_rate_limiter.reset()

    with TestClient(fast_api_mod.app, base_url="https://testserver") as client:
        with client.websocket_connect("/ws", headers=_cookie_headers()) as ws1:
            assert ws1.receive_json()["type"] == "session_ready"
            assert fast_api_mod.app.state.live_session_manager.active_sessions == 1

            # Second simultaneous session exceeds cap=1 -> rejected with 1013.
            with pytest.raises(WebSocketDisconnect) as cap_exc:
                with client.websocket_connect("/ws", headers=_cookie_headers()):
                    pass
            assert cap_exc.value.code == 1013
            ws1.send_json({"type": "close"})

    assert fast_api_mod.app.state.live_session_manager.active_sessions == 0

    # Per-IP session rate limit (1 session per window -> 2nd rejected with 1008).
    _set_ws_env(monkeypatch, MAX_CONCURRENT_LIVE_SESSIONS="5", MAX_SESSIONS_PER_IP_WINDOW="1")
    fast_api_mod.app.state.auth_rate_limiter.reset()
    with TestClient(fast_api_mod.app, base_url="https://testserver") as client:
        with client.websocket_connect("/ws", headers=_cookie_headers()) as ws1:
            assert ws1.receive_json()["type"] == "session_ready"
            ws1.send_json({"type": "close"})
            assert ws1.receive_json()["reason"] == "client_closed"

        with pytest.raises(WebSocketDisconnect) as rate_exc:
            with client.websocket_connect("/ws", headers=_cookie_headers()):
                pass
        assert rate_exc.value.code == 1008


def test_ws_watchdog_enforces_idle_timeout_and_max_duration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies FinOps watchdog emits idle_timeout and max_duration cleanly."""
    import app.fast_api_app as fast_api_mod

    async def silent_stream(_queue: Any) -> AsyncGenerator[Any, None]:
        await asyncio.sleep(5)
        if False:
            yield None

    fast_api_mod.app.state.runner = FakeLiveRunner(silent_stream)
    prev_tick = fast_api_mod.app.state.live_watchdog_tick_seconds
    fast_api_mod.app.state.live_watchdog_tick_seconds = 0.05

    try:
        # 1. Idle timeout triggers session_ended(reason="idle_timeout")
        _set_ws_env(
            monkeypatch,
            MAX_LIVE_SESSION_SECONDS="10",
            LIVE_SESSION_WARNING_SECONDS="2",
            LIVE_IDLE_TIMEOUT_SECONDS="1",
        )
        fast_api_mod.app.state.auth_rate_limiter.reset()
        with TestClient(fast_api_mod.app, base_url="https://testserver") as client:
            with client.websocket_connect("/ws", headers=_cookie_headers()) as ws:
                assert ws.receive_json()["type"] == "session_ready"
                ended = ws.receive_json()
                assert ended == {"type": "session_ended", "reason": "idle_timeout"}

        # 2. Hard max_duration triggers session_warning + session_ended(reason="max_duration")
        _set_ws_env(
            monkeypatch,
            MAX_LIVE_SESSION_SECONDS="2",
            LIVE_SESSION_WARNING_SECONDS="1",
            LIVE_IDLE_TIMEOUT_SECONDS="10",
        )
        fast_api_mod.app.state.auth_rate_limiter.reset()
        with TestClient(fast_api_mod.app, base_url="https://testserver") as client:
            with client.websocket_connect("/ws", headers=_cookie_headers()) as ws:
                assert ws.receive_json()["type"] == "session_ready"
                warn = ws.receive_json()
                assert warn["type"] == "session_warning"
                ended = ws.receive_json()
                assert ended == {"type": "session_ended", "reason": "max_duration"}
    finally:
        fast_api_mod.app.state.live_watchdog_tick_seconds = prev_tick
        fast_api_mod.app.state.runner = None
