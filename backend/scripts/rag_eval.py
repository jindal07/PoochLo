"""Retrieval recall@4 over tests/rag_eval.yaml (spec §8.4).

    uv run python scripts/rag_eval.py [--no-asset]

--no-asset runs every question without the machine tag, the harder case where the technician has not
named the machine.
"""
import asyncio
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT.parent / ".env")

from app.rag import get_index  # noqa: E402

NAMES = {"hi": "Hindi", "ta": "Tamil", "mr": "Marathi"}


async def main() -> None:
    use_asset = "--no-asset" not in sys.argv
    cases = yaml.safe_load((ROOT / "tests" / "rag_eval.yaml").read_text())
    index = await get_index()
    known = {c.id for c in index.chunks}
    total = hit = 0
    print(f"{len(index.chunks)} chunks; machine tag {'passed' if use_asset else 'withheld'}\n")
    for lang, items in cases.items():
        found = 0
        for item in items:
            assert item["expect"] in known, f"unknown chunk id in eval: {item['expect']}"
            got = [h.chunk.id for h in await index.query(item["q"], item.get("asset") if use_asset else None)]
            ok = item["expect"] in got
            found += ok
            if not ok:
                print(f"  MISS [{lang}] {item['q']}\n        wanted {item['expect']}; got {got}")
        print(f"{NAMES[lang]:8s} recall@4 = {found}/{len(items)}")
        total += len(items)
        hit += found
    print(f"\nOverall  recall@4 = {hit}/{total} = {hit / total:.0%}")


asyncio.run(main())
