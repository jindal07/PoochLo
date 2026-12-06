"""Talks to the gateway as a browser would: 20 ms PCM frames in, events and audio out.

    uv run python scripts/gateway_check.py [--mode A|B] [--wav fixture.wav] [--interrupt] [--url ws://127.0.0.1:8080]

Speech fixtures are text-to-speech, so this checks behaviour and timing of the
gateway, not recognition quality.
"""
import argparse
import asyncio
import json
import os
import time
import wave

import websockets

FIX = os.path.join(os.path.dirname(__file__), "..", "tests", "fixtures")
FRAME = 640  # 20 ms at 16 kHz, 16-bit


def pcm(name: str) -> bytes:
    with wave.open(os.path.join(FIX, name), "rb") as w:
        return w.readframes(w.getnframes())


async def speak(ws, data: bytes, mode: str) -> float:
    """Send one utterance. Returns the time the last speech frame was sent."""
    if mode == "B":
        await ws.send(json.dumps({"type": "activity_start"}))
    for i in range(0, len(data), FRAME):
        await ws.send(data[i : i + FRAME])
        await asyncio.sleep(0.02)
    t_last = time.monotonic()
    if mode == "B":
        await ws.send(json.dumps({"type": "activity_end"}))
    else:
        for _ in range(100):  # the microphone stays open: 2 s of silence lets the server end the turn
            await ws.send(b"\0" * FRAME)
            await asyncio.sleep(0.02)
    return t_last


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="B")
    ap.add_argument("--wav", default="hindi_tts_smoke.wav")
    ap.add_argument("--lang", default="auto")
    ap.add_argument("--interrupt", action="store_true", help="talk over the answer with hindi_tts_interrupt.wav")
    ap.add_argument("--url", default="ws://127.0.0.1:8080")
    a = ap.parse_args()

    url = f"{a.url}/ws/live?tech_id=check&lang_hint={a.lang}&vad_mode={a.mode}&origin=test&code={os.environ.get('ACCESS_CODE', '')}"
    async with websockets.connect(url, max_size=None) as ws:
        t0 = time.monotonic()
        state = {"audio": 0, "t_first": None, "t_last_speech": None, "turns_done": 0, "interrupted_at": None, "barge_at": None}
        speaking = asyncio.Event()
        finished = asyncio.Event()

        async def reader():
            async for msg in ws:
                now = time.monotonic()
                if isinstance(msg, bytes):
                    state["audio"] += len(msg)
                    if state["t_first"] is None:
                        state["t_first"] = now
                    speaking.set()
                    continue
                ev = json.loads(msg)
                kind = ev["type"]
                if kind == "transcript_out" and not ev["final"]:
                    continue
                shown = {k: v for k, v in ev.items() if k != "type"}
                print(f"[{now - t0:6.2f}] {kind:15s} {json.dumps(shown, ensure_ascii=False)[:150]}")
                if kind == "interrupted":
                    state["interrupted_at"] = now
                if kind in ("turn_complete", "interrupted"):
                    state["turns_done"] += 1
                    if not a.interrupt or state["turns_done"] >= 2:
                        finished.set()
                if kind == "error":
                    finished.set()

        task = asyncio.create_task(reader())
        state["t_last_speech"] = await speak(ws, pcm(a.wav), a.mode)
        if a.interrupt:
            await asyncio.wait_for(speaking.wait(), 20)
            await asyncio.sleep(2.0)  # let the answer get going
            state["barge_at"] = time.monotonic()
            print(f"[{state['barge_at'] - t0:6.2f}] -- interrupting")
            await speak(ws, pcm("hindi_tts_interrupt.wav"), a.mode)
        try:
            await asyncio.wait_for(finished.wait(), 60)
        except asyncio.TimeoutError:
            print("timed out waiting for the turn to finish")
        task.cancel()

    print("---")
    print(f"agent audio received: {state['audio'] / 48000:.1f} s")
    if state["t_first"] and state["t_last_speech"]:
        print(f"last speech frame sent -> first audio byte received: {(state['t_first'] - state['t_last_speech']) * 1000:.0f} ms (client clock)")
    if state["interrupted_at"] and state["barge_at"]:
        print(f"interrupting speech began -> `interrupted` received: {(state['interrupted_at'] - state['barge_at']) * 1000:.0f} ms")


asyncio.run(main())
