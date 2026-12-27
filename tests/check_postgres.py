"""Run only against the disposable GitHub Actions service."""
import asyncio
import os
import asyncpg
from custom_components.ha_timeseries_storage.database import probe, CheckError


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
        assert result["tls"] is False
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
