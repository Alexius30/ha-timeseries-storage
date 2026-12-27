import unittest
from custom_components.ha_timeseries_storage.configuration import defaults, evaluate, snapshot


class TestConfiguration(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(entity="sensor.grid", integration="mqtt", device="wallbox", labels=["home"], unit="W")]
        self.config = defaults()
        self.config["groups"] = [{"name":"Fast", "seconds":5}, {"name":"Slow", "seconds":90}]

    def rule(self, field, value, group="", action="include"):
        self.config["rules"].append(dict(field=field,value=value,group=group,action=action))

    def result(self, known=None):
        r=evaluate(self.config, self.rows, known)[1]["sensor.grid"]
        return {k:r[k] for k in ("status","seconds")}

    def test_baseline_and_new(self):
        inventory, _ = evaluate(self.config, self.rows, None)
        self.assertEqual(self.result()["status"], "unselected")
        self.assertEqual(snapshot(inventory)["unit"], ["W"])
        inventory["entity"].clear()
        self.assertEqual(self.result(inventory), {"status":"provisional","seconds":60})
        self.config["provisional"]=False
        self.assertEqual(self.result(inventory)["status"], "unselected")

    def test_conflict_and_exclusion(self):
        self.rule("device","wallbox","Fast")
        self.assertEqual(self.result(), {"status":"included","seconds":5})
        self.rule("integration","mqtt","Slow")
        self.assertEqual(self.result()["seconds"],5)
        self.rule("label","home",action="exclude")
        self.assertEqual(self.result(), {"status":"excluded","seconds":None})

    def test_invalid_values(self):
        for key,value in [("interval",0),("interval",True),("review_days",-1),("log_level","other"),
                          ("groups",[{"name":"Fast","seconds":0}]),("provisional","yes")]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                evaluate({**self.config,key:value},self.rows,None)
        self.rule("unit","W","missing")
        with self.assertRaises(ValueError):
            self.result()

    def test_reject_plan_chains_and_cycles(self):
        for plans in [[("a","a")],[("a","b"),("b","c")],[("a","b"),("b","a")],[("a","b"),("a","c")]]:
            self.config["plans"]=[dict(source=s,target=t) for s,t in plans]
            with self.assertRaises(ValueError):
                self.result()


class TestPreferences(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from unittest.mock import AsyncMock
        from custom_components.ha_timeseries_storage.preferences import Preferences
        self.store = AsyncMock()
        self.prefs = Preferences(self.store,"test")
        self.get_inventory = lambda: ([], {})
        self.save = dict(action="save",config=defaults(),revision=0)

    async def test_preview_and_write_error(self):
        await self.prefs.request(self.get_inventory, dict(self.save,action="preview"))
        self.store.async_save.assert_not_called()
        self.store.async_save.side_effect = OSError("storage unavailable")
        with self.assertRaises(OSError):
            await self.prefs.request(self.get_inventory,self.save)
        self.assertEqual(self.prefs.data["revision"],0)

    async def test_parallel_edits(self):
        import asyncio
        results=await asyncio.gather(*(self.prefs.request(self.get_inventory,self.save)
                                       for _ in range(2)),return_exceptions=True)
        self.assertEqual(sum(isinstance(r,ValueError) for r in results),1)
        self.store.async_save.assert_awaited_once()

    async def test_inventory_changed(self):
        with self.assertRaises(ValueError):
            await self.prefs.request(self.get_inventory,dict(self.save,reviewed={"entity":["sensor.a"]}))
        self.store.async_save.assert_not_called()

    async def test_baseline_and_review(self):
        empty=snapshot(evaluate(defaults(), [], None)[0])
        await self.prefs.request(self.get_inventory,dict(self.save,reviewed=empty))
        rows=[dict(entity="sensor.pv",device=None,integration=None,unit="W",labels=[])]
        read=await self.prefs.request(lambda:(rows,{}),dict(action="read"))
        self.assertEqual(read["results"]["sensor.pv"]["status"],"provisional")
        cfg=defaults()
        cfg["rules"].append(dict(field="entity",value="sensor.pv",action="exclude",group=""))
        saved=await self.prefs.request(lambda:(rows,{}),dict(action="save",revision=1,config=cfg))
        self.assertEqual(saved["results"]["sensor.pv"]["status"],"excluded")
        self.assertIn("sensor.pv",saved["known"]["entity"])

    async def test_optional_log_sink(self):
        from unittest.mock import Mock
        core = {"logs_v1": Mock()}
        self.prefs.provider = lambda: core
        self.prefs.log("info","config.saved","sensitive local text")
        core["logs_v1"].assert_called_once_with("ha_timeseries_storage","config.saved","info",resolved=False)
        core["logs_v1"].side_effect = RuntimeError("offline")
        result = await self.prefs.request(self.get_inventory,self.save)
        self.assertEqual(result["revision"],1)
        self.assertEqual(result["events"][0]["code"],"config.saved")
        self.prefs.provider = lambda: True
        self.prefs.log("info","config.saved","old core")
        self.assertEqual(self.prefs.events[0]["message"],"old core")

    async def test_compact_preview_and_fresh_save(self):
        rows = [dict(entity="sensor.a", labels=[], unit="W")]
        read = await self.prefs.request(lambda: (rows, {}), {"action":"read"})
        msg = dict(self.save, inventory_id=read["inventory_id"])
        preview = await self.prefs.request(self.get_inventory, dict(msg,action="preview"))
        self.assertNotIn("rows", preview)
        self.assertIn("sensor.a",preview["results"])
        saved = await self.prefs.request(self.get_inventory,msg)
        self.assertEqual(saved["rows"], [])
        self.assertNotEqual(saved["inventory_id"],read["inventory_id"])
        self.assertEqual(saved["results"], {})

class LogContract(unittest.TestCase):
    def test_comparison_and_legacy_bridge(self):
        from custom_components.ha_timeseries_storage.preferences import Preferences
        from unittest.mock import Mock
        sink=Mock()
        provider={"logs_v2":sink}
        prefs=Preferences(None,"test",lambda:provider)
        prefs.log("error","db.connection","Test",subject="ha_history",expected="OK",actual="timeout")
        self.assertIn("Soll OK · Ist timeout",prefs.events[0]["message"])
        self.assertEqual(sink.call_args.kwargs["actual"],"timeout")
        provider.clear()
        provider["logs_v1"]=sink
        prefs.forward("db.connection","error",resolved=True,subject="ha_history")
        self.assertEqual(sink.call_args.kwargs,{"resolved":True})
