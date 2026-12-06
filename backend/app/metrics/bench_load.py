"""Loads one benchmark run into BigQuery `bench_runs`, replacing any earlier load of the same run.

    uv run python -m app.metrics.bench_load ../bench/results/2026-12-06

A run that contains text-to-speech placeholder clips is loaded with valid_for_language_claims = false,
and the Results page then says there is no valid run instead of showing its figures.
"""
import asyncio
import json
import sys
from pathlib import Path

from .store import now_ts

COLUMNS = ("mode", "lang", "source", "speaker", "clip", "kind", "ttfa_ms", "barge_server_ms", "barge_outcome", "false_barge", "tool_ok", "cer", "error")


async def main() -> None:
    from ..config import settings  # noqa: F401
    from .store import build_store

    run = Path(sys.argv[1]).resolve()
    meta = json.loads((run / "meta.json").read_text())
    rows = [json.loads(line) for line in (run / "results.jsonl").read_text().splitlines() if line.strip()]
    stamp = now_ts()
    out = [{"run_id": run.name, "valid_for_language_claims": bool(meta.get("valid_for_language_claims")), "snr": str(r.get("snr")), "loaded_at": stamp,
            **{c: r.get(c) for c in COLUMNS}} for r in rows]
    store = build_store()
    await store.query("DELETE FROM `{ds}.bench_runs` WHERE run_id = @run", {"run": run.name})
    await store.append("bench_runs", out)
    print(f"loaded {len(out)} trials of run {run.name} (valid for language claims: {bool(meta.get('valid_for_language_claims'))})")


if __name__ == "__main__":
    asyncio.run(main())
