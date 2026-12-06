"""Local retrieval: multilingual embeddings in memory, cosine similarity, plus exact matches on fault code and asset.

Chosen over Vertex AI RAG Engine as the default because the managed vector store bills continuously, and the
corpus is a few dozen chunks. Embeddings come from Vertex (`text-multilingual-embedding-002`), so a Hindi,
Tamil or Marathi question lands on the English manual section without a translation step.
"""
import hashlib
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

from google import genai
from google.genai import types

from .chunks import Chunk, load_corpus, normalise_fault

EMBED_MODEL = "text-multilingual-embedding-002"
FAULT_BOOST = 0.12  # the chunk names the fault code that is in the question
ASSET_BOOST = 0.04  # the chunk is about the asset in question
MIN_SCORE = 0.65  # below this a chunk is not about the question at all (set from the probes in PROGRESS.md)
_BATCH = 20


@dataclass
class Hit:
    chunk: Chunk
    score: float


def _unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class LocalIndex:
    def __init__(self, data_dir: Path, cache_dir: Path, client: genai.Client | None = None) -> None:
        self.data_dir = data_dir
        self.cache_file = cache_dir / "rag_embeddings.json"
        self._client = client
        self.chunks: list[Chunk] = []
        self._vectors: dict[str, list[float]] = {}

    @property
    def client(self) -> genai.Client:
        if self._client is None:
            self._client = genai.Client(vertexai=True, project=os.environ["GOOGLE_CLOUD_PROJECT"], location=os.environ.get("GOOGLE_CLOUD_LOCATION", "asia-south1"))
        return self._client

    async def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), _BATCH):
            resp = await self.client.aio.models.embed_content(model=EMBED_MODEL, contents=texts[i : i + _BATCH], config=types.EmbedContentConfig(task_type=task))
            out += [_unit(e.values) for e in resp.embeddings]
        return out

    async def build(self) -> int:
        """Loads the corpus and embeds whatever is not already cached. Returns the number of chunks embedded now."""
        self.chunks = load_corpus(self.data_dir)
        cache: dict[str, list[float]] = {}
        if self.cache_file.exists():
            cache = json.loads(self.cache_file.read_text())
        keys = {c.id: hashlib.sha256(f"{EMBED_MODEL}\n{c.embed_text}".encode()).hexdigest() for c in self.chunks}
        missing = [c for c in self.chunks if keys[c.id] not in cache]
        if missing:
            for c, v in zip(missing, await self._embed([c.embed_text for c in missing], "RETRIEVAL_DOCUMENT")):
                cache[keys[c.id]] = v
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            self.cache_file.write_text(json.dumps({k: cache[k] for k in keys.values()}))
        self._vectors = {c.id: cache[keys[c.id]] for c in self.chunks}
        return len(missing)

    async def add(self, chunk: Chunk) -> None:
        """Adds one chunk at run time (a fix note from a debrief). Replaces any chunk with the same id."""
        self.chunks = [c for c in self.chunks if c.id != chunk.id] + [chunk]
        self._vectors[chunk.id] = (await self._embed([chunk.embed_text], "RETRIEVAL_DOCUMENT"))[0]

    def get(self, chunk_id: str) -> Chunk | None:
        return next((c for c in self.chunks if c.id == chunk_id), None)

    async def query(self, text: str, asset_id: str | None = None, k: int = 4) -> list[Hit]:
        q = (await self._embed([text], "RETRIEVAL_QUERY"))[0]
        faults = set(normalise_fault(text))
        asset = (asset_id or "").strip().upper()
        hits = []
        for c in self.chunks:
            score = sum(a * b for a, b in zip(q, self._vectors[c.id]))
            if faults & set(c.fault_codes):
                score += FAULT_BOOST
            if asset and asset in (a.upper() for a in c.asset_ids):
                score += ASSET_BOOST
            hits.append(Hit(c, score))
        hits.sort(key=lambda h: h.score, reverse=True)
        # Chat messages are in the technicians' own words, so they out-score the English manual on a
        # Hindi or Marathi question and would fill every slot. Half the slots are therefore kept for
        # approved documents (manual, SOP) and half for experience (chat, fix notes); a side with
        # nothing relevant gives its slots to the other. Approved documents are listed first.
        relevant = [h for h in hits if h.score >= MIN_SCORE]
        official = [h for h in relevant if h.chunk.doc_type in ("manual", "sop")]
        experience = [h for h in relevant if h.chunk.doc_type not in ("manual", "sop")]
        half = (k + 1) // 2
        take_official = official[: max(half, k - len(experience))]
        room = k - len(take_official)
        # A fix note for this machine and fault is the most specific experience there is, and chat
        # messages about the same incident would otherwise always out-number it. It gets one slot.
        notes = [h for h in experience if h.chunk.doc_type == "fix_note"][:1] if room else []
        chats = [h for h in experience if h not in notes][: room - len(notes)]
        return take_official + notes + chats
