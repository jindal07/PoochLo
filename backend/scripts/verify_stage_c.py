"""Stage C: re-verify, with real calls, the stack facts the build depends on.

    uv run python scripts/verify_stage_c.py

Each check opens its own short session. Speech inputs are macOS text-to-speech
fixtures: fine for "does the API behave as assumed", useless for any claim
about recognition quality.
"""
import asyncio
import json
import os
import sys
import time
import wave

from dotenv import load_dotenv
from google import genai
from google.genai import types

HERE = os.path.dirname(__file__)
FIX = os.path.join(HERE, "..", "tests", "fixtures")
load_dotenv(os.path.join(HERE, "..", "..", ".env"))

PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
LOCATION = os.environ["GOOGLE_CLOUD_LOCATION"]
MODEL = os.environ.get("LIVE_MODEL", "gemini-3.8-live")
FLASH = os.environ.get("FLASH_MODEL", "gemini-3.8-flash")
client = genai.Client(vertexai=True, project=PROJECT, location=LOCATION)

PERSONA = "You are PoochLo, a calm senior maintenance technician. Reply in the user's language in at most two short sentences."
AUDIO = [types.Modality.AUDIO]
TRANSCRIBE = types.AudioTranscriptionConfig()
MANUAL_VAD = types.RealtimeInputConfig(automatic_activity_detection=types.AutomaticActivityDetection(disabled=True))


