"""Prepares microphone files for the in-browser barge-in measurement (frontend/scripts/bench-browser.mjs).

    uv run --project backend --group bench python bench/browser_clips.py <out dir> [--source tts|human|all]

Each file is what Chrome's fake microphone will play: a noise bed at a set level, with one short
interruption clip starting 5 seconds in, or noise alone. 48 kHz, as Chrome's fake device expects.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from mix import BEDS, RATE, bed_segment, load_bed, noise_gain, normalise_speech, read_wav, trim  # noqa: E402

SPEECH_AT_S = 5.0
SNRS = [None, 10.0, 5.0, 0.0]


def write48(path: Path, x: np.ndarray) -> None:
    import wave

    up = np.interp(np.arange(len(x) * 3) / 3.0, np.arange(len(x)), x)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
        w.writeframes((np.clip(up, -1, 1) * 32767).astype(np.int16).tobytes())


def main() -> None:
    out = Path(sys.argv[1])
    source = sys.argv[sys.argv.index("--source") + 1] if "--source" in sys.argv else "all"
    out.mkdir(parents=True, exist_ok=True)
    clips = [r for r in csv.DictReader((HERE / "corpus" / "manifest.csv").open()) if r["kind"] == "barge" and source in ("all", r["source"])]
    items, n = [], 0
    for c in clips:
        speech = normalise_speech(trim(read_wav(HERE / "corpus" / c["file"])))
        for snr in SNRS:
            n += 1
            bed_name = BEDS[n % len(BEDS)]
            bed = load_bed(bed_name)
            total = int((SPEECH_AT_S + 6) * RATE)
            x = np.zeros(total) if snr is None else bed_segment(bed, n * 7919, total) * noise_gain(bed, snr)
            start = int(SPEECH_AT_S * RATE)
            x[start : start + len(speech)] += speech
            name = f"barge_{c['clip_id']}_{'clean' if snr is None else int(snr)}.wav"
            write48(out / name, x)
            items.append({"file": name, "kind": "barge", "lang": c["lang"], "source": c["source"], "speaker": c["speaker"], "clip": c["clip_id"],
                          "snr": "clean" if snr is None else snr, "bed": bed_name, "speech_at_s": SPEECH_AT_S, "speech_s": round(len(speech) / RATE, 2)})
    # Noise alone, for false triggers with the browser's own noise suppression in the path. Level as for a
    # 10, 5 and 0 dB trial, i.e. relative to normal speech level.
    for bed_name in BEDS:
        bed = load_bed(bed_name)
        for snr in (10.0, 5.0, 0.0):
            name = f"noise_{bed_name}_{int(snr)}.wav"
            write48(out / name, bed_segment(bed, 0, 14 * RATE) * noise_gain(bed, snr))
            items.append({"file": name, "kind": "noise", "bed": bed_name, "snr": snr})
    (out / "index.json").write_text(json.dumps(items, indent=1))
    print(f"{len(items)} microphone files in {out} ({sum(i['kind'] == 'barge' for i in items)} with speech, {sum(i['kind'] == 'noise' for i in items)} noise only)")


if __name__ == "__main__":
    main()
