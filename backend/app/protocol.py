"""Server-to-client events for /ws/live. Mirrors frontend/src/protocol.ts: keep the two in step.

Binary WebSocket frames carry audio (16 kHz PCM up, 24 kHz PCM down); text
frames carry these JSON events.
"""
from typing import Any


def session(session_id: str, vad_mode: str, model: str) -> dict[str, Any]:
    return {"type": "session", "sessionId": session_id, "vadMode": vad_mode, "model": model, "simulated": False}


def user_speech(state: str) -> dict[str, Any]:
    return {"type": "user_speech", "state": state}


def transcript(direction: str, turn_id: str, text: str, final: bool, lang: str | None) -> dict[str, Any]:
    ev: dict[str, Any] = {"type": f"transcript_{direction}", "turnId": turn_id, "text": text, "final": final}
    if lang:
        ev["lang"] = lang
    return ev


def agent_audio(turn_id: str, state: str) -> dict[str, Any]:
    return {"type": "agent_audio", "turnId": turn_id, "state": state}


def latency(turn_id: str, ttfa_ms: int, endpoint_ms: int | None) -> dict[str, Any]:
    ev: dict[str, Any] = {"type": "latency", "turnId": turn_id, "ttfaMs": ttfa_ms}
    if endpoint_ms is not None:
        ev["endpointMs"] = endpoint_ms
    return ev


def interrupted(turn_id: str) -> dict[str, Any]:
    return {"type": "interrupted", "turnId": turn_id}


def turn_complete(turn_id: str) -> dict[str, Any]:
    return {"type": "turn_complete", "turnId": turn_id}


def tool_call(call_id: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_call", "callId": call_id, "name": name, "args": args}


def tool_result(call_id: str, name: str, ok: bool, duration_ms: int, summary: str | None = None) -> dict[str, Any]:
    ev: dict[str, Any] = {"type": "tool_result", "callId": call_id, "name": name, "ok": ok, "durationMs": duration_ms}
    if summary:
        ev["summary"] = summary
    return ev


def error(message: str) -> dict[str, Any]:
    return {"type": "error", "message": message}
