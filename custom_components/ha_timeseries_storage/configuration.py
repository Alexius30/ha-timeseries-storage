"""Plan recording from metadata only. Never read or mutate measurement data."""
from .rules import FIELDS
import re, json, math
from uuid import uuid5, NAMESPACE_URL

ORDER = "entity combined device label area device_class state_class integration domain unit".split()


def defaults():
    return {"migration": {}, "priority": ORDER.copy(), "categories": [], "rules": [], "groups": [], "plans": [], "interval": 60,
            "review_days": 365, "provisional": True, "log_level": "info"}


def require(ok, message="Ungültige Konfiguration"):
    if not ok:
        raise ValueError(message)


def seconds(value):
    require(type(value) is int and 1 <= value <= 86400, "Intervall muss 1 bis 86400 Sekunden betragen.")


def name(value):
    require(isinstance(value, str) and value.strip() == value and 0 < len(value) <= 255)


def prepare(config):
    """Apply the same checks to previews and saved settings."""
    config = migrate(config)
    require(isinstance(config, dict) and config.keys() == defaults().keys())
    seconds(config["interval"])
    require(type(config["review_days"]) is int and 1 <= config["review_days"] <= 36500)
    require(type(config["provisional"]) is bool and config["log_level"] in ("info", "warning", "error", "critical", "fatal"))
    priority = config["priority"]
    require(isinstance(priority,list) and all(isinstance(k, str) for k in priority) and sorted(priority)==sorted(ORDER))
    groups, categories = {}, {}
    for items, index in [(config["categories"], categories), (config["groups"], groups)]:
        names=set()
        require(isinstance(items,list))
        for item in items:
            require(isinstance(item,dict))
            for key in ("id","name","icon","color"):
                name(item.get(key))
            require(item["id"] not in index and item["id"]!="@default" and item["name"].casefold() not in names,
                    "Name oder ID bereits vergeben.")
            require(re.fullmatch(r"#[a-fA-F0-9]{6}",item["color"]) and re.fullmatch(r"[a-z0-9-]+",item["icon"]))
            names.add(item["name"].casefold())
            index[item["id"]]=item
    for g in groups.values():
        require(isinstance(g.get("category"), str) and g["category"] in categories and type(g.get("active")) is bool)
        require(g.get("mode") in ("fixed","change","threshold","combined"))
        seconds(g.get("seconds"))
        minimum=g.get("minimum")
        require(type(minimum) is int and 0<=minimum<=86400 and
                (g["mode"]!="combined" or minimum<=g["seconds"]), "Mindestabstand prüfen.")
        threshold=g.get("threshold")
        require(type(threshold) in (float,int) and math.isfinite(threshold) and threshold>0,"Mindeständerung prüfen.")

    patterns = migration_patterns(config["migration"])
    index, seen = {}, set()
    for i,rule in enumerate(config["rules"]):
        require(isinstance(rule,dict) and set(rule)=={"field","value","action","group"})
        field,value,action,target=(rule[k] for k in ("field","value","action","group"))
        require(field in ORDER and action in ("include","exclude"))
        require(isinstance(target,str) and (not target or (action=="include" and (target=="@default" or target in groups))),"Ungültige Gruppe.")
        if field=="combined":
            require(isinstance(value,str) and len(value)<=8192)
            pairs=json.loads(value)
            require(isinstance(pairs,list) and 2<=len(pairs)<=32)
        else:
            pairs=[[field,value]]
        keys=set()
        for pair in pairs:
            require(isinstance(pair,list) and len(pair)==2)
            k,v=pair
            name(k)
            name(v)
            require(k in FIELDS and (k=="label" or all(key!=k for key,_ in keys)))
            keys.add((k,v))
        signature=frozenset(keys)
        require(len(keys)==len(pairs) and signature not in seen,"Doppelter Filter.")
        seen.add(signature)
        index.setdefault(min(keys),[]).append((signature,i))

    sources, targets = set(), set()
    for plan in config["plans"]:
        require(isinstance(plan, dict) and set(plan) == {"source", "target"})
        source, target = plan["source"], plan["target"]
        name(source)
        name(target)
        require(source != target and source not in sources | targets and target not in sources,
                "Doppelte Quelle, Kette oder identisches Ziel.")
        sources.add(source)
        targets.add(target)
    return config, groups, patterns, index, {key:i for i,key in enumerate(priority)}


def evaluate(config, rows, known, *, prepared=None):
    """Reuse validated rule indexes for live metadata changes."""
    config, groups, patterns, index, ranks = prepared or prepare(config)
    inventory={key:set() for key in FIELDS}
    results={}
    rules=config["rules"]
    for row in rows:
        entity=row["entity"]
        keys={(k,row[k]) for k in FIELDS-{"label"} if row.get(k)}
        keys.update(("label",v) for v in row["labels"])
        for k,v in keys:
            inventory[k].add(v)
        hits=[i for k in keys for required,i in index.get(k,()) if required<=keys] if index else []
        if len(hits)>1:
            hits.sort(key=lambda i:(ranks[rules[i]["field"]],i))
        exclusions=[i for i in hits if rules[i]["action"]=="exclude"]
        new=known is not None and entity not in known["entity"]
        status="included" if hits else "provisional" if new and config["provisional"] else "unselected"
        candidates=[i for i in hits if rules[i]["group"]]
        winner=candidates[0] if candidates else None
        target=rules[winner]["group"] if candidates else ""
        if exclusions:
            status,winner,target="excluded",exclusions[0],""
        elif candidates and any(rules[i]["field"]==rules[winner]["field"] and rules[i]["group"]!=target for i in candidates):
            status,winner,target="conflict",None,""
        pattern = next((key for key, regex in patterns if regex.fullmatch(entity)), None) if patterns else None
        if pattern:
            status,winner,target="excluded",None,""
        profile=groups.get(target)
        if profile and not profile["active"]:
            status="paused"
        interval=config["interval"] if not profile else profile["seconds"] if profile["mode"] in ("combined","fixed") else None
        results[entity]=dict(status=status,seconds=interval if status in ("included","provisional") else None,
                             group=target,winner=winner,hits=hits)

        if pattern:
            results[entity]["pattern"] = pattern
        elif winner is None and hits and status=="included":
            results[entity]["winner"] = hits[0]

    return inventory, results


