"""Mixes a speech clip with a noise bed at a set signal-to-noise ratio (spec §8.9).

SNR here is the ratio of speech power to noise power, measured over the parts of the clip where
someone is actually speaking (pauses and leading or trailing silence are left out), in dB.
Speech is first brought to a common level so every clip meets the noise on the same footing.

    python bench/mix.py speech.wav noise.wav 5 out.wav     # write one mixed file to listen to
"""
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 16000
SPEECH_DBFS = -23.0  # level each clip's active speech is normalised to
NOISE_DIR = Path(__file__).parent / "noise"
BEDS = ("compressor", "cnc", "conveyor", "factory")


def read_wav(path: str | Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            raise ValueError(f"{path}: need 16 kHz mono 16-bit (convert with: afconvert -f WAVE -d LEI16@16000 -c 1 in out.wav)")
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0


def write_wav(path: str | Path, x: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def active_mask(x: np.ndarray, win_ms: int = 20, floor_db: float = -35.0) -> np.ndarray:
    """True where the 20 ms window is within 35 dB of the clip's loudest window: a simple speech-activity mask."""
    win = RATE * win_ms // 1000
    n = len(x) // win
    if n == 0:
        return np.ones(len(x), dtype=bool)
    rms = np.sqrt(np.mean(x[: n * win].reshape(n, win) ** 2, axis=1) + 1e-12)
    keep = rms >= rms.max() * 10 ** (floor_db / 20)
    mask = np.repeat(keep, win)
    return np.concatenate([mask, np.full(len(x) - len(mask), bool(keep[-1]))])


def trim(x: np.ndarray, pad_ms: int = 40) -> np.ndarray:
    """Cuts leading and trailing silence, so a clip's first and last samples are speech (within 40 ms)."""
    idx = np.flatnonzero(active_mask(x))
    if len(idx) == 0:
        return x
    pad = RATE * pad_ms // 1000
    return x[max(0, idx[0] - pad) : min(len(x), idx[-1] + pad)]


def normalise_speech(x: np.ndarray) -> np.ndarray:
    m = active_mask(x)
    rms = np.sqrt(np.mean(x[m] ** 2) + 1e-12)
    return x * (10 ** (SPEECH_DBFS / 20) / rms)


def noise_gain(noise: np.ndarray, snr_db: float) -> float:
    """Gain that puts `noise` at `snr_db` below speech normalised to SPEECH_DBFS."""
    rms = np.sqrt(np.mean(noise ** 2) + 1e-12)
    return 10 ** ((SPEECH_DBFS - snr_db) / 20) / rms


def load_bed(name: str) -> np.ndarray:
    return read_wav(NOISE_DIR / f"{name}.wav")


def bed_segment(bed: np.ndarray, start: int, length: int) -> np.ndarray:
    """`length` samples of the bed from `start`, wrapping round."""
    idx = (start + np.arange(length)) % len(bed)
    return bed[idx]


def measured_snr(speech: np.ndarray, noise: np.ndarray) -> float:
    m = active_mask(speech)
    return 10 * np.log10(np.mean(speech[m] ** 2) / (np.mean(noise[m] ** 2) + 1e-12))


if __name__ == "__main__":
    speech_path, noise_path, snr, out = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
    s = normalise_speech(trim(read_wav(speech_path)))
    bed = read_wav(noise_path)
    lead = RATE * 3 // 2
    n = bed_segment(bed, 0, len(s) + 2 * lead) * noise_gain(bed, snr)
    mixed = n.copy()
    mixed[lead : lead + len(s)] += s
    peak = np.abs(mixed).max()
    if peak > 0.99:
        mixed *= 0.99 / peak
    write_wav(out, mixed)
    print(f"wrote {out}: {len(mixed) / RATE:.1f} s, measured SNR {measured_snr(s, n[lead:lead + len(s)]):.1f} dB (asked {snr:g})")
