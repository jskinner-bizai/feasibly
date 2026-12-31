"""Put things into groups: seating, teams, packing, matching work to people."""

from __future__ import annotations

from types import SimpleNamespace as NS

from ..model import Model, Rule
from ..patch import drop, put
from ..spec import F, Problems, dec, esc, fits, nice, scale, total, unknown, up, whole
from .base import Built, ids, join, known, small_enough, top, unlimited

NAME = "assign"
BLURB = "Put items into groups: seating, teams, packing, matching work to people or models."
BEND = ("placed", "capacity", "min", "only", "not", "together", "apart", "tags")
NEVER = ()
GOALS = ("score", "fewest_groups", "balance", "cost")

_amount = [F("num", lo=0, exact=True), F("map", of=F("num", lo=0, exact=True))]

FIELDS = top({
    "groups": F("list", req=True, of=F("obj", fields={
        "id": F("str", req=True),
        "capacity": F("any", "a number, or {seats: 8, kg: 100}", alts=_amount),
        "min": F("int", "fewest items, if the group is used at all", lo=0),
        "tags": F("map", "limits by item tag, e.g. {senior: {min: 1, max: 2}}", default=dict, of=F("obj", fields={
            "min": F("int", lo=0), "max": F("int", lo=0)})),
        "cost": F("num", "cost of using the group at all", lo=0, exact=True),
    })),
    "items": F("list", req=True, of=F("obj", fields={
        "id": F("str", req=True),
        "size": F("any", "how much capacity it takes", default=1, alts=_amount),
        "tags": F("list", of=F("str"), default=list),
        "only": F("list", "allowed groups", of=F("str")),
        "not": F("list", "forbidden groups", of=F("str"), default=list),
        "scores": F("map", "how good each group is for this item; missing means 0", of=F("num", exact=True), default=dict),
        "optional": F("bool", "may be left out", default=False),
    })),
    "together": F("list", "these items share a group", default=list, of=F("list", of=F("str"))),
    "apart": F("list", "no two of these share a group", default=list, of=F("list", of=F("str"))),
}, NAME, GOALS, ["score", "balance"], BEND, NEVER)

EXAMPLE = {
    "kind": "assign",
    "groups": [{"id": "Table 1", "capacity": 4}, {"id": "Table 2", "capacity": 4}],
    "items": [
        {"id": "Tom", "scores": {"Table 1": 5}}, {"id": "Ana"}, {"id": "Raj", "not": ["Table 2"]},
        {"id": "Lee"}, {"id": "Kim"}, {"id": "Zoe", "scores": {"Table 2": 3}},
    ],
    "together": [["Tom", "Ana"]],
    "apart": [["Raj", "Lee"]],
}


