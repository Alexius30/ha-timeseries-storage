from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch
import sys

from custom_components.ha_timeseries_storage import database as db


class ReaderTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.conn = MagicMock()
        self.info = dict(db="ha_history", login="timeseries_storage", readonly="on",
                         tls=True, unsafe=False, timescale="2.31", postgres="18")
        self.hyper = dict(time_index=True, num_chunks=135, compression_enabled=True)
        self.columns = [(t, k, v) for t, fields in db.COLUMNS.items() for k, v in fields.items()]
        self.conn.fetchrow = AsyncMock(side_effect=lambda sql: self.info if sql == db.CHECK else self.hyper)
        self.samples = [("sensor.a", datetime.now(timezone.utc), 1798038087796865001, "W", 0, None)]
        self.conn.fetch = AsyncMock(side_effect=lambda sql: self.columns if sql == db.SCHEMA else self.samples)

    async def test_sample(self):
        result = await db.inspect_history(self.conn)
        self.assertIs(result["tls"], True)
        self.assertTrue(result["time_index"])
        self.conn.transaction.assert_called_once_with(readonly=True)
        self.assertEqual(result["samples"][0]["time_ns"], "1798038087796865001")
        self.assertEqual(result["samples"][0]["value"], 0)
        for sql in (db.CHECK, db.SCHEMA, db.HYPER, db.SAMPLE):
            self.assertTrue(sql.strip().startswith("SELECT"))
        self.assertIn("LIMIT 10", db.SAMPLE)

    async def test_identity_privileges_extension(self):
        for key, value in dict(db="homeassistant", login="postgres", readonly="off",
                               unsafe=True, timescale=None).items():
            with self.subTest(key=key), patch.dict(self.info, {key:value}):
                with self.assertRaises(db.CheckError):
                    await db.inspect_history(self.conn)
        self.conn.fetch.assert_not_awaited()

    async def test_schema(self):
        self.columns.pop()
        with self.assertRaisesRegex(db.CheckError, "schema"):
            await db.inspect_history(self.conn)

    async def test_hypertable(self):
        self.hyper = None
        with self.assertRaisesRegex(db.CheckError, "hypertable"):
            await db.inspect_history(self.conn)

    async def test_empty_history(self):
        self.samples.clear()
        self.assertEqual((await db.inspect_history(self.conn))["samples"], [])

    async def test_disabled(self):
        with self.assertRaisesRegex(db.CheckError, "disabled"):
            await db.probe({})

    async def test_connection_and_errors(self):
        driver = MagicMock()
        driver.connect = AsyncMock(return_value=self.conn)
        driver.QueryCanceledError = driver.InvalidAuthorizationSpecificationError = KeyError
        driver.InsufficientPrivilegeError = PermissionError
        settings = dict(host="localhost", port=5432, password="secret", ssl="prefer")
        with patch.dict(sys.modules, {"asyncpg":driver}):
            await db.probe(settings)
            self.conn.terminate.assert_called_once()
            self.assertEqual(driver.connect.call_args.kwargs["server_settings"]["default_transaction_read_only"], "on")
            for error, code in [(TimeoutError,"timeout"), (PermissionError,"permission"), (OSError,"connection")]:
                driver.connect.side_effect = error("secret")
                with self.assertRaisesRegex(db.CheckError, "^"+code+"$"):
                    await db.probe(settings)
            self.assertEqual(driver.connect.await_count, 4)
            driver.connect.side_effect = None
            self.conn.fetchrow.side_effect = TimeoutError("secret")
            with self.assertRaisesRegex(db.CheckError, "^timeout$"):
                await db.probe(settings)
            self.assertEqual(self.conn.terminate.call_count, 2)

    async def test_custom_ca_no_fallback(self):
        driver = MagicMock()
        error = db.ssl.SSLCertVerificationError("sensitive details")
        error.verify_code = 62
        driver.connect = AsyncMock(side_effect=error)
        settings = dict(host=db.HOST, port=5432, password="secret", ssl="verify-full",
                        ca_file="/config/ssl/test.crt")
        with patch.dict(sys.modules, {"asyncpg": driver}), patch.object(db, "tls_option") as option:
            with self.assertRaisesRegex(db.CheckError, "^tls_hostname$"):
                await db.probe(settings)
            option.assert_called_once_with("verify-full", settings["ca_file"])
            driver.connect.assert_awaited_once()
            self.assertIs(driver.connect.call_args.kwargs["ssl"], option.return_value)
