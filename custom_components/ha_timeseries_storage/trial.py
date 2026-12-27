"""One explicitly started, bounded trial. HA history is never a write target."""
import asyncio
from collections import deque
from datetime import datetime, timezone
from time import monotonic
from uuid import UUID, uuid4

from .database import tls_option
from .persistence import Trial, prepare_batch, MAX_ROWS, TARGET, IDENTITY

CLEANER = "trial_cleaner"
ACCESS = """
SELECT NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
 OR EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid)
 OR has_schema_privilege('trial','CREATE')
 OR has_table_privilege('trial.samples','UPDATE,TRUNCATE,TRIGGER'))
 AND has_table_privilege('trial.samples','SELECT')
 AND has_table_privilege('trial.samples','INSERT') = $1
 AND has_table_privilege('trial.samples','DELETE') <> $1
FROM pg_roles r WHERE rolname=current_user
"""
REPORT = """
SELECT count(*) AS total, count(DISTINCT entity_id) AS entities,
 count(DISTINCT payload->>'measurement') AS units,
 min(sampled_at) AS first_at, max(sampled_at) AS last_at,
 coalesce(max(seq)+1-count(*),0) AS gaps,
 count(*) - count(DISTINCT (entity_id,time_ns)) AS repeated,
 count(*) FILTER (WHERE extract(epoch FROM sampled_at)*1000000000 <> time_ns
 OR NOT (payload ?& ARRAY['state','measurement','value','attributes'])) AS invalid
FROM trial.samples WHERE run_id=$1
"""


async def connect(settings, clean=False):
    import asyncpg

    role = CLEANER if clean else TARGET[1]
    tls = await asyncio.to_thread(tls_option, settings["ssl"], settings.get("ca_file"))
    conn = await asyncpg.connect(
        database=TARGET[0], user=role, password=settings[role], host=settings["host"],
        port=settings["port"], ssl="require" if tls == "prefer" else tls,
        timeout=4, command_timeout=4, statement_cache_size=0,
        server_settings={"search_path":"pg_catalog", "lock_timeout":"1000",
                         "statement_timeout":"3500", "application_name":"HA Timeseries Trial"})
    try:
        if (tuple(await conn.fetchrow(IDENTITY)) != (TARGET[0], role, role)
                or not await conn.fetchval(ACCESS, not clean)):
            raise PermissionError("trial_role")
        return conn
    except BaseException:
        conn.terminate()
        raise


def configured(settings):
    return bool(settings.get(TARGET[1]) and settings.get(CLEANER)
                and settings.get("ssl") in ("prefer", "verify-ca", "verify-full"))


async def inspect_run(settings, run_id, expected=None):
    clean = expected is not None
    conn = await connect(settings, clean)
    try:
        async with conn.transaction(readonly=not clean):
            if clean:
                await conn.execute("LOCK TABLE trial.samples IN SHARE ROW EXCLUSIVE MODE")
            summary = dict(await conn.fetchrow(REPORT, run_id))
            for key in ("first_at", "last_at"):
                if summary[key]:
                    summary[key] = summary[key].isoformat()
            if clean:
                if summary != expected:
                    raise RuntimeError("changed")
                result = await conn.execute("DELETE FROM trial.samples WHERE run_id=$1", run_id)
                if (result != f"DELETE {summary['total']}" or
                        await conn.fetchval("SELECT EXISTS(SELECT FROM trial.samples WHERE run_id=$1)", run_id)):
                    raise RuntimeError("cleanup")
            return summary
    finally:
        conn.terminate()