def pcm(name: str) -> bytes:
    with wave.open(os.path.join(FIX, name), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        return w.readframes(w.getnframes())


def blob(data: bytes) -> types.Blob:
    return types.Blob(data=data, mime_type="audio/pcm;rate=16000")


async def stream(session, data: bytes, realtime: bool = True) -> None:
    """Send PCM in 100 ms chunks, paced like a microphone or as one fast burst."""
    for i in range(0, len(data), 3200):
        await session.send_realtime_input(audio=blob(data[i : i + 3200]))
        if realtime:
            await asyncio.sleep(0.1)


async def collect(session, timeout: float = 40.0, on_tool=None, stop_on_interrupt: bool = False) -> dict:
    """Read one model turn."""
    out = {"audio": 0, "heard": "", "said": "", "tools": [], "interrupted": False, "t_first": None, "t_interrupted": None, "handle": None}

    async def loop():
        async for msg in session.receive():
            if msg.data:
                out["t_first"] = out["t_first"] or time.monotonic()
                out["audio"] += len(msg.data)
            if msg.session_resumption_update and msg.session_resumption_update.new_handle:
                out["handle"] = msg.session_resumption_update.new_handle
            if msg.tool_call:
                for fc in msg.tool_call.function_calls or []:
                    out["tools"].append({"name": fc.name, "args": dict(fc.args or {})})
                    if on_tool:
                        await on_tool(fc)
            sc = msg.server_content
            if not sc:
                continue
            if sc.input_transcription and sc.input_transcription.text:
                out["heard"] += sc.input_transcription.text
            if sc.output_transcription and sc.output_transcription.text:
                out["said"] += sc.output_transcription.text
            if sc.interrupted:
                out["interrupted"] = True
                out["t_interrupted"] = time.monotonic()
                if stop_on_interrupt:
                    return
            if sc.turn_complete:
                return

    try:
        await asyncio.wait_for(loop(), timeout)
    except asyncio.TimeoutError:
        if not out["handle"]:
            raise
    return out


def cfg(**kw) -> types.LiveConnectConfig:
    base = dict(response_modalities=AUDIO, input_audio_transcription=TRANSCRIBE, output_audio_transcription=TRANSCRIBE, system_instruction=PERSONA)
    base.update(kw)
    return types.LiveConnectConfig(**base)


# ───────────────────────── checks ─────────────────────────


async def check_manual_vad():
    """Mode B: automatic detection off; activity_start, a fast burst of audio, activity_end."""
    async with client.aio.live.connect(model=MODEL, config=cfg(realtime_input_config=MANUAL_VAD)) as s:
        await s.send_realtime_input(activity_start=types.ActivityStart())
        await stream(s, pcm("hindi_tts_smoke.wav"), realtime=False)  # whole utterance at once, like the lead-in burst
        await s.send_realtime_input(activity_end=types.ActivityEnd())
        t_end = time.monotonic()
        r = await collect(s)
    assert r["audio"] > 0, "no reply audio"
    ttfa = (r["t_first"] - t_end) * 1000
    return f"reply {r['audio'] / 48000:.1f} s; first audio {ttfa:.0f} ms after activity_end; burst-sent audio accepted; heard: {r['heard'].strip()[:60]}"


async def check_manual_vad_paced():
    """Mode B as the browser sends it: 600 ms of lead-in at once, the rest in real time."""
    data = pcm("hindi_tts_smoke.wav")
    lead = 16000 * 2 * 6 // 10
    async with client.aio.live.connect(model=MODEL, config=cfg(realtime_input_config=MANUAL_VAD)) as s:
        await s.send_realtime_input(activity_start=types.ActivityStart())
        await stream(s, data[:lead], realtime=False)
        await stream(s, data[lead:], realtime=True)
        await s.send_realtime_input(activity_end=types.ActivityEnd())
        t_end = time.monotonic()
        r = await collect(s)
    assert r["audio"] > 0, "no reply audio"
    return f"first audio {(r['t_first'] - t_end) * 1000:.0f} ms after activity_end (one run, TTS clip, measured from this Mac, not from the gateway)"


async def check_tamil():
    async with client.aio.live.connect(model=MODEL, config=cfg()) as s:
        await stream(s, pcm("tamil_tts_smoke.wav"))
        await s.send_realtime_input(audio_stream_end=True)
        r = await collect(s)
    assert r["audio"] > 0, "no reply audio"
    return f"heard: {r['heard'].strip()[:70]} | said: {r['said'].strip()[:90]}"


SEARCH_DECL = types.FunctionDeclaration(
    name="search_knowledge",
    description="Search the plant's manuals, SOPs and shift log. Call this before answering any technical question.",
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={"query": types.Schema(type=types.Type.STRING), "fault_code": types.Schema(type=types.Type.STRING)},
        required=["query"],
    ),
)
GROUNDING = {
    "results": [
        {
            "doc": "Arkon AC-75 manual",
            "section": "6.2",
            "snippet": "E-47 means discharge over-temperature. If it returns within a week of cleaning the cooler, inspect the cooling fan motor bearing BRG-6205.",
        }
    ]
}
GROUNDED_PERSONA = PERSONA + " Always call search_knowledge before answering a technical question, and answer only from its results, naming the manual section."


async def _tool_roundtrip(decl: types.FunctionDeclaration):
    conf = cfg(system_instruction=GROUNDED_PERSONA, tools=[types.Tool(function_declarations=[decl])])
    t_resp = {}

    async with client.aio.live.connect(model=MODEL, config=conf) as s:

        async def answer(fc):
            await s.send_tool_response(function_responses=[types.FunctionResponse(id=fc.id, name=fc.name, response=GROUNDING)])
            t_resp["t"] = time.monotonic()

        await stream(s, pcm("hindi_tts_smoke.wav"))
        await s.send_realtime_input(audio_stream_end=True)
        r = await collect(s, on_tool=answer)
        # With a non-blocking tool the first turn may end before the answer; read one more turn if so.
        if r["tools"] and not r["said"].strip():
            r2 = await collect(s)
            r["said"], r["audio"] = r2["said"], r2["audio"]
    assert r["tools"], f"model did not call the tool; said: {r['said'][:80]}"
    grounded = any(k in r["said"] for k in ("6.2", "तापमान", "temperature", "ताप", "बेयरिंग", "bearing", "ओवर"))
    return f"called {r['tools'][0]['name']}({json.dumps(r['tools'][0]['args'], ensure_ascii=False)}); answer uses the result: {grounded}; said: {r['said'].strip()[:110]}"


