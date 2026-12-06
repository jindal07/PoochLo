# PoochLo latency and noise benchmark, 2026-12-06

> **These are not results.** This run used text-to-speech placeholder clips (and there is no Marathi voice: the Hindi voice read the Marathi lines). It shows that the harness measures what it should. It says nothing reliable about how the system hears Hindi, Tamil or Marathi speakers, and none of its figures may be quoted as a language or noise claim. Re-run with recordings from native speakers (`bench/corpus/RECORDING_SCRIPT.md`).

## What was run

- **Trials:** 216 (216 completed, 0 failed), from 18 clips.
- **Speakers:** Hindi 1 (TTS); Marathi 1 (TTS); Tamil 1 (TTS). `TTS` is a synthetic voice, not a person.
- **Noise:** real industrial recordings (compressor, CNC, conveyor, factory floor; CC0, see `bench/noise/LICENCES.md`), mixed at clean, 10 dB, 5 dB, 0 dB. The microphone signal is continuous: noise before, during and after speech.
- **Modes:** B: client VAD; A: server VAD, low sensitivity; A: server VAD, high sensitivity.
- **Where:** gateway and harness on one laptop; model `gemini-3.8-live` in `asia-south1`. Network from that laptop to the model endpoint: TCP connect 9.0 ms, TLS ready 24.9 ms (median of 5).
- **Client VAD settings (mode B):** {"positiveSpeechThreshold": 0.5, "negativeSpeechThreshold": 0.35, "minSpeechMs": 250, "redemptionMs": 450}.
- All times are from one monotonic clock in the harness. p50 / p90 use linear interpolation; with a handful of samples, p90 is close to the worst case.

## Against the targets

| Target | Mode | Hindi | Tamil | Marathi |
|---|---|---|---|---|
| First audio p50 under 1000 ms at 5 dB | B | MISSED: 1260 ms (n=4) | MISSED: 1425 ms (n=4) | MISSED: 1440 ms (n=4) |
| First audio p50 under 1000 ms at 5 dB | A-LOW | MISSED: 1064 ms (n=4) | met: 945 ms (n=3) | MISSED: 1650 ms (n=4) |
| First audio p50 under 1000 ms at 5 dB | A-HIGH | met: 892 ms (n=4) | MISSED: 1604 ms (n=4) | MISSED: 1244 ms (n=4) |
| Server barge-in p50 under 1000 ms, all noise levels | B | met: 335 ms (n=5) | met: 343 ms (n=6) | met: 330 ms (n=7) |
| Server barge-in p50 under 1000 ms, all noise levels | A-LOW | MISSED: 1394 ms (n=1) | met: 191 ms (n=2) | met: 234 ms (n=3) |
| Server barge-in p50 under 1000 ms, all noise levels | A-HIGH | met: 275 ms (n=3) | met: 288 ms (n=3) | met: 368 ms (n=4) |
| Local barge-in stop p90 under 300 ms (in the browser) | B | met: p50 74 ms, p90 74 ms (n=24) |  |  |

"First audio" is measured from the last sample of the technician's speech to the first byte of the agent's reply, so it includes the wait each mode needs to decide the turn is over. On a question that needs a lookup, the first audio is usually a short holding line; the answer follows the tool call.

## First audio after end of utterance (ms, p50 / p90)

**B: client VAD**

| Noise | Hindi | Tamil | Marathi | All |
|---|---|---|---|---|
| clean | 1083 / 1119 (n=4) | 1302 / 1749 (n=4) | 1356 / 2597 (n=4) | 1196 / 1853 (n=12) |
| 10 dB | 1388 / 1662 (n=4) | 1336 / 1687 (n=4) | 1519 / 2061 (n=4) | 1380 / 1811 (n=12) |
| 5 dB | 1260 / 1438 (n=4) | 1425 / 1928 (n=4) | 1440 / 2091 (n=4) | 1380 / 2078 (n=12) |
| 0 dB | 1794 / 2912 (n=3) | 1550 / 1891 (n=4) | 2913 / 3994 (n=4) | 1794 / 3192 (n=11) |

**A: server VAD, low sensitivity**

| Noise | Hindi | Tamil | Marathi | All |
|---|---|---|---|---|
| clean | 904 / 1440 (n=4) | 1526 / 1661 (n=4) | 988 / 1229 (n=4) | 998 / 1655 (n=12) |
| 10 dB | 1034 / 1703 (n=4) | 967 / 1371 (n=4) | 1097 / 1694 (n=4) | 1057 / 1877 (n=12) |
| 5 dB | 1064 / 1488 (n=4) | 945 / 1579 (n=3) | 1650 / 1746 (n=4) | 1240 / 1738 (n=11) |
| 0 dB | 1747 / 2511 (n=3) | 1061 / 1546 (n=3) | 1016 / 1398 (n=4) | 1068 / 1842 (n=10) |

**A: server VAD, high sensitivity**

