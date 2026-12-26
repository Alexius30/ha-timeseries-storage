"""Evaluate metadata when the registry or configuration changes."""
from dataclasses import dataclass

FIELDS = frozenset({"entity", "device", "integration", "unit", "label", "domain", "area", "device_class", "state_class"})


@dataclass(frozen=True)
class Selection:
    include: frozenset[tuple[str, str]] = frozenset()
    exclude: frozenset[tuple[str, str]] = frozenset()

    def __post_init__(self):
        for key, value in self.include | self.exclude:
            if key not in FIELDS or not isinstance(value, str) or not value.strip():
                raise ValueError(f"Invalid selector {key}")

    def decide(self, entity, *, device=None, integration=None, unit=None, labels=(), new=False):
        if not entity or isinstance(labels, str):
            raise ValueError("Invalid metadata")
        keys = {("entity", entity), ("device", device),
                ("integration", integration), ("unit", unit)}
        keys.update(("label", label) for label in labels)
        if not self.exclude.isdisjoint(keys):
            return "excluded"
        if not self.include.isdisjoint(keys):
            return "included"
        return "provisional" if new else "unselected"