async def check_tool_blocking():
    return await _tool_roundtrip(SEARCH_DECL)


async def check_tool_non_blocking():
    decl = SEARCH_DECL.model_copy(update={"behavior": types.Behavior.NON_BLOCKING})
    return await _tool_roundtrip(decl)


async def check_image():
    """One JPEG frame as realtime video, then a spoken-style question as text."""
    with open(os.path.join(FIX, "tag_c2_e47.jpg"), "rb") as f:
        jpeg = f.read()
    conf = cfg(system_instruction="Read asset tags and error codes from the camera exactly as printed. Answer in one short English sentence.")
    async with client.aio.live.connect(model=MODEL, config=conf) as s:
        for _ in range(2):
            await s.send_realtime_input(video=types.Blob(data=jpeg, mime_type="image/jpeg"))
            await asyncio.sleep(1.0)
        await s.send_realtime_input(text="Which asset tag and which error code do you see on the camera?")
        r = await collect(s)
    said = r["said"].upper().replace(" ", "")
    assert "C2" in said and ("E-47" in said or "E47" in said), f"did not read the tag: {r['said'][:100]}"
    return f"read from a 768 px JPEG: {r['said'].strip()[:100]}"


async def check_interrupt():
    """Server VAD: speak over the model's answer and time the `interrupted` signal."""
    long_persona = "Give a long, detailed answer of at least ten sentences in the user's language."
    async with client.aio.live.connect(model=MODEL, config=cfg(system_instruction=long_persona)) as s:
        await stream(s, pcm("hindi_tts_smoke.wav"))
        await s.send_realtime_input(audio_stream_end=True)

        t_start = {}

        async def barge():
            # Wait until the answer is audibly under way, then talk over it.
            await asyncio.sleep(0.1)
            while not first.is_set():
                await asyncio.sleep(0.05)
            await asyncio.sleep(1.5)
            t_start["t"] = time.monotonic()
            await stream(s, pcm("hindi_tts_interrupt.wav"))

        first = asyncio.Event()

        async def watch():
            out = {"interrupted": False, "t": None, "audio": 0}
            async for msg in s.receive():
                if msg.data:
                    out["audio"] += len(msg.data)
                    first.set()
                sc = msg.server_content
                if sc and sc.interrupted:
                    out["interrupted"], out["t"] = True, time.monotonic()
                    return out
                if sc and sc.turn_complete:
                    return out
            return out

        task = asyncio.create_task(barge())
        r = await asyncio.wait_for(watch(), 45)
        task.cancel()
    assert r["interrupted"], "no `interrupted` signal before the turn completed"
    return f"`interrupted` arrived {(r['t'] - t_start['t']) * 1000:.0f} ms after the interrupting clip began (TTS clip, server VAD, default sensitivity)"


async def check_resumption_and_compression():
    conf = cfg(
        session_resumption=types.SessionResumptionConfig(),
        context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        speech_config=types.SpeechConfig(language_code="hi-IN"),
    )
    async with client.aio.live.connect(model=MODEL, config=conf) as s:
        await s.send_realtime_input(text="मेरा नाम रवि है और मैं C2 कंप्रेसर पर काम कर रहा हूँ। बस 'ठीक है' कहिए।")
        r = await collect(s)
        # The handle is sent after the turn completes, so keep reading briefly.
        if not r["handle"]:
            try:
                r["handle"] = (await collect(s, timeout=5))["handle"]
            except asyncio.TimeoutError:
                pass
    assert r["handle"], "no resumption handle was issued"
    conf2 = cfg(session_resumption=types.SessionResumptionConfig(handle=r["handle"]))
    async with client.aio.live.connect(model=MODEL, config=conf2) as s:
        await s.send_realtime_input(text="मैं किस मशीन पर काम कर रहा हूँ? एक शब्द में।")
        r2 = await collect(s)
    remembered = "C2" in r2["said"].upper().replace(" ", "")
    return f"handle issued; compression and language_code=hi-IN accepted; resumed session remembers the machine: {remembered} (said: {r2['said'].strip()[:60]})"


