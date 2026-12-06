"""Speech and noise for the automated demo recording.

    uv run --project backend --group bench python demo/make_audio.py [--snr 5] [--bed compressor] [--force]

The technician's lines (demo/lines.json) are synthesised with ElevenLabs voices from .env (one per language),
brought to the benchmark's speech level, and written as 16 kHz WAVs. The noise bed is one of the CC0 machine
recordings in bench/noise, scaled so that it sits `snr` dB below the speech (same definition as bench/mix.py).
This is SYNTHETIC speech and SIMULATED noise; the video says so on screen.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import httpx
import numpy as np
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
import mix  # noqa: E402

load_dotenv(ROOT / ".env")
OUT = ROOT / "demo" / "out" / "audio"
VOICES = {"hi": "ELEVENLABS_VOICE_ID", "mr": "ELEVENLABS_VOICE_ID_MARATHI", "ta": "ELEVENLABS_VOICE_ID_TAMIL"}
MODEL = "eleven_v3"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snr", type=float, default=5.0)
    ap.add_argument("--bed", default="compressor", choices=mix.BEDS)
    ap.add_argument("--force", action="store_true", help="synthesise again even if the clip exists (uses ElevenLabs characters)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    lines = json.loads((ROOT / "demo" / "lines.json").read_text())
    api = httpx.Client(base_url="https://api.elevenlabs.io", headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"].strip()}, timeout=120)
    index, used = [], 0
    for ln in lines:
        path = OUT / f"{ln['id']}.wav"
        if a.force or not path.exists():
            voice = os.environ[VOICES[ln["lang"]]].strip()
            r = api.post(f"/v1/text-to-speech/{voice}", params={"output_format": "pcm_16000"}, json={"text": ln["text"], "model_id": MODEL, "language_code": ln["lang"]})
            if r.status_code != 200:
                sys.exit(f"{ln['id']}: ElevenLabs answered {r.status_code}: {r.text[:300]}")
            x = np.frombuffer(r.content, dtype=np.int16).astype(np.float64) / 32768.0
            mix.write_wav(path, mix.normalise_speech(mix.trim(x)))
            used += len(ln["text"])
        x = mix.read_wav(path)
        index.append({**ln, "file": path.name, "seconds": round(len(x) / mix.RATE, 2), "source": f"ElevenLabs {MODEL}, synthetic"})
        print(f"{ln['id']} {ln['lang']} {len(x) / mix.RATE:5.1f} s  {ln['en'][:60]}")
    bed = mix.load_bed(a.bed)
    mix.write_wav(OUT / "noise.wav", bed * mix.noise_gain(bed, a.snr))
    meta = {"snr_db": a.snr, "bed": a.bed, "bed_licence": "CC0, see bench/noise/LICENCES.md", "speech_level_dbfs": mix.SPEECH_DBFS, "lines": index}
    (OUT / "index.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    print(f"noise bed: {a.bed} at {a.snr:g} dB SNR, {len(bed) / mix.RATE:.0f} s loop | ElevenLabs characters used this run: {used}")


if __name__ == "__main__":
    main()
