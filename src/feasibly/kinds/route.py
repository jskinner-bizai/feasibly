"""Vehicle routes: which vehicle visits which stop, in what order, at what time."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

from ..model import Model, Rule
from ..patch import drop, put
from ..spec import F, Problems, dec, esc, fits, last_time, nice, parse_time, scale, show_time, total, unknown, up, whole
from .base import Built, ids, join, known, plural, small_enough, top, unlimited

NAME = "route"
BLURB = "Which vehicle visits which stop, in what order and when: windows, capacity, skills."
BEND = ("serve", "capacity", "window", "shift", "vehicle", "max_stops")
NEVER = ("skill",)
GOALS = ("served", "travel", "vehicles", "finish")
#: vehicles x stops x stops. Past this the model takes minutes just to write down.
BIGGEST = 400_000

_amount = [F("num", lo=0, exact=True), F("map", of=F("num", lo=0, exact=True))]
_place = {"lat": F("num"), "lng": F("num"), "place": F("str", "key into travel.minutes, instead of lat/lng")}

FIELDS = top({
    "depot": F("obj", "where vehicles start and finish", req=True, fields=_place),
    "vehicles": F("list", req=True, of=F("obj", fields={
        "id": F("str", req=True),
        "start": F("time", "earliest departure", req=True),
        "end": F("time", "latest return", req=True),
        "capacity": F("any", "a number, or {boxes: 20, kg: 500}", alts=_amount),
        "skills": F("list", of=F("str"), default=list),
        "max_stops": F("int", lo=1),
        "from": F("obj", "start and finish here instead of the depot", fields=_place),
        "returns": F("bool", "false: the route ends at the last stop", default=True),
    })),
    "stops": F("list", req=True, of=F("obj", fields={
        "id": F("str", req=True), **_place,
        "minutes": F("int", "time spent at the stop", default=0, lo=0, hi=10080),
        "size": F("any", "what it takes up on the vehicle", alts=_amount),
        "window": F("list", "[earliest, latest] time the work may start", of=F("time"), size=2),
        "skills": F("list", "the vehicle must have all of these", of=F("str"), default=list),
        "vehicle": F("str", "must be served by this vehicle"),
        "optional": F("bool", "may be skipped", default=False),
        "value": F("int", "worth of serving an optional stop", default=1, lo=0, hi=10**6),
    })),
    "travel": F("obj", "how to work out travel time", default=dict, fields={
        "speed_kmh": F("num", default=40, lo=1),
        "detour": F("num", "road distance divided by straight-line distance", default=1.3, lo=1),
        "minutes": F("map", "real travel minutes: {from place: {to place: minutes}}", of=F("map", of=F("num", lo=0, hi=10080))),
    }),
}, NAME, GOALS, ["served", "travel"], BEND, NEVER)

EXAMPLE = {
    "kind": "route",
    "depot": {"lat": 42.4606, "lng": -83.1346},
    "vehicles": [
        {"id": "van1", "start": "08:00", "end": "13:00", "capacity": 12},
        {"id": "van2", "start": "09:00", "end": "14:00", "capacity": 8, "skills": ["fridge"]},
    ],
    "stops": [
        {"id": "Oak Park", "lat": 42.4595, "lng": -83.1827, "minutes": 10, "size": 4, "window": ["08:30", "10:00"]},
        {"id": "Royal Oak", "lat": 42.4895, "lng": -83.1446, "minutes": 10, "size": 3},
        {"id": "Hamtramck", "lat": 42.3928, "lng": -83.0496, "minutes": 15, "size": 5, "skills": ["fridge"]},
        {"id": "Corktown", "lat": 42.3310, "lng": -83.0660, "minutes": 10, "size": 4, "window": ["10:00", "12:00"]},
        {"id": "Warren", "lat": 42.5145, "lng": -83.0147, "minutes": 10, "size": 3, "optional": True},
    ],
}


def _km(a, b) -> float:
    la, lb = math.radians(a["lat"]), math.radians(b["lat"])
    h = (math.sin((lb - la) / 2) ** 2
         + math.cos(la) * math.cos(lb) * math.sin(math.radians(b["lng"] - a["lng"]) / 2) ** 2)
    return 12742 * math.asin(math.sqrt(min(1.0, h)))


def _dims(v) -> dict:
    return {} if v is None else {"load": v} if not isinstance(v, dict) else dict(v)


def prepare(raw: dict, c: dict, errs: Problems) -> NS:
    vid, sid = ids(c["vehicles"], "/vehicles", errs), ids(c["stops"], "/stops", errs)
    mat = c["travel"].get("minutes")
    tr = {"speed_kmh": 40, "detour": 1.3, **{k: v for k, v in c["travel"].items() if v is not None}}

    def place(o, path):
        if mat is not None:
            if o.get("place") is None:
                errs.add(path, "missing `place`", "travel.minutes is given, so every location needs a `place`")
            return
        if o.get("place") is not None:
            errs.add(path + "/place", "`place` only works with travel.minutes")
        elif o.get("lat") is None or o.get("lng") is None:
            errs.add(path, "needs `lat` and `lng`", "or give travel.minutes and use `place`")
        elif not (-90 <= o["lat"] <= 90 and -180 <= o["lng"] <= 180):
            errs.add(path, "lat/lng out of range", "lat is -90..90, lng is -180..180")

    place(c["depot"], "/depot")
    times = [(f"/vehicles/{i}/{k}", parse_time(v[k])) for i, v in enumerate(c["vehicles"]) for k in ("start", "end")]
    times += [(f"/stops/{i}/window/{k}", parse_time(t)) for i, s in enumerate(c["stops"])
              for k, t in enumerate(s["window"] or [])]
    style = times[0][1][0] if times else "clock"
    for path, t in times:
        if t[0] != style:
            errs.add(path, "mixes HH:MM with full dates", "use one style everywhere")
    V, S = [], []
    for i, v in enumerate(c["vehicles"]):
        a, b = parse_time(v["start"])[1], parse_time(v["end"])[1]
        if b <= a:
            errs.add(f"/vehicles/{i}", "end must be after start",
                     "times past midnight can be written as 25:30" if style == "clock" else None)
        if v["from"]:
            place(v["from"], f"/vehicles/{i}/from")
        V.append(NS(id=v["id"], i=i, start=a, end=b, cap=_dims(v["capacity"]), skills=set(v["skills"]),
                    max_stops=v["max_stops"], home=v["from"] or c["depot"], back=v["returns"]))
    fleet = set().union(*[v.skills for v in V]) if V else set()
    for i, s in enumerate(c["stops"]):
        place(s, f"/stops/{i}")
        w = [parse_time(t)[1] for t in s["window"]] if s["window"] else None
        if w and w[1] < w[0]:
            errs.add(f"/stops/{i}/window", "window ends before it starts")
        for k in s["skills"]:
            if k not in fleet:
                errs.add(f"/stops/{i}/skills", f"no vehicle has the skill {k!r}", unknown(k, fleet))
        if s["vehicle"] is not None:
            known(s["vehicle"], vid, f"/stops/{i}/vehicle", "vehicle", errs)
        S.append(NS(id=s["id"], i=i, at=s, mins=s["minutes"], size=_dims(s["size"]), window=w,
                    skills=set(s["skills"]), pin=vid.get(s["vehicle"]), optional=s["optional"], value=s["value"]))
    small_enough(len(V) * len(S) ** 2, BIGGEST, "/stops", f"{len(S)} stops with {plural(len(V), 'vehicle')}", errs)
    dims = {d for v in V for d in v.cap}
    for s in S if dims else []:
        at = f"/stops/{s.i}/size"
        if not isinstance(c["stops"][s.i]["size"], dict) and s.size and dims != {"load"}:
            if len(dims) == 1:
                s.size = {next(iter(dims)): s.size["load"]}
            else:
                errs.add(at, "vehicles limit several things, so size must name them",
                         "e.g. {" + ", ".join(f"{d}: 1" for d in sorted(dims)) + "}")
            continue
        for d in s.size:
            if d not in dims:
                errs.add(f"{at}/{esc(d)}", f"no vehicle has a capacity called {d!r}",
                         "give vehicle capacity as {" + d + ": ...}" if dims == {"load"} else unknown(d, dims))
    for d in sorted(dims):
        fits([v.cap.get(d, 0) for v in V] + [s.size.get(d, 0) for s in S], "/stops", errs)
    names = {"depot": c["depot"]}
    if mat is not None:
        need = {s.at.get("place") for s in S} | {v.home.get("place") for v in V}
        need.discard(None)
        for a in sorted(need):
            if a not in mat:
                errs.add("/travel/minutes", f"no row for place {a!r}", unknown(a, mat))
                continue
            for b in sorted(need - {a}):
                if b not in mat[a]:
                    errs.add(f"/travel/minutes/{esc(a)}", f"no time from {a!r} to {b!r}")
    errs.raise_if_any()

    def drive(a, b) -> int:
        if mat is not None:
            return 0 if a["place"] == b["place"] else math.ceil(mat[a["place"]][b["place"]])
        return math.ceil(_km(a, b) * tr["detour"] / tr["speed_kmh"] * 60 - 1e-9)

    places = [s.at for s in S]
    return NS(raw=raw, dims=dims, V=V, S=S, vid=vid, sid=sid, style=style, drive=drive, names=names,
              between=[[drive(a, b) for b in places] for a in places],
              out=[[drive(v.home, b) for b in places] for v in V],
              home=[[drive(a, v.home) if v.back else 0 for a in places] for v in V],
              estimated=None if mat is not None else tr, goal=c["goal"], bend=c["may_bend"])


def build(mo: Model, p: NS) -> Built:
    m, V, S, raw = mo.m, p.V, p.S, p.raw
    n = len(S)
    span = sum(s.mins for s in S) + sum(max(r, default=0) for r in p.between)
    windows = [x for s in S if s.window for x in s.window]
    latest = last_time(p.style)
    lo = min([v.start for v in V] + (windows if mo.relax else []), default=0)
    hi = max([v.end for v in V] + windows, default=0) + (span if mo.relax else 0)
    if mo.relax:
        lo = max(0, lo - 1440) if p.style == "clock" else lo - 1440
    on = {(k, j): mo.flag("on") for k in range(len(V)) for j in range(n)}
    t = [mo.num(lo, hi + (1440 if mo.relax else 0), "t") for _ in S]
    travel, used, idles, finish = [], [], [], mo.num(lo, hi + 1440 + span, "finish")
    arcs_of = {}
    for j, s in enumerate(S):
        got = sum(on[k, j] for k in range(len(V)))
        if s.optional:
            m.add(got <= 1)
        else:
            m.add(got <= 1)
            m.add(got >= 1 - mo.give(Rule("serve", f"{s.id} must be visited", 40000, 0, lambda _, s=s: (
                f"Allow {s.id} to be skipped", [put(raw, f"/stops/{s.i}/optional", True)])), 1))
        if s.window:
            a, b = s.window
            span_txt = f"{show_time(a, p.style)} to {show_time(b, p.style)}"
            late = b + mo.give(Rule("window", f"{s.id} must start between {span_txt}", 12000, 60,
                                          lambda x, s=s, b=b: (
                f"Let {s.id} start as late as {show_time(b + x, p.style)} instead of {show_time(b, p.style)}",
                [put(raw, f"/stops/{s.i}/window/1", show_time(b + x, p.style))]), step=5), 1440)
            early = a - mo.give(Rule("window", f"{s.id} must start between {span_txt}", 12000, 60,
                                          lambda x, s=s, a=a: (
                f"Let {s.id} start as early as {show_time(a - x, p.style)} instead of {show_time(a, p.style)}",
                [put(raw, f"/stops/{s.i}/window/0", show_time(a - x, p.style))]), step=5), max(5, a - lo))
            # The window only matters if someone goes there.
            for k in range(len(V)):
                m.add(t[j] <= late).only_enforce_if(on[k, j])
                m.add(t[j] >= early).only_enforce_if(on[k, j])
        if s.pin is not None:
            m.add(sum(on[k, j] for k in range(len(V)) if k != s.pin) <= mo.give(Rule(
                "vehicle", f"{s.id} must go on {V[s.pin].id}", 20000, 0, lambda _, s=s: (
                    f"Let any vehicle serve {s.id}", [drop(f"/stops/{s.i}/vehicle")])), 1))
    for k, v in enumerate(V):
        for j, s in enumerate(S):
            if s.skills - v.skills:
                m.add(on[k, j] <= mo.give(Rule(
                    "skill", f"{v.id} cannot do {s.id}: it lacks {join(sorted(s.skills - v.skills))}", 90000, 0,
                    lambda _, v=v, s=s: (f"Give {v.id} {join(sorted(s.skills - v.skills))}",
                                         [put(raw, f"/vehicles/{v.i}/skills", sorted(v.skills | s.skills))])), 1))
        idle = mo.flag("idle")
        used.append(~idle)
        idles.append(idle)
        start_slack = mo.give(Rule("shift", f"{v.id} starts at {show_time(v.start, p.style)}", 14000, 60,
                                   lambda x, v=v: (
            f"Start {v.id} at {show_time(v.start - x, p.style)} instead of {show_time(v.start, p.style)}",
            [put(raw, f"/vehicles/{v.i}/start", show_time(v.start - x, p.style))]), step=5), max(5, v.start - lo))
        end_slack = mo.give(Rule("shift", f"{v.id} must be back by {show_time(v.end, p.style)}", 14000, 60,
                                 lambda x, v=v: (
            f"Let {v.id} finish at {show_time(min(latest, v.end + x), p.style)} instead of {show_time(v.end, p.style)}",
            [put(raw, f"/vehicles/{v.i}/end", show_time(min(latest, v.end + x), p.style))]), step=5), max(1440, hi - v.end))
        arcs = [(0, 0, idle)]
        for j, s in enumerate(S):
            first, last = mo.flag("first"), mo.flag("last")
            arcs += [(0, j + 1, first), (j + 1, 0, last), (j + 1, j + 1, ~on[k, j])]
            arcs_of[k, None, j], arcs_of[k, j, None] = first, last
            travel += [first * p.out[k][j], last * p.home[k][j]]
            m.add(t[j] >= v.start - start_slack + p.out[k][j]).only_enforce_if(first)
            m.add(t[j] + s.mins + p.home[k][j] <= v.end + end_slack).only_enforce_if(last)
            m.add(finish >= t[j] + s.mins + p.home[k][j]).only_enforce_if(last)
            m.add_implication(on[k, j], ~idle)
            for i in range(n):
                if i != j:
                    a = mo.flag("arc")
                    arcs.append((i + 1, j + 1, a))
                    arcs_of[k, i, j] = a
                    travel.append(a * p.between[i][j])
                    m.add(t[j] >= t[i] + S[i].mins + p.between[i][j]).only_enforce_if(a)
        m.add_circuit(arcs)
        for d, cap in v.cap.items():
            sizes = [s.size.get(d, 0) for s in S]
            f = scale(sizes + [cap])
            unit = "" if d == "load" else f" {d}"
            m.add(sum(on[k, j] * up(z, f) for j, z in enumerate(sizes)) <= up(cap, f) + mo.give(Rule(
                "capacity", f"{v.id} carries at most {nice(cap)}{unit}", 22000, max(1, 400 // f),
                lambda x, v=v, d=d, cap=cap, f=f, unit=unit: (
                    f"Load {v.id} with {nice(whole(cap + x / f))}{unit} instead of {nice(cap)}",
                    [put(raw, f"/vehicles/{v.i}/capacity" + ("" if d == "load" and not isinstance(
                        raw["vehicles"][v.i]["capacity"], dict) else f"/{esc(d)}"), whole(cap + x / f))])),
                sum(up(z, f) for z in sizes)))
        if v.max_stops:
            m.add(sum(on[k, j] for j in range(n)) <= v.max_stops + mo.give(Rule(
                "max_stops", f"{v.id} makes at most {plural(v.max_stops, 'stop')}", 16000, 3000,
                lambda x, v=v: (f"Give {v.id} {v.max_stops + x} stops instead of {v.max_stops}",
                                [put(raw, f"/vehicles/{v.i}/max_stops", v.max_stops + x)])), n))
    goals = {"travel": (sum(travel), "min"), "vehicles": (sum(used), "min"), "finish": (finish, "min")}
    opt = [on[k, j] * s.value for j, s in enumerate(S) if s.optional for k in range(len(V))]
    if opt:
        goals["served"] = (sum(opt), "max")

    held: set[int] = set()

    def distance(prev):
        rows = [(p.vid[v], p.sid[r["stop"]], parse_time(r["start"])) for v, rs in prev["routes"].items() if v in p.vid
                for r in rs if r["stop"] in p.sid]
        far = {j: max(abs(at[1] - lo), abs(hi - at[1])) for _, j, at in rows if at[0] == p.style}
        # Sending a stop to another vehicle, or not at all, outweighs any number of minutes.
        big = sum(far.values()) + 1
        cost = []
        for k, j, at in rows:
            cost.append((1 - on[k, j]) * big)
            if j in far:
                d = mo.num(0, far[j], "moved")
                m.add(d >= t[j] - at[1]).only_enforce_if(on[k, j])
                m.add(d >= at[1] - t[j]).only_enforce_if(on[k, j])
                cost.append(d)
                held.add(j)
        cost += [on[k, p.sid[s]] * big for s in prev["skipped"] or [] if s in p.sid for k in range(len(V))]
        return sum(cost) if cost else None

    seed = (lambda secs: _seed(m, p, NS(on=on, t=t, arcs=arcs_of, idles=idles, finish=finish), secs)) if n > 9 and V and not mo.relax else None
    return Built(NS(on=on, t=t, arcs=arcs_of, held=held), goals, distance, seed)


def _seed(m, p: NS, x: NS, seconds: float) -> None:
    """Hand CP-SAT a good starting plan from OR-Tools' routing heuristics.

    CP-SAT is what proves a route is best, but on its own it is slow to find a first good one.
    Nothing here is trusted: the plan is only a hint, and the final answer still has to pass check().
    """
    from ortools.constraint_solver import pywrapcp
    from ortools.constraint_solver import routing_enums_pb2 as enums

    V, S, n = p.V, p.S, len(p.S)
    lo, hi = min(v.start for v in V), max(v.end for v in V)
    # Nodes: stops first, then a start and an end for every vehicle.
    man = pywrapcp.RoutingIndexManager(n + 2 * len(V), len(V), [n + 2 * k for k in range(len(V))],
                                       [n + 2 * k + 1 for k in range(len(V))])
    rt = pywrapcp.RoutingModel(man)
    keep_alive = []

    def leg(k):
        def cost(i, j):
            a, b = man.IndexToNode(i), man.IndexToNode(j)
            if a < n and b < n:
                return p.between[a][b]
            return p.home[k][a] if a < n else p.out[k][b] if b < n else 0
        return cost

    clocks = []
    for k in range(len(V)):
        go = leg(k)
        spend = lambda i, j, go=go: go(i, j) + (S[man.IndexToNode(i)].mins if man.IndexToNode(i) < n else 0)  # noqa: E731
        keep_alive += [go, spend]
        rt.SetArcCostEvaluatorOfVehicle(rt.RegisterTransitCallback(go), k)
        clocks.append(rt.RegisterTransitCallback(spend))
    rt.AddDimensionWithVehicleTransits(clocks, hi - lo, hi - lo, False, "time")
    clock = rt.GetDimensionOrDie("time")
    for k, v in enumerate(V):
        clock.CumulVar(rt.Start(k)).SetRange(v.start - lo, v.end - lo)
        clock.CumulVar(rt.End(k)).SetRange(v.start - lo, v.end - lo)
    dims = sorted({d for v in V for d in v.cap})
    for nth, d in enumerate(dims):
        f = scale([s.size.get(d, 0) for s in S] + [v.cap[d] for v in V if d in v.cap])
        load = lambda i, d=d, f=f: up(S[man.IndexToNode(i)].size.get(d, 0), f) if man.IndexToNode(i) < n else 0  # noqa: E731
        keep_alive.append(load)
        rt.AddDimensionWithVehicleCapacity(rt.RegisterUnaryTransitCallback(load), 0,
                                           [up(v.cap[d], f) if d in v.cap else 10**12 for v in V], True, f"load{nth}")
    if any(v.max_stops for v in V):
        one = lambda i: int(man.IndexToNode(i) < n)  # noqa: E731
        keep_alive.append(one)
        rt.AddDimensionWithVehicleCapacity(rt.RegisterUnaryTransitCallback(one), 0,
                                           [v.max_stops or n for v in V], True, "stops")
    for j, s in enumerate(S):
        ix = man.NodeToIndex(j)
        if s.window:
            if s.window[1] < lo or s.window[0] > hi:
                if not s.optional:
                    return
                rt.AddDisjunction([ix], 0)
                rt.ActiveVar(ix).SetValue(0)
                continue
            clock.CumulVar(ix).SetRange(max(0, s.window[0] - lo), min(hi, s.window[1]) - lo)
        ok = [k for k, v in enumerate(V) if not s.skills - v.skills and s.pin in (None, k)]
        if s.optional:
            rt.AddDisjunction([ix], 5000 * (1 + s.value))
        if not ok:
            if s.optional:
                rt.ActiveVar(ix).SetValue(0)
                continue
            return
        if len(ok) < len(V):
            rt.VehicleVar(ix).SetValues(([-1] if s.optional else []) + ok)
    if "vehicles" in p.goal and ("travel" not in p.goal or p.goal.index("vehicles") < p.goal.index("travel")):
        rt.SetFixedCostOfAllVehicles(20000)
    q = pywrapcp.DefaultRoutingSearchParameters()
    q.first_solution_strategy = enums.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    q.local_search_metaheuristic = enums.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    q.time_limit.FromMilliseconds(int(seconds * 1000))
    sol = rt.SolveWithParameters(q)
    if not sol:
        return
    chosen, where, last = set(), {}, lo
    for k in range(len(V)):
        ix, prev, now = rt.Start(k), None, V[k].start
        while not rt.IsEnd(ix):
            ix = sol.Value(rt.NextVar(ix))
            j = None if rt.IsEnd(ix) else man.IndexToNode(ix)
            if prev is None and j is None:
                break
            chosen.add((k, prev, j))
            if j is None:
                last = max(last, now + p.home[k][prev])
            else:
                now += p.out[k][j] if prev is None else p.between[prev][j]
                now = max(now, S[j].window[0]) if S[j].window else now
                where[j] = k
                m.add_hint(x.t[j], now)
                now += S[j].mins
            prev = j
        m.add_hint(x.idles[k], k not in where.values())
    m.add_hint(x.finish, last)
    for j in range(n):
        if j not in where:
            m.add_hint(x.t[j], lo)
    for key, lit in x.arcs.items():
        m.add_hint(lit, key in chosen)
    for (k, j), lit in x.on.items():
        m.add_hint(lit, where.get(j) == k)


def extract(value, b: Built, p: NS) -> dict:
    routes, seen = {}, set()
    for k, v in enumerate(p.V):
        seq, here = [], None
        while True:
            nxt = next((j for j in range(len(p.S)) if j != here and value(b.vars.arcs[k, here, j])), None)
            if nxt is None:
                break
            seq.append(nxt)
            here = nxt
        seen |= set(seq)
        rows, leave = [], v.start
        for n, j in enumerate(seq):
            # Start each job as early as the route allows, unless the solver held it to a promised time.
            s = p.S[j]
            arrive = leave + (p.out[k][j] if n == 0 else p.between[seq[n - 1]][j])
            start = max(arrive, s.window[0]) if s.window else arrive
            if j in b.vars.held:
                start = max(start, value(b.vars.t[j]))
            leave = start + s.mins
            rows.append({"stop": s.id, "arrive": arrive, "start": start, "leave": leave})
        if rows and rows[0]["arrive"] < rows[0]["start"]:
            rows[0]["arrive"] = rows[0]["start"]  # leave later rather than wait at the first door
        for r in rows:
            for f in ("arrive", "start", "leave"):
                r[f] = show_time(r[f], p.style)
        routes[v.id] = rows
    return {"routes": routes, "skipped": [s.id for j, s in enumerate(p.S) if j not in seen]}


PLAN = F("obj", fields={
    "routes": F("map", "vehicle -> stops in order", req=True, of=F("list", of=F("obj", fields={
        "stop": F("str", req=True), "start": F("time", "when work starts", req=True),
        "arrive": F("time"), "leave": F("time")}))),
    "skipped": F("list", of=F("str"))})


def check(p: NS, plan: dict) -> tuple[list[dict], dict]:
    bad: list[dict] = []

    def no(rule, text):
        bad.append({"rule": rule, "text": text})

    clock = lambda m: show_time(m, p.style)  # noqa: E731
    seen: dict[str, str] = {}
    drive_total, wait_total, by_vehicle = 0, 0, {}
    for vid, rows in plan["routes"].items():
        if vid not in p.vid:
            no("unknown", f"no vehicle called {vid!r}")
            continue
        k = p.vid[vid]
        v, prev, free, drive = p.V[k], None, p.V[k].start, 0
        load: dict[str, float] = {}
        depart = None
        for r in rows:
            j = p.sid.get(r["stop"])
            if j is None:
                no("unknown", f"no stop called {r['stop']!r}")
                continue
            s, st = p.S[j], parse_time(r["start"])
            if st[0] != p.style:
                no("unknown", f"{s.id}: time style does not match the problem")
                continue
            st = st[1]
            if s.id in seen:
                no("serve", f"{s.id} is visited twice")
            come, go = (parse_time(r[f]) if r.get(f) else None for f in ("arrive", "leave"))
            if go and go != (p.style, st + s.mins):
                no("times", f"{s.id} starts at {clock(st)} and takes {s.mins} minutes, so {vid} cannot leave at {r['leave']}")
            seen[s.id] = vid
            leg = p.drive(v.home if prev is None else p.S[prev].at, s.at)
            drive += leg
            if st < free + leg:
                src = "the depot" if prev is None else p.S[prev].id
                no("travel", f"{vid} cannot reach {s.id} from {src} by {clock(st)}; earliest is {clock(free + leg)}")
            if come and not (come[0] == p.style and free + leg <= come[1] <= st):
                no("times", f"{vid} cannot arrive at {s.id} at {r['arrive']} and start at {clock(st)}")
            if prev is None:
                depart = st - leg
            else:
                wait_total += max(0, st - free - leg)
            if s.window and not s.window[0] <= st <= s.window[1]:
                no("window", f"{s.id} starts at {clock(st)}, outside {clock(s.window[0])} to {clock(s.window[1])}")
            if s.skills - v.skills:
                no("skill", f"{vid} lacks {join(sorted(s.skills - v.skills))} for {s.id}")
            if s.pin is not None and s.pin != k:
                no("vehicle", f"{s.id} must go on {p.V[s.pin].id}, not {vid}")
            for d, z in s.size.items():
                load[d] = total([load.get(d, 0), z])
            free, prev = st + s.mins, j
        back = free
        if prev is not None and v.back:
            leg = p.drive(p.S[prev].at, v.home)
            back, drive = free + leg, drive + leg
        if prev is not None and back > v.end:
            no("shift", f"{vid} finishes at {clock(back)}, after {clock(v.end)}")
        for d, z in load.items():
            if d in v.cap and dec(z) > dec(v.cap[d]):
                no("capacity", f"{vid} carries {nice(z)}{'' if d == 'load' else ' ' + d}, over {nice(v.cap[d])}")
        if v.max_stops and len(rows) > v.max_stops:
            no("max_stops", f"{vid} makes {len(rows)} stops, over {v.max_stops}")
        drive_total += drive
        if prev is not None:
            by_vehicle[vid] = {"stops": len(rows), "leaves": clock(depart), "back": clock(back), "driving_minutes": drive}
    for s in p.S:
        if s.id not in seen and not s.optional:
            no("serve", f"{s.id} is not visited")
        if plan["skipped"] is not None and (s.id in seen) == (s.id in plan["skipped"]):
            no("skipped", f"{s.id} is on {seen[s.id]}'s route and also skipped" if s.id in seen else
               f"{s.id} is not visited but not listed in skipped")
    for n in plan["skipped"] or []:
        if n not in p.sid:
            no("unknown", f"skipped has {n!r}, which is not in the problem")
    notes = unlimited(p.V, p.dims)
    if p.estimated:
        notes.append(f"Travel times are estimates: straight line x {nice(p.estimated['detour'])} at "
                     f"{nice(p.estimated['speed_kmh'])} km/h. Pass travel.minutes for real road times.")
    return bad, {"info": {"driving_minutes": drive_total, "waiting_minutes": wait_total,
                          "vehicles_used": len(by_vehicle), "by_vehicle": by_vehicle}, "notes": notes}


def changes(p: NS, old: dict, new: dict) -> list[dict]:
    def flat(plan):
        return {r["stop"]: (v, r["start"]) for v, rows in plan["routes"].items() for r in rows}

    a, b, out = flat(old), flat(new), []
    for s in p.S:
        if a.get(s.id) != b.get(s.id):
            say = lambda x: f"{x[0]} at {x[1]}" if x else "not visited"  # noqa: E731
            out.append({"stop": s.id, "was": say(a.get(s.id)), "now": say(b.get(s.id))})
    return out + [{"stop": s, "was": f"{v} at {at}", "now": "no longer in the problem"} for s, (v, at) in a.items() if s not in p.sid]


def table(p: NS, plan: dict) -> list[str]:
    out = []
    for v, rows in plan["routes"].items():
        out.append(f"{v}: " + ("  >  ".join(f"{r['start'][-5:]} {r['stop']}" for r in rows) or "not used"))
    if plan["skipped"]:
        out.append("skipped: " + ", ".join(plan["skipped"]))
    return out


def headline(p: NS) -> list[str]:
    out = []
    for d in sorted({d for v in p.V for d in v.cap}):
        if all(d in v.cap for v in p.V):
            need, have = total(s.size.get(d, 0) for s in p.S if not s.optional), total(v.cap[d] for v in p.V)
            if need > have:
                out.append(f"The stops add up to {nice(need)}{'' if d == 'load' else ' ' + d} "
                           f"and the vehicles carry {nice(have)} in one trip each")
    return out