| Noise | Hindi | Tamil | Marathi | All |
|---|---|---|---|---|
| clean | 1320 / 2929 (n=4) | 965 / 1274 (n=4) | 1026 / 1245 (n=4) | 1044 / 1628 (n=12) |
| 10 dB | 1094 / 1488 (n=4) | 814 / 922 (n=4) | 1170 / 1690 (n=4) | 974 / 1554 (n=12) |
| 5 dB | 892 / 1240 (n=4) | 1604 / 2911 (n=4) | 1244 / 1554 (n=4) | 1033 / 2206 (n=12) |
| 0 dB | 1848 / 2491 (n=3) | 852 / 1126 (n=3) | 1839 / 2410 (n=4) | 1248 / 2447 (n=10) |

![First audio by noise level](ttfa.png)

## Barge-in: speaking over the agent's answer

A second clip is spoken 2 to 3.5 s into the agent's answer. "Interrupted" means the server signalled the interruption within 3 s. "Answer already sent" means the server had finished streaming the answer by then, so there was nothing left for it to interrupt (in the app, the local stop silences playback regardless). "Missed" means the agent carried on.

| Mode | Noise | Speech onset → `interrupted` (p50 / p90) | Onset → last answer audio (p50 / p90) | Interrupted | Answer already sent | Missed |
|---|---|---|---|---|---|---|
| B | clean | 318 / 333 (n=3) | 142 / 176 (n=3) | 3/6 | 3/6 | 0/6 |
| B | 10 dB | 280 / 330 (n=5) | 253 / 276 (n=5) | 5/6 | 1/6 | 0/6 |
| B | 5 dB | 335 / 372 (n=5) | 201 / 218 (n=5) | 5/6 | 1/6 | 0/6 |
| B | 0 dB | 395 / 644 (n=5) | 371 / 584 (n=5) | 5/6 | 0/6 | 1/6 |
| A-LOW | clean | 201 / 227 (n=4) | 116 / 170 (n=4) | 4/6 | 2/6 | 0/6 |
| A-LOW | 10 dB | 1394 / 1394 (n=1) | 1256 / 1256 (n=1) | 1/6 | 1/6 | 4/6 |
| A-LOW | 5 dB | – | – | 0/6 | 3/6 | 3/6 |
| A-LOW | 0 dB | 1347 / 1347 (n=1) | 1347 / 1347 (n=1) | 1/5 | 1/5 | 3/5 |
| A-HIGH | clean | 222 / 271 (n=4) | 66 / 119 (n=4) | 4/6 | 2/6 | 0/6 |
| A-HIGH | 10 dB | 526 / 547 (n=3) | 462 / 512 (n=3) | 3/6 | 1/6 | 2/6 |
| A-HIGH | 5 dB | 2736 / 3958 (n=2) | 2676 / 3903 (n=2) | 1/6 | 1/6 | 4/6 |
| A-HIGH | 0 dB | 288 / 288 (n=1) | 219 / 219 (n=1) | 1/4 | 0/4 | 3/4 |

By language, all noise levels together:

| Mode | Hindi | Tamil | Marathi |
|---|---|---|---|
| B | 335 / 417 (n=5) | 343 / 555 (n=6) | 330 / 395 (n=7) |
| A-LOW | 1394 / 1394 (n=1) | 191 / 208 (n=2) | 234 / 1124 (n=3) |
| A-HIGH | 275 / 3466 (n=3) | 288 / 478 (n=3) | 368 / 1012 (n=4) |

![Server barge-in latency](barge.png)

## False barge-ins and answers to nothing

In a question trial the microphone carries only noise while the agent answers, so any interruption is a false one. "Answered early" counts trials where the agent began to speak before the technician had finished.

| Mode | Noise | False barge-in | Answered early | Got an answer |
|---|---|---|---|---|
| B | clean | 0/12 (0%) | 0/12 (0%) | 12/12 (100%) |
| B | 10 dB | 0/12 (0%) | 0/12 (0%) | 12/12 (100%) |
| B | 5 dB | 0/12 (0%) | 0/12 (0%) | 12/12 (100%) |
| B | 0 dB | 2/12 (17%) | 1/12 (8%) | 12/12 (100%) |
| A-LOW | clean | 0/12 (0%) | 0/12 (0%) | 12/12 (100%) |
| A-LOW | 10 dB | 0/12 (0%) | 0/12 (0%) | 12/12 (100%) |
| A-LOW | 5 dB | 1/12 (8%) | 1/12 (8%) | 12/12 (100%) |
| A-LOW | 0 dB | 0/12 (0%) | 0/12 (0%) | 10/12 (83%) |
| A-HIGH | clean | 0/12 (0%) | 0/12 (0%) | 12/12 (100%) |
| A-HIGH | 10 dB | 0/12 (0%) | 0/12 (0%) | 12/12 (100%) |
| A-HIGH | 5 dB | 0/12 (0%) | 0/12 (0%) | 12/12 (100%) |
| A-HIGH | 0 dB | 0/12 (0%) | 0/12 (0%) | 10/12 (83%) |

Client VAD (mode B), on the question clip:

