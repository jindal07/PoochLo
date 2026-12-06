# Latency and noise benchmark

Measures what the jury asked for (spec §8.9): how fast the agent answers and how fast it stops when
interrupted, in Hindi, Tamil and Marathi, with real industrial noise at set levels, and whether noise
alone ever cuts it off.

## What is here

| Path | What it is |
|---|---|
| `corpus/script.json` | The 66 lines speakers record: 12 questions and 10 interruptions per language, with the tool each question should trigger |
| `corpus/RECORDING_SCRIPT.md` | The same, as a sheet to hand to speakers, with instructions and the consent text |
| `corpus/speakers.csv` | One row per speaker: initials, language, consent, date |
| `corpus/clips/` | The recordings (not committed), named `<line id>__<initials>.wav` |
| `corpus/build.py` | Builds `manifest.csv` from what is in `clips/`; `--tts` makes placeholder clips |
| `noise/` | Four 60-second beds of real machine noise (CC0), with sources in `LICENCES.md` |
| `mix.py` | Mixes speech into noise at a signal-to-noise ratio measured over active speech |
| `vad.py` | The app's speech detector (Silero v5, same thresholds), in Python |
| `run_bench.py` | Runs the trials against a running gateway and writes `results.jsonl` |
| `browser_clips.py`, `../frontend/scripts/bench-browser.mjs` | The in-browser measurement of the local stop time |
| `report.py` | Tables and charts from the results |
| `results/<date>/` | One run: `results.jsonl`, `meta.json`, `browser.json`, `report.md`, charts |

## Running it

```bash
# 1. Recordings in corpus/clips/, speakers in corpus/speakers.csv, then:
python bench/corpus/build.py

# 2. Gateway running (cd backend && uv run uvicorn app.main:app --port 8080), then the matrix:
uv run --project backend --group bench python bench/run_bench.py --source human

# 3. In-browser local stop time (needs the frontend dev server: cd frontend && npx vite --port 5199):
uv run --project backend --group bench python bench/browser_clips.py /tmp/poochlo-mic --source human
(cd frontend && node scripts/bench-browser.mjs /tmp/poochlo-mic ../bench/results/<date>)

# 4. Report:
uv run --project backend --group bench python bench/report.py bench/results/<date>
```

A full run with 2 speakers per language is about 150 clips × 4 noise levels × 3 modes. Use `--queries`,
`--barges`, `--snrs` and `--modes` to run a slice first.

## Placeholder clips

`python bench/corpus/build.py --tts` makes synthetic clips with macOS voices so the harness can be
exercised before recordings exist. They are marked `source=tts` in the manifest, the report opens with
a warning when any are present, and the charts are watermarked. There is no Marathi system voice, so
the Hindi voice reads the Marathi lines. **Nothing measured on placeholder clips is a result.**

## What the benchmark does not cover

- The harness sends audio straight to the gateway, so it has no loudspeaker, room or microphone in the
  loop: no echo, no reverberation, no microphone latency.
- In mode B the harness runs the detector on raw noisy audio. The app's browser cleans the audio first.
- Noise is mixed digitally at a ratio; it is not played at a known sound level in a room.
- The gateway ran on a laptop, not in the cloud.
