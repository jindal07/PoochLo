"""Fix notes: what a technician said in the 20-second debrief, structured, kept, and made findable.

The note's home is a comment on its work order in Atlas, so it survives a gateway restart and anyone
with CMMS access can read it. The comment ends with one machine-readable line; everything above it is
for people. On startup the gateway reads the notes back from Atlas and puts them in the retrieval index.

A new note is findable at once but marked unverified until a supervisor approves it (spec §8.3, §8.7).
"""
import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from google import genai
from google.genai import types

from .cmms.base import COHORT_POOCHLO, COHORT_TRIAL_POOCHLO, CMMSClient, CMMSError
from .rag import Chunk
from .rag.index import LocalIndex

log = logging.getLogger("poochlo.fixnotes")
IST = ZoneInfo("Asia/Kolkata")
_MARK = "— poochlo-fixnote: "
_LINE = re.compile(re.escape(_MARK) + r"(\{.*\})\s*$")


@dataclass
class FixNote:
    id: str
    work_order_id: int
    asset_id: str
    cause: str
    action: str
    minutes: int
    tip: str
    author: str
    fault_code: str | None = None
    parts: list[str] = field(default_factory=list)
    language: str = "en"
    transcript: str = ""
    status: str = "pending_approval"  # pending_approval | approved
    approved_by: str | None = None
    date: str = ""  # ISO date
    comment_id: int | None = None
    work_order_number: str | None = None

    @property
    def approved(self) -> bool:
        return self.status == "approved"

    def to_client(self) -> dict:
        """The shape the browser expects (frontend/src/protocol.ts `FixNote`)."""
        return {
            "id": self.id, "workOrderId": self.work_order_number or str(self.work_order_id), "assetId": self.asset_id,
            "faultCode": self.fault_code, "cause": self.cause, "action": self.action, "parts": self.parts, "minutes": self.minutes,
            "tip": self.tip, "language": self.language, "status": self.status, "author": self.author, "simulated": False,
        }

    def to_comment(self) -> str:
        head = "FIX NOTE, approved by " + (self.approved_by or "supervisor") if self.approved else "FIX NOTE, pending supervisor approval"
        lines = [
            f"{head} (from {self.author}'s debrief)",
            f"Cause: {self.cause}",
            f"Action: {self.action}",
            f"Parts: {', '.join(self.parts) or 'none'}",
            f"Time: {self.minutes} min",
            f"Tip: {self.tip or 'none'}",
        ]
        if self.transcript:
            lines.append(f'Said ({self.language}): "{self.transcript}"')
        meta = {k: v for k, v in asdict(self).items() if k != "comment_id"}
        return "\n".join(lines) + "\n" + _MARK + json.dumps(meta, ensure_ascii=False)

    @staticmethod
    def from_comment(text: str, comment_id: int) -> "FixNote | None":
        m = _LINE.search(text or "")
        if not m:
            return None
        try:
            note = FixNote(**json.loads(m.group(1)))
        except (ValueError, TypeError):
            return None
        note.comment_id = comment_id
        return note

    def to_chunk(self) -> Chunk:
        said = f'\nIn the technician\'s words: "{self.transcript}"' if self.transcript else ""
        return Chunk(
            id=self.id, doc_type="fix_note", doc="Fix note", section=self.work_order_number or str(self.work_order_id),
            title=f"{self.asset_id} {self.fault_code or ''}".strip(),
            text=f"Cause: {self.cause}\nAction: {self.action}\nParts: {', '.join(self.parts) or 'none'}\nTime taken: {self.minutes} min\nTip: {self.tip}{said}",
            asset_ids=[self.asset_id], fault_codes=[self.fault_code] if self.fault_code else [], date=self.date, sender=self.author,
            language=self.language, approved=self.approved,
        )


_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "cause": types.Schema(type=types.Type.STRING, description="Root cause found, in English, one sentence. Empty if not said."),
        "action": types.Schema(type=types.Type.STRING, description="What was done to fix it, in English, one sentence. Empty if not said."),
        "parts": types.Schema(type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING), description="Part numbers used, with quantity if said, e.g. 'BRG-6205 × 1'."),
        "minutes": types.Schema(type=types.Type.INTEGER, description="Time the job took, in minutes. 0 if not said."),
        "tip": types.Schema(type=types.Type.STRING, description="Advice for the next technician, in English. Empty if none was given."),
    },
    required=["cause", "action", "parts", "minutes", "tip"],
)
_INSTRUCTION = (
    "A maintenance technician has just finished a job and described it aloud. Extract a fix note from what they said. "
    "Write the fields in plain English. Use only what was said: leave a field empty or 0 rather than guess. "
    "Keep part numbers, fault codes and machine tags exactly as spoken."
)


async def extract(transcript: str, context: str) -> dict:
    """Structures a debrief transcript with Gemini Flash. Raises on failure; the caller has a fallback."""
    client = genai.Client(vertexai=True, project=os.environ["GOOGLE_CLOUD_PROJECT"], location=os.environ.get("FLASH_LOCATION", "global"))
    resp = await client.aio.models.generate_content(
        model=os.environ.get("FLASH_MODEL", "gemini-3.8-flash"),
        contents=f"{_INSTRUCTION}\n\nJob: {context}\n\nWhat the technician said:\n{transcript}",
        config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=_SCHEMA, temperature=0),
    )
    data = json.loads(resp.text)
    return {
        "cause": str(data.get("cause") or "").strip(), "action": str(data.get("action") or "").strip(),
        "parts": [str(p).strip() for p in data.get("parts") or [] if str(p).strip()],
        "minutes": max(0, int(data.get("minutes") or 0)), "tip": str(data.get("tip") or "").strip(),
    }


class FixNoteStore:
    def __init__(self, cmms: CMMSClient, index: LocalIndex | None) -> None:
        self.cmms = cmms
        self.index = index
        self.notes: dict[str, FixNote] = {}

    async def load(self) -> int:
        """Reads every fix note back from Atlas (comments on voice-raised work orders) into memory and the index."""
        for wo in await self.cmms.list_all_work_orders():
            if wo.cohort not in (COHORT_POOCHLO, COHORT_TRIAL_POOCHLO):
                continue
            for c in await self.cmms.list_comments(wo.id):
                note = FixNote.from_comment(c.text, c.id)
                if note:
                    self.notes[note.id] = note
                    if self.index:
                        await self.index.add(note.to_chunk())
        return len(self.notes)

    def list(self) -> list[FixNote]:
        return sorted(self.notes.values(), key=lambda n: (n.approved, n.date), reverse=False)

    async def save(self, note: FixNote) -> FixNote:
        existing = self.notes.get(note.id)
        if existing and existing.comment_id:
            note.comment_id = existing.comment_id
            await self.cmms.update_comment(existing.comment_id, note.to_comment())
        else:
            note.comment_id = await self.cmms.add_comment(note.work_order_id, note.to_comment())
        self.notes[note.id] = note
        if self.index:
            await self.index.add(note.to_chunk())
        return note

    async def approve(self, note_id: str, by: str) -> FixNote:
        note = self.notes.get(note_id)
        if note is None:
            raise CMMSError(f"No fix note {note_id}")
        if not note.approved:
            note.status, note.approved_by = "approved", by
            await self.save(note)
        return note


def new_note_id(work_order_id: int) -> str:
    return f"fixnote-{work_order_id}"


def today() -> str:
    return datetime.now(IST).date().isoformat()
