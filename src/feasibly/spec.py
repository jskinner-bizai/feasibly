"""Field specs: one definition drives validation, defaults, JSON Schema and the help text."""

from __future__ import annotations

import datetime as dt
import difflib
import math
import re
from dataclasses import dataclass, field
from decimal import Context, Decimal
from typing import Any


@dataclass
class F:
    """One field. `t` is str, int, num, bool, time, date, obj, list, map, or any."""

    t: str
    doc: str = ""
    req: bool = False
    default: Any = None
    of: F | None = None
    fields: dict[str, F] | None = None
    enum: tuple | None = None
    lo: float | None = None
    hi: float | None = None
    #: Amounts that get added up and compared. Kept exact, so only so many decimals are allowed.
    exact: bool = False
    alts: list[F] | None = None
    size: int | None = None


@dataclass
class Problems:
    """Collects every input error so a caller can fix them all in one go."""

    items: list[dict] = field(default_factory=list)

    def add(self, path: str, message: str, hint: str | None = None) -> None:
        e = {"path": path.encode("utf-8", "replace").decode() or "/", "message": message.encode("utf-8", "replace").decode()}
        if hint:
            e["hint"] = hint
        self.items.append(e)

    def raise_if_any(self) -> None:
        if self.items:
            raise InputError(self.items)


class InputError(ValueError):
    """The problem as written is malformed. `errors` lists every issue with a JSON pointer."""

    def __init__(self, errors: list[dict]):
        self.errors = errors
        super().__init__("; ".join(f"{e['path']}: {e['message']}" for e in errors))


def esc(key: Any) -> str:
    """Escape one JSON pointer token."""
    return str(key).replace("~", "~0").replace("/", "~1")


def closest(word: Any, options) -> str | None:
    hit = difflib.get_close_matches(str(word), [str(o) for o in options], n=1, cutoff=0.55)
    return hit[0] if hit else None


def unknown(word: Any, options) -> str | None:
    """A did-you-mean hint, or the list of valid names when it is short."""
    c = closest(word, options)
    if c:
        return f"did you mean {c!r}?"
    opts = [str(o) for o in options]
    return "known: " + ", ".join(opts[:12]) if 0 < len(opts) <= 12 else None


