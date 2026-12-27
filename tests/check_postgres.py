"""Run only against the disposable GitHub Actions service."""
import asyncio
import os
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from custom_components.ha_timeseries_storage import trial as live
from datetime import datetime, timezone
from custom_components.ha_timeseries_storage.persistence import Trial, prepare_batch
import asyncpg
from custom_components.ha_timeseries_storage.database import probe, CheckError


async def check_trial(admin):
    # Disposable service only. Neither role nor schema exists in the HA integration.
    await admin.execute("CREATE DATABASE timeseries_trial")
    await admin.execute("CREATE ROLE trial_writer LOGIN PASSWORD 'ci-trial'")
    await admin.execute("CREATE ROLE trial_cleaner LOGIN PASSWORD 'ci-clean'")
    async def connect(user="trial_writer", password="ci-trial"):
        return await asyncpg.connect(host="127.0.0.1", database="timeseries_trial",
                                     user=user, password=password, ssl=False)
    owner = await connect("postgres", "ci-test")
    try:
        await owner.execute(Path("trial.sql").read_text())
        row = dict(time=datetime(2026,1,1,tzinfo=timezone.utc), time_ns=1767225600000000000,
                   entity_id="sensor.test", state="0", measurement="°C", value=0.0,
                   attributes={"label":"Öl"}, raw_fields={})
        batch = prepare_batch(0, [row, dict(row, state="unknown", value=None)])
        trial = Trial(connect, 60)
        # Reproduce a committed batch whose acknowledgement never arrived.
        await owner.execute("INSERT INTO trial.samples VALUES ($1,0,$2,$3,$4,$5::jsonb)",
                            trial.run_id, *batch.rows[0])
        await trial.write(batch)
        assert trial.confirmed == 2
        assert await owner.fetchval("SELECT payload->'attributes'->>'label' FROM trial.samples LIMIT 1") == "Öl"
        other = Trial(connect, 60)
        await other.write(batch)
        await owner.execute("INSERT INTO trial.samples VALUES ($1,3,$2,$3,$4,$5::jsonb)",
                            trial.run_id, *batch.rows[0])
        try:
            await trial.write(prepare_batch(2, [row, dict(row, state="different")]))
        except RuntimeError as err:
            assert str(err) == "batch_conflict"
        else:
            raise AssertionError("conflict accepted")
        assert trial.stopped and trial.confirmed == 2
        assert not await owner.fetchval("SELECT EXISTS(SELECT FROM trial.samples WHERE seq=2)")
        assert not await owner.fetchval("SELECT has_table_privilege('trial_writer','trial.samples','DELETE')")
        settings = dict(host="127.0.0.1", port=5432, ssl="verify-full",
                        trial_writer="ci-trial", trial_cleaner="ci-clean")
        # Only the disposable PostgreSQL container has TLS disabled.
        with patch.object(live, "tls_option", return_value=False):
            report = await live.inspect_run(settings, trial.run_id)
            assert report["total"] == 3 and report["gaps"] == 1
            await live.inspect_run(settings, trial.run_id, report)
            from unittest.mock import AsyncMock
            capture = SimpleNamespace(hass=True, on_sample=None)
            manager = live.TrialManager(capture, settings, AsyncMock())
            status = await manager.command("start", token=manager.start_token)
            capture.on_sample(row)
            async with asyncio.timeout(5):
                while manager.writer and not manager.writer.confirmed:
                    await asyncio.sleep(.01)
            manager.stop()
            if manager.task:
                await manager.task
            review = await manager.command("review", status["run"])
            assert review["report"]["total"] == review["confirmed"] == 1
            assert review["report"]["invalid"] == 0
            await manager.command("delete", status["run"], review["token"])
            assert not manager.meta
        assert await owner.fetchval("SELECT count(*) FROM trial.samples WHERE run_id=$1", other.run_id) == 2
        assert await owner.fetchval("SELECT count(*) FROM trial.samples") == 2
    finally:
        await owner.close()


async def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("CI only")
    admin = await asyncpg.connect(host="127.0.0.1", database="ha_history",
                                 user="postgres", password="ci-test", ssl=False)
    try:
        await admin.execute("""
            CREATE EXTENSION IF NOT EXISTS timescaledb;
            CREATE ROLE timeseries_storage LOGIN PASSWORD 'ci-reader';
            CREATE TABLE public.entities(id bigint PRIMARY KEY, entity_id text, domain text, friendly_name text);
            CREATE TABLE public.measurements(time timestamptz NOT NULL, time_ns bigint,
                entity_ref bigint, measurement text, value double precision, state text,
                attributes jsonb, tags jsonb, raw_fields jsonb);
            SELECT create_hypertable('public.measurements','time');
            INSERT INTO public.entities VALUES (1,'sensor.test','sensor',NULL);
            INSERT INTO public.measurements(time,time_ns,entity_ref,measurement,value)
                SELECT to_timestamp(i),i::bigint*1000000000,1,'W',i FROM generate_series(1,12) i;
            REVOKE CREATE ON SCHEMA public FROM PUBLIC;
            GRANT USAGE ON SCHEMA public TO timeseries_storage;
            GRANT SELECT ON public.entities,public.measurements TO timeseries_storage;
        """)
        settings = dict(host="127.0.0.1", port=5432, ssl="disable", password="ci-reader")
        result = await probe(settings)
        assert result["tls"] is False and result["time_index"]
        await check_trial(admin)
        rows = result["samples"]
        assert [r["value"] for r in rows] == list(range(12,2,-1))
        await admin.execute("GRANT UPDATE(value) ON public.measurements TO timeseries_storage")
        try:
            await probe(settings)
        except CheckError as error:
            assert str(error) == "unsafe"
        else:
            raise AssertionError("Column privilege not detected")
        assert await admin.fetchval("SELECT count(*) FROM public.measurements") == 12
    finally:
        await admin.close()


asyncio.run(main())
