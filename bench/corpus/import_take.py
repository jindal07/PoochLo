"""Splits one continuous recording of the 22 Hindi lines into benchmark clips.

    uv run --project backend --group bench python bench/corpus/import_take.py <recording> <initials> [--dry-run]

The speaker reads the lines from bench/corpus/hindi_recording.html in order, with a pause between lines,
in one take (any format the phone saves). This script
  1. converts it to 16 kHz mono and cuts it at pauses of 0.9 s or longer;
  2. asks Gemini Flash to transcribe each piece and matches it to the closest script line, in order,
     so a repeated line (the speaker's retry) keeps only its last take;
  3. writes clips/<line id>__<initials>.wav and prints every match with its score for a human check.
Lines it could not match are listed, not guessed. Add the speaker to speakers.csv (with consent) yourself.
"""
import difflib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "bench"))
sys.path.insert(0, str(ROOT / "backend"))
import mix  # noqa: E402

LINES = sorted((x for x in json.loads((HERE / "script.json").read_text())["items"] if x["id"].startswith("hi_")), key=lambda x: (x["kind"] != "query", x["id"]))  # the page's order
MIN_GAP_S, MIN_LEN_S, PAD_S = 0.9, 0.25, 0.15


def load(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(mix.RATE), "-f", "s16le", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0


def segments(x: np.ndarray) -> list[tuple[int, int]]:
    win = mix.RATE // 50  # 20 ms
    n = len(x) // win
    db = 20 * np.log10(np.sqrt(np.mean(x[: n * win].reshape(n, win) ** 2, axis=1)) + 1e-9)
    floor = np.percentile(db, 10)
    voiced = db > max(floor + 12, np.percentile(db, 95) - 35)
    out, start, quiet = [], None, 0
    for i, v in enumerate(voiced):
        if v:
            start = i if start is None else start
            quiet = 0
        elif start is not None:
            quiet += 1
            if quiet * 0.02 >= MIN_GAP_S:
                out.append((start, i - quiet + 1))
                start, quiet = None, 0
    if start is not None:
        out.append((start, n))
    pad = int(PAD_S * 50)
    return [(max(0, a - pad) * win, min(n, b + pad) * win) for a, b in out if (b - a) * 0.02 >= MIN_LEN_S]


def norm(s: str) -> str:
    return re.sub(r"[\s\W_]+", "", s.lower())


def transcribe(clips: list[np.ndarray]) -> list[str]:
    from dotenv import load_dotenv
    from google import genai
    from google.genai import types

    load_dotenv(ROOT / ".env")
    client = genai.Client(vertexai=True, project=os.environ["GOOGLE_CLOUD_PROJECT"], location=os.environ.get("FLASH_LOCATION", "global"))
    out = []
    for c in clips:
        wav = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(mix.RATE), "-ac", "1", "-i", "-", "-f", "wav", "-"],
                             input=(np.clip(c, -1, 1) * 32767).astype(np.int16).tobytes(), check=True, capture_output=True).stdout
        r = client.models.generate_content(model=os.environ.get("FLASH_MODEL", "gemini-3.8-flash"), contents=[
            types.Part.from_bytes(data=wav, mime_type="audio/wav"),
            "Transcribe this short Hindi/Hinglish utterance exactly. Write Hindi words in Devanagari and English words in Latin script. Output only the transcript."])
        out.append((r.text or "").strip())
    return out


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    src, who, dry = Path(sys.argv[1]), sys.argv[2].strip().upper(), "--dry-run" in sys.argv
    if not re.fullmatch(r"[A-Z]{1,4}", who):
        sys.exit("initials: 1 to 4 letters, e.g. RK")
    x = load(src)
    segs = segments(x)
    print(f"{src.name}: {len(x) / mix.RATE:.1f} s, {len(segs)} spoken pieces (expected {len(LINES)}, more if lines were repeated)")
    texts = transcribe([x[a:b] for a, b in segs])

    # Match pieces to lines in order: each piece takes the best line at or after the previous match (allowing a repeat).
    chosen: dict[str, tuple[int, float, str]] = {}
    cursor = 0
    for k, t in enumerate(texts):
        scores = [(difflib.SequenceMatcher(None, norm(t), norm(LINES[j]["text"])).ratio(), j) for j in range(max(0, cursor - 1), len(LINES))]
        score, j = max(scores) if scores else (0.0, -1)
        mark = "" if score >= 0.55 else "  <- no confident match, skipped"
        print(f"  piece {k + 1:2d} {segs[k][0] / mix.RATE:6.1f}s  {score:4.2f}  {LINES[j]['id'] if j >= 0 else '-':<7} heard: {t[:70]}{mark}")
        if score >= 0.55:
            chosen[LINES[j]["id"]] = (k, score, t)  # a later take of the same line replaces the earlier one
            cursor = j + 1

    missing = [l["id"] for l in LINES if l["id"] not in chosen]
    print(f"\nmatched {len(chosen)} of {len(LINES)} lines" + (f"; missing: {', '.join(missing)}" if missing else ""))
    if dry:
        return
    (HERE / "clips").mkdir(exist_ok=True)
    for line_id, (k, _, _) in chosen.items():
        a, b = segs[k]
        mix.write_wav(HERE / "clips" / f"{line_id}__{who}.wav", x[a:b])
    print(f"wrote {len(chosen)} clips to bench/corpus/clips/ as <line>__{who}.wav. Add {who} to speakers.csv with consent, then run bench/corpus/build.py.")


if __name__ == "__main__":
    main()