def snapshot(inventory):
    return {field: sorted(values) for field, values in inventory.items()}


def migrate(config):
    """Upgrade old name references without mutating the persisted object."""
    require(isinstance(config,dict))
    config = {"migration": {}, **config}
    for field in ("groups", "rules", "plans"):
        require(isinstance(config.get(field), list))
    require(isinstance(config.get("categories", []), list))
    if "priority" in config and all(isinstance(g,dict) and "id" in g for g in config["groups"]):
        return config
    from copy import deepcopy
    cfg=deepcopy(config)
    cfg.setdefault("priority", ORDER.copy())
    cfg.setdefault("categories",[])
    ids={}
    for g in cfg["groups"]:
        require(isinstance(g,dict) and set(g)=={"name","seconds"})
        name(g["name"])
        key=g["name"].casefold()
        ids[key]=uuid5(NAMESPACE_URL,"timeseries/"+key).hex
        g.update(id=ids[key],category="legacy",icon="timer",color="#3988ce",
                 active=True,mode="fixed",minimum=0,threshold=1)
    if ids:
        cfg["categories"].append(dict(id="legacy",name="Bestand",icon="layers",color="#8b929b"))
        for r in cfg["rules"]:
            require(isinstance(r, dict) and isinstance(r.get("group"), str))
            if r["group"]:
                r["group"]=ids.get(r["group"].casefold(),r["group"])
    return cfg


def migration_patterns(meta):
    require(isinstance(meta, dict) and set(meta) <= {"additional_entity_rules", "excluded_state_fields",
            "review_old_trackers", "reasons", "excluded_measurements"})
    for key in ("excluded_state_fields", "review_old_trackers", "excluded_measurements"):
        values = meta.get(key, [])
        require(isinstance(values, list) and all(isinstance(v,str) and v for v in values))
    require(isinstance(meta.get("reasons", {}), dict))
    patterns = meta.get("additional_entity_rules", {})
    require(isinstance(patterns, dict) and len(patterns) <= 64)
    compiled = []
    for key, value in patterns.items():
        name(key)
        require(isinstance(value, str) and 0 < len(value) <= 512)
        # Limit the migration dialect to literals, alternatives and simple ID suffixes.
        simple = value.replace(r"\.", ".").replace(r"\d+", "0")
        for suffix in ("+", "*"):
            simple = simple.replace("[a-z0-9_]"+suffix, "a")
        require(re.fullmatch(r"[a-z0-9_.()|?]+", simple) and
                value.count("?") <= 3 and value.count("+")+value.count("*") <= 4
                and "(?" not in value and "??" not in value and "." not in value.replace(r"\.", ""),
                "Nicht unterstütztes Entitätsmuster")
        try:
            compiled.append((key, re.compile(value)))
        except re.error as exc:
            raise ValueError("Ungültiges Muster") from exc
    return compiled


def import_filters(config, raw, rows):
    from copy import deepcopy
    cfg = deepcopy(config)
    require(isinstance(raw, dict))
    if raw.get("format") == "timeseries-v1":
        for key in ("rules", "groups", "categories", "priority", "migration", "interval"):
            require(key in raw)
            cfg[key] = raw[key]
        return cfg, "Vollständiger Profil- und Filterersatz im Entwurf"
    require("entities" in raw and "domains" in raw, "Keine Migrationsdatei")
    meta = cfg["migration"]
    for key in ("reasons", "additional_entity_rules"):
        values = raw.get(key, {})
        require(isinstance(values, dict))
        existing = meta.setdefault(key, {})
        require(all(k not in existing or existing[k]==v for k,v in values.items()), "Abweichender Import mit gleichem Schlüssel")
        existing.update(values)
    for key in ("excluded_state_fields", "review_old_trackers", "excluded_measurements"):
        values = raw.get(key, [])
        require(isinstance(values,list) and all(isinstance(v,str) for v in values))
        meta[key] = sorted(set(meta.get(key, [])) | set(values))
    known = {row.get("unit") for row in rows}
    missing = set(meta["excluded_measurements"]) - known
    rules = {(r["field"],r["value"]):r for r in cfg["rules"]}
    replaced = added = 0
    for field,key in (("domain","domains"),("entity","entities"),("entity","cleanup_new_entities"),("unit","excluded_measurements")):
        values = raw.get(key, [])
        require(isinstance(values,list))
        for value in values:
            name(value)
            if field=="unit" and value not in known:
                continue
            old = rules.get((field,value))
            if old and old["action"]=="exclude":
                continue
            replaced += int(bool(old))
            added += int(not old)
            rules[field,value] = dict(field=field,value=value,action="exclude",group="")
    cfg["rules"] = list(rules.values())
    return cfg, (f"{added} neue Ausschlüsse · {replaced} ersetzte Freigaben · "
                 f"Messwerte ohne HA-Einheit zur Prüfung: {', '.join(sorted(missing)) or 'keine'}")