def prepare(raw: dict, c: dict, errs: Problems) -> NS:
    gid, iid = ids(c["groups"], "/groups", errs), ids(c["items"], "/items", errs)
    tags = {t for it in c["items"] for t in it["tags"]}
    G = []
    for i, g in enumerate(c["groups"]):
        for t, lim in g["tags"].items():
            if t not in tags and (lim["min"] or 0) > 0:
                errs.add(f"/groups/{i}/tags/{esc(t)}", f"no item has the tag {t!r}", unknown(t, tags))
        cap = {} if g["capacity"] is None else {"size": g["capacity"]} if not isinstance(g["capacity"], dict) else g["capacity"]
        G.append(NS(id=g["id"], i=i, cap=cap, min=g["min"] or 0, tags=g["tags"], cost=g["cost"] or 0))
    dims = {d for g in G for d in g.cap}
    plain = len(dims) == 1 and next(iter(dims))
    items = []
    for i, it in enumerate(c["items"]):
        at = f"/items/{i}"
        size = it["size"] if isinstance(it["size"], dict) else {plain or "size": it["size"]}
        if not isinstance(it["size"], dict) and len(dims) > 1:
            errs.add(at + "/size", "groups limit several things, so size must name them",
                     "e.g. {" + ", ".join(f"{d}: 1" for d in sorted(dims)) + "}")
        elif isinstance(it["size"], dict) and dims:
            for d in size:
                if d not in dims:
                    errs.add(f"{at}/size/{esc(d)}", f"no group has a capacity called {d!r}",
                             "give group capacity as {" + d + ": ...}" if dims == {"size"} else unknown(d, dims))
        for f in ("only", "not"):
            for k, g in enumerate(it[f] or []):
                known(g, gid, f"{at}/{f}/{k}", "group", errs)
        for g in it["scores"]:
            known(g, gid, f"{at}/scores/{esc(g)}", "group", errs)
        items.append(NS(id=it["id"], i=i, size=size, tags=set(it["tags"]),
                        only=None if it["only"] is None else {gid[g] for g in it["only"] if g in gid},
                        bans={gid[g] for g in it["not"] if g in gid},
                        scores={gid[g]: v for g, v in it["scores"].items() if g in gid}, optional=it["optional"]))
    sets = {}
    for f in ("together", "apart"):
        sets[f] = [(k, [iid[n] for j, n in enumerate(names) if known(n, iid, f"/{f}/{k}/{j}", "item", errs)])
                   for k, names in enumerate(c[f])]
    for k, names in enumerate(c["apart"]):
        if len(set(names)) < len(names):
            errs.add(f"/apart/{k}", "lists the same name twice, and nobody can be kept apart from themselves")
    for d in sorted(dims):
        fits([g.cap.get(d, 0) for g in G] + [it.size.get(d, 0) for it in items], "/items", errs)
    fits([v for it in items for v in it.scores.values()], "/items", errs)
    fits([g.cost for g in G], "/groups", errs)
    small_enough(len(G) * len(items), 40_000, "/items", f"{len(items)} items in {len(G)} groups", errs)
    return NS(raw=raw, dims=dims, G=G, I=items, gid=gid, iid=iid, sets=sets, goal=c["goal"], bend=c["may_bend"])


