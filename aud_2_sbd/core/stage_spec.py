"""How a stage declares its parameters, so the UI can build controls from one place.

Every stage file holds a SPEC built from these classes. The UI reads SPEC and draws the
panel; the stage reads its own values back by key. Nothing else describes a stage.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Param:
    key: str
    label: str
    default: object
    kind: str = "float"            # float, int, bool, choice, text, file; data: kept, but no control for it
    minimum: float = 0.0
    maximum: float = 1.0
    step: float = 0.1
    unit: str = ""
    choices: tuple = ()
    group: str = ""
    help: str = ""


@dataclass(frozen=True)
class StageSpec:
    id: str
    name: str
    tier: str                      # "repair" or "live"
    params: tuple
    enabled_by_default: bool = False
    ai_only: bool = False
    matrix_only: bool = False
    changes_length: bool = False   # true for stages that change timing, so delta listen is off
    help: str = ""
    actions: tuple = field(default=())   # (key, label) pairs for buttons such as Detect

    def defaults(self):
        values = {p.key: p.default for p in self.params}
        values["enabled"] = self.enabled_by_default
        return values

    def param(self, key):
        for p in self.params:
            if p.key == key:
                return p
        raise KeyError(key)


def merged(spec, values):
    """Stage values with defaults filled in for anything missing or out of range."""
    out = spec.defaults()
    for p in spec.params:
        if p.key not in (values or {}):
            continue
        v = values[p.key]
        if p.kind in ("float", "int"):
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            v = min(max(v, p.minimum), p.maximum)
            if p.kind == "int":
                v = int(round(v))
        elif p.kind == "bool":
            v = bool(v)
        elif p.kind == "choice" and v not in p.choices:
            continue
        out[p.key] = v
    if values and "enabled" in values:
        out["enabled"] = bool(values["enabled"])
    return out
