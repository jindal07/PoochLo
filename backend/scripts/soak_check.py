"""Holds one session open past the Live API's ~10-minute connection limit, then checks it still works.

    uv run python scripts/soak_check.py [--minutes 11.5]

Turn 1 states a fact, the session idles, turn 2 asks for it back. Passing means ADK's
session resumption carried the conversation across the reconnect. Text-to-speech input.
"""
import argparse
import asyncio
import json
import os
import time
import wave

import websockets

FIX = os.path.join(os.path.dirname(__file__), "..", "tests", "fixtures")


def pcm(name):
    with wave.open(os.path.join(FIX, name), "rb") as w:
        return w.readframes(w.getnframes())


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=11.5)
    ap.add_argument("--url", default="ws://127.0.0.1:8080")
    a = ap.parse_args()
    async with websockets.connect(f"{a.url}/ws/live?tech_id=soak&vad_mode=B&origin=test", max_size=None, ping_interval=20) as ws:
        t0 = time.monotonic()
        done = asyncio.Event()
        last = {}

        async def reader():
            async for m in ws:
                if isinstance(m, bytes):
                    continue
                e = json.loads(m)
                if e["type"] == "transcript_out" and e["final"]:
                    last["said"] = e["text"]
                if e["type"] == "transcript_in" and e["final"]:
                    last["heard"] = e["text"]
                if e["type"] in ("turn_complete", "error"):
                    last["end"] = e
                    done.set()

        task = asyncio.create_task(reader())

        async def turn(name):
            done.clear()
            await ws.send(json.dumps({"type": "activity_start"}))
            d = pcm(name)
            for i in range(0, len(d), 640):
                await ws.send(d[i : i + 640])
                await asyncio.sleep(0.02)
            await ws.send(json.dumps({"type": "activity_end"}))
            await asyncio.wait_for(done.wait(), 60)
            print(f"[{(time.monotonic() - t0) / 60:5.1f} min] heard: {last.get('heard', '')[:70]}")
            print(f"            said:  {last.get('said', '')[:110]}   ({last['end']['type']})")

        await turn("hindi_tts_smoke.wav")
        print(f"idling until {a.minutes} min ...", flush=True)
        await asyncio.sleep(max(0, a.minutes * 60 - (time.monotonic() - t0)))
        await turn("hindi_tts_recall.wav")
        task.cancel()


asyncio.run(main())
