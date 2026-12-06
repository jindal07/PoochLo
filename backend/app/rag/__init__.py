"""Retrieval over the plant's manuals, SOP, shift log and fix notes, behind one interface (spec §8.4)."""
import os
from pathlib import Path

from .chunks import Chunk
from .index import Hit, LocalIndex

_ROOT = Path(__file__).resolve().parents[3]
_index: LocalIndex | None = None


async def get_index() -> LocalIndex:
    """The shared index, built on first use. `RAG_BACKEND=local` is the only backend built so far."""
    global _index
    backend = os.environ.get("RAG_BACKEND", "local")
    if backend != "local":
        raise RuntimeError(f"RAG_BACKEND={backend!r} is not built yet; use RAG_BACKEND=local")
    if _index is None:
        index = LocalIndex(_ROOT / "data", _ROOT / "backend" / ".cache")
        await index.build()
        _index = index
    return _index


__all__ = ["Chunk", "Hit", "LocalIndex", "get_index"]
