"""How well the app's speech detector hears each demo clip, offline: by noise level, noise bed and signal level.

    uv run --project backend --group bench python demo/vad_probe.py
"""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
import mix  # noqa: E402
from vad import StreamingVad, session  # noqa: E402
import vad as V  # noqa: E402

AUDIO = ROOT / "demo" / "out" / "audio"


def probs(x: np.ndarray) -> np.ndarray:
    """Raw speech probability per 32 ms frame."""
    v = StreamingVad()
    out = []
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    orig = v._step
    v._step = lambda p: (out.append(p), orig(p))[1]
    v.feed(pcm.tobytes())
    return np.array(out)


def coverage(speech: np.ndarray, noise: np.ndarray | None, gain_db: float = 0.0) -> tuple[float, float]:
    """Share of the clip's speech frames above the start threshold (0.7), and seconds until the first one."""
    lead = np.zeros(mix.RATE)  # one second before the line, noise only
    x = np.concatenate([lead, speech, np.zeros(mix.RATE // 2)])
    if noise is not None:
        x = x + noise[: len(x)]
    p = probs(x * 10 ** (gain_db / 20))
    a, b = mix.RATE // 512, (mix.RATE + len(speech)) // 512
    seg = p[a:b]
    first = np.flatnonzero(seg >= 0.7)
    return float(np.mean(seg >= 0.7)), (first[0] * 0.032 if len(first) else float("nan"))


clips = {p.stem: mix.read_wav(p) for p in sorted(AUDIO.glob("s*.wav"))}
extra = {"lekha (macOS)": mix.normalise_speech(mix.trim(mix.read_wav(ROOT / "backend/tests/fixtures/e2e/hi_2.wav")))}
print("share of speech frames the detector scores >= 0.7 (needs a run of about 8 frames, 250 ms, to open a turn)\n")
print(f"{'clip':<16}{'clean':>7}" + "".join(f"{b[:4]}@{s:>2}".rjust(9) for b in ("compressor", "factory") for s in (15, 10, 5)) + "   compressor@10 +12 dB gain")
for name, sp in {**clips, **extra}.items():
    row = [coverage(sp, None)[0]]
    for bed in ("compressor", "factory"):
        nb = mix.load_bed(bed)
        for snr in (15, 10, 5):
            row.append(coverage(sp, nb * mix.noise_gain(nb, snr))[0])
    nb = mix.load_bed("compressor")
    boosted = coverage(sp, nb * mix.noise_gain(nb, 10), gain_db=12)[0]
    print(f"{name:<16}" + "".join(f"{v:>7.0%}" if i == 0 else f"{v:>9.0%}" for i, v in enumerate(row)) + f"{boosted:>12.0%}")