def build(mo: Model, p: NS) -> Built:
    m, raw, G, I = mo.m, p.raw, p.G, p.I  # noqa: E741
    x = {(i, g): mo.flag("x") for i in range(len(I)) for g in range(len(G))}
    used = [mo.flag("used") for _ in G]
    for i, it in enumerate(I):
        at, got = f"/items/{it.i}", sum(x[i, g] for g in range(len(G)))
        m.add(got <= 1)
        if not it.optional:
            m.add(got >= 1 - mo.give(Rule("placed", f"{it.id} needs a place", 40000, 0, lambda _, it=it, at=at: (
                f"Leave {it.id} out", [put(raw, at + "/optional", True)])), 1))
        if it.only is not None:
            m.add(sum(x[i, g] for g in range(len(G)) if g not in it.only) <= mo.give(Rule(
                "only", f"{it.id} can only go in {join(G[g].id for g in sorted(it.only))}", 18000, 0,
                lambda _, it=it, at=at: (f"Let {it.id} go in any group", [drop(at + "/only")])), 1))
        for g in sorted(it.bans):
            m.add(x[i, g] <= mo.give(Rule("not", f"{it.id} cannot go in {G[g].id}", 18000, 0,
                                          lambda _, it=it, at=at, g=g: (
                f"Let {it.id} go in {G[g].id}",
                [drop(f"{at}/not/{k}") for k, name in enumerate(raw["items"][it.i]["not"]) if name == G[g].id])), 1))
    for g, grp in enumerate(G):
        at, count = f"/groups/{grp.i}", sum(x[i, g] for i in range(len(I)))
        for i in range(len(I)):
            m.add_implication(x[i, g], used[g])
        m.add(count >= used[g])
        for d, cap in grp.cap.items():
            sizes = [it.size.get(d, 0) for it in I]
            f = scale(sizes + [cap])
            unit = "" if d == "size" else f" {d}"
            m.add(sum(x[i, g] * up(z, f) for i, z in enumerate(sizes)) <= up(cap, f) + mo.give(Rule(
                "capacity", f"{grp.id} holds {nice(cap)}{unit}", 20000, max(1, 1000 // f),
                lambda a, grp=grp, d=d, cap=cap, f=f, unit=unit, at=at: (
                    f"Let {grp.id} hold {nice(whole(cap + a / f))}{unit} instead of {nice(cap)}",
                    [put(raw, at + "/capacity" + (f"/{esc(d)}" if isinstance(raw["groups"][grp.i]["capacity"], dict) else ""),
                         whole(cap + a / f))])), sum(up(z, f) for z in sizes)))
        if grp.min:
            m.add(count >= grp.min * used[g] - mo.give(Rule("min", f"{grp.id} needs at least {grp.min} if used", 15000, 3000,
                                                       lambda a, grp=grp, at=at: (
                f"Run {grp.id} with {grp.min - a} instead of {grp.min}", [put(raw, at + "/min", grp.min - a)])), grp.min))
        for t, lim in grp.tags.items():
            n = sum(x[i, g] for i, it in enumerate(I) if t in it.tags)
            if lim["min"]:
                m.add(n >= lim["min"] - mo.give(Rule(
                    "tags", f"{grp.id} needs at least {lim['min']} {t}", 17000, 3000,
                    lambda a, grp=grp, t=t, v=lim["min"], at=at: (
                        f"Give {grp.id} {v - a} {t} instead of {v}", [put(raw, f"{at}/tags/{esc(t)}/min", v - a)])),
                    lim["min"]))
            if lim["max"] is not None:
                m.add(n <= lim["max"] + mo.give(Rule(
                    "tags", f"{grp.id} takes at most {lim['max']} {t}", 17000, 3000,
                    lambda a, grp=grp, t=t, v=lim["max"], at=at: (
                        f"Allow {v + a} {t} in {grp.id} instead of {v}", [put(raw, f"{at}/tags/{esc(t)}/max", v + a)])),
                    len(I)))
    for k, team in p.sets["together"]:
        for a, b in zip(team, team[1:]):
            s = mo.give(Rule("together", f"{I[a].id} and {I[b].id} go together", 20000, 0, lambda _, k=k, team=team: (
                f"Split up {join(I[i].id for i in team)}", [drop(f"/together/{k}")])), 1)
            for g in range(len(G)):
                m.add(x[a, g] - x[b, g] <= s)
                m.add(x[b, g] - x[a, g] <= s)
    for k, team in p.sets["apart"]:
        s = mo.give(Rule("apart", f"{join(I[i].id for i in team)} stay apart", 20000, 0, lambda _, k=k, team=team: (
            f"Let {join(I[i].id for i in team)} share a group", [drop(f"/apart/{k}")])), len(team))
        for g in range(len(G)):
            m.add(sum(x[i, g] for i in team) <= 1 + s)
    goals = {"fewest_groups": (sum(used), "min")}
    vals = [v for it in I for v in it.scores.values()]
    if vals:
        f = scale(vals)
        goals["score"] = (sum(x[i, g] * up(v, f) for i, it in enumerate(I) for g, v in it.scores.items()), "max")
    if len(G) > 1:
        top_n, low = mo.num(0, len(I)), mo.num(0, len(I))
        for g in range(len(G)):
            m.add(sum(x[i, g] for i in range(len(I))) <= top_n)
            m.add(sum(x[i, g] for i in range(len(I))) >= low)
        goals["balance"] = (top_n - low, "min")
    if any(g.cost for g in G):
        f = scale([g.cost for g in G])
        goals["cost"] = (sum(used[k] * up(g.cost, f) for k, g in enumerate(G)), "min")

    def distance(prev):
        was = [(p.iid[i], p.gid[g]) for i, g in prev["assignments"].items() if i in p.iid and g in p.gid]
        out = [p.iid[i] for i in prev["left_out"] or [] if i in p.iid]
        changed = sum(1 - x[k] for k in was) + sum(x[i, g] for i in out for g in range(len(G)))
        return [("fewest changes", changed)] if was or out else []

    return Built(x, goals, distance)


def extract(value, b: Built, p: NS) -> dict:
    out, left = {}, []
    for i, it in enumerate(p.I):
        g = next((g for g in range(len(p.G)) if value(b.vars[i, g])), None)
        if g is None:
            left.append(it.id)
        else:
            out[it.id] = p.G[g].id
    return {"assignments": out, "left_out": left}


PLAN = F("obj", fields={"assignments": F("map", "item -> group", req=True, of=F("str")),
                        "left_out": F("list", of=F("str"))})


def check(p: NS, plan: dict) -> tuple[list[dict], dict]:
    bad: list[dict] = []

    def no(rule, text):
        bad.append({"rule": rule, "text": text})

    inside: dict[int, list[NS]] = {g: [] for g in range(len(p.G))}
    where: dict[int, int] = {}
    scores = []
    for iid, gid in plan["assignments"].items():
        if iid not in p.iid or gid not in p.gid:
            no("unknown", f"{iid!r} in {gid!r}: not in the problem")
            continue
        it, g = p.I[p.iid[iid]], p.gid[gid]
        where[p.iid[iid]] = g
        inside[g].append(it)
        scores.append(it.scores.get(g, 0))
        if it.only is not None and g not in it.only:
            no("only", f"{iid} is in {gid}, which is not one of its allowed groups")
        if g in it.bans:
            no("not", f"{iid} cannot be in {gid}")
    for i, it in enumerate(p.I):
        if i not in where and not it.optional:
            no("placed", f"{it.id} has no place")
        if plan["left_out"] is not None and (i in where) == (it.id in plan["left_out"]):
            no("left_out", f"{it.id} is in {p.G[where[i]].id} and also left out" if i in where else
               f"{it.id} has no place but is not listed in left_out")
    for n in plan["left_out"] or []:
        if n not in p.iid:
            no("unknown", f"left_out has {n!r}, which is not in the problem")
    for g, members in inside.items():
        grp = p.G[g]
        for d, cap in grp.cap.items():
            z = total(it.size.get(d, 0) for it in members)
            if dec(z) > dec(cap):
                no("capacity", f"{grp.id} holds {nice(z)}, over {nice(cap)}{'' if d == 'size' else ' ' + d}")
        if members and len(members) < grp.min:
            no("min", f"{grp.id} has {len(members)}, under {grp.min}")
        for t, lim in grp.tags.items():
            n = sum(t in it.tags for it in members)
            if n < (lim["min"] or 0):
                no("tags", f"{grp.id} has {n} {t}, needs {lim['min']}")
            if lim["max"] is not None and n > lim["max"]:
                no("tags", f"{grp.id} has {n} {t}, over {lim['max']}")
    for _, team in p.sets["together"]:
        if len({where.get(i) for i in team}) > 1:
            no("together", f"{join(p.I[i].id for i in team)} are split up")
    for _, team in p.sets["apart"]:
        spots = [where[i] for i in team if i in where]
        if len(set(spots)) < len(spots):
            no("apart", f"{join(p.I[i].id for i in team)} are not all apart")
    info = {"group_sizes": {p.G[g].id: len(v) for g, v in inside.items()}}
    if any(it.scores for it in p.I):
        info["score"] = total(scores)
    if any(g.cost for g in p.G):
        info["cost"] = total(p.G[g].cost for g, v in inside.items() if v)
    return bad, {"info": info, "notes": unlimited(p.G, p.dims)}


def changes(p: NS, old: dict, new: dict) -> list[dict]:
    a, b = old["assignments"], new["assignments"]
    gone = [{"item": i, "was": g, "now": "no longer in the problem"} for i, g in a.items() if i not in p.iid]
    return gone + [{"item": it.id, "was": a.get(it.id, "left out"), "now": b.get(it.id, "left out")}
            for it in p.I if a.get(it.id) != b.get(it.id)]


def table(p: NS, plan: dict) -> list[str]:
    out = [f"{g.id}: " + (", ".join(i for i, x in plan["assignments"].items() if x == g.id) or "empty") for g in p.G]
    return out + ([f"left out: {', '.join(plan['left_out'])}"] if plan["left_out"] else [])


def headline(p: NS) -> list[str]:
    out = []
    for d in sorted({d for g in p.G for d in g.cap}):
        if all(d in g.cap for g in p.G):
            need, have = total(it.size.get(d, 0) for it in p.I if not it.optional), total(g.cap[d] for g in p.G)
            if need > have:
                out.append(f"The items add up to {nice(need)} {d} and the groups hold {nice(have)}")
    return out
