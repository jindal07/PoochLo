"""Spec Phase 0 gate: open a Gemini Live session, send a Hindi WAV, save the spoken reply.

    uv run python scripts/phase0_live.py [input.wav] [reply.wav]

Reads GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION and LIVE_MODEL from ../.env or the environment.
"""
import asyncio, os, sys, time, wave
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
MODEL = os.environ.get("LIVE_MODEL", "gemini-3.8-live")
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "tests", "fixtures", "hindi_tts_smoke.wav")
OUT = sys.argv[2] if len(sys.argv) > 2 else "phase0_reply.wav"


async def main() -> None:
    client = genai.Client(vertexai=True, project=os.environ["GOOGLE_CLOUD_PROJECT"], location=os.environ["GOOGLE_CLOUD_LOCATION"])
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        system_instruction="You are PoochLo, a calm senior maintenance technician. Reply in the user's language in two short sentences.",
    )
    with wave.open(SRC, "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2), "need 16 kHz mono 16-bit"
        pcm = w.readframes(w.getnframes())

    reply, heard, said = bytearray(), "", ""
    t_open = time.monotonic()
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        print(f"connected to {MODEL} in {os.environ['GOOGLE_CLOUD_LOCATION']} ({(time.monotonic() - t_open) * 1000:.0f} ms)")
        for i in range(0, len(pcm), 3200):  # 100 ms chunks, paced like a microphone
            await session.send_realtime_input(audio=types.Blob(data=pcm[i : i + 3200], mime_type="audio/pcm;rate=16000"))
            await asyncio.sleep(0.1)
        await session.send_realtime_input(audio_stream_end=True)
        t_end, t_first = time.monotonic(), None
        async for msg in session.receive():
            sc = msg.server_content
            if msg.data:
                t_first = t_first or time.monotonic()
                reply.extend(msg.data)
            if sc and sc.input_transcription and sc.input_transcription.text:
                heard += sc.input_transcription.text
            if sc and sc.output_transcription and sc.output_transcription.text:
                said += sc.output_transcription.text
            if sc and sc.turn_complete:
                break

    with wave.open(OUT, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(bytes(reply))
    print(f"heard: {heard.strip()}\nsaid:  {said.strip()}")
    print(f"reply audio: {len(reply) / 48000:.1f} s saved to {OUT}")
    if t_first:
        print(f"end of sent audio to first reply audio: {(t_first - t_end) * 1000:.0f} ms (includes the server's end-of-speech wait)")


asyncio.run(main())
