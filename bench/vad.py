"""The browser's speech detector, in Python, so the benchmark can run it on noisy audio.

This mirrors what the app does in mode B (frontend/src/audio/engine.ts with @ricky0123/vad-web 0.0.31):
the same Silero v5 model file, the same 512-sample frames with 64 samples of context, and the same
start / confirm / misfire / end logic with the same thresholds. Keep VAD_TUNING here equal to the one
in engine.ts.

What it does NOT reproduce: the browser's own noise suppression and gain control, which run before
the detector in the app. The benchmark therefore feeds the detector harsher audio than the app does.
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime as ort

MODEL = Path(__file__).resolve().parents[1] / "frontend" / "node_modules" / "@ricky0123" / "vad-web" / "dist" / "silero_vad_v5.onnx"
FRAME = 512  # samples at 16 kHz = 32 ms
CONTEXT = 64
FRAME_MS = 32

VAD_TUNING = {"positiveSpeechThreshold": 0.7, "negativeSpeechThreshold": 0.55, "minSpeechMs": 250, "redemptionMs": 450}

_session: ort.InferenceSession | None = None


def session() -> ort.InferenceSession:
    global _session
    if _session is None:
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        _session = ort.InferenceSession(str(MODEL), sess_options=opts, providers=["CPUExecutionProvider"])
    return _session


@dataclass
class VadEvent:
    kind: str  # start | confirm | misfire | end
    sample: int  # index of the first sample AFTER the frame that produced the event


class StreamingVad:
    """Feed 16 kHz int16 PCM in any chunk size; get events with sample-accurate positions."""

    def __init__(self, tuning: dict | None = None) -> None:
        t = {**VAD_TUNING, **(tuning or {})}
        self.pos_thr, self.neg_thr = t["positiveSpeechThreshold"], t["negativeSpeechThreshold"]
        self.min_frames = t["minSpeechMs"] // FRAME_MS
        self.redemption_frames = t["redemptionMs"] // FRAME_MS
        self.state = np.zeros((2, 1, 128), dtype=np.float32)
        self.context = np.zeros(CONTEXT, dtype=np.float32)
        self.sr = np.array(16000, dtype=np.int64)
        self.buf = np.zeros(0, dtype=np.float32)
        self.consumed = 0
        self.speaking = False
        self.confirmed = False
        self.speech_frames = 0
        self.redemption = 0
        self.segment_speech_frames = 0
        self.probs: list[float] = []

    def feed(self, pcm16: bytes) -> list[VadEvent]:
        self.buf = np.concatenate([self.buf, np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0])
        events: list[VadEvent] = []
        while len(self.buf) >= FRAME:
            frame, self.buf = self.buf[:FRAME], self.buf[FRAME:]
            self.consumed += FRAME
            x = np.concatenate([self.context, frame])[None, :]
            self.context = frame[-CONTEXT:].copy()
            out, self.state = session().run(["output", "stateN"], {"input": x, "state": self.state, "sr": self.sr})
            p = float(out.reshape(-1)[0])
            self.probs.append(p)
            events += self._step(p)
        return events

    def _step(self, p: float) -> list[VadEvent]:
        # Same order of checks as vad-web's FrameProcessor.process.
        ev: list[VadEvent] = []
        is_speech = p >= self.pos_thr
        if self.speaking:
            self.segment_speech_frames += is_speech
        if is_speech:
            self.speech_frames += 1
            self.redemption = 0
        if is_speech and not self.speaking:
            self.speaking = True
            self.segment_speech_frames = 1
            ev.append(VadEvent("start", self.consumed))
        if self.speaking and self.speech_frames == self.min_frames and not self.confirmed:
            self.confirmed = True
            ev.append(VadEvent("confirm", self.consumed))
        if p < self.neg_thr and self.speaking:
            self.redemption += 1
            if self.redemption >= self.redemption_frames:
                enough = self.segment_speech_frames >= self.min_frames
                ev.append(VadEvent("end" if enough else "misfire", self.consumed))
                self.speaking = self.confirmed = False
                self.redemption = self.speech_frames = self.segment_speech_frames = 0
        if not self.speaking:
            self.speech_frames = 0
        return ev
