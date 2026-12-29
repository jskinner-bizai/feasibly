"""Small random problems, plus every possible plan for each. Used to test the solver against brute force."""

import itertools
import random

from feasibly.kinds import KINDS


def roster(r: random.Random):
    # Either early in a week, or across Sunday midnight.
    days = r.choice([["2027-01-04", "2027-01-05", "2027-01-06"], ["2027-01-09", "2027-01-10", "2027-01-11"]])
    slots = [("06:00", "14:00"), ("12:00", "20:00"), ("20:00", "23:00"), ("22:00", "30:00")]
    picks = r.sample([(d, s) for d in days for s in slots], r.randint(2, 4))
    skills = ["a", "b"]
    people = [{"id": n, "skills": r.sample(skills, r.randint(0, 2))} for n in ("P", "Q", "R")[: r.randint(2, 3)]]
    for q in people:
        if r.random() < 0.4:
            q["max_hours"] = r.choice([8, 11, 16])
        if r.random() < 0.2:
            q["max_hours_per_week"] = r.choice([6, 8, 16])
        if r.random() < 0.2:
            q["min_hours"] = r.choice([3, 8])
        if r.random() < 0.4:
            q["unavailable"] = [r.choice(days + ["mon", "s0", {"start": days[0] + "T10:00", "end": days[1] + "T07:00"}])]
        if r.random() < 0.5:
            q["prefers"] = [r.choice(days + ["s1"])]
        if r.random() < 0.3:
            q["avoids"] = [r.choice(days + ["s0"])]
    owned = {k for q in people for k in q["skills"]}
    shifts = []
    for i, (d, (a, b)) in enumerate(picks):
        end = f"{d}T{b}" if b < "24" else f"{d[:-2]}{int(d[-2:]) + 1:02d}T06:00"
        s = {"id": f"s{i}", "start": f"{d}T{a}", "end": end, "need": r.choice([0, 1, 1, 1, 2])}
        if r.random() < 0.2:
            s["max"] = s["need"] + 1
        if owned and s["need"] and r.random() < 0.4:
            s["skills"] = {r.choice(sorted(owned)): 1}
        shifts.append(s)
    p = {"kind": "roster", "shifts": shifts, "people": people, "goal": ["requests"]}
    rules = {}
    if r.random() < 0.5:
        rules["min_rest_hours"] = r.choice([8, 11])
    if r.random() < 0.3:
        rules["max_days_in_row"] = r.choice([1, 2])
    if r.random() < 0.3:
        rules["max_shifts_per_day"] = 1
    if rules:
        p["rules"] = rules
    names = [q["id"] for q in people]
    if r.random() < 0.2:
        p["apart"] = [r.sample(names, 2)]
    elif r.random() < 0.2:
        p["together"] = [r.sample(names, 2)]
    if r.random() < 0.2:
        p["fixed"] = [{"person": r.choice(names), "shift": r.choice(shifts)["id"]}]

    def plans():
        subsets = [list(c) for n in range(len(names) + 1) for c in itertools.combinations(names, n)]
        for combo in itertools.product(subsets, repeat=len(shifts)):
            yield {"assignments": {s["id"]: list(c) for s, c in zip(shifts, combo)}}

    return p, plans, lambda i: i.get("preferred_shifts_given", 0) - i.get("avoided_shifts_given", 0)


def route(r: random.Random):
    spots = [f"L{i}" for i in range(5)]
    mins = {a: {b: r.randint(5, 40) for b in spots if b != a} for a in spots}
    vehicles = [{"id": f"v{i}", "start": "08:00", "end": r.choice(["09:30", "11:00", "12:00"])}
                for i in range(r.randint(1, 2))]
    for v in vehicles:
        if r.random() < 0.4:
            v["capacity"] = r.choice([2, 3, 4])
        if r.random() < 0.3:
            v["skills"] = ["cold"]
        if r.random() < 0.2:
            v["max_stops"] = r.choice([1, 2])
        if r.random() < 0.2:
            v["returns"] = False
    stops = []
    for i in range(r.randint(1, 3)):
        s = {"id": f"c{i}", "place": spots[i + 1], "minutes": r.choice([0, 5, 20]), "size": r.randint(1, 2)}
        if r.random() < 0.5:
            a = r.randint(8, 10)
            s["window"] = [f"{a:02d}:00", f"{a + r.randint(0, 1):02d}:{r.choice(['15', '45'])}"]
        if any(v.get("skills") for v in vehicles) and r.random() < 0.3:
            s["skills"] = ["cold"]
        if r.random() < 0.2:
            s["vehicle"] = r.choice(vehicles)["id"]
        if r.random() < 0.3:
            s["optional"], s["value"] = True, r.randint(1, 3)
            if r.random() < 0.4:
                s["window"] = r.choice([["06:00", "07:00"], ["13:00", "14:00"]])  # nobody works then
        stops.append(s)
    p = {"kind": "route", "depot": {"place": "L0"}, "vehicles": vehicles, "stops": stops, "travel": {"minutes": mins},
         "goal": ["travel"]}

    def plans():
        t = lambda x: int(x[:2]) * 60 + int(x[3:])  # noqa: E731
        show = lambda x: f"{x // 60:02d}:{x % 60:02d}"  # noqa: E731
        for where in itertools.product([None] + vehicles, repeat=len(stops)):
            groups = [[s for s, w in zip(stops, where) if w is v] for v in vehicles]
            for orders in itertools.product(*[list(itertools.permutations(g)) for g in groups]):
                routes = {}
                for v, seq in zip(vehicles, orders):
                    clock, at, rows = t(v["start"]), "L0", []
                    for s in seq:
                        clock += mins[at][s["place"]]
                        if s.get("window"):
                            clock = max(clock, t(s["window"][0]))
                        rows.append({"stop": s["id"], "start": show(clock)})
                        clock, at = clock + s["minutes"], s["place"]
                    routes[v["id"]] = rows
                yield {"routes": routes}

    return p, plans, lambda i: -i["driving_minutes"]


