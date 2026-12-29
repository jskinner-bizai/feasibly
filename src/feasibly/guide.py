"""Reference text, generated from the same field specs that validate input."""

from __future__ import annotations

import json

from .kinds import KINDS
from .spec import describe


def kinds_text() -> str:
    w = max(map(len, KINDS))
    return "\n".join(f"{n:<{w}}  {k.BLURB}" for n, k in KINDS.items()) + "\n\nNext: feasibly guide <kind>"


def _compact(v, depth: int = 0) -> str:
    """JSON with one list entry per line, so an example stays short but readable."""
    if depth < 2 and isinstance(v, dict) and depth == 0:
        return "{\n" + ",\n".join(f"  {json.dumps(k)}: {_compact(x, 1)}" for k, x in v.items()) + "\n}"
    if depth == 1 and isinstance(v, list) and v and isinstance(v[0], dict):
        return "[\n" + ",\n".join("    " + json.dumps(x) for x in v) + "\n  ]"
    return json.dumps(v)


def guide(name: str) -> str:
    k = KINDS[name]
    return "\n".join([
        f"{name}: {k.BLURB}", "", "Fields (* = required):", *describe(k.FIELDS), "", "Example:", _compact(k.EXAMPLE), "",
        "Plan format, for `check` and `keep`: " + PLANS[name],
        "Times are local: 'HH:MM' or 'YYYY-MM-DDTHH:MM'. Extra or misspelled fields are errors, not ignored.",
    ])


PLANS = {
    "roster": '{"assignments": {"open@2027-01-04": ["Ana"]}}',
    "route": '{"routes": {"van1": [{"stop": "Oak Park", "start": "08:30"}]}}',
    "schedule": '{"tasks": {"mix bread": {"start": "06:00", "on": ["Mia"]}}}',
    "assign": '{"assignments": {"Tom": "Table 1"}}',
    "select": '{"picked": ["email series"]}',
}