| Noise | Speech onset → VAD reports speech (p50 / p90, ms) | Short noises rejected (total) | Speech not detected |
|---|---|---|---|
| clean | 36 / 78 (n=18) | 0 | 0/18 |
| 10 dB | 36 / 100 (n=18) | 1 | 0/18 |
| 5 dB | 68 / 132 (n=18) | 4 | 0/18 |
| 0 dB | 100 / 318 (n=18) | 1 | 0/18 |

## In the browser: the local stop

The app stops playback on the device as soon as its own detector reports speech, without waiting for the server. This was measured in Chrome with the prepared noisy files as the microphone and the simulated agent voice playing, so Chrome's noise suppression and the real detector are in the path. There is no loudspeaker, room or physical microphone in this measurement.

- **Speech over playback:** 24/24 runs stopped the agent. Detector reports speech → output silent: 74 / 74 (n=24) ms.
- **That figure starts when the detector reports speech.** The detector itself needs time from the true start of speech (mode B barge-in clips in the harness, which has no noise suppression):

| Noise | True onset → detector reports speech (p50 / p90, ms) | Estimated true onset → silent (p50 / p90, ms) |
|---|---|---|
| clean | 56 / 82 (n=6) | 98 / 124 |
| 10 dB | 62 / 78 (n=6) | 104 / 120 |
| 5 dB | 64 / 102 (n=6) | 106 / 144 |
| 0 dB | 160 / 418 (n=5) | 202 / 460 |

The estimate adds the two and removes the one detector frame counted in both. It is the fairer number to hold against the 300 ms target, and it still leaves out the microphone's and loudspeaker's own delays.

- **Noise alone, while the agent speaks:** 2/12 runs interrupted the agent falsely; 1 more paused it briefly and resumed.

| Noise bed | as loud as a 10 dB trial | as loud as a 5 dB trial | as loud as a 0 dB trial |
|---|---|---|---|
| cnc | FALSE INTERRUPTION | FALSE INTERRUPTION | brief pause, resumed |
| compressor | no reaction | no reaction | no reaction |
| conveyor | no reaction | no reaction | no reaction |
| factory | no reaction | no reaction | no reaction |

## Was the question understood

Tool accuracy: the expected tool was called with the expected machine tag, fault code and part number. Character error rate (CER) compares the transcript with the script.

| Mode | Noise | Tool accuracy | CER Hindi (median) | CER Tamil (median) | CER Marathi (median) |
|---|---|---|---|---|---|
| B | clean | 12/12 (100%) | 0.28 (n=4) | 0.55 (n=4) | 0.39 (n=4) |
| B | 10 dB | 11/12 (92%) | 0.39 (n=4) | 0.28 (n=4) | 0.50 (n=4) |
| B | 5 dB | 11/12 (92%) | 0.39 (n=4) | 0.54 (n=4) | 0.44 (n=4) |
| B | 0 dB | 8/12 (67%) | 0.41 (n=4) | 0.53 (n=4) | 0.45 (n=4) |
| A-LOW | clean | 11/12 (92%) | 0.36 (n=4) | 0.69 (n=4) | 0.39 (n=4) |
| A-LOW | 10 dB | 10/12 (83%) | 0.28 (n=4) | 0.51 (n=4) | 0.41 (n=4) |
| A-LOW | 5 dB | 9/12 (75%) | 0.43 (n=4) | 0.80 (n=4) | 0.54 (n=4) |
| A-LOW | 0 dB | 8/12 (67%) | 0.34 (n=3) | 0.52 (n=3) | 0.42 (n=4) |
| A-HIGH | clean | 10/12 (83%) | 0.36 (n=4) | 0.69 (n=4) | 0.39 (n=4) |
| A-HIGH | 10 dB | 12/12 (100%) | 0.39 (n=4) | 0.53 (n=4) | 0.32 (n=4) |
| A-HIGH | 5 dB | 11/12 (92%) | 0.40 (n=4) | 0.54 (n=4) | 0.51 (n=4) |
| A-HIGH | 0 dB | 7/12 (58%) | 0.43 (n=3) | 0.56 (n=3) | 0.77 (n=4) |

CER here is inflated and should be read as a trend across noise levels, not as a level: the script writes machine tags and English words in Latin letters ("Compressor C2", "E-47") and the transcript often writes them in the local script or as words ("कंप्रेसर", "ई 47"), and every such difference counts as an error.

## Read these numbers with care

- **Synthetic speech.** A text-to-speech voice is cleaner, steadier and more evenly pronounced than a technician, and mispronounces codes in its own ways. Human recordings may do better or worse.
- **Small samples.** Each cell holds a few trials. Differences of 100 to 200 ms between cells are within run-to-run variation.
- **Mode B is tested without the browser's noise suppression**, which the app applies before its speech detector. The app has the easier job.
- **Noise level is relative, not absolute.** 0 dB means noise as loud as the speech at the microphone. How that maps to a plant depends on how close the microphone is to the mouth.
- **One laptop, one network.** A deployed gateway in Mumbai would be closer to the model; a phone on mobile data would be further from the gateway.
- Trials that failed outright: 0 of 216.

