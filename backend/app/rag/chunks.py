"""Turns the plant's documents into retrievable chunks with the metadata the agent and the policy guard need.

Manuals and SOPs: one chunk per numbered section. A section is hazardous if it carries a `HAZARD:` line,
and is a procedure if it carries `PROCEDURE FOR: <fault>`.
WhatsApp export: one chunk per burst of conversation, keeping date and senders.
"""
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

ASSETS = ("C1", "C2", "CNC-3", "CV-L3", "P4")
FAULT_RE = re.compile(r"\b(E-\d{2}|SP-\d{2}|CL-\d{2}|OL-\d)\b")
_ASSET_RE = re.compile(r"(?<![A-Za-z0-9-])(" + "|".join(re.escape(a) for a in ASSETS) + r")(?![A-Za-z0-9])")
# How a document is named in a citation, spoken or on a chip.
SHORT_NAMES = {
    "arkon_ac75_manual": "Arkon AC-75 manual",
    "cnc3_manual": "CNC-3 manual",
    "conveyor_manual": "Conveyor manual",
    "pump_p4_manual": "P4 pump manual",
    "loto_sop_hi": "LOTO SOP (हिंदी)",
}
_HEADING = re.compile(r"^(#{2,3})\s+(.*)$")
_SECTION_NO = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(.*)$")
_WA_LINE = re.compile(r"^(\d{2})/(\d{2})/(\d{2}), (\d{2}):(\d{2}) - ([^:]+): (.*)$")


@dataclass
class Chunk:
    id: str
    doc_type: str  # manual | sop | chat | fix_note
    doc: str
    text: str
    section: str | None = None
    title: str | None = None
    asset_ids: list[str] = field(default_factory=list)
    fault_codes: list[str] = field(default_factory=list)
    procedure_for: list[str] = field(default_factory=list)
    hazards: list[str] = field(default_factory=list)
    date: str | None = None  # ISO date
    sender: str | None = None
    language: str = "en"
    approved: bool = True

    @property
    def hazard(self) -> str:
        return self.hazards[0] if self.hazards else "none"

    @property
    def embed_text(self) -> str:
        head = " | ".join(x for x in (self.doc, self.section, self.title) if x)
        return f"{head}\n{self.text}"

    def to_dict(self) -> dict:
        return asdict(self)


def normalise_fault(text: str) -> list[str]:
    """Fault codes in a query, however they were spoken or transcribed: 'E47', 'E 47', 'E-4-7', 'ई 47' are all E-47."""
    t = text.upper().replace("ई", "E").replace("इ", "E")
    found = []
    for prefix, digits in (("E", 2), ("SP", 2), ("CL", 2), ("OL", 1)):
        pattern = rf"(?<![A-Z]){prefix}[\s-]*" + r"[\s-]*".join([r"(\d)"] * digits) + r"(?!\d)"
        for m in re.finditer(pattern, t):
            code = f"{prefix}-{''.join(m.groups())}"
            if code not in found:
                found.append(code)
    return found


def _assets_in(text: str) -> list[str]:
    seen = []
    for m in _ASSET_RE.finditer(text):
        if m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


def parse_markdown(path: Path, doc_type: str, language: str = "en") -> list[Chunk]:
    lines = path.read_text(encoding="utf-8").splitlines()
    title = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), path.stem)
    doc = SHORT_NAMES.get(path.stem, title.split(":")[0].strip())
    header = "\n".join(lines[:8])
    applies = re.search(r"Applies to:\s*([^\n.]+)", header)
    doc_assets = [a.strip() for a in applies.group(1).split(",")] if applies else []
    date = None
    m = re.search(r"(\d{1,2})\s+(नवंबर|अक्टूबर|दिसंबर)\s+(\d{4})", header)
    if m:
        month = {"अक्टूबर": 10, "नवंबर": 11, "दिसंबर": 12}[m.group(2)]
        date = f"{m.group(3)}-{month:02d}-{int(m.group(1)):02d}"
    else:
        m = re.search(r"Rev\.\s*\d+,\s*([A-Z][a-z]+)\s+(\d{4})", header)
        if m:
            date = datetime.strptime(f"1 {m.group(1)} {m.group(2)}", "%d %B %Y").date().isoformat()

    # Split at ## and ###. A ## section that has ### children contributes only its own lead-in text.
    sections: list[tuple[str, list[str]]] = []
    for ln in lines:
        h = _HEADING.match(ln)
        if h:
            sections.append((h.group(2).strip(), []))
        elif sections:
            sections[-1][1].append(ln)

    chunks = []
    for heading, body in sections:
        hazards = [ln.split(":", 1)[1].strip().lower() for ln in body if ln.startswith("HAZARD:")]
        procedure_for = [ln.split(":", 1)[1].strip() for ln in body if ln.startswith("PROCEDURE FOR:")]
        text = "\n".join(ln for ln in body if not ln.startswith(("HAZARD:", "PROCEDURE FOR:"))).strip()
        if len(text) < 40:
            continue  # a bare parent heading
        num = _SECTION_NO.match(heading)
        section, sec_title = (num.group(1), num.group(2)) if num else (None, heading)
        faults = list(dict.fromkeys(procedure_for + FAULT_RE.findall(f"{heading}\n{text}")))
        chunks.append(
            Chunk(
                id=f"{path.stem}#{section or sec_title.lower().replace(' ', '-')}",
                doc_type=doc_type, doc=doc, section=section, title=sec_title, text=text,
                asset_ids=doc_assets, fault_codes=faults, procedure_for=procedure_for, hazards=hazards,
                date=date, language=language, approved=True,
            )
        )
    return chunks


def parse_whatsapp(path: Path, max_messages: int = 6, max_gap_hours: float = 3.0) -> list[Chunk]:
    messages = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        m = _WA_LINE.match(ln)
        if m:
            dd, mm, yy, hh, mi, name, body = m.groups()
            messages.append((datetime(2000 + int(yy), int(mm), int(dd), int(hh), int(mi)), name.strip(), body.strip()))

    clusters: list[list] = []
    for msg in messages:
        if clusters and len(clusters[-1]) < max_messages and (msg[0] - clusters[-1][-1][0]).total_seconds() <= max_gap_hours * 3600:
            clusters[-1].append(msg)
        else:
            clusters.append([msg])

    chunks = []
    for cluster in clusters:
        first = cluster[0][0]
        text = "\n".join(f"{name}: {body}" for _, name, body in cluster)
        # The sender shown on the citation is whoever wrote the most in this burst.
        by_sender: dict[str, int] = {}
        for _, name, body in cluster:
            by_sender[name] = by_sender.get(name, 0) + len(body)
        chunks.append(
            Chunk(
                id=f"wa#{first:%Y-%m-%dT%H:%M}", doc_type="chat", doc="Line 3 shift group", text=text,
                asset_ids=_assets_in(text), fault_codes=list(dict.fromkeys(FAULT_RE.findall(text))),
                date=first.date().isoformat(), sender=max(by_sender, key=by_sender.get), language="hinglish", approved=True,
            )
        )
    return chunks


def load_corpus(data_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for p in sorted((data_dir / "manuals").glob("*.md")):
        chunks += parse_markdown(p, "manual")
    for p in sorted((data_dir / "sops").glob("*.md")):
        chunks += parse_markdown(p, "sop", language="hi")
    for p in sorted((data_dir / "whatsapp").glob("*.txt")):
        chunks += parse_whatsapp(p)
    return chunks
