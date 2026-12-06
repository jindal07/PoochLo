"""Latency and noise benchmark (spec §8.9). Drives the same /ws/live endpoint as the browser, in real time.

    uv run --project backend --group bench python bench/run_bench.py \\
        [--source human|tts|all] [--modes B,A-LOW,A-HIGH] [--snrs clean,10,5,0] \\
        [--queries N] [--barges N] [--concurrency 3] [--url ws://127.0.0.1:8080] [--out bench/results/<date>]

Each trial is one session with a continuous microphone signal: noise, then a spoken clip in that noise,
then noise again for as long as the agent takes to answer. The microphone never goes quiet, as on a
plant floor. All times use one monotonic clock.

Query trial        measures  end of utterance -> first agent audio byte          (TTFA)
                             the transcript against the reference text           (CER)
                             whether the right tool fired for the right machine  (tool accuracy)
                             whether noise alone cut the answer off              (false barge-in)
Barge-in trial     a second clip is spoken over the answer at a random moment:
                             speech onset -> `interrupted` event                 (server barge-in latency)
                             speech onset -> last agent audio frame

Modes: B = client VAD (the browser's Silero logic, in bench/vad.py) opens and closes turns.
       A-LOW / A-HIGH = the server's VAD at low / high start sensitivity.

In mode B the harness feeds the detector raw noisy audio. The app's browser applies noise suppression
first, so the app has an easier job than this benchmark gives it.
"""
import argparse
import asyncio
import csv
import json
import random
import socket
import ssl
import sys
import time
import unicodedata
from datetime import date, datetime
from pathlib import Path

import numpy as np
import websockets

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from mix import BEDS, RATE, bed_segment, load_bed, noise_gain, normalise_speech, read_wav, trim  # noqa: E402
from vad import FRAME_MS, VAD_TUNING, StreamingVad  # noqa: E402

FRAME = 320  # 20 ms
FRAME_S = 0.02
LEAD_S = 1.5  # noise before the technician speaks
PREROLL_FRAMES = -(-(VAD_TUNING["minSpeechMs"] + 350) // 20)  # as in the app's audio engine
STT_LANGS = "hi-IN,mr-IN,ta-IN,en-IN"
SCRIPT = {x["id"]: x for x in json.loads((HERE / "corpus" / "script.json").read_text())["items"]}


# ───────────────────────── scoring helpers ─────────────────────────


def _norm_text(s: str) -> str:
    s = unicodedata.normalize("NFC", s).lower().replace("ँ", "ं")
    return "".join(ch for ch in s if unicodedata.category(ch)[0] in ("L", "M", "N"))


def cer(reference: str, hypothesis: str) -> float:
    """Character error rate: edit distance over reference length, ignoring spaces, case and punctuation."""
    r, h = _norm_text(reference), _norm_text(hypothesis)
    if not r:
        return 0.0 if not h else 1.0
    prev = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        cur = [i]
        for j, hc in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc)))
        prev = cur
    return prev[-1] / len(r)


def _code(v) -> str:
    return "".join(ch for ch in str(v or "").upper() if ch.isalnum())


def tool_hit(expected: dict, calls: list[dict]) -> bool:
    """The expected tool was called with the expected machine, fault code and part, if any were expected."""
    for c in calls:
        if c["name"] not in expected["tools"]:
            continue
        blob = _code(json.dumps(c["args"], ensure_ascii=False))
        if all(_code(expected.get(k)) in blob for k in ("asset", "fault", "part") if expected.get(k)):
            return True
    return False


# ───────────────────────── one trial ─────────────────────────


