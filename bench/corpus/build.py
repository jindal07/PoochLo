"""Builds the benchmark corpus index.

    python bench/corpus/build.py             # write RECORDING_SCRIPT.md and manifest.csv from what is in clips/
    python bench/corpus/build.py --tts       # also (re)generate text-to-speech PLACEHOLDER clips (macOS `say`)

Human recordings go in clips/ named  <line id>__<speaker initials>.wav  (for example hi_q01__RK.wav),
16 kHz mono 16-bit, and each speaker is listed in speakers.csv with their consent.
Placeholder clips are named  <line id>__TTS.wav  and are flagged source=tts everywhere they appear.
"""
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
CLIPS = HERE / "clips"
SCRIPT = json.loads((HERE / "script.json").read_text())["items"]
BY_ID = {x["id"]: x for x in SCRIPT}
NAMES = {"hi": "Hindi", "ta": "Tamil", "mr": "Marathi"}
# macOS voices. There is no Marathi voice, so the Hindi voice reads the Marathi lines: not Marathi speech.
VOICES = {"hi": "Lekha", "ta": "Vani", "mr": "Lekha"}


def tts() -> None:
    CLIPS.mkdir(exist_ok=True)
    made = 0
    for x in SCRIPT:
        if "tts" not in x:
            continue
        with tempfile.NamedTemporaryFile(suffix=".aiff") as tmp:
            subprocess.run(["say", "-v", VOICES[x["lang"]], "-o", tmp.name, x["tts"]], check=True)
            subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", tmp.name, str(CLIPS / f"{x['id']}__TTS.wav")], check=True)
        made += 1
    print(f"generated {made} text-to-speech placeholder clips")


def recording_script() -> None:
    out = [
        "# Recording script for the PoochLo benchmark",
        "",
        "Thank you for helping. This takes about ten minutes per language.",
        "",
        "## Before you start",
        "",
        "- Record only **your own first language** (Hindi, Tamil or Marathi).",
        "- Use your phone's voice recorder in a quiet room, phone about a hand's width from your mouth.",
        "- Speak the way you would to a colleague on the shop floor: normal speed, not reading-aloud voice.",
        "- Say machine tags and codes the way you naturally would (for example \"C two\", \"E forty-seven\" or \"E four seven\").",
        "- If a line sounds unnatural in your language, **change the wording and tell us what you said**, so the reference text can be corrected.",
        "- One recording per line. Leave half a second of silence before and after.",
        "- Name each file with the line's ID and your initials, for example `hi_q01__RK`.",
        "",
        "## Consent",
        "",
        "Your recordings are used only to measure how well the system hears speech over machine noise. They are stored with",
        "your initials, not your name, are not published, and are deleted on request. Please confirm you agree when you send them.",
        "",
    ]
    for lang in ("hi", "ta", "mr"):
        out += [f"## {NAMES[lang]}", "", "### Questions (12)", "", "| ID | Say this |", "|---|---|"]
        out += [f"| `{x['id']}` | {x['text']} |" for x in SCRIPT if x["lang"] == lang and x["kind"] == "query"]
        out += ["", "### Interruptions (10): short, as if cutting someone off", "", "| ID | Say this |", "|---|---|"]
        out += [f"| `{x['id']}` | {x['text']} |" for x in SCRIPT if x["lang"] == lang and x["kind"] == "barge"]
        out += [""]
    out += [
        "## For whoever collects the files",
        "",
        "Convert each to 16 kHz mono WAV (`afconvert -f WAVE -d LEI16@16000 -c 1 in.m4a out.wav`), put them in",
        "`bench/corpus/clips/`, add one row per speaker to `bench/corpus/speakers.csv` (initials, language, consent, date),",
        "then run `python bench/corpus/build.py`. The benchmark needs at least 2 speakers per language to meet the spec.",
        "",
        "Note: the Tamil and Marathi lines were drafted by a non-native writer. Please correct them.",
    ]
    (HERE / "RECORDING_SCRIPT.md").write_text("\n".join(out) + "\n")


def manifest() -> None:
    speakers = {}
    sp = HERE / "speakers.csv"
    if not sp.exists():
        sp.write_text("initials,language,consent,date,notes\n")
    for row in csv.DictReader(sp.open()):
        speakers[row["initials"].strip()] = row
    rows, problems = [], []
    for f in sorted(CLIPS.glob("*.wav")):
        line_id, _, speaker = f.stem.partition("__")
        x = BY_ID.get(line_id)
        if x is None or not speaker:
            problems.append(f"{f.name}: not named <line id>__<speaker>.wav")
            continue
        human = speaker != "TTS"
        consent = "n/a (synthetic)" if not human else speakers.get(speaker, {}).get("consent", "MISSING")
        if human and consent.strip().lower() not in ("yes", "y"):
            problems.append(f"{f.name}: no consent recorded for speaker {speaker} in speakers.csv; clip left out")
            continue
        rows.append({
            "clip_id": f.stem, "file": f"clips/{f.name}", "line_id": line_id, "lang": x["lang"], "kind": x["kind"],
            "speaker": speaker, "source": "human" if human else "tts", "consent": consent, "text": x["text"],
        })
    with (HERE / "manifest.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["clip_id", "file", "line_id", "lang", "kind", "speaker", "source", "consent", "text"])
        w.writeheader()
        w.writerows(rows)
    by = {}
    for r in rows:
        by[(r["lang"], r["source"], r["kind"])] = by.get((r["lang"], r["source"], r["kind"]), 0) + 1
    print(f"manifest.csv: {len(rows)} clips")
    for k in sorted(by):
        print(f"  {NAMES[k[0]]:8s} {k[1]:5s} {k[2]:5s} {by[k]}")
    for p in problems:
        print("  !", p)


if __name__ == "__main__":
    if "--tts" in sys.argv:
        tts()
    recording_script()
    manifest()
