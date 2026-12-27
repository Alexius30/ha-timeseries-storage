"""Isolated test batches. No HA entry point, credentials, DDL or history target."""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from time import monotonic
from uuid import uuid4

from .capture import _epoch_ns

MAX_ROWS = 128
MAX_BYTES = 1024 * 1024
TARGET = ("timeseries_trial", "trial_writer")
IDENTITY = "SELECT current_database(), session_user, current_user"
# A retry must reuse both the sequence numbers and the immutable payload.
INSERT = """
INSERT INTO trial.samples (run_id, seq, sampled_at, time_ns, entity_id, payload)
SELECT $1, $2::bigint + n - 1, stamp, ns, entity, body::jsonb
FROM unnest($3::timestamptz[], $4::bigint[], $5::text[], $6::text[])
WITH ORDINALITY AS input(stamp, ns, entity, body, n)
ON CONFLICT (run_id, seq) DO NOTHING
"""
VERIFY = """
SELECT count(*) FROM trial.samples s
JOIN unnest($3::timestamptz[], $4::bigint[], $5::text[], $6::text[])
WITH ORDINALITY AS input(stamp, ns, entity, body, n)
ON s.run_id=$1 AND s.seq=$2::bigint+n-1
WHERE s.sampled_at=stamp AND s.time_ns=ns AND s.entity_id=entity AND s.payload=body::jsonb
"""


@dataclass(frozen=True)
class Batch:
    first: int
    rows: tuple


def prepare_batch(first, records):
    """Freeze a bounded batch off the HA event loop before opening a connection."""
    if type(first) is not int or first < 0:
        raise ValueError("sequence")
    rows = []
    size = 0
    for record in records:
        if len(rows) >= MAX_ROWS:
            raise ValueError("batch_rows")
        stamp, ns, entity = record["time"], record["time_ns"], record["entity_id"]
        if (not isinstance(stamp, datetime) or stamp.utcoffset() is None
                or type(ns) is not int or ns != _epoch_ns(stamp.astimezone(timezone.utc))
                or not -(2**63) <= ns < 2**63):
            raise ValueError("timestamp")
        if not isinstance(entity, str) or not entity or "\x00" in entity:
            raise ValueError("entity")
        value = record["value"]
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ValueError("value")
        if not isinstance(record["state"], str) or not isinstance(record["measurement"], str):
            raise ValueError("measurement")
        body = json.dumps({k: v for k, v in record.items() if k not in ("time", "time_ns", "entity_id")},
                          ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        size += len(body.encode()) + len(entity.encode())
        if size > MAX_BYTES:
            raise ValueError("batch_bytes")
        rows.append((stamp.astimezone(timezone.utc), ns, entity, body))
    if not rows:
        raise ValueError("empty")
    return Batch(first, tuple(rows))


class Trial:
    """One bounded run. Only callers with a separate trial connector can use it."""

    def __init__(self, connect, seconds, *, reuse=False):
        self._idle = None
        self._reuse = reuse
        if type(seconds) is not int or not 1 <= seconds <= 600:
            raise ValueError("duration")
        self.run_id = uuid4()
        self._connect = connect
        self._deadline = monotonic() + seconds
        self._active = None
        self.stopped = False
        self.confirmed = self.retries = self.failures = 0
        self.last_ms = None

    def stop(self):
        """Latch shut even if the automatic timer has failed."""
        self.stopped = True
        if self._idle is not None:
            self._idle.terminate()
            self._idle = None
        if self._active is not None:
            self._active.cancel()

    def _remaining(self):
        left = self._deadline - monotonic()
        if self.stopped or left <= 0:
            self.stopped = True
            raise RuntimeError("stopped")
        return left

    async def write(self, batch):
        self._remaining()
        if self._active is not None or batch.first != self.confirmed:
            raise RuntimeError("sequence")
        started = monotonic()
        self._active = asyncio.create_task(self._send(batch))
        try:
            await self._active
            self.confirmed += len(batch.rows)
        except (Exception, asyncio.CancelledError):
            self.failures += 1
            self.stopped = True
            raise
        finally:
            self._active = None
            self.last_ms = round((monotonic() - started) * 1000, 2)

    async def _send(self, batch):
        import asyncpg

        args = (self.run_id, batch.first, *zip(*batch.rows))
        for attempt in range(2):
            try:
                async with asyncio.timeout(min(5, self._remaining())):
                    conn, self._idle = self._idle, None
                    if conn is None or conn.is_closed():
                        conn = await self._connect()
                    try:
                        async with conn.transaction():
                            if tuple(await conn.fetchrow(IDENTITY)) != (*TARGET, TARGET[1]):
                                raise PermissionError("trial_target")
                            self._remaining()
                            await conn.execute(INSERT, *args)
                            if await conn.fetchval(VERIFY, *args) != len(batch.rows):
                                raise RuntimeError("batch_conflict")
                            self._remaining()
                        if self._reuse and not self.stopped:
                            self._idle, conn = conn, None
                    finally:
                        if conn is not None:
                            conn.terminate()
                return
            except (ConnectionError, TimeoutError, asyncpg.PostgresConnectionError):
                if attempt:
                    raise
                self._remaining()
                self.retries += 1
                await asyncio.sleep(0.1)