class TrialManager:
    def __init__(self, capture, settings, store):
        self.capture, self.settings, self.store = capture, settings, store
        self.journal = None
        self.meta = {}
        self.writer = self.task = self.timer = None
        self.queue = deque()
        self.lock = asyncio.Lock()
        self.closed = False
        self.review = None
        self.generation = 0
        self.start_token = uuid4().hex

    async def restore(self):
        self.meta = await self.store.async_load() or {}
        if self.meta.get("phase") == "running":
            self.meta.update(phase="interrupted", simulated=None, confirmed=None)

    def status(self):
        result = dict(self.meta, configured=configured(self.settings), busy=self.lock.locked() or bool(self.task and not self.writer))
        if not self.meta and result["configured"]:
            result["token"] = self.start_token
        if self.writer:
            w = self.writer
            result.update(confirmed=w.confirmed, retries=w.retries, failures=w.failures,
                          last_ms=w.last_ms, remaining=max(0, w._deadline-monotonic()) if not w.stopped else 0)
        if self.review:
            result.update(report=self.review[0], token=self.review[1])
        return result

    def stop(self, reason="manual"):
        self.generation += 1
        self.start_token = uuid4().hex
        if not self.writer or self.meta.get("phase") != "running":
            return
        self.meta["phase"] = reason
        self.capture.on_sample = None
        self.timer.cancel()
        self.writer.stop()
        self.queue.clear()
        self.wake.set()

    async def close(self):
        self.closed = True
        self.stop("interrupted")
        async with self.lock:
            if self.task:
                await self.task

    async def command(self, action, run="", token=""):
        if action == "stop":
            self.stop()
        elif action != "status":
            if self.closed or self.lock.locked() or self.task or not configured(self.settings):
                raise RuntimeError("unavailable")
            async with self.lock:
                if action == "start":
                    if token != self.start_token:
                        raise RuntimeError("stale_start")
                    self.start_token = uuid4().hex
                    await self._start()
                elif run and run == self.meta.get("run") and self.meta["target"] == self._target():
                    if action == "review":
                        self.review = None
                        report = await inspect_run(self.settings, UUID(run))
                        self.review = (report, uuid4().hex)
                    elif action == "delete" and self.review and token == self.review[1]:
                        report, self.review = self.review[0], None
                        await inspect_run(self.settings, UUID(run), report)
                        await self.store.async_remove()
                        self.meta = {}
                    else:
                        raise RuntimeError("review_required")
                else:
                    raise RuntimeError("run")
        return self.status()

    def _target(self):
        return [self.settings["host"], self.settings["port"]]

    async def _start(self):
        if self.meta or self.capture.hass is None:
            raise RuntimeError("pending")
        generation = self.generation
        for clean in (False, True):
            conn = await connect(self.settings, clean)
            conn.terminate()
        if self.closed or generation != self.generation:
            raise RuntimeError("cancelled")
        writer = Trial(lambda: connect(self.settings), 600, reuse=True)
        meta = dict(run=str(writer.run_id), started=datetime.now(timezone.utc).isoformat(),
                    target=self._target(), phase="running", simulated=0, confirmed=0)
        await self.store.async_save(meta.copy())
        self.meta = meta
        if self.closed or generation != self.generation or monotonic() >= writer._deadline:
            self.meta["phase"] = "interrupted"
            return
        self.writer = writer
        self.wake = asyncio.Event()
        self.timer = asyncio.get_running_loop().call_later(writer._deadline-monotonic(), self.stop, "finished")
        self.capture.on_sample = self._sample
        self.task = asyncio.create_task(self._worker())

    def _sample(self, record):
        if monotonic() >= self.writer._deadline:
            self.stop("finished")
            return
        self.meta["simulated"] += 1
        if len(self.queue) >= 2*MAX_ROWS:
            self.stop("overflow")
            return
        self.queue.append(record)
        self.wake.set()

    async def _worker(self):
        w = self.writer
        try:
            while not w.stopped:
                await self.wake.wait()
                self.wake.clear()
                while self.queue and not w.stopped:
                    records = [self.queue.popleft() for _ in range(min(MAX_ROWS, len(self.queue)))]
                    batch = await asyncio.to_thread(prepare_batch, w.confirmed, records)
                    if not w.stopped:
                        await w.write(batch)
        except (Exception, asyncio.CancelledError):
            self.stop("failed")
        finally:
            self.stop("failed")
            self.meta.update(confirmed=w.confirmed, retries=w.retries, failures=w.failures,
                             last_ms=w.last_ms, ended=datetime.now(timezone.utc).isoformat())
            self.writer = None
            try:
                await self.store.async_save(self.meta.copy())
            except Exception:
                self.meta["phase"] = "interrupted"
            finally:
                self.task = None
                if self.journal:
                    phase=self.meta["phase"]
                    bad=phase in ("failed","overflow","interrupted") or self.meta["simulated"]!=w.confirmed
                    code="trial.overflow" if phase=="overflow" else "trial.failed" if bad else "trial.state"
                    self.journal.log("error" if bad else "info",code,"Schreibtest · "+phase,
                        subject="Schreibtest",expected=f"{self.meta['simulated']} Einträge",
                        actual=f"{w.confirmed} bestätigt · {phase} · {w.failures} Fehler")
                    if not bad and phase=="finished":
                        for prior in ("trial.failed","trial.overflow"):
                            self.journal.forward(prior,"error",resolved=True,subject="Schreibtest")
