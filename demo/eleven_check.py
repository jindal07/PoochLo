"""Checks the ElevenLabs key and voice in .env without printing either: quota, which models speak Hindi, Marathi
and Tamil, the voice's details, and (with --speak) one short test line per language.

    uv run --project backend python demo/eleven_check.py [--speak]
"""
import json
import os
import sys
import wave
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
KEY, VOICE = os.environ.get("ELEVENLABS_API_KEY", "").strip(), os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
api = httpx.Client(base_url="https://api.elevenlabs.io", headers={"xi-api-key": KEY}, timeout=90)


def show(r):
    try:
        return json.dumps(r.json(), ensure_ascii=False)[:260]
    except Exception:
        return r.text[:260]


print(f"key: {len(KEY)} characters | voice id: {len(VOICE)} characters")
r = api.get("/v1/user/subscription")
if r.status_code == 200:
    s = r.json()
    print(f"account: tier={s.get('tier')} status={s.get('status')} | characters used {s.get('character_count')} of {s.get('character_limit')}")
else:
    print("subscription:", r.status_code, show(r))

r = api.get("/v1/models")
tts = {}
if r.status_code == 200:
    for m in r.json():
        if m.get("can_do_text_to_speech"):
            langs = {x["language_id"] for x in m.get("languages", [])}
            tts[m["model_id"]] = langs
            print(f"model {m['model_id']:<28} hi={'yes' if 'hi' in langs else 'no':<3} mr={'yes' if 'mr' in langs else 'no':<3} ta={'yes' if 'ta' in langs else 'no':<3} ({len(langs)} languages)")
else:
    print("models:", r.status_code, show(r))

r = api.get(f"/v1/voices/{VOICE}")
if r.status_code == 200:
    v = r.json()
    print(f"voice: name={v.get('name')!r} category={v.get('category')} labels={v.get('labels')}")
    print("  verified languages:", sorted({x.get("language") for x in (v.get("verified_languages") or [])}))
else:
    print("voice:", r.status_code, show(r))

if "--speak" in sys.argv:
    out = ROOT / "demo" / "out" / "check"
    out.mkdir(parents=True, exist_ok=True)
    model = next((m for m in ("eleven_v3", "eleven_multilingual_v2") if {"hi", "mr", "ta"} <= tts.get(m, set())), None) or "eleven_v3"
    print(f"test speech with model {model}:")
    for lang, text in (("hi", "C2 पर E-47 फिर आ गया है, क्या करूं?"), ("mr", "C2 वर E-47 पुन्हा आला आहे, काय करू?"), ("ta", "C2-ல் E-47 மறுபடியும் வந்துவிட்டது, என்ன செய்வது?")):
        r = api.post(f"/v1/text-to-speech/{VOICE}", params={"output_format": "pcm_16000"}, json={"text": text, "model_id": model, "language_code": lang})
        if r.status_code != 200:
            print(f"  {lang}: FAILED {r.status_code} {show(r)}")
            continue
        with wave.open(str(out / f"{lang}.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(r.content)
        print(f"  {lang}: ok, {len(r.content) / 32000:.1f} s, {len(text)} characters -> demo/out/check/{lang}.wav")
    r = api.get("/v1/user/subscription")
    if r.status_code == 200:
        print("characters used now:", r.json().get("character_count"))