def schedule(r: random.Random):
    show = lambda x: f"{x // 60:02d}:{x % 60:02d}"  # noqa: E731
    step = 10
    res = [{"id": "m", "capacity": r.choice([1, 1, 2])}, {"id": "n"}]
    if r.random() < 0.4:
        a = r.randint(0, 4)
        res[0]["blocked"] = [[show(a * step), show((a + r.randint(1, 2)) * step)]]
    tasks = []
    for i in range(r.randint(2, 3)):
        t = {"id": f"t{i}", "minutes": step * r.randint(1, 3)}
        x = r.random()
        if x < 0.4:
            t["uses"] = ["m"]
        elif x < 0.7:
            t["one_of"] = ["m", "n"]
        if i and r.random() < 0.4:
            a = {"task": f"t{r.randrange(i)}", "gap": r.choice([0, step])}
            if r.random() < 0.4:
                a["max_gap"] = a["gap"] + r.choice([0, step])
            t["after"] = [a]
        if r.random() < 0.3:
            t["deadline"] = show(step * r.randint(2, 6))
        if r.random() < 0.2:
            t["earliest"] = show(step * r.randint(1, 3))
        if r.random() < 0.15:
            t["at"] = show(step * r.randint(0, 3))
        tasks.append(t)
    slots = 7
    p = {"kind": "schedule", "start": "00:00", "deadline": show(slots * step), "resources": res, "tasks": tasks,
         "goal": ["finish"]}

    def plans():
        opts = [[(s, o) for s in range(slots) for o in (t.get("one_of") or [None])] for t in tasks]
        for combo in itertools.product(*opts):
            yield {"tasks": {t["id"]: {"start": show(s * step), "on": [o] if o else []} for t, (s, o) in zip(tasks, combo)}}

    return p, plans, lambda i: -int(i["finishes"][:2]) * 60 - int(i["finishes"][3:])


def assign(r: random.Random):
    groups = [{"id": f"g{i}", "capacity": r.choice([1, 2, 2.5, 3, 1.5001])} for i in range(r.randint(2, 3))]
    names = [f"i{k}" for k in range(r.randint(2, 4))]
    items = []
    for n in names:
        it = {"id": n, "tags": r.sample(["x", "y"], r.randint(0, 2))}
        if r.random() < 0.3:
            it["size"] = r.choice([0.5, 1.5, 2, 0.50005, 0.750005])
        if r.random() < 0.25:
            it["not"] = [r.choice(groups)["id"]]
        if r.random() < 0.2:
            it["only"] = [r.choice(groups)["id"]]
        if r.random() < 0.5:
            it["scores"] = {r.choice(groups)["id"]: r.choice([1, 2, -1, 0.5, 1.0004])}
        if r.random() < 0.2:
            it["optional"] = True
        items.append(it)
    have = {t for it in items for t in it["tags"]}
    for g in groups:
        if r.random() < 0.2:
            g["min"] = 2
        if have and r.random() < 0.3:
            g["tags"] = {r.choice(sorted(have)): r.choice([{"min": 1}, {"max": 1}, {"max": 0}])}
    p = {"kind": "assign", "groups": groups, "items": items, "goal": ["score"]}
    if r.random() < 0.3:
        p["together"] = [r.sample(names, 2)]
    if r.random() < 0.3:
        p["apart"] = [r.sample(names, 2)]

    def plans():
        for combo in itertools.product([None] + [g["id"] for g in groups], repeat=len(items)):
            yield {"assignments": {n: g for n, g in zip(names, combo) if g}}

    return p, plans, lambda i: i.get("score", 0)


def select(r: random.Random):
    names = [f"o{k}" for k in range(r.randint(3, 6))]
    opts = []
    for n in names:
        o = {"id": n, "value": r.choice([1, 1.0004, 2, 3.5, 5]), "uses": {"usd": r.choice([1, 2.25, 4, 1.0833, 1e-6]), "hrs": r.randint(0, 3)}}
        if r.random() < 0.4:
            o["group"] = r.choice(["a", "b"])
        if r.random() < 0.25:
            o["must"] = True
        if r.random() < 0.2:
            o["requires"] = [r.choice([m for m in names if m != n])]
        if r.random() < 0.2:
            o["excludes"] = [r.choice([m for m in names if m != n])]
        opts.append(o)
    p = {"kind": "select", "limits": {"usd": r.choice([3, 3.0833, 6.5, 9]), "hrs": r.randint(2, 6)}, "options": opts,
         "goal": ["value"]}
    gs = sorted({o["group"] for o in opts if "group" in o})
    if gs and r.random() < 0.5:
        p["groups"] = {r.choice(gs): r.choice([{"max": 1}, {"min": 1}, {"min": 2}])}
    if r.random() < 0.3:
        p["pick"] = r.choice([{"min": 2}, {"max": 2}, {"min": 3}])

    def plans():
        for n in range(len(names) + 1):
            for c in itertools.combinations(names, n):
                yield {"picked": list(c)}

    return p, plans, lambda i: i["value"]


GEN = {"roster": roster, "route": route, "schedule": schedule, "assign": assign, "select": select}
assert set(GEN) == set(KINDS)


def make(kind: str, seed: int):
    return GEN[kind](random.Random(f"{kind}{seed}"))
