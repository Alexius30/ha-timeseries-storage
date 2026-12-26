import json
import unittest
from custom_components.ha_timeseries_storage.configuration import defaults,evaluate,migrate


class Profiles(unittest.TestCase):
    def setUp(self):
        self.row=dict(entity="sensor.a",device="d",labels=["t","u"],unit="%",device_class="humidity")
        self.cfg=migrate(dict(defaults(),groups=[dict(name=str(n),seconds=n) for n in (100,300,600)]))

    def add(self,k,v,n):
        group=self.cfg["groups"][n]["id"] if n is not None else ""
        self.cfg["rules"].append(dict(field=k,value=v,group=group,action="include" if group else "exclude"))

    def result(self):
        return evaluate(self.cfg,[self.row],None)[1]["sensor.a"]

    def test_priority(self):
        for k,v,n in [("label","t",2),("device","d",1),("entity","sensor.a",0)]:
            self.add(k,v,n)
            self.assertEqual(self.result()["seconds"],[100,300,600][n])
        self.cfg["priority"].reverse()
        self.assertEqual(self.result()["seconds"],600)
        self.add("label","u",0)
        self.assertEqual(self.result()["status"],"conflict")
        self.add("unit","%",None)
        self.assertEqual(self.result()["status"],"excluded")

    def test_percent(self):
        for i,k in enumerate(["battery","humidity"]):
            self.add("combined",json.dumps([["device_class",k],["unit","%"]]),i)
        self.assertEqual(self.result()["seconds"],300)
        self.row["device_class"]="battery"
        self.assertEqual(self.result()["seconds"],100)
        self.cfg["groups"][0]["active"]=False
        self.assertEqual(self.result()["status"],"paused")

    def test_legacy(self):
        old=defaults()
        for key in ["priority","categories"]:del old[key]
        old.update(groups=[dict(name="Alt",seconds=55)],rules=[dict(field="device",value="d",action="include",group="Alt")])
        self.cfg=migrate(old)
        self.cfg["groups"][0]["name"]="Neu"
        self.assertEqual(self.result()["seconds"],55)
        self.assertEqual(old["groups"][0]["name"],"Alt")

    def test_scale(self):
        self.add("label","t",2)
        results=evaluate(self.cfg,[dict(self.row,entity=f"sensor.a{i}") for i in range(10000)],None)[1]
        self.assertEqual(len(results),10000)
        self.assertEqual(results["sensor.a9999"]["seconds"],600)

    def test_invalid_input(self):
        for field in ("groups", "rules", "categories", "plans", "priority"):
            for value in (None, {}, [None]):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    evaluate({**defaults(), field: value}, [], None)

    def test_import_idempotent_and_exclusions(self):
        from custom_components.ha_timeseries_storage.configuration import import_filters
        raw=dict(entities=["sensor.old"], domains=["camera"], excluded_measurements=["%","unknown"],
                 additional_entity_rules={"sample":r"sensor\.a"}, review_old_trackers=["device_tracker.old"],
                 excluded_state_fields=["private_field"])
        self.add("entity","sensor.a",1)
        cfg,_=import_filters(self.cfg,raw,[self.row])
        self.assertEqual(cfg,import_filters(cfg,raw,[self.row])[0])
        self.assertEqual(evaluate(cfg,[self.row],None)[1]["sensor.a"]["status"],"excluded")
        self.assertFalse(any(r["value"] in ("unknown","private_field","device_tracker.old") for r in cfg["rules"]))
        self.assertEqual(len(self.cfg["rules"]),1)
        raw["additional_entity_rules"]={"bad":"(a+)+"}
        with self.assertRaises(ValueError):
            evaluate(import_filters(defaults(),raw,[])[0],[],None)
