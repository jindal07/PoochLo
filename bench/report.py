"""Turns a benchmark run into a report: Markdown tables and PNG charts (spec §8.9).

    uv run --project backend --group bench python bench/report.py bench/results/<date>

Reads results.jsonl and meta.json written by run_bench.py, and browser.json if bench-browser.mjs has
been run. Every number in the report is computed here from those files; nothing is typed in.
"""
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

LANGS = {"hi": "Hindi", "ta": "Tamil", "mr": "Marathi"}
MODE_NAMES = {"B": "B: client VAD", "A-LOW": "A: server VAD, low sensitivity", "A-HIGH": "A: server VAD, high sensitivity"}
COLOURS = {"B": "#FFD600", "A-LOW": "#221B00", "A-HIGH": "#8A8474"}
TARGET_TTFA = 1000
TARGET_BARGE_SERVER = 1000
TARGET_BARGE_LOCAL_P90 = 300


def pct(values: list[float], p: float) -> float | None:
    """Percentile by linear interpolation. With very few samples p90 is close to the maximum."""
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    if len(v) == 1:
        return v[0]
    k = (len(v) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def fmt(x, unit: str = "") -> str:
    return "–" if x is None else f"{x:.0f}{unit}"


def p50p90(values) -> str:
    v = [x for x in values if x is not None]
    return "–" if not v else f"{fmt(pct(v, 50))} / {fmt(pct(v, 90))} (n={len(v)})"


def rate(flags) -> str:
    f = [x for x in flags if x is not None]
    return "–" if not f else f"{sum(bool(x) for x in f)}/{len(f)} ({100 * sum(bool(x) for x in f) / len(f):.0f}%)"


def snr_label(s) -> str:
    return "clean" if s == "clean" else f"{float(s):g} dB"


def main() -> None:
    out = Path(sys.argv[1])
    rows = [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines() if line.strip()]
    meta = json.loads((out / "meta.json").read_text())
    browser = json.loads((out / "browser.json").read_text()) if (out / "browser.json").exists() else None
    ok = [r for r in rows if not r.get("error")]
    modes = [m for m in meta["modes"] if any(r["mode"] == m for r in ok)]
    snrs = [s if s == "clean" else float(s) for s in meta["snrs"]]
    langs = [lang for lang in LANGS if any(r["lang"] == lang for r in ok)]
    valid = meta.get("valid_for_language_claims", False)
    sel = lambda **kw: [r for r in ok if all(r.get(k) == v for k, v in kw.items())]
    queries = [r for r in ok if r["kind"] == "query"]
    barges = [r for r in ok if r["kind"] == "barge" and r.get("barge_attempted")]

    L: list[str] = []
    add = L.append
    add(f"# PoochLo latency and noise benchmark, {meta['started'][:10]}")
    add("")
    if not valid:
        add("> **These are not results.** This run used text-to-speech placeholder clips"
            + (" (and there is no Marathi voice: the Hindi voice read the Marathi lines)" if any(lang == "mr" and sp == "TTS" for lang, sp in meta["speakers"]) else "")
            + ". It shows that the harness measures what it should. It says nothing reliable about how the system hears"
            " Hindi, Tamil or Marathi speakers, and none of its figures may be quoted as a language or noise claim."
            " Re-run with recordings from native speakers (`bench/corpus/RECORDING_SCRIPT.md`).")
        add("")
    add("## What was run")
    add("")
    add(f"- **Trials:** {len(rows)} ({len(ok)} completed, {len(rows) - len(ok)} failed), from {meta['clips']} clips.")
    spk = defaultdict(set)
    for lang, s in meta["speakers"]:
        spk[lang].add(s)
    add("- **Speakers:** " + "; ".join(f"{LANGS[lang]} {len(v)} ({', '.join(sorted(v))})" for lang, v in spk.items()) + ". `TTS` is a synthetic voice, not a person.")
    add(f"- **Noise:** real industrial recordings (compressor, CNC, conveyor, factory floor; CC0, see `bench/noise/LICENCES.md`), mixed at {', '.join(snr_label(s) for s in snrs)}. The microphone signal is continuous: noise before, during and after speech.")
    add("- **Modes:** " + "; ".join(MODE_NAMES[m] for m in modes) + ".")
    add(f"- **Where:** gateway and harness on one laptop; model `gemini-3.8-live` in `asia-south1`. Network from that laptop to the model endpoint: TCP connect {meta['network']['tcp_connect_ms_median']} ms, TLS ready {meta['network']['tls_ready_ms_median']} ms (median of {meta['network']['samples']}).")
    add(f"- **Client VAD settings (mode B):** {json.dumps(meta['vad_tuning'])}.")
    add("- All times are from one monotonic clock in the harness. p50 / p90 use linear interpolation; with a handful of samples, p90 is close to the worst case.")
    add("")

    # ── Targets ──
    add("## Against the targets")
    add("")
    add("| Target | Mode | " + " | ".join(LANGS[lang] for lang in langs) + " |")
    add("|---|---|" + "---|" * len(langs))
    for m in modes:
        cells = []
        for lang in langs:
            v = [r["ttfa_ms"] for r in sel(mode=m, snr=5.0, lang=lang, kind="query") if r.get("ttfa_ms") is not None]
            p = pct(v, 50)
            cells.append("–" if p is None else f"{'met' if p < TARGET_TTFA else 'MISSED'}: {p:.0f} ms (n={len(v)})")
        add(f"| First audio p50 under {TARGET_TTFA} ms at 5 dB | {m} | " + " | ".join(cells) + " |")
    for m in modes:
        cells = []
        for lang in langs:
            v = [r["barge_server_ms"] for r in barges if r["mode"] == m and r["lang"] == lang and r.get("barge_server_ms") is not None]
            p = pct(v, 50)
            cells.append("–" if p is None else f"{'met' if p < TARGET_BARGE_SERVER else 'MISSED'}: {p:.0f} ms (n={len(v)})")
        add(f"| Server barge-in p50 under {TARGET_BARGE_SERVER} ms, all noise levels | {m} | " + " | ".join(cells) + " |")
    if browser:
        v = browser["local_stop_ms"]
        p = pct(v, 90)
        verdict = "–" if p is None else f"{'met' if p < TARGET_BARGE_LOCAL_P90 else 'MISSED'}: p50 {pct(v, 50):.0f} ms, p90 {p:.0f} ms (n={len(v)})"
        add(f"| Local barge-in stop p90 under {TARGET_BARGE_LOCAL_P90} ms (in the browser) | B | " + " | ".join([verdict] + [""] * (len(langs) - 1)) + " |")
    else:
        add(f"| Local barge-in stop p90 under {TARGET_BARGE_LOCAL_P90} ms | | not measured in this run (`frontend/scripts/bench-browser.mjs`) |" + " |" * (len(langs) - 1))
    add("")
    add("\"First audio\" is measured from the last sample of the technician's speech to the first byte of the agent's reply, so it includes the wait each mode needs to decide the turn is over. On a question that needs a lookup, the first audio is usually a short holding line; the answer follows the tool call.")
    add("")

    # ── TTFA ──
    add("## First audio after end of utterance (ms, p50 / p90)")
    add("")
    for m in modes:
        add(f"**{MODE_NAMES[m]}**")
        add("")
        add("| Noise | " + " | ".join(LANGS[lang] for lang in langs) + " | All |")
        add("|---|" + "---|" * (len(langs) + 1))
        for s in snrs:
            cells = [p50p90([r.get("ttfa_ms") for r in sel(mode=m, snr=s, lang=lang, kind="query")]) for lang in langs]
            add(f"| {snr_label(s)} | " + " | ".join(cells) + f" | {p50p90([r.get('ttfa_ms') for r in sel(mode=m, snr=s, kind='query')])} |")
        add("")
    add("![First audio by noise level](ttfa.png)")
    add("")

    # ── Barge-in ──
    add("## Barge-in: speaking over the agent's answer")
    add("")
    add("A second clip is spoken 2 to 3.5 s into the agent's answer. \"Interrupted\" means the server signalled the interruption within 3 s. \"Answer already sent\" means the server had finished streaming the answer by then, so there was nothing left for it to interrupt (in the app, the local stop silences playback regardless). \"Missed\" means the agent carried on.")
    add("")
    add("| Mode | Noise | Speech onset → `interrupted` (p50 / p90) | Onset → last answer audio (p50 / p90) | Interrupted | Answer already sent | Missed |")
    add("|---|---|---|---|---|---|---|")
    for m in modes:
        for s in snrs:
            b = [r for r in barges if r["mode"] == m and r["snr"] == s]
            if not b:
                continue
            oc = lambda name: sum(1 for r in b if r.get("barge_outcome") == name)
            add(f"| {m} | {snr_label(s)} | {p50p90([r.get('barge_server_ms') for r in b])} | {p50p90([r.get('barge_last_audio_ms') for r in b])} | {oc('interrupted')}/{len(b)} | {oc('answer_already_sent')}/{len(b)} | {oc('missed')}/{len(b)} |")
    add("")
    add("By language, all noise levels together:")
    add("")
    add("| Mode | " + " | ".join(LANGS[lang] for lang in langs) + " |")
    add("|---|" + "---|" * len(langs))
    for m in modes:
        add(f"| {m} | " + " | ".join(p50p90([r.get("barge_server_ms") for r in barges if r["mode"] == m and r["lang"] == lang]) for lang in langs) + " |")
    add("")
    add("![Server barge-in latency](barge.png)")
    add("")

    # ── False triggers ──
    add("## False barge-ins and answers to nothing")
    add("")
    add("In a question trial the microphone carries only noise while the agent answers, so any interruption is a false one. \"Answered early\" counts trials where the agent began to speak before the technician had finished.")
    add("")
    add("| Mode | Noise | False barge-in | Answered early | Got an answer |")
    add("|---|---|---|---|---|")
    for m in modes:
        for s in snrs:
            q = sel(mode=m, snr=s, kind="query")
            if q:
                add(f"| {m} | {snr_label(s)} | {rate([r.get('false_barge') for r in q])} | {rate([r.get('answered_before_speech_ended') for r in q])} | {rate([r.get('answered') for r in q])} |")
    add("")
    vb = [r for r in ok if r["mode"] == "B"]
    if vb:
        add("Client VAD (mode B), on the question clip:")
        add("")
        add("| Noise | Speech onset → VAD reports speech (p50 / p90, ms) | Short noises rejected (total) | Speech not detected |")
        add("|---|---|---|---|")
        for s in snrs:
            q = [r for r in vb if r["snr"] == s]
            add(f"| {snr_label(s)} | {p50p90([r.get('vad_onset_ms') for r in q])} | {sum(r.get('vad_misfires') or 0 for r in q)} | {sum(1 for r in q if r.get('vad_onset_ms') is None)}/{len(q)} |")
        add("")

    # ── In the browser ──
    if browser:
        add("## In the browser: the local stop")
        add("")
        add("The app stops playback on the device as soon as its own detector reports speech, without waiting for the server. This was measured in Chrome with the prepared noisy files as the microphone and the simulated agent voice playing, so Chrome's noise suppression and the real detector are in the path. There is no loudspeaker, room or physical microphone in this measurement.")
        add("")
        ls = browser["local_stop_ms"]
        add(f"- **Speech over playback:** {browser['speech_interrupted']}/{browser['speech_runs']} runs stopped the agent. Detector reports speech → output silent: {p50p90(ls)} ms.")
        add("- **That figure starts when the detector reports speech.** The detector itself needs time from the true start of speech (mode B barge-in clips in the harness, which has no noise suppression):")
        add("")
        add("| Noise | True onset → detector reports speech (p50 / p90, ms) | Estimated true onset → silent (p50 / p90, ms) |")
        add("|---|---|---|")
        tail = (pct(ls, 50) or 0) - 32  # the app's figure already includes one 32 ms detector frame
        for s in snrs:
            v = [r.get("barge_vad_onset_ms") for r in ok if r["mode"] == "B" and r["kind"] == "barge" and r["snr"] == s and r.get("barge_vad_onset_ms") is not None]
            est = "–" if not v else f"{pct(v, 50) + tail:.0f} / {pct(v, 90) + tail:.0f}"
            add(f"| {snr_label(s)} | {p50p90(v)} | {est} |")
        add("")
        add(f"The estimate adds the two and removes the one detector frame counted in both. It is the fairer number to hold against the {TARGET_BARGE_LOCAL_P90} ms target, and it still leaves out the microphone's and loudspeaker's own delays.")
        add("")
        noise_rows = [r for r in browser["rows"] if r["kind"] == "noise"]
        if noise_rows:
            add(f"- **Noise alone, while the agent speaks:** {browser['noise_false_interruptions']}/{browser['noise_runs']} runs interrupted the agent falsely; {browser['noise_false_pauses']} more paused it briefly and resumed.")
            add("")
            beds = sorted({r["bed"] for r in noise_rows})
            levels = sorted({r["snr"] for r in noise_rows}, reverse=True)
            add("| Noise bed | " + " | ".join(f"as loud as a {snr_label(x)} trial" for x in levels) + " |")
            add("|---|" + "---|" * len(levels))
            for bname in beds:
                cells = []
                for x in levels:
                    r = next((r for r in noise_rows if r["bed"] == bname and r["snr"] == x), None)
                    cells.append("–" if r is None else ("FALSE INTERRUPTION" if r["interrupted"] else ("brief pause, resumed" if r["falsePauses"] else "no reaction")))
                add(f"| {bname} | " + " | ".join(cells) + " |")
            add("")

    # ── Understanding ──
    add("## Was the question understood")
    add("")
    add("Tool accuracy: the expected tool was called with the expected machine tag, fault code and part number. Character error rate (CER) compares the transcript with the script.")
    add("")
    add("| Mode | Noise | Tool accuracy | " + " | ".join(f"CER {LANGS[lang]} (median)" for lang in langs) + " |")
    add("|---|---|---|" + "---|" * len(langs))
    for m in modes:
        for s in snrs:
            q = sel(mode=m, snr=s, kind="query")
            if not q:
                continue
            cers = []
            for lang in langs:
                v = [r["cer"] for r in q if r["lang"] == lang and r.get("cer") is not None]
                cers.append("–" if not v else f"{statistics.median(v):.2f} (n={len(v)})")
            add(f"| {m} | {snr_label(s)} | {rate([r.get('tool_ok') for r in q])} | " + " | ".join(cers) + " |")
    add("")
    add("CER here is inflated and should be read as a trend across noise levels, not as a level: the script writes machine tags and English words in Latin letters (\"Compressor C2\", \"E-47\") and the transcript often writes them in the local script or as words (\"कंप्रेसर\", \"ई 47\"), and every such difference counts as an error.")
    add("")

    # ── Notes ──
    add("## Read these numbers with care")
    add("")
    if not valid:
        add("- **Synthetic speech.** A text-to-speech voice is cleaner, steadier and more evenly pronounced than a technician, and mispronounces codes in its own ways. Human recordings may do better or worse.")
    add("- **Small samples.** Each cell holds a few trials. Differences of 100 to 200 ms between cells are within run-to-run variation.")
    add("- **Mode B is tested without the browser's noise suppression**, which the app applies before its speech detector. The app has the easier job.")
    add("- **Noise level is relative, not absolute.** 0 dB means noise as loud as the speech at the microphone. How that maps to a plant depends on how close the microphone is to the mouth.")
    add("- **One laptop, one network.** A deployed gateway in Mumbai would be closer to the model; a phone on mobile data would be further from the gateway.")
    add(f"- Trials that failed outright: {len(rows) - len(ok)} of {len(rows)}." + ("" if len(rows) == len(ok) else " Reasons: " + "; ".join(sorted({str(r['error'])[:80] for r in rows if r.get('error')}))))
    add("")
    (out / "report.md").write_text("\n".join(L) + "\n")

    # ── Charts ──
    def style(ax):
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#DDD6C2", linewidth=0.8)
        ax.set_axisbelow(True)

    watermark = None if valid else "TEXT-TO-SPEECH PLACEHOLDER DATA: NOT RESULTS"
    x = range(len(snrs))
    fig, axes = plt.subplots(1, len(langs), figsize=(4.2 * len(langs), 3.8), sharey=True)
    axes = [axes] if len(langs) == 1 else list(axes)
    for ax, lang in zip(axes, langs):
        for m in modes:
            ys = [pct([r.get("ttfa_ms") for r in sel(mode=m, snr=s, lang=lang, kind="query")], 50) for s in snrs]
            ax.plot(x, ys, marker="o", color=COLOURS[m], label=MODE_NAMES[m], linewidth=2.5, markeredgecolor="#221B00")
        ax.axhline(TARGET_TTFA, color="#BA1A1A", linestyle="--", linewidth=1)
        ax.set_xticks(list(x), [snr_label(s) for s in snrs])
        ax.set_title(LANGS[lang], loc="left", fontweight="bold")
        ax.set_xlabel("Noise (signal-to-noise ratio)")
        style(ax)
    axes[0].set_ylabel("First audio after end of utterance, p50 (ms)")
    axes[0].text(0.02, TARGET_TTFA, " target", color="#BA1A1A", va="bottom", fontsize=8, transform=axes[0].get_yaxis_transform())
    axes[-1].legend(frameon=False, fontsize=8, loc="upper left")
    if watermark:
        fig.text(0.5, 0.5, watermark, ha="center", va="center", fontsize=20, color="#BA1A1A", alpha=0.22, rotation=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out / "ttfa.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    width = 0.8 / max(1, len(modes))
    for i, m in enumerate(modes):
        p50s = [pct([r.get("barge_server_ms") for r in barges if r["mode"] == m and r["snr"] == s], 50) or 0 for s in snrs]
        p90s = [pct([r.get("barge_server_ms") for r in barges if r["mode"] == m and r["snr"] == s], 90) or 0 for s in snrs]
        pos = [j + i * width - 0.4 + width / 2 for j in x]
        ax.bar(pos, p50s, width * 0.92, color=COLOURS[m], edgecolor="#221B00", linewidth=0.8, label=f"{MODE_NAMES[m]} (bar p50, tick p90)")
        ax.scatter(pos, p90s, marker="_", color="#221B00", s=160, zorder=3)
    ax.axhline(TARGET_BARGE_SERVER, color="#BA1A1A", linestyle="--", linewidth=1)
    ax.set_xticks(list(x), [snr_label(s) for s in snrs])
    ax.set_xlabel("Noise (signal-to-noise ratio)")
    ax.set_ylabel("Speech onset → server `interrupted` (ms)")
    ax.legend(frameon=False, fontsize=8)
    style(ax)
    if watermark:
        fig.text(0.5, 0.5, watermark, ha="center", va="center", fontsize=16, color="#BA1A1A", alpha=0.22, rotation=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out / "barge.png", dpi=150)
    plt.close(fig)
    print(f"wrote {out / 'report.md'}, ttfa.png, barge.png  ({len(ok)} trials, valid_for_language_claims={valid})")


if __name__ == "__main__":
    main()
