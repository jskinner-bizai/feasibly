"""Pick the best subset: budgets, portfolios, feature lists, which offers to send."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

from ..model import Model, Rule
from ..patch import drop, put
from ..spec import F, Problems, dec, esc, fits, nice, scale, total, unknown, up, whole
from .base import Built, ids, known, small_enough, top

NAME = "select"
BLURB = "Pick the best set of options under budgets: spend plans, portfolios, backlogs, offers."
BEND = ("limit", "pick", "groups", "must", "excludes")
NEVER = ("requires",)
GOALS = ("value", "fewest", "spend")

_range = {"min": F("int", lo=0), "max": F("int", lo=0)}

FIELDS = top({
    "limits": F("map", "budgets, e.g. {usd: 10000, hours: 40}", default=dict, of=F("num", lo=0, exact=True)),
    "options": F("list", req=True, of=F("obj", fields={
        "id": F("str", req=True),
        "value": F("num", "how much it is worth", default=0, exact=True),
        "uses": F("map", "how much of each limit it takes", default=dict, of=F("num", lo=0, exact=True)),
        "group": F("str", "a label that `groups` can limit"),
        "must": F("bool", "always picked", default=False),
        "requires": F("list", "only with all of these", of=F("str"), default=list),
        "excludes": F("list", "never with any of these", of=F("str"), default=list),
    })),
    "pick": F("obj", "how many options in total", fields=_range),
    "groups": F("map", "how many per group, e.g. {email: {max: 1}}", default=dict, of=F("obj", fields=_range)),
}, NAME, GOALS, ["value", "spend"], BEND, NEVER)

EXAMPLE = {
    "kind": "select",
    "limits": {"usd": 10000, "hours": 60},
    "options": [
        {"id": "new landing page", "value": 8, "uses": {"usd": 3000, "hours": 25}},
        {"id": "email series", "value": 5, "uses": {"usd": 500, "hours": 15}, "group": "email"},
        {"id": "win-back email", "value": 4, "uses": {"usd": 400, "hours": 8}, "group": "email"},
        {"id": "trade show", "value": 9, "uses": {"usd": 7500, "hours": 30}},
        {"id": "retargeting ads", "value": 6, "uses": {"usd": 4000, "hours": 5}, "requires": ["new landing page"]},
    ],
    "groups": {"email": {"max": 1}},
}


def prepare(raw: dict, c: dict, errs: Problems) -> NS:
    oid = ids(c["options"], "/options", errs)
    groups = {o["group"] for o in c["options"] if o["group"]}
    opts = []
    for i, o in enumerate(c["options"]):
        at = f"/options/{i}"
        for d in o["uses"]:
            if d not in c["limits"]:
                errs.add(f"{at}/uses/{esc(d)}", f"no limit called {d!r}", unknown(d, c["limits"]) or "add it to `limits`")
        links = {}
        for f in ("requires", "excludes"):
            links[f] = [(k, oid[n]) for k, n in enumerate(o[f]) if known(n, oid, f"{at}/{f}/{k}", "option", errs)]
            if any(j == i for _, j in links[f]):
                errs.add(f"{at}/{f}", "an option cannot refer to itself")
        opts.append(NS(id=o["id"], i=i, value=o["value"], uses=o["uses"], group=o["group"], must=o["must"], **links))
    for g, r in c["groups"].items():
        if g not in groups:
            errs.add(f"/groups/{esc(g)}", f"no option has the group {g!r}", unknown(g, groups))
    for path, r in [("/pick", c["pick"])] + [(f"/groups/{esc(g)}", r) for g, r in c["groups"].items()]:
        if r and r["min"] is not None and r["max"] is not None and r["max"] < r["min"]:
            errs.add(path, "max is below min")
    for d, cap in c["limits"].items():
        fits([cap] + [o.uses.get(d, 0) for o in opts], f"/limits/{esc(d)}", errs)
    fits([o.value for o in opts], "/options", errs)
    small_enough(len(opts), 20_000, "/options", f"{len(opts)} options", errs)
    return NS(raw=raw, opts=opts, oid=oid, limits=c["limits"], pick=c["pick"] or {"min": None, "max": None},
              groups=c["groups"], goal=c["goal"], bend=c["may_bend"])


def build(mo: Model, p: NS) -> Built:
    m, raw, opts = mo.m, p.raw, p.opts
    x = [mo.flag("x") for _ in opts]
    used_up, rough = [], set()
    for d, cap in p.limits.items():
        z = [o.uses.get(d, 0) for o in opts]
        f = scale(z + [cap])
        most = sum(up(k, f) for k in z)
        taken = sum(v * up(k, f) for v, k in zip(x, z))
        if most:
            used_up.append([up(k, f) for k in z])
        m.add(taken <= up(cap, f) + mo.give(Rule(
            "limit", f"{d} is limited to {nice(cap)}", 12000, 0,
            lambda a, d=d, cap=cap, f=f: (f"Raise {d} to {nice(whole(cap + a / f))} from {nice(cap)}",
                                          [put(raw, f"/limits/{esc(d)}", whole(cap + a / f))])), most))

    def between(expr, r, rule, name, path, n):
        if r["min"]:
            m.add(expr >= r["min"] - mo.give(Rule(rule, f"{name}: pick at least {r['min']}", 15000, 3000, lambda a: (
                f"Pick {r['min'] - a} {name[:-1] if name == 'options' and r['min'] - a == 1 else name} "
                f"instead of at least {r['min']}", [put(raw, path + "/min", r["min"] - a)])), r["min"]))
        if r["max"] is not None:
            m.add(expr <= r["max"] + mo.give(Rule(rule, f"{name}: pick at most {r['max']}", 15000, 3000, lambda a: (
                f"Allow {r['max'] + a} {name} instead of {r['max']}", [put(raw, path + "/max", r["max"] + a)])), n))

    between(sum(x), p.pick, "pick", "options", "/pick", len(opts))
    for g, r in p.groups.items():
        rows = [x[i] for i, o in enumerate(opts) if o.group == g]
        between(sum(rows), r, "groups", g, f"/groups/{esc(g)}", len(rows))
    for i, o in enumerate(opts):
        at = f"/options/{o.i}"
        if o.must:
            m.add(x[i] >= 1 - mo.give(Rule("must", f"{o.id} has to be picked", 20000, 0, lambda _, o=o, at=at: (
                f"Make {o.id} optional", [put(raw, at + "/must", False)])), 1))
        for k, j in o.requires:
            m.add(x[i] <= x[j] + mo.give(Rule("requires", f"{o.id} only works with {opts[j].id}", 60000, 0,
                                              lambda _, o=o, j=j, k=k, at=at: (
                f"Pick {o.id} without {opts[j].id}", [drop(f"{at}/requires/{k}")])), 1))
        for k, j in o.excludes:
            m.add(x[i] + x[j] <= 1 + mo.give(Rule("excludes", f"{o.id} cannot be combined with {opts[j].id}", 22000, 0,
                                                  lambda _, o=o, j=j, k=k, at=at: (
                f"Allow {o.id} together with {opts[j].id}", [drop(f"{at}/excludes/{k}")])), 1))
    f = scale([o.value for o in opts])
    goals = {"fewest": (sum(x), "min")}
    if any(o.value for o in opts):
        goals["value"] = (sum(v * up(o.value, f) for v, o in zip(x, opts)), "max")
    if used_up:
        # Budgets have different units, so compare each as a share of everything on offer: used / total, added up
        # over a common denominator. When that gets too big to be exact, say the result is not proven.
        shares = [(z, sum(z)) for z in used_up]
        shares = [([v // g for v in z], s // g) for z, s in shares for g in [math.gcd(*z)]]
        whole_share = math.lcm(*(s for _, s in shares))
        if whole_share * len(shares) > 10**15:
            whole_share, rough = 10**15 // len(shares), {"spend"}
        goals["spend"] = (sum(x[i] * sum(z[i] * (whole_share // s) for z, s in shares) for i in range(len(opts))), "min")

    def distance(prev):
        was = {p.oid[n] for n in prev["picked"] if n in p.oid}
        return [("fewest changes", sum((1 - v) if i in was else v for i, v in enumerate(x)))] if x else []

    return Built(x, goals, distance, rough=frozenset(rough))


def extract(value, b: Built, p: NS) -> dict:
    return {"picked": [o.id for v, o in zip(b.vars, p.opts) if value(v)]}


PLAN = F("obj", fields={"picked": F("list", req=True, of=F("str"))})


def check(p: NS, plan: dict) -> tuple[list[dict], dict]:
    bad: list[dict] = []

    def no(rule, text):
        bad.append({"rule": rule, "text": text})

    got = []
    for n in plan["picked"]:
        if n not in p.oid:
            no("unknown", f"no option called {n!r}")
        elif n in got:
            no("unknown", f"{n} is picked twice")
        else:
            got.append(n)
    mine = [p.opts[p.oid[n]] for n in got]
    used = {d: total(o.uses.get(d, 0) for o in mine) for d in p.limits}
    for d, z in used.items():
        if dec(z) > dec(p.limits[d]):
            no("limit", f"uses {nice(z)} {d}, over {nice(p.limits[d])}")

    def span(n, r, rule, name):
        if r["min"] and n < r["min"]:
            no(rule, f"{n} {name} picked, needs at least {r['min']}")
        if r["max"] is not None and n > r["max"]:
            no(rule, f"{n} {name} picked, at most {r['max']} allowed")

    span(len(mine), p.pick, "pick", "options")
    for g, r in p.groups.items():
        span(sum(o.group == g for o in mine), r, "groups", g)
    for o in p.opts:
        if o.must and o.id not in got:
            no("must", f"{o.id} has to be picked")
    for o in mine:
        for _, j in o.requires:
            if p.opts[j].id not in got:
                no("requires", f"{o.id} needs {p.opts[j].id}")
        for _, j in o.excludes:
            if p.opts[j].id in got:
                no("excludes", f"{o.id} cannot be combined with {p.opts[j].id}")
    return bad, {"info": {"value": total(o.value for o in mine), "used": used,
                          "left": {d: whole(p.limits[d] - z) for d, z in used.items()}}, "notes": []}


def changes(p: NS, old: dict, new: dict) -> list[dict]:
    a, b = set(old["picked"]), set(new["picked"])
    return [{"option": n, "now": "picked" if n in b else "dropped"} for n in
            [o.id for o in p.opts if o.id in a ^ b] + sorted(a - b - set(p.oid))]


def table(p: NS, plan: dict) -> list[str]:
    return [f"{n}  (value {nice(p.opts[p.oid[n]].value)})" for n in plan["picked"]] or ["nothing picked"]