async def check_flash_json():
    schema = types.Schema(
        type=types.Type.OBJECT,
        properties={
            "cause": types.Schema(type=types.Type.STRING),
            "action": types.Schema(type=types.Type.STRING),
            "minutes": types.Schema(type=types.Type.INTEGER),
            "tip": types.Schema(type=types.Type.STRING),
        },
        required=["cause", "action", "minutes", "tip"],
    )
    text = "Cooling fan motor का bearing घिस गया था। BRG-6205 बदला, पैंतालीस मिनट लगे। Tip: fins साफ़ करने से पहले fan को हाथ से घुमाकर आवाज़ सुन लो।"
    last = None
    for loc in (LOCATION, "global"):
        try:
            c = genai.Client(vertexai=True, project=PROJECT, location=loc)
            t0 = time.monotonic()
            resp = await c.aio.models.generate_content(
                model=FLASH,
                contents=f"Extract a maintenance fix note from this debrief. Write the fields in English.\n\n{text}",
                config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema),
            )
            data = json.loads(resp.text)
            assert data["minutes"] == 45, data
            return f"{FLASH} in {loc}: {(time.monotonic() - t0) * 1000:.0f} ms -> {json.dumps(data, ensure_ascii=False)[:150]}"
        except Exception as e:  # try the next location
            last = e
    raise last


async def check_embeddings():
    model = "text-multilingual-embedding-002"
    texts = [
        "C2 पर E-47 फिर आ गया, क्या करूँ?",  # Hindi query
        "E-47 trips when discharge temperature exceeds 110 °C; inspect the cooling fan motor bearing.",  # right English source
        "Adjust the tail pulley tracking bolt a quarter turn to correct conveyor belt drift.",  # wrong English source
    ]
    resp = await client.aio.models.embed_content(model=model, contents=texts)
    v = [e.values for e in resp.embeddings]

    def cos(a, b):
        dot = sum(x * y for x, y in zip(a, b))
        return dot / ((sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5))

    right, wrong = cos(v[0], v[1]), cos(v[0], v[2])
    assert right > wrong, f"cross-language ranking failed: {right:.3f} vs {wrong:.3f}"
    return f"{model}, {len(v[0])} dims: Hindi query vs right English chunk {right:.3f}, vs wrong chunk {wrong:.3f}"


CHECKS = [
    ("Manual activity signals (VAD mode B) + burst audio", check_manual_vad),
    ("Manual activity signals, real-time paced", check_manual_vad_paced),
    ("Tamil in, Tamil out (TTS smoke)", check_tamil),
    ("Function call, blocking", check_tool_blocking),
    ("Function call, NON_BLOCKING", check_tool_non_blocking),
    ("Camera frame (JPEG) read", check_image),
    ("Interruption signal (server VAD)", check_interrupt),
    ("Session resumption + compression + language_code", check_resumption_and_compression),
    ("Flash structured output (fix note)", check_flash_json),
    ("Multilingual embeddings, Hindi -> English", check_embeddings),
]


async def main() -> None:
    print(f"project={PROJECT} location={LOCATION} live={MODEL}\n")
    failed = 0
    only = sys.argv[1:]
    for name, fn in [c for c in CHECKS if not only or any(o.lower() in c[0].lower() for o in only)]:
        t0 = time.monotonic()
        try:
            detail = await fn()
            print(f"PASS  {name}  [{time.monotonic() - t0:.1f}s]\n      {detail}")
        except Exception as e:
            failed += 1
            print(f"FAIL  {name}  [{time.monotonic() - t0:.1f}s]\n      {type(e).__name__}: {str(e)[:300]}")
    print(f"\nfailed: {failed}")


asyncio.run(main())
