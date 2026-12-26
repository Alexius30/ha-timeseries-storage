"""Plan recording from metadata only. Never read or mutate measurement data."""
from .rules import FIELDS, Selection


def defaults():
    return {"rules": [], "groups": [], "plans": [], "interval": 60,
            "review_days": 365, "provisional": True, "log_level": "info"}


def require(ok, message="Ungültige Konfiguration"):
    if not ok:
        raise ValueError(message)


def seconds(value):
    require(type(value) is int and 1 <= value <= 86400, "Intervall muss 1 bis 86400 Sekunden betragen.")


def name(value):
    require(isinstance(value, str) and value.strip() == value and 0 < len(value) <= 255)


def evaluate(config, rows, known):
    """Apply the same checks to previews and saved settings."""
    require(isinstance(config, dict) and config.keys() == defaults().keys())
    seconds(config["interval"])
    require(type(config["review_days"]) is int and 1 <= config["review_days"] <= 36500)
    require(type(config["provisional"]) is bool and config["log_level"] in ("info", "warning", "error"))
    for field in ("groups", "rules", "plans"):
        require(isinstance(config[field], list))
    groups = {}
    for group in config["groups"]:
        require(isinstance(group, dict) and set(group) == {"name", "seconds"})
        key = group["name"]
        name(key)
        require(key.casefold() not in groups, "Gruppenname bereits vergeben.")
        seconds(group["seconds"])
        groups[key.casefold()] = group["seconds"]

    selectors = {}
    for rule in config["rules"]:
        require(isinstance(rule, dict) and set(rule) == {"field", "value", "action", "group"})
        field, value, action, group = (rule[k] for k in ("field", "value", "action", "group"))
        name(field)
        name(value)
        require(field in FIELDS and action in ("include", "exclude"))
        require(isinstance(group, str) and (not group or
                (action == "include" and group.casefold() in groups)), "Ungültige Intervallgruppe.")
        require((field, value) not in selectors, "Doppelte Filterregel.")
        selectors[field, value] = rule
    selection = Selection(*(frozenset(k for k, r in selectors.items() if r["action"] == a)
                            for a in ("include", "exclude")))
    inventory = {key: set() for key in FIELDS}
    results = {}
    for row in rows:
        entity = row["entity"]
        keys = [(k, row[k]) for k in ("entity", "device", "integration", "unit") if row[k]]
        keys.extend(("label", label) for label in row["labels"])
        for field, value in keys:
            inventory[field].add(value)
        new = known is not None and entity not in known["entity"]
        status = selection.decide(entity, device=row["device"], integration=row["integration"],
                                  unit=row["unit"], labels=row["labels"], new=new and config["provisional"])
        matched = {selectors[k]["group"] for k in keys if k in selectors and selectors[k]["group"]}
        interval = None
        if status in ("included", "provisional"):
            if len(matched) > 1:
                status = "conflict"
            else:
                interval = groups[next(iter(matched)).casefold()] if matched else config["interval"]
        results[entity] = {"status": status, "seconds": interval}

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
    return inventory, results


def snapshot(inventory):
    return {field: sorted(values) for field, values in inventory.items()}
