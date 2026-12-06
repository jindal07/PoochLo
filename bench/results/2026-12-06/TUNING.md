# Speech-detector tuning, 6 Dec 2026

**Not results.** Speech was text-to-speech. The noise is real. Treat the choice as provisional until it is
repeated on native-speaker recordings.

## Why

In the browser (Chrome, its noise suppression on, the real Silero detector), real CNC machine noise alone
interrupted the simulated agent in 2 of 12 noise-only runs at the starting settings. The spec asks for
plant noise alone never to trigger a barge-in (§8.1).

## In the browser: noise alone, and real interruptions at 5 and 0 dB

Files: `browser.json` (starting settings, all noise levels) and `sweep_*.json`.

| Speech threshold (start / end) | Min speech | Noise alone: false interruptions | Noise alone: brief pause, resumed | Interruption clips that stopped the agent |
|---|---|---|---|---|
| 0.5 / 0.35 (starting) | 250 ms | 2/12 (CNC at 10 and 5 dB) | 1 | 24/24 (all levels) |
| 0.6 / 0.45 | 400 ms | 0/12 | 3 | 12/12 (5 and 0 dB) |
| **0.7 / 0.55 (chosen)** | 250 ms | **0/12** | 2 | **12/12** (5 and 0 dB) |
| 0.8 / 0.65 | 250 ms | 0/12 | 0 | 12/12 (5 and 0 dB) |

Only the CNC recording caused any reaction; compressor, conveyor and factory-floor noise caused none at any setting.

## Offline, raw audio (no browser noise suppression): what a stricter threshold costs

24 trials per cell (6 interruption clips × 4 noise beds; 6 when clean).

| Threshold | Noise | Interruption detected | Onset → detector reports speech, p50 / p90 |
|---|---|---|---|
| 0.5 | clean | 6/6 | 48 / 80 ms |
| 0.5 | 5 dB | 24/24 | 48 / 102 ms |
| 0.5 | 0 dB | 23/24 | 80 / 170 ms |
| 0.7 | clean | 6/6 | 48 / 80 ms |
| 0.7 | 5 dB | 24/24 | 48 / 112 ms |
| 0.7 | 0 dB | 20/24 | 112 / 189 ms |
| 0.8 | clean | 6/6 | 48 / 80 ms |
| 0.8 | 5 dB | 24/24 | 48 / 134 ms |
| 0.8 | 0 dB | 20/24 | 112 / 314 ms |

Question clips stayed in one piece equally at every setting (48/48 at 5 dB, 45/48 at 0 dB), so the stricter
threshold does not cut utterances short.

## Choice

**0.7 / 0.55, min speech 250 ms.** It removed the false interruptions, kept every interruption in the browser
at 5 and 0 dB, and costs little delay down to 5 dB. 0.8 was cleaner still on noise but was not chosen: a
synthetic voice is louder and steadier than a tired technician, a missed "ruko" matters more than a
half-second pause that resumes by itself, and 0.8 has the worst delay tail at 0 dB.

The cost shows at 0 dB on raw audio: 20 of 24 interruptions detected, against 23 of 24 at 0.5.

`../2026-12-06-modeB-threshold-0.7/` re-runs mode B at 5 and 0 dB with the chosen settings. Its tool accuracy
at 5 dB (8/12) is lower than the main run's (11/12); the misses were the model mishearing codes ("BRG 6208",
"ESP 21") on different noise segments, not shortened utterances. With 12 trials a cell, that is within
run-to-run variation.
