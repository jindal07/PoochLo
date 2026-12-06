# Noise recordings

Real industrial recordings from Freesound, each marked **Creative Commons 0 (public domain)** on its page when
checked on 6 Dec 2026. CC0 needs no attribution; the sources are listed so the choice can be checked.

| Bed | Freesound ID | Title | Uploader | Page |
|---|---|---|---|---|
| `compressor.wav` | 732688 | Basement Ambience_Air Compressor | LewisEmmott5 | https://freesound.org/s/732688/ |
| `cnc.wav` | 238535 | CNC_Maschine.wav | guterton.wav | https://freesound.org/s/238535/ |
| `conveyor.wav` | 478247 | Conveyor belt | TiesWijnen | https://freesound.org/s/478247/ |
| `factory.wav` | 718192 | factory sounds 01 (20 s to 80 s) | Searing_Darkness | https://freesound.org/s/718192/ |

Processing (`bench/noise/` was built from Freesound's high-quality MP3 previews): converted to 16 kHz mono,
level-normalised to about -26 dBFS, looped with a one-second crossfade to 60 seconds. `mix.py` rescales each bed to
the signal-to-noise ratio a trial asks for, so the stored level carries no meaning.

Limits worth knowing:
- These are someone else's machines, not the fictional plant's, and were recorded at unknown distance and level.
- The sources are MP3 previews, so content above about 16 kHz is gone. The pipeline works at 16 kHz, so nothing it uses is lost.
- No grinding recording is included: none of the candidates checked was both clearly a grinder and CC0.
- Recordings of real plant noise at a known sound level would be a better test; these make the benchmark repeatable.