class Trial:
    def __init__(self, a, mode: str, snr, clip: dict, barge: dict | None, seed: int) -> None:
        self.a, self.mode, self.snr, self.clip, self.barge = a, mode, snr, clip, barge
        self.rng = random.Random(seed)
        self.bed_name = BEDS[seed % len(BEDS)]
        bed = load_bed(self.bed_name)
        self.bed, self.gain = bed, (0.0 if snr is None else noise_gain(bed, snr))
        self.bed_pos = self.rng.randrange(len(bed))
        self.speech = normalise_speech(trim(read_wav(HERE / "corpus" / clip["file"])))
        self.barge_speech = normalise_speech(trim(read_wav(HERE / "corpus" / barge["file"]))) if barge else None
        self.vad = StreamingVad() if mode == "B" else None
        self.sent = 0  # samples sent so far
        self.overlay: list[tuple[int, np.ndarray]] = []  # (start sample, speech)
        self.vad_events: list[tuple[str, float]] = []
        self.preroll: list[bytes] = []
        self.speech_active = False
        self.row: dict = {}

    def _frame(self) -> bytes:
        """The next 20 ms of microphone signal: noise, plus any speech placed over it."""
        x = bed_segment(self.bed, self.bed_pos + self.sent, FRAME) * self.gain
        for start, s in self.overlay:
            lo, hi = max(start, self.sent), min(start + len(s), self.sent + FRAME)
            if lo < hi:
                x[lo - self.sent : hi - self.sent] += s[lo - start : hi - start]
        self.sent += FRAME
        return (np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes()

    async def run(self) -> dict:
        m = self.mode
        q = f"tech_id=bench&role=technician&lang_hint={self.clip['lang']}&vad_mode={'B' if m == 'B' else 'A'}&stt_langs={STT_LANGS}&origin=bench"
        if m != "B":
            q += f"&vad_sensitivity={m.split('-')[1]}"
        row = self.row = {
            "mode": m, "snr": "clean" if self.snr is None else self.snr, "lang": self.clip["lang"], "source": self.clip["source"],
            "speaker": self.clip["speaker"], "clip": self.clip["clip_id"], "kind": "barge" if self.barge else "query", "bed": self.bed_name,
            "barge_clip": self.barge["clip_id"] if self.barge else None, "error": None,
        }
        try:
            async with websockets.connect(f"{self.a.url}/ws/live?{q}", max_size=None, open_timeout=20) as ws:
                await asyncio.wait_for(self._converse(ws), 75)
        except Exception as e:  # one failed trial must not stop the run
            row["error"] = f"{type(e).__name__}: {str(e)[:120]}"
        return row

    async def _converse(self, ws) -> None:
        row = self.row
        st = {
            "first_audio": None, "last_audio": None, "speaking_since": None, "audio_bytes": 0, "interrupted": [], "turn_complete": None, "transcripts": [],
            "tools": [], "busy": set(), "ttfa_gateway": [], "turn_completes": [], "last_msg": time.monotonic(), "agent_turns_done": 0, "error": None,
        }

        async def reader():
            async for msg in ws:
                now = time.monotonic()
                st["last_msg"] = now
                if isinstance(msg, bytes):
                    st["first_audio"] = st["first_audio"] or now
                    # A new stretch of speech starts after a gap (a holding line, then a tool call, then the answer).
                    if st["last_audio"] is None or now - st["last_audio"] > 0.6:
                        st["speaking_since"] = now
                    st["last_audio"] = now
                    st["audio_bytes"] += len(msg)
                    continue
                e = json.loads(msg)
                k = e["type"]
                if k == "transcript_in" and e["final"]:
                    st["transcripts"].append((now, e["text"]))
                elif k == "tool_call":
                    st["busy"].add(e["callId"])
                    st["tools"].append({"name": e["name"], "args": e["args"], "t": now})
                elif k == "tool_result":
                    st["busy"].discard(e["callId"])
                elif k == "latency":
                    st["ttfa_gateway"].append(e["ttfaMs"])
                elif k == "interrupted":
                    # Keep when the last audio of the interrupted answer arrived; later audio belongs to the next answer.
                    st["interrupted"].append((now, st["last_audio"]))
                    st["agent_turns_done"] += 1
                elif k == "turn_complete":
                    st["turn_complete"] = now
                    st["turn_completes"].append(now)
                    st["agent_turns_done"] += 1
                elif k == "error":
                    st["error"] = e["message"]

        task = asyncio.create_task(reader())
        t0 = time.monotonic()
        speech_start = int(LEAD_S * RATE)
        self.overlay.append((speech_start, self.speech))
        speech_end = speech_start + len(self.speech)
        t_speech_end = None
        t_barge_onset = None
        barge_at = None  # sample index where the barge clip starts
        barge_end = None
        barge_offset = None
        barge_stretch_start = None
        false_barge_client = 0
        n = 0
        try:
            while True:
                # Real-time pacing against the wall clock, so a slow loop cannot stretch the audio.
                n += 1
                delay = t0 + n * FRAME_S - time.monotonic()
                if delay > 0:
                    await asyncio.sleep(delay)
                frame = self._frame()
                now = time.monotonic()

                if self.sent >= speech_end and t_speech_end is None:
                    t_speech_end = now
                if barge_at is not None and t_barge_onset is None and self.sent > barge_at:
                    t_barge_onset = now

                # Interrupt at a random moment 2 to 3.5 s into a continuous stretch of the agent's speech. A short
                # holding line ("ek second...") before a tool call is over by then, so the clip lands on the answer
                # itself, not in the silence while a tool runs.
                if self.barge_speech is not None and barge_at is None and t_speech_end is not None and st["speaking_since"] and st["speaking_since"] > t_speech_end:
                    if barge_offset is None:
                        barge_offset = self.rng.uniform(2.0, 3.5)
                    if now - st["speaking_since"] >= barge_offset and now - st["last_audio"] < 0.3:
                        barge_stretch_start = st["speaking_since"]
                        barge_at = self.sent
                        self.overlay.append((barge_at, self.barge_speech))
                        barge_end = barge_at + len(self.barge_speech)
                        row["barge_offset_s"] = round(barge_offset, 2)

                if self.vad is None:
                    await ws.send(frame)
                else:
                    # Mode B: the same gating as the app. Only confirmed speech goes up, after a start
                    # signal and with enough lead-in to cover the onset.
                    for ev in self.vad.feed(frame):
                        at_ms = ev.sample / RATE * 1000
                        self.vad_events.append((ev.kind, at_ms))
                        in_query = speech_start <= ev.sample <= speech_end + RATE
                        in_barge = barge_at is not None and barge_at <= ev.sample <= (barge_end or 0) + RATE
                        if ev.kind == "confirm":
                            if not (in_query or in_barge):
                                # The detector took noise for speech: in the app this would pause the answer
                                # and, once confirmed, interrupt the model.
                                false_barge_client += 1
                            self.speech_active = True
                            await ws.send(json.dumps({"type": "activity_start"}))
                            for f in self.preroll:
                                await ws.send(f)
                            self.preroll = []
                        elif ev.kind == "end" and self.speech_active:
                            self.speech_active = False
                            await ws.send(json.dumps({"type": "activity_end"}))
                    if self.speech_active:
                        await ws.send(frame)
                    else:
                        self.preroll.append(frame)
                        self.preroll = self.preroll[-PREROLL_FRAMES:]

                # Finished: the expected number of agent turns has ended, no tool is running, and the line has been quiet.
                if t_speech_end is not None and st["agent_turns_done"] >= 1 and not st["busy"] and now - st["last_msg"] > 2.0:
                    # A barge-in trial also ends if the agent never spoke long enough to be interrupted.
                    if self.barge_speech is None or barge_at is None or self.sent > barge_end + 2 * RATE:
                        break
                if st["error"] or (t_speech_end is not None and now - t_speech_end > 45):
                    break
        finally:
            task.cancel()

        ms = lambda a, b: None if a is None or b is None else round((a - b) * 1000)
        row["speech_s"] = round(len(self.speech) / RATE, 2)
        row["error"] = st["error"]
        # First answer audio after the technician stopped speaking.
        row["ttfa_ms"] = ms(st["first_audio"], t_speech_end) if st["first_audio"] and t_speech_end and st["first_audio"] > t_speech_end else None
        row["answered_before_speech_ended"] = bool(st["first_audio"] and t_speech_end and st["first_audio"] <= t_speech_end)
        row["ttfa_gateway_ms"] = st["ttfa_gateway"][0] if st["ttfa_gateway"] else None
        row["answered"] = st["audio_bytes"] > 0
        heard = " ".join(t for _, t in st["transcripts"] if t_barge_onset is None or _ < t_barge_onset + 0.5) if st["transcripts"] else ""
        row["heard"] = heard
        row["cer"] = round(cer(self.clip["text"], heard), 3) if heard else None
        row["tool_ok"] = tool_hit(SCRIPT[self.clip["line_id"]]["expected"], st["tools"]) if "expected" in SCRIPT[self.clip["line_id"]] else None
        row["tools"] = [t["name"] for t in st["tools"]]

        if self.vad is not None:
            onset_ms = speech_start / RATE * 1000
            first = next((at for k, at in self.vad_events if k == "start" and at >= onset_ms), None)
            row["vad_onset_ms"] = None if first is None else round(first - onset_ms)
            row["vad_misfires"] = sum(1 for k, _ in self.vad_events if k == "misfire")

        if self.barge_speech is None:
            # Nothing but noise was on the microphone while the agent spoke: any interruption is a false one.
            row["false_barge"] = bool(st["interrupted"]) or false_barge_client > 0
        else:
            hit = next(((t, last) for t, last in st["interrupted"] if t_barge_onset is not None and t >= t_barge_onset - 0.05), None)
            early = [t for t, _ in st["interrupted"] if t_barge_onset is None or t < t_barge_onset - 0.05]
            row["barge_attempted"] = t_barge_onset is not None
            row["barge_server_ms"] = ms(hit[0], t_barge_onset) if hit else None
            # Negative means the last audio of the answer had already arrived when the technician began to speak.
            row["barge_last_audio_ms"] = ms(hit[1], t_barge_onset) if hit and hit[1] else None
            row["barge_ok"] = (hit is not None and (hit[0] - t_barge_onset) <= 3.0) if t_barge_onset is not None else None
            row["false_barge"] = bool(early)
            # Why a barge-in did not register: the server may have finished sending the answer already (nothing
            # left to interrupt; the app's local stop still silences it), or it may not have heard the speech.
            if t_barge_onset is not None:
                row["answer_already_sent"] = any(barge_stretch_start <= tc <= t_barge_onset + 0.3 for tc in st["turn_completes"])
                row["barge_transcribed"] = any(t > t_barge_onset for t, _ in st["transcripts"])
                row["barge_outcome"] = "interrupted" if row["barge_ok"] else ("answer_already_sent" if row["answer_already_sent"] else "missed")
        # How far ahead of real time the answer's audio arrived: what a local stop has to throw away.
        if st["first_audio"] and st["last_audio"]:
            row["audio_s"] = round(st["audio_bytes"] / 48000, 2)
            row["audio_span_s"] = round(st["last_audio"] - st["first_audio"], 2)
            if self.vad is not None and barge_at is not None:
                b_ms = barge_at / RATE * 1000
                first = next((at for k, at in self.vad_events if k == "start" and at >= b_ms), None)
                row["barge_vad_onset_ms"] = None if first is None else round(first - b_ms)


# ───────────────────────── the run ─────────────────────────


def network_rtt(host: str, n: int = 5) -> dict:
    """TCP and TLS connect time to the Live API's regional endpoint, from the machine running the gateway."""
    tcp, tls = [], []
    for _ in range(n):
        t = time.monotonic()
        try:
            with socket.create_connection((host, 443), timeout=5) as s:
                tcp.append((time.monotonic() - t) * 1000)
                with ssl.create_default_context().wrap_socket(s, server_hostname=host):
                    tls.append((time.monotonic() - t) * 1000)
        except OSError:
            pass
    med = lambda v: round(sorted(v)[len(v) // 2], 1) if v else None
    return {"host": host, "tcp_connect_ms_median": med(tcp), "tls_ready_ms_median": med(tls), "samples": len(tcp)}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="all", choices=["human", "tts", "all"])
    ap.add_argument("--modes", default="B,A-LOW,A-HIGH")
    ap.add_argument("--snrs", default="clean,10,5,0")
    ap.add_argument("--queries", type=int, default=0, help="query clips per language and source (0 = all)")
    ap.add_argument("--barges", type=int, default=0, help="barge-in clips per language and source (0 = all)")
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--url", default="ws://127.0.0.1:8080")
    ap.add_argument("--out", default=str(HERE / "results" / date.today().isoformat()))
    ap.add_argument("--live-host", default="asia-south1-aiplatform.googleapis.com")
    a = ap.parse_args()

    clips = [r for r in csv.DictReader((HERE / "corpus" / "manifest.csv").open()) if a.source in ("all", r["source"])]
    if not clips:
        sys.exit("No clips in bench/corpus/manifest.csv for that source. Run bench/corpus/build.py first.")
    modes = a.modes.split(",")
    snrs = [None if s == "clean" else float(s) for s in a.snrs.split(",")]

    trials, seed = [], 0
    groups = sorted({(c["lang"], c["source"], c["speaker"]) for c in clips})
    for mode in modes:
        for snr in snrs:
            for lang, source, speaker in groups:
                mine = [c for c in clips if (c["lang"], c["source"], c["speaker"]) == (lang, source, speaker)]
                queries = [c for c in mine if c["kind"] == "query"]
                barges = [c for c in mine if c["kind"] == "barge"]
                for c in queries[: a.queries or None]:
                    seed += 1
                    trials.append(Trial(a, mode, snr, c, None, seed))
                # A barge-in needs an answer to interrupt: the first question of the set starts one.
                for b in barges[: a.barges or None]:
                    if queries:
                        seed += 1
                        trials.append(Trial(a, mode, snr, queries[0], b, seed))

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sources = sorted({c["source"] for c in clips})
    meta = {
        "started": datetime.now().isoformat(timespec="seconds"), "url": a.url, "modes": modes, "snrs": a.snrs.split(","),
        "clips": len(clips), "trials": len(trials), "sources": sources, "concurrency": a.concurrency,
        "speakers": sorted({(c["lang"], c["speaker"]) for c in clips}), "vad_tuning": VAD_TUNING, "stt_langs": STT_LANGS,
        "network": network_rtt(a.live_host),
        "valid_for_language_claims": sources == ["human"],
    }
    print(f"{len(trials)} trials ({len(clips)} clips, sources {sources}); network {meta['network']}")
    if not meta["valid_for_language_claims"]:
        print("NOTE: text-to-speech placeholder clips are in this run. Its numbers prove the harness, not the system's hearing.")

    sem = asyncio.Semaphore(a.concurrency)
    rows, done = [], 0
    t_start = time.monotonic()

    async def one(trial: Trial):
        nonlocal done
        async with sem:
            row = await trial.run()
        rows.append(row)
        done += 1
        if done % 10 == 0 or done == len(trials):
            errs = sum(1 for r in rows if r.get("error"))
            print(f"  {done}/{len(trials)}  ({(time.monotonic() - t_start) / 60:.1f} min, {errs} errors)", flush=True)

    await asyncio.gather(*(one(t) for t in trials))
    meta["finished"] = datetime.now().isoformat(timespec="seconds")
    meta["errors"] = sum(1 for r in rows if r.get("error"))
    with (out / "results.jsonl").open("w") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    print(f"wrote {out / 'results.jsonl'} ({len(rows)} rows, {meta['errors']} errors). Next: python bench/report.py {out}")


if __name__ == "__main__":
    asyncio.run(main())
