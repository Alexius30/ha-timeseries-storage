import asyncio
from datetime import datetime, timezone
import sys
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.ha_timeseries_storage import persistence as p


class TrialTests(IsolatedAsyncioTestCase):
    def setUp(self):
        driver = SimpleNamespace(PostgresConnectionError=ConnectionError)
        self.enterContext(patch.dict(sys.modules, {"asyncpg": driver}))
        self.row = dict(time=datetime(1970,1,1,tzinfo=timezone.utc), time_ns=0,
                        entity_id="sensor.test", state="0", value=0, measurement="W",
                        attributes={"nested": [1]})
        self.batch = p.prepare_batch(0, [self.row])
        self.conn = MagicMock()
        self.conn.fetchrow = AsyncMock(return_value=(*p.TARGET, p.TARGET[1]))
        self.conn.execute = AsyncMock()
        self.conn.fetchval = AsyncMock(return_value=1)
        self.connect = AsyncMock(return_value=self.conn)
        self.run_test = p.Trial(self.connect, 600)

    def test_bounds_and_snapshot(self):
        self.row["attributes"]["nested"].append(2)
        self.assertIn('"nested":[1]', self.batch.rows[0][-1])
        for rows in ([], [self.row]*129, [dict(self.row, state="a"*1048576)],
                     [dict(self.row, time_ns=1)], [dict(self.row, value=float("nan"))],
                     [dict(self.row, time=datetime(1970,1,1))]):
            with self.assertRaises(ValueError):
                p.prepare_batch(0, rows)
        for seconds in (0, 601, True):
            with self.assertRaises(ValueError):
                p.Trial(self.connect, seconds)

    async def test_no_history(self):
        self.conn.fetchrow.return_value = ("ha_history", "timeseries_storage", "timeseries_storage")
        with self.assertRaises(PermissionError):
            await self.run_test.write(self.batch)
        self.conn.execute.assert_not_awaited()
        self.conn.terminate.assert_called_once()

    async def test_retry_same_batch(self):
        self.connect.side_effect = [ConnectionResetError(), self.conn]
        await self.run_test.write(self.batch)
        self.assertEqual(self.run_test.retries, 1)
        self.assertEqual(self.run_test.confirmed, 1)
        with self.assertRaisesRegex(RuntimeError, "sequence"):
            await self.run_test.write(self.batch)

    async def test_expired_without_timer(self):
        with patch.object(p, "monotonic", return_value=self.run_test._deadline):
            with self.assertRaisesRegex(RuntimeError, "stopped"):
                await self.run_test.write(self.batch)
        self.connect.assert_not_awaited()

    async def test_stop_during_insert(self):
        entered = asyncio.Event()
        async def block(*args):
            entered.set()
            await asyncio.Event().wait()
        self.conn.execute.side_effect = block
        task = asyncio.create_task(self.run_test.write(self.batch))
        await asyncio.wait_for(entered.wait(), 2)
        self.run_test.stop()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.conn.terminate.assert_called_once()
        self.assertEqual(self.run_test.confirmed, 0)
        with self.assertRaisesRegex(RuntimeError, "stopped"):
            await self.run_test.write(self.batch)