_TIME = re.compile(r"([0-9]{1,2}):([0-9]{2})")
_ISO = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})[T ]([0-9]{2}):([0-9]{2})(:00)?")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_EPOCH = dt.datetime(2000, 1, 3)  # a Monday
#: The latest time that can be written as HH:MM. 24:00 and up mean the next days.
LAST_CLOCK = 99 * 60 + 59
_FIRST_YEAR, _LAST_YEAR = 1970, 2199
_LAST_DATE = int((dt.datetime(_LAST_YEAR, 12, 31, 23, 59) - _EPOCH).total_seconds() // 60)


def last_time(style: str) -> int:
    """The latest minute that can still be written down."""
    return LAST_CLOCK if style == "clock" else _LAST_DATE


def parse_time(v: Any) -> tuple[str, int] | None:
    """'HH:MM' gives ('clock', minutes). 'YYYY-MM-DDTHH:MM' gives ('date', minutes since a fixed Monday)."""
    if not isinstance(v, str):
        return None
    m = _TIME.fullmatch(v)
    if m:
        h, mi = int(m[1]), int(m[2])
        return ("clock", h * 60 + mi) if mi < 60 else None
    m = _ISO.fullmatch(v)
    if m:
        try:
            d = dt.datetime.fromisoformat(f"{m[1]}T{m[2]}:{m[3]}")
        except ValueError:
            return None
        if not _FIRST_YEAR <= d.year <= _LAST_YEAR:
            return None
        return "date", int((d - _EPOCH).total_seconds() // 60)
    return None


def parse_date(v: Any) -> dt.date | None:
    try:
        d = dt.date.fromisoformat(v) if isinstance(v, str) and _DATE.fullmatch(v) else None
    except ValueError:
        return None
    return d if d and _FIRST_YEAR <= d.year <= _LAST_YEAR else None


def show_time(minutes: int, style: str) -> str:
    if style == "clock":
        return f"{minutes // 60:02d}:{minutes % 60:02d}"
    return (_EPOCH + dt.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M")


def day_of(minutes: int) -> dt.date:
    return (_EPOCH + dt.timedelta(minutes=minutes)).date()


def minutes_at(d: dt.date, clock: int) -> int:
    return (d - _EPOCH.date()).days * 1440 + clock


_EXACT = Context(prec=400)
#: Decimal places accepted in amounts such as sizes, budgets and scores.
PLACES = 6
#: Largest total, counted in the smallest unit used, that the solver handles exactly.
_MOST = 10**12
#: The same for a cost: everything that could be paid for, added up. Well inside the solver's 64-bit numbers.
_MOST_COST = 10**17


class Written(float):
    """A number that remembers its digits, so 1.00000000000000001 is not quietly read as 1."""

    text: str

    def __new__(cls, text: str):
        out = super().__new__(cls, text)
        out.text = text
        return out

    def __reduce__(self):
        return Written, (self.text,)


def written(text: str) -> Written:
    """Read a JSON number without losing digits."""
    power = text.lower().partition("e")[2]
    if len(text) > 40 or (power and abs(int(power)) > 300):
        raise ValueError(f"the number {text[:20]}... has too many digits")
    return Written(text)


def dec(v: float) -> Decimal:
    """The number as the caller wrote it: 0.1 is one tenth, not the nearest binary fraction."""
    d = Decimal(v.text if isinstance(v, Written) else str(v))
    return d.normalize(_EXACT) if d.is_finite() else d


def minutes(hours: float, promise: bool = False) -> int:
    """Hours as whole minutes. Part of a minute never bends a limit: caps round down, promises round up.
    8.166666666666666 is 490 minutes typed as a fraction, so a sliver off a whole minute counts as whole."""
    m = dec(hours) * 60
    near = round(m)
    return near if abs(m - near) < Decimal("0.001") else math.ceil(m) if promise else math.floor(m)


def places(v: float) -> int:
    return max(0, -dec(v).as_tuple().exponent)


def scale(values) -> int:
    """The power of ten that turns every value into a whole number."""
    return 10 ** max((places(v) for v in values), default=0)


def up(v: float, f: int) -> int:
    return int(dec(v) * f)


def total(values) -> float:
    """An exact sum."""
    return whole(float(sum((dec(v) for v in values), Decimal(0))))


def fits(values, path: str, errs: Problems) -> None:
    """Amounts that are added together have to stay exact inside the solver."""
    values = list(values)
    if any(places(v) > PLACES for v in values):
        return  # already reported
    f = scale(values)
    if sum(abs(up(v, f)) for v in values) > _MOST:
        errs.add(path, "these numbers are too large and too precise to add up exactly", "use bigger units or fewer decimals")


def cost_fits(rates_and_minutes: list[tuple[float, int]], path: str, errs: Problems) -> None:
    """Each rate with the most minutes it could be paid for."""
    f = scale([r for r, _ in rates_and_minutes])
    if f <= 10**PLACES and sum(up(r, f) * m for r, m in rates_and_minutes) > _MOST_COST:
        errs.add(path, "these rates are too large and too precise to add up exactly", "use fewer decimals")


def nice(n: float) -> str:
    """12.0 -> '12', 7.50 -> '7.5'."""
    return f"{n:.{PLACES}f}".rstrip("0").rstrip(".") if isinstance(n, float) else str(n)


def whole(x: float):
    """48.0 -> 48, 7.5 -> 7.5."""
    x = round(x, PLACES)
    return int(x) if x == int(x) else x


def _type_ok(v: Any, t: str) -> bool:
    if t == "any":
        return True
    if t == "bool":
        return isinstance(v, bool)
    if t == "int":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "num":
        return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")
    if t == "time":
        return parse_time(v) is not None
    if t == "date":
        return parse_date(v) is not None
    return isinstance(v, {"str": str, "obj": dict, "map": dict, "list": list}[t])


_WORDS = {
    "int": "a whole number", "num": "a number", "bool": "true or false", "str": "text",
    "time": "a time such as '09:30' or '2027-01-04T09:30' (local, no time zone)",
    "date": f"a date such as '2027-01-04', from {_FIRST_YEAR} to {_LAST_YEAR}", "obj": "an object", "map": "an object", "list": "a list",
}


def validate(v: Any, f: F, path: str, errs: Problems) -> Any:
    """Check `v` against `f`, fill defaults, and return the cleaned value."""
    if f.alts:
        for a in f.alts:
            if _type_ok(v, a.t):
                return validate(v, a, path, errs)
        errs.add(path, "expected " + " or ".join(_WORDS[a.t] for a in f.alts))
        return v
    if isinstance(v, str) and any("\ud800" <= ch <= "\udfff" for ch in v):
        errs.add(path, "contains a broken Unicode character")
        return ""
    if not _type_ok(v, f.t):
        got = "null" if v is None else "float" if isinstance(v, float) else type(v).__name__
        errs.add(path, f"expected {_WORDS[f.t]}, got {got}" + (f" {v!r}" if isinstance(v, (str, int, float)) else ""))
        return v
    if f.t == "time":
        style, at = parse_time(v)
        return show_time(at, style)
    if f.enum and v not in f.enum:
        errs.add(path, f"{v!r} is not one of: {', '.join(map(str, f.enum))}", unknown(v, f.enum))
    if f.lo is not None and f.t in ("int", "num") and v < f.lo:
        errs.add(path, f"must be at least {f.lo}")
    if f.t in ("int", "num"):
        most = 10**9 if f.hi is None else f.hi
        if abs(v) > most:
            errs.add(path, f"is too large, the most is {most:,}")
            return 0
        if f.exact and places(v) > PLACES:
            errs.add(path, f"has more than {PLACES} decimal places", f"round it, for example to {nice(round(float(v), PLACES))}")
    if f.t == "list":
        if f.size and len(v) != f.size:
            errs.add(path, f"expected exactly {f.size} entries, got {len(v)}")
        return [validate(x, f.of, f"{path}/{i}", errs) if f.of else x for i, x in enumerate(v)]
    if f.t == "map":
        for k in v:
            validate(k, F("str"), path, errs)
            if isinstance(k, str) and not k.strip():
                errs.add(path, "has an entry with an empty name")
        return {k: validate(x, f.of, f"{path}/{esc(k)}", errs) if f.of else x for k, x in v.items()}
    if f.t == "obj" and f.fields is not None:
        out = {}
        for k in v:
            if k not in f.fields:
                errs.add(f"{path}/{esc(k)}", f"unknown field {k!r}", unknown(k, f.fields))
        for k, sub in f.fields.items():
            if k in v and v[k] is not None:
                out[k] = validate(v[k], sub, f"{path}/{k}", errs)
            elif sub.req:
                errs.add(path, f"missing required field {k!r}", sub.doc or None)
            else:
                out[k] = sub.default() if callable(sub.default) else sub.default
        return out
    return v


def to_schema(f: F) -> dict:
    if f.alts:
        s: dict = {"anyOf": [to_schema(a) for a in f.alts]}
    else:
        s = {"any": {}, "str": {"type": "string"}, "int": {"type": "integer"}, "num": {"type": "number"},
             "bool": {"type": "boolean"}, "obj": {"type": "object"}, "map": {"type": "object"},
             "list": {"type": "array"},
             "time": {"type": "string", "pattern": r"^(\d{1,2}:[0-5]\d|\d{4}-\d{2}-\d{2}[T ]([01]\d|2[0-3]):[0-5]\d(:00)?)$"},
             "date": {"type": "string", "format": "date"}}[f.t].copy()
    if f.doc:
        s["description"] = f.doc
    if f.enum:
        s["enum"] = list(f.enum)
    if f.lo is not None:
        s["minimum"] = f.lo
    if f.hi is not None:
        s["maximum"] = f.hi
    if f.t == "list" and f.of:
        s["items"] = to_schema(f.of)
        if f.size:
            s["minItems"] = s["maxItems"] = f.size
    if f.t == "map" and f.of:
        s["additionalProperties"] = to_schema(f.of)
    if f.t == "obj" and f.fields is not None:
        s["properties"] = {k: to_schema(x) for k, x in f.fields.items()}
        s["additionalProperties"] = False
        req = [k for k, x in f.fields.items() if x.req]
        if req:
            s["required"] = req
    return s


def _tname(f: F) -> str:
    if f.alts:
        return " or ".join(_tname(a) for a in f.alts)
    if f.enum:
        return "|".join(map(str, f.enum))
    if f.t == "list":
        return f"[{_tname(f.of)}{', ...' if not f.size else ' x' + str(f.size)}]" if f.of else "[...]"
    if f.t == "map":
        return "{name: " + (_tname(f.of) if f.of else "...") + "}"
    return {"obj": "{...}", "str": "text", "num": "number", "int": "int"}.get(f.t, f.t)


def describe(f: F, indent: int = 0) -> list[str]:
    """A short plain-text reference, built for reading by people and models."""
    lines = []
    for k, x in (f.fields or {}).items():
        star = "*" if x.req else ""
        note = x.doc
        if isinstance(x.default, (int, float)) and "efault" not in note:
            note += ("; " if note else "") + f"default {str(x.default).lower()}"
        lines.append(f"{'  ' * indent}{k}{star}: {_tname(x)}" + (f"  # {note}" if note else ""))
        inner = x.of if x.t in ("list", "map") else x
        for cand in ([inner] if inner and not inner.alts else (inner.alts or []) if inner else []):
            if cand.fields:
                lines += describe(cand, indent + 1)
    return lines
