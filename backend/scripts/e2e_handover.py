"""Shift handover, by voice through the gateway against real Gemini and the live Atlas (spec §8.7, P1).

    uv run python scripts/e2e_handover.py [--keep]

Sets up two open work orders, then:
  shift 1  the technician finishes one job and gives the 20-second debrief; the fix note is saved and the job closed.
  shift 2  a new session asks "pichhli shift mein kya hua?"; the briefing must come from shift_handover and
           cover the job still open, the job that was closed, and the new fix note, marked unverified.

Speech is text-to-speech. Both work orders are deleted afterwards unless --keep is given; restart the
gateway afterwards to drop the test's fix note from its memory.
"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from e2e_stage_g import AtlasClient, COHORT_POOCHLO, Voice, report  # noqa: E402


def mentions(said, *words):
    text = " ".join(said).lower()
    return any(w.lower() in text for w in words)


async def main():
    keep = "--keep" in sys.argv
    atlas = AtlasClient(os.environ["ATLAS_BASE_URL"], os.environ["ATLAS_USER"], os.environ["ATLAS_PASSWORD"])
    done = await atlas.create_work_order("C2", "[E-47] C2: Replace cooling fan motor bearing", "Cooling fan motor bearing suspected.\nRaised by voice through PoochLo by ravi.", "E-47", COHORT_POOCHLO, raised_by="ravi")
    left = await atlas.create_work_order("CV-L3", "[OL-2] CV-L3: Motor overload trips under load", "Trips after about ten minutes under load.\nRaised by voice through PoochLo by meena.", "OL-2", COHORT_POOCHLO, raised_by="meena")
    print(f"set up: open work orders {done.extra.get('customId')} (C2, E-47) and {left.extra.get('customId')} (CV-L3, OL-2)")
    ok = False
    try:
        async with Voice() as shift1:
            await shift1.say("hi_g1.wav", "C2 ka bearing wala kaam ho gaya.")
            await shift1.say("hi_g2.wav", "(the debrief) Bearing ghis gaya tha. Naya bearing laga diya. 45 minute lage. Tip: fan ko haath se ghuma kar awaaz sun lo.")
            await shift1.say("hi_g3.wav", "Haan, work order band kar do.")
            await shift1.say("hi_6.wav", "Haan, pakka karo.")
        closed = (await atlas.get_work_order(done.id)).status == "COMPLETE"

        async with Voice(tech="sunil") as shift2:
            await shift2.say("hi_h1.wav", "Pichhli shift mein kya hua? Handover dijiye.")
        summary = next((s for n, s in shift2.results if n == "shift_handover"), "")
        cited = [s for e in shift2.events if e["type"] == "sources" for s in e["sources"] if s["docType"] == "fix_note"]

        ok = report("shift handover", {
            "shift 1: the fix note was saved and the job closed": closed and any(e["type"] == "debrief" and e["state"] == "saved" for e in shift1.events),
            "shift 2: the briefing came from shift_handover": bool(shift2.called("shift_handover")),
            "it did not search the documents instead": not shift2.called("search_knowledge"),
            "the tool found the job still open": "still open" in summary and not summary.startswith("0 job"),
            "the tool found the closed job": "closed" in summary and "0 jobs closed" not in summary,
            "the tool found the new fix note": "new fix note" in summary,
            "the fix note is shown as a source, marked unverified": any(not s["approved"] for s in cited),
            "the agent mentioned the conveyor job that is still open": mentions(shift2.said, "CV", "conveyor", "कन्वेयर", "कनवेयर", "overload", "ओवरलोड", "OL"),
            "the agent mentioned the bearing fix": mentions(shift2.said, "bearing", "बेयरिंग", "बियरिंग"),
            "the agent spoke at all": bool(shift2.said),
        })
        print(f"\ntool summary shown in the glass box: {summary!r}")
    finally:
        if keep:
            print(f"kept: {atlas.work_order_url(done.id)} and {atlas.work_order_url(left.id)}")
        else:
            for w in (done, left):
                await atlas._request("DELETE", f"/work-orders/{w.id}")
            print("cleaned up: both work orders deleted (restart the gateway to drop the test's fix note from memory)")
        await atlas.aclose()
    print("\nALL PASSED" if ok else "\nSOME CHECKS FAILED")


asyncio.run(main())
