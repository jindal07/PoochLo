"""Where measurements go. BigQuery in real use; an in-memory stand-in for unit tests.

High-volume, low-stakes rows (turns, tool calls, audit) are streamed in small batches from a background
task, so a slow or failing BigQuery never delays a technician's answer. Tables that are replaced or
corrected (work orders, trial attempts) go through load jobs instead, which keeps them editable at once.
"""
import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger("poochlo.metrics")


def now_ts() -> str:
    return datetime.now(timezone.utc).isoformat()


class MemoryStore:
    """Keeps rows in lists. Used by tests and when METRICS=off."""

    enabled = False

    def __init__(self) -> None:
        self.tables: dict[str, list[dict]] = {}

    def emit(self, table: str, row: dict) -> None:
        self.tables.setdefault(table, []).append(row)

    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def flush(self) -> None: ...

    async def replace(self, table: str, rows: list[dict]) -> None:
        self.tables[table] = list(rows)

    async def append(self, table: str, rows: list[dict]) -> None:
        self.tables.setdefault(table, []).extend(rows)

    async def query(self, sql: str, params: dict | None = None) -> list[dict]:
        raise NotImplementedError("MemoryStore cannot run SQL")


class BigQueryStore:
    enabled = True

    def __init__(self, project: str, dataset: str) -> None:
        from google.cloud import bigquery

        self._bq = bigquery
        self.client = bigquery.Client(project=project)
        self.dataset = f"{project}.{dataset}"
        self._buffer: dict[str, list[dict]] = {}
        self._task: asyncio.Task | None = None

    def table(self, name: str) -> str:
        return f"{self.dataset}.{name}"

    # ── streamed rows ──

    def emit(self, table: str, row: dict) -> None:
        self._buffer.setdefault(table, []).append(row)

    async def start(self) -> None:
        self._task = asyncio.create_task(self._pump())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        await self._flush()

    async def flush(self) -> None:
        await self._flush()

    async def _pump(self) -> None:
        while True:
            await asyncio.sleep(2.0)
            await self._flush()

    async def _flush(self) -> None:
        pending, self._buffer = self._buffer, {}
        for table, rows in pending.items():
            try:
                errors = await asyncio.to_thread(self.client.insert_rows_json, self.table(table), rows)
                if errors:
                    log.warning("BigQuery rejected %d rows for %s: %s", len(errors), table, str(errors[:1])[:300])
            except Exception as e:  # metrics must never take the gateway down
                log.warning("could not write %d rows to %s: %s", len(rows), table, e)

    # ── load jobs ──

    async def _load(self, table: str, rows: list[dict], disposition: str) -> None:
        def run() -> None:
            config = self._bq.LoadJobConfig(write_disposition=disposition, source_format=self._bq.SourceFormat.NEWLINE_DELIMITED_JSON,
                                            schema=self.client.get_table(self.table(table)).schema)
            self.client.load_table_from_json(rows, self.table(table), job_config=config).result()

        await asyncio.to_thread(run)

    async def replace(self, table: str, rows: list[dict]) -> None:
        await self._load(table, rows, "WRITE_TRUNCATE")

    async def append(self, table: str, rows: list[dict]) -> None:
        if rows:
            await self._load(table, rows, "WRITE_APPEND")

    async def query(self, sql: str, params: dict | None = None) -> list[dict]:
        def run() -> list[dict]:
            qp = [self._bq.ScalarQueryParameter(k, "STRING" if isinstance(v, str) else "INT64" if isinstance(v, int) else "FLOAT64", v) for k, v in (params or {}).items()]
            job = self.client.query(sql.replace("{ds}", self.dataset), job_config=self._bq.QueryJobConfig(query_parameters=qp))
            return [dict(r.items()) for r in job.result()]

        return await asyncio.to_thread(run)


def build_store() -> MemoryStore | BigQueryStore:
    if os.environ.get("METRICS", "on") == "off" or not os.environ.get("GOOGLE_CLOUD_PROJECT") or not os.environ.get("BQ_DATASET"):
        return MemoryStore()
    return BigQueryStore(os.environ["GOOGLE_CLOUD_PROJECT"], os.environ["BQ_DATASET"])


def jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return value
