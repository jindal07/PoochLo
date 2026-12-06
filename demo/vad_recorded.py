"""Runs the speech detector over the microphone track a take actually recorded, line by line.

    uv run --project backend --group bench python demo/vad_recorded.py demo/out/probe
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
sys.path.insert(0, str(ROOT / "demo"))
import mix  # noqa: E402
from vad_probe import probs  # noqa: E402

take = Path(sys.argv[1])
T = json.loads((take / "timeline.json").read_text())
x = mix.read_wav(take / "mic16.wav")
p = probs(x)
off = T["recStart"]["mic"]
if "audioStop" in T:
    want = (T["audioStop"] - off) / 1000
    print(f"wall-clock time recorded: {want:.1f} s; audio captured: {len(x) / 16000:.1f} s; lost {want - len(x) / 16000:+.1f} s")
print(f"recorded mic: {len(x) / 16000:.1f} s, rms {20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9):.1f} dBFS, peak {np.max(np.abs(x)):.2f}")
for pl in T["plays"]:
    a = (pl["start"] - off) / 1000
    b = a + pl["seconds"]
    seg = p[int(a / 0.032) : int(b / 0.032)]
    w = x[int(a * 16000) : int(b * 16000)]
    # Dropouts: 10 ms windows that are digital silence in the middle of the line.
    win = w[: len(w) // 160 * 160].reshape(-1, 160)
    silent = float(np.mean(np.sqrt(np.mean(win ** 2, axis=1)) < 1e-4)) if len(win) else 0
    run = best = 0
    for v in seg:
        run = run + 1 if v >= 0.7 else 0
        best = max(best, run)
    print(f"{pl['id']} at {a:6.1f}s: frames>=0.7 {np.mean(seg >= 0.7):4.0%}, longest run {best * 32:4d} ms, level {20 * np.log10(np.sqrt(np.mean(w ** 2)) + 1e-9):6.1f} dBFS, silent windows {silent:4.0%}")
