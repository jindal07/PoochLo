"""Spec Phase 4 gate, by voice through the gateway against real Gemini and the live Atlas.

    uv run python scripts/e2e_stage_g.py [camera|debrief|all] [--keep]

camera   Frames of a printed "C2 / E-47" tag are sent as the camera would send them; the agent must read
         the tag, report it and ask for confirmation.
debrief  A work order is set up, then: "kaam ho gaya" -> the debrief -> a structured fix note that is a
         comment in Atlas and findable in a later session, unverified until a supervisor approves it.

Speech is text-to-speech. The test work order is deleted afterwards unless --keep is given.
"""
import asyncio
import base64
import json
import os
import sys
import time
import urllib.request
import wave
from pathlib import Path

import websockets
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT.parent / ".env")

from app.cmms.atlas import AtlasClient  # noqa: E402
from app.cmms.base import COHORT_POOCHLO  # noqa: E402
from app.fixnotes import FixNote  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
HTTP = "http://127.0.0.1:8080"
WS = "ws://127.0.0.1:8080"


def pcm(name):
    with wave.open(str(FIX / "e2e" / name), "rb") as w:
        return w.readframes(w.getnframes())


def api(path, method="GET"):
    req = urllib.request.Request(HTTP + path, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


class Voice:
    """One session with the gateway, speaking clips and collecting what comes back."""

    def __init__(self, tech="ravi", role="technician"):
        self.url = f"{WS}/ws/live?tech_id={tech}&role={role}&lang_hint=hi&vad_mode=B&origin=test&code={os.environ.get('ACCESS_CODE', '')}"
        self.tools, self.events, self.said, self.results = [], [], [], []
        self.done = asyncio.Event()
        self.busy = set()
        self.last = time.monotonic()

    async def __aenter__(self):
        self.ws = await websockets.connect(self.url, max_size=None)
        self.t0 = time.monotonic()
        self.task = asyncio.create_task(self._read())
        return self

    async def __aexit__(self, *exc):
        self.task.cancel()
        await self.ws.close()

    async def _read(self):
        async for m in self.ws:
            self.last = time.monotonic()
            if isinstance(m, bytes):
                continue
            e = json.loads(m)
            k, stamp = e["type"], f"[{time.monotonic() - self.t0:6.1f}]"
            if k == "transcript_in" and e["final"]:
                print(f"{stamp} TECH : {e['text']}")
            elif k == "transcript_out" and e["final"]:
                self.said.append(e["text"])
                print(f"{stamp} AGENT: {e['text']}")
            elif k == "tool_call":
                self.busy.add(e["callId"])
                self.done.clear()
                self.tools.append((e["name"], e["args"]))
                print(f"{stamp}   tool {e['name']}({json.dumps(e['args'], ensure_ascii=False)[:150]})")
            elif k == "tool_result":
                self.busy.discard(e["callId"])
                self.results.append((e["name"], e.get("summary", "")))
                print(f"{stamp}   ->   {e['name']} {e['durationMs']} ms: {e.get('summary', '')}")
            elif k in ("sources", "camera_read", "debrief", "action_proposed", "action_executed", "action_cancelled", "loto", "error"):
                self.events.append(e)
                if k == "sources":
                    print(f"{stamp}   cite " + "; ".join(f"{s['docType']}:{s['id']}{'' if s['approved'] else ' (unverified)'}" for s in e["sources"]))
                else:
                    print(f"{stamp}   {k}: {json.dumps({x: y for x, y in e.items() if x != 'type'}, ensure_ascii=False)[:200]}")
            elif k in ("turn_complete", "interrupted"):
                self.done.set()

    async def say(self, clip, gloss):
        print(f"\n--- technician says: {gloss}")
        self.done.clear()
        await self.ws.send(json.dumps({"type": "activity_start"}))
        d = pcm(clip)
        for i in range(0, len(d), 640):
            await self.ws.send(d[i : i + 640])
            await asyncio.sleep(0.02)
        await self.ws.send(json.dumps({"type": "activity_end"}))
        try:
            while True:
                await asyncio.wait_for(self.done.wait(), 75)
                await asyncio.sleep(0.3)
                if self.done.is_set() and not self.busy and time.monotonic() - self.last > 2.5:
                    return
        except asyncio.TimeoutError:
            print("    (no turn_complete within 75 s)")

    def called(self, name):
        return [a for n, a in self.tools if n == name]


def report(title, checks):
    print(f"\n=== {title}")
    for name, ok in checks.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    return all(checks.values())


async def camera():
    jpeg = base64.b64encode((FIX / "tag_c2_e47.jpg").read_bytes()).decode()
    async with Voice() as v:
        async def frames():
            for _ in range(12):  # the camera stays on, one frame a second
                await v.ws.send(json.dumps({"type": "image", "data": jpeg}))
                await asyncio.sleep(1.0)

        cam = asyncio.create_task(frames())
        await asyncio.sleep(2.2)
        await v.say("hi_g_cam.wav", "Camera mein kya dikh raha hai? Yeh kaun si machine hai?")
        cam.cancel()
        readings = v.called("report_camera_reading")
        spoken = " ".join(v.said).upper().replace(" ", "").replace("-", "")
        return report("camera gate", {
            "the agent reported a camera reading": bool(readings),
            "it read the tag as C2": any(str(a.get("asset_id", "")).upper() == "C2" for a in readings),
            "it read the code as E-47": any(str(a.get("fault_code", "")).upper().replace(" ", "") in ("E-47", "E47") for a in readings),
            "the screen was told (camera_read event)": any(e["type"] == "camera_read" and e["assetId"] == "C2" and e.get("faultCode") == "E-47" for e in v.events),
            "it said the tag back and asked": "C2" in spoken and ("E47" in spoken or "EFORTYSEVEN" in spoken),
        })


async def debrief(keep):
    atlas = AtlasClient(os.environ["ATLAS_BASE_URL"], os.environ["ATLAS_USER"], os.environ["ATLAS_PASSWORD"])
    wo = await atlas.create_work_order("C2", "[E-47] C2: Replace cooling fan motor bearing", "Cooling fan motor bearing suspected.\nRaised by voice through PoochLo by ravi.", "E-47", COHORT_POOCHLO, raised_by="ravi")
    number = wo.extra.get("customId")
    print(f"set up: open work order {number} (id {wo.id}) on C2, raised by ravi")
    ok = False
    try:
        async with Voice() as v:
            await v.say("hi_g1.wav", "C2 ka bearing wala kaam ho gaya.")
            await v.say("hi_g2.wav", "(the debrief) Bearing ghis gaya tha. Naya bearing laga diya. 45 minute lage. Tip: fins saaf karne se pehle fan ko haath se ghuma kar awaaz sun lo.")
            saved = [e for e in v.events if e["type"] == "debrief" and e["state"] == "saved"]
            await v.say("hi_g3.wav", "Haan, work order band kar do.")
            await v.say("hi_6.wav", "Haan, pakka karo.")
            first = v

        comments = await atlas.list_comments(wo.id)
        notes = [n for n in (FixNote.from_comment(c.text, c.id) for c in comments) if n]
        note = notes[0] if notes else None
        if note:
            print("\nfix note as stored on the work order in Atlas:")
            print("  " + comments[0].text.split("— poochlo-fixnote")[0].strip().replace("\n", "\n  "))
        status, listed = api("/api/fix-notes")
        mine = next((n for n in listed if n["id"] == f"fixnote-{wo.id}"), None) if status == 200 else None
        after = await atlas.get_work_order(wo.id)

        # A later session, a different question: is the note found, and is it marked unverified?
        async with Voice() as later:
            await later.say("hi_g4.wav", "C2 par E-47 ke liye kisi ne koi tip di hai kya?")
        cited = [s for e in later.events if e["type"] == "sources" for s in e["sources"] if s["docType"] == "fix_note"]

        denied, _ = api(f"/api/fix-notes/fixnote-{wo.id}/approve?tech_id=ravi&role=technician", "POST")
        granted, approved = api(f"/api/fix-notes/fixnote-{wo.id}/approve?tech_id=meena&role=supervisor", "POST")
        comments = await atlas.list_comments(wo.id)

        ok = report("debrief gate", {
            "found the open work order and started the debrief": bool(first.called("start_debrief")) and any(e["type"] == "debrief" and e["state"] == "started" for e in first.events),
            "saved a fix note after the technician spoke": bool(saved),
            "the note is a comment on the work order in Atlas": note is not None,
            "it has a cause, an action and the 45 minutes": bool(note and note.cause and note.action and note.minutes == 45),
            "it kept the tip": bool(note and "fan" in note.tip.lower()),
            "it kept the technician's own words": bool(note and note.transcript),
            "the gateway lists it as pending approval": bool(mine and mine["status"] == "pending_approval") or bool(mine and approved.get("status") == "approved"),
            "the work order was closed after a read-back and a yes": after.status == "COMPLETE" and any(e["type"] == "action_executed" for e in first.events),
            "a later session finds the note, marked unverified": any(not s["approved"] for s in cited),
            "a technician cannot approve it (403)": denied == 403,
            "a supervisor can, and Atlas shows it": granted == 200 and approved.get("status") == "approved" and any("approved by meena" in c.text for c in comments),
        })
    finally:
        if keep:
            print(f"kept: {atlas.work_order_url(wo.id)}")
        else:
            await atlas._request("DELETE", f"/work-orders/{wo.id}")
            print(f"cleaned up: work order {number} deleted (restart the gateway to drop its note from memory)")
        await atlas.aclose()
    return ok


async def main():
    which = next((a for a in sys.argv[1:] if not a.startswith("--")), "all")
    results = []
    if which in ("camera", "all"):
        results.append(await camera())
    if which in ("debrief", "all"):
        results.append(await debrief("--keep" in sys.argv))
    print("\nALL PASSED" if all(results) else "\nSOME CHECKS FAILED")


if __name__ == "__main__":
    asyncio.run(main())
