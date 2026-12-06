# PoochLo latency and noise benchmark, 2026-12-06

> **These are not results.** This run used text-to-speech placeholder clips (and there is no Marathi voice: the Hindi voice read the Marathi lines). It shows that the harness measures what it should. It says nothing reliable about how the system hears Hindi, Tamil or Marathi speakers, and none of its figures may be quoted as a language or noise claim. Re-run with recordings from native speakers (`bench/corpus/RECORDING_SCRIPT.md`).

## What was run

- **Trials:** 36 (36 completed, 0 failed), from 18 clips.
- **Speakers:** Hindi 1 (TTS); Marathi 1 (TTS); Tamil 1 (TTS). `TTS` is a synthetic voice, not a person.
- **Noise:** real industrial recordings (compressor, CNC, conveyor, factory floor; CC0, see `bench/noise/LICENCES.md`), mixed at 5 dB, 0 dB. The microphone signal is continuous: noise before, during and after speech.
- **Modes:** B: client VAD.
- **Where:** gateway and harness on one laptop; model `gemini-3.8-live` in `asia-south1`. Network from that laptop to the model endpoint: TCP connect 7.7 ms, TLS ready 20.6 ms (median of 5).
- **Client VAD settings (mode B):** {"positiveSpeechThreshold": 0.7, "negativeSpeechThreshold": 0.55, "minSpeechMs": 250, "redemptionMs": 450}.
- All times are from one monotonic clock in the harness. p50 / p90 use linear interpolation; with a handful of samples, p90 is close to the worst case.

## Against the targets

| Target | Mode | Hindi | Tamil | Marathi |
|---|---|---|---|---|
| First audio p50 under 1000 ms at 5 dB | B | MISSED: 1220 ms (n=4) | MISSED: 1388 ms (n=4) | MISSED: 1730 ms (n=4) |
| Server barge-in p50 under 1000 ms, all noise levels | B | met: 618 ms (n=3) | – | met: 461 ms (n=4) |
| Local barge-in stop p90 under 300 ms | | not measured in this run (`frontend/scripts/bench-browser.mjs`) | | |

"First audio" is measured from the last sample of the technician's speech to the first byte of the agent's reply, so it includes the wait each mode needs to decide the turn is over. On a question that needs a lookup, the first audio is usually a short holding line; the answer follows the tool call.

## First audio after end of utterance (ms, p50 / p90)

**B: client VAD**

| Noise | Hindi | Tamil | Marathi | All |
|---|---|---|---|---|
| 5 dB | 1220 / 2489 (n=4) | 1388 / 2417 (n=4) | 1730 / 2270 (n=4) | 1246 / 2745 (n=12) |
| 0 dB | 1483 / 2171 (n=4) | 1916 / 2934 (n=4) | 2302 / 2357 (n=3) | 1669 / 2386 (n=11) |

![First audio by noise level](ttfa.png)

## Barge-in: speaking over the agent's answer

A second clip is spoken 2 to 3.5 s into the agent's answer. "Interrupted" means the server signalled the interruption within 3 s. "Answer already sent" means the server had finished streaming the answer by then, so there was nothing left for it to interrupt (in the app, the local stop silences playback regardless). "Missed" means the agent carried on.

| Mode | Noise | Speech onset → `interrupted` (p50 / p90) | Onset → last answer audio (p50 / p90) | Interrupted | Answer already sent | Missed |
|---|---|---|---|---|---|---|
| B | 5 dB | 319 / 498 (n=3) | 266 / 486 (n=3) | 3/6 | 2/6 | 1/6 |
| B | 0 dB | 578 / 631 (n=4) | 496 / 567 (n=4) | 4/6 | 1/6 | 1/6 |

By language, all noise levels together:

| Mode | Hindi | Tamil | Marathi |
|---|---|---|---|
| B | 618 / 632 (n=3) | – | 461 / 542 (n=4) |

![Server barge-in latency](barge.png)

## False barge-ins and answers to nothing

In a question trial the microphone carries only noise while the agent answers, so any interruption is a false one. "Answered early" counts trials where the agent began to speak before the technician had finished.

| Mode | Noise | False barge-in | Answered early | Got an answer |
|---|---|---|---|---|
| B | 5 dB | 0/12 (0%) | 0/12 (0%) | 12/12 (100%) |
| B | 0 dB | 2/12 (17%) | 1/12 (8%) | 12/12 (100%) |

Client VAD (mode B), on the question clip:

| Noise | Speech onset → VAD reports speech (p50 / p90, ms) | Short noises rejected (total) | Speech not detected |
|---|---|---|---|
| 5 dB | 68 / 132 (n=18) | 0 | 0/18 |
| 0 dB | 116 / 215 (n=18) | 2 | 0/18 |

## Was the question understood

Tool accuracy: the expected tool was called with the expected machine tag, fault code and part number. Character error rate (CER) compares the transcript with the script.

| Mode | Noise | Tool accuracy | CER Hindi (median) | CER Tamil (median) | CER Marathi (median) |
|---|---|---|---|---|---|
| B | 5 dB | 8/12 (67%) | 0.28 (n=4) | 0.57 (n=4) | 0.41 (n=4) |
| B | 0 dB | 7/12 (58%) | 0.56 (n=4) | 0.60 (n=4) | 0.69 (n=4) |

CER here is inflated and should be read as a trend across noise levels, not as a level: the script writes machine tags and English words in Latin letters ("Compressor C2", "E-47") and the transcript often writes them in the local script or as words ("कंप्रेसर", "ई 47"), and every such difference counts as an error.

## Read these numbers with care

- **Synthetic speech.** A text-to-speech voice is cleaner, steadier and more evenly pronounced than a technician, and mispronounces codes in its own ways. Human recordings may do better or worse.
- **Small samples.** Each cell holds a few trials. Differences of 100 to 200 ms between cells are within run-to-run variation.
- **Mode B is tested without the browser's noise suppression**, which the app applies before its speech detector. The app has the easier job.
- **Noise level is relative, not absolute.** 0 dB means noise as loud as the speech at the microphone. How that maps to a plant depends on how close the microphone is to the mouth.
- **One laptop, one network.** A deployed gateway in Mumbai would be closer to the model; a phone on mobile data would be further from the gateway.
- Trials that failed outright: 0 of 36.

