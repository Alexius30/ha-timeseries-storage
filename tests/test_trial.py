import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.ha_timeseries_storage import trial


class TrialTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.conn = MagicMock()
        self.connect = self.enterContext(patch.object(trial, "connect", return_value=self.conn))
        self.capture = SimpleNamespace(hass=True, on_sample=None)
        self.store = AsyncMock()
        self.manager = trial.TrialManager(self.capture, dict(host="test", port=5432, ssl="prefer",
            trial_writer="a", trial_cleaner="b"), self.store)
        self.addAsyncCleanup(self.manager.close)

    async def test_timeout_and_review_required(self):
        m = self.manager
        state = await m.command("start", token=m.start_token)
        with self.assertRaises(RuntimeError):
            await m.command("start", token=m.start_token)
        m.timer._run()
        await m.task
        self.assertIsNone(self.capture.on_sample)
        self.assertEqual(m.meta["phase"], "finished")
        with self.assertRaises(RuntimeError):
            await m.command("delete", state["run"])
        with patch.object(trial, "inspect_run", return_value={"total":0}) as check:
            result = await m.command("review", state["run"])
            for run, token in [("wrong", result["token"]), (state["run"], "wrong")]:
                with self.assertRaises(RuntimeError):
                    await m.command("delete", run, token)
            self.assertEqual(check.await_count, 1)
            await m.command("delete", state["run"], result["token"])
            self.store.async_remove.assert_awaited_once()

    async def test_stop_invalidates_delayed_start(self):
        token = self.manager.status()["token"]
        self.manager.stop()
        with self.assertRaisesRegex(RuntimeError, "stale_start"):
            await self.manager.command("start", token=token)
        self.connect.assert_not_awaited()

    async def test_stop_during_start(self):
        async def abort(*args):
            self.manager.stop()
            return self.conn
        self.connect.side_effect = abort
        with self.assertRaises(RuntimeError):
            await self.manager.command("start", token=self.manager.start_token)
        self.assertIsNone(self.capture.on_sample)

    async def test_restart_never_restarts(self):
        self.store.async_load.return_value = {"phase":"running", "run":"old"}
        await self.manager.restore()
        self.assertEqual(self.manager.meta["phase"], "interrupted")
        with self.assertRaises(RuntimeError):
            await self.manager.command("start", token=self.manager.start_token)
        self.connect.assert_not_awaited()

    async def test_overflow_fails_closed(self):
        await self.manager.command("start", token=self.manager.start_token)
        for _ in range(2*trial.MAX_ROWS+1):
            self.capture.on_sample({})
        await self.manager.task
        self.assertEqual(self.manager.meta["phase"], "overflow")
        self.assertFalse(self.manager.queue)
        self.assertIsNone(self.capture.on_sample)
