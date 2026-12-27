"""One manual, bounded read against the migrated history. No background polling."""
import asyncio
from datetime import timezone
import math
from pathlib import Path
import ssl

CA_ROOT = Path("/config/ssl")
TLS_MODES = ("prefer", "verify-full", "verify-ca", "disable")

DATABASE = "ha_history"
ROLE = "timeseries_storage"
HOST = "77b2833f-timescaledb"

# Check the types actually consumed by the reader, including nanosecond ordering.
COLUMNS = {
    "entities": {"id": "int8", "entity_id": "text", "domain": "text", "friendly_name": "text"},
    "measurements": {"time": "timestamptz", "time_ns": "int8", "entity_ref": "int8",
                     "measurement": "text", "value": "float8", "state": "text",
                     "attributes": "jsonb", "tags": "jsonb", "raw_fields": "jsonb"},
}
CHECK = """
SELECT current_database() AS db, current_user AS login,
       current_setting('transaction_read_only') AS readonly,
       (SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()) AS tls,
       current_setting('server_version') AS postgres,
       (SELECT extversion FROM pg_extension WHERE extname='timescaledb') AS timescale,
       (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls
        OR has_schema_privilege('public','CREATE')
        OR EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid)
        OR EXISTS (
            SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='public' AND c.relname IN ('entities','measurements')
            AND (c.relowner=r.oid OR has_table_privilege(c.oid,'DELETE,TRUNCATE,TRIGGER,MAINTAIN')
                 OR has_any_column_privilege(c.oid,'INSERT,UPDATE,REFERENCES'))
        )) AS unsafe
FROM pg_roles r WHERE r.rolname=current_user
"""
SCHEMA = """
SELECT table_name, column_name, udt_name FROM information_schema.columns
WHERE table_schema='public' AND table_name IN ('entities','measurements')
"""
HYPER = """
SELECT num_chunks, compression_enabled,
       EXISTS (
           SELECT FROM pg_index i JOIN pg_attribute a
             ON a.attrelid=i.indrelid AND a.attnum=i.indkey[0]
           JOIN pg_class c ON c.oid=i.indexrelid
           JOIN pg_am am ON am.oid=c.relam
           WHERE i.indrelid='public.measurements'::regclass AND a.attname='time'
             AND i.indisvalid AND i.indisready AND i.indpred IS NULL AND am.amname='btree'
       ) AS time_index
FROM timescaledb_information.hypertables
WHERE hypertable_schema='public' AND hypertable_name='measurements'
"""
SAMPLE = """
SELECT e.entity_id, m.time, m.time_ns, m.measurement, m.value, m.state
FROM public.measurements m JOIN public.entities e ON e.id=m.entity_ref
ORDER BY m.time DESC, m.time_ns DESC LIMIT 10
"""


class CheckError(Exception):
    """Only fixed error codes may cross the API boundary."""


async def inspect_history(conn):
    async with conn.transaction(readonly=True):
        info = await conn.fetchrow(CHECK)
        if not info or (info["db"], info["login"], info["readonly"]) != (DATABASE, ROLE, "on"):
            raise CheckError("identity")
        if info["unsafe"]:
            raise CheckError("unsafe")
        if not info["timescale"]:
            raise CheckError("extension")
        cols = {(t, k): v for t, k, v in await conn.fetch(SCHEMA)}
        if any(cols.get((t, k)) != v for t, fields in COLUMNS.items() for k, v in fields.items()):
            raise CheckError("schema")
        hyper = await conn.fetchrow(HYPER)
        if not hyper:
            raise CheckError("hypertable")
        samples = []
        for entity, stamp, ns, unit, value, state in await conn.fetch(SAMPLE):
            samples.append(dict(entity=entity, time=stamp.astimezone(timezone.utc).isoformat(),
                                time_ns=str(ns), measurement=unit, state=state,
                                value=value if value is None or math.isfinite(value) else str(value)))
        return dict(tls=info["tls"], postgres=info["postgres"], timescale=info["timescale"],
                    time_index=hyper["time_index"],
                    chunks=hyper["num_chunks"], compression=hyper["compression_enabled"],
                    samples=samples)


def tls_option(mode, ca_file):
    """Keep driver defaults for existing entries. Load custom trust off the event loop."""
    if mode not in TLS_MODES or (ca_file and mode in ("disable", "prefer")):
        raise CheckError("tls_mode")
    if not ca_file:
        return mode
    try:
        path = Path(ca_file).resolve(strict=True)
        if (not path.is_relative_to(CA_ROOT) or path.suffix not in (".crt", ".pem")
                or not path.is_file() or path.stat().st_size > 1048576):
            raise ValueError
        pem = path.read_text(encoding="ascii")
        if "PRIVATE KEY" in pem:
            raise ValueError
        context = ssl.create_default_context(cadata=pem)
        context.check_hostname = mode == "verify-full"
        return context
    except (OSError, RuntimeError, ValueError):
        raise CheckError("ca_file") from None


async def probe(settings):
    if not settings.get("password"):
        raise CheckError("disabled")
    import asyncpg

    try:
        async with asyncio.timeout(12):
            tls = await asyncio.to_thread(tls_option, settings["ssl"], settings.get("ca_file"))
            conn = await asyncpg.connect(
                host=settings["host"], port=settings["port"], database=DATABASE,
                user=ROLE, password=settings["password"], ssl=tls,
                timeout=5, command_timeout=5, statement_cache_size=0,
                server_settings={"default_transaction_read_only": "on", "search_path": "pg_catalog",
                                 "statement_timeout": "4500", "lock_timeout": "1000",
                                 "application_name": "HA Timeseries Readonly"})
            try:
                return await inspect_history(conn)
            finally:
                conn.terminate()
    except CheckError:
        raise
    except ssl.SSLCertVerificationError as exc:
        code = {62: "tls_hostname", 64: "tls_hostname", 10: "tls_expired"}
        raise CheckError(code.get(getattr(exc, "verify_code", None), "tls_certificate")) from None
    except (TimeoutError, asyncpg.QueryCanceledError):
        raise CheckError("timeout") from None
    except asyncpg.InvalidAuthorizationSpecificationError:
        raise CheckError("auth") from None
    except asyncpg.InsufficientPrivilegeError:
        raise CheckError("permission") from None
    except Exception:
        raise CheckError("connection") from None
