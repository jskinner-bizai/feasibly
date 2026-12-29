"""How big can problems get? Run: python bench/sizes.py"""

import random

from feasibly import solve


def roster(people: int, days: int, seed: int = 1) -> dict:
    r = random.Random(seed)
    last = f"2027-02-{days:02d}"
    per = max(1, round(people * 5 / 7 / 3 * 0.8))
    names = [f"P{i:02d}" for i in range(people)]
    return {
        "kind": "roster",
        "shifts": [{"id": s, "start": a, "end": b, "dates": f"2027-02-01/{last}", "need": per, "skills": {"lead": 1} if per > 1 else {}}
                   for s, a, b in (("early", "07:00", "15:00"), ("late", "15:00", "23:00"), ("night", "23:00", "07:00"))],
        "people": [{"id": n, "skills": ["lead"] if i % 3 == 0 else [], "max_hours_per_week": 40,
                    "unavailable": [f"2027-02-{r.randint(1, days):02d}" for _ in range(2)],
                    "prefers": [r.choice(["early", "late", "night"])]} for i, n in enumerate(names)],
        "rules": {"min_rest_hours": 11, "max_days_in_row": 5},
    }


def route(stops: int, vans: int, seed: int = 1, windows: bool = True) -> dict:
    r = random.Random(seed)
    out = []
    for i in range(stops):
        s = {"id": f"S{i:02d}", "lat": 42.33 + r.random() * 0.25, "lng": -83.25 + r.random() * 0.3, "minutes": 8,
             "size": r.randint(1, 4)}
        if windows and r.random() < 0.4:
            h = r.randint(8, 14)
            s["window"] = [f"{h:02d}:00", f"{h + 2:02d}:00"]
        out.append(s)
    return {"kind": "route", "depot": {"lat": 42.46, "lng": -83.13}, "stops": out,
            "vehicles": [{"id": f"van{k}", "start": "08:00", "end": "17:00", "capacity": 40} for k in range(vans)]}


def schedule(jobs: int, machines: int, seed: int = 1) -> dict:
    r = random.Random(seed)
    tasks = []
    for j in range(jobs):
        for k, mc in enumerate(r.sample(range(machines), machines)):
            tasks.append({"id": f"j{j}.{k}", "minutes": r.randint(5, 60), "uses": [f"m{mc}"],
                          "after": [f"j{j}.{k - 1}"] if k else []})
    return {"kind": "schedule", "start": "00:00", "resources": [{"id": f"m{i}"} for i in range(machines)], "tasks": tasks}


def assign(items: int, groups: int, seed: int = 1) -> dict:
    r = random.Random(seed)
    names = [f"i{k}" for k in range(items)]
    return {"kind": "assign", "groups": [{"id": f"g{k}", "capacity": -(-items // groups) + 1} for k in range(groups)],
            "items": [{"id": n, "scores": {f"g{r.randrange(groups)}": r.randint(1, 5)}} for n in names],
            "apart": [r.sample(names, 2) for _ in range(items // 4)]}


CASES = [
    ("roster 10 people x 7 days", roster(10, 7)), ("roster 30 people x 14 days", roster(30, 14)),
    ("roster 50 people x 28 days", roster(50, 28)),
    ("route 10 stops, 2 vans", route(10, 2)), ("route 20 stops, 3 vans", route(20, 3)),
    ("route 40 stops, 4 vans", route(40, 4)), ("route 60 stops, 5 vans", route(60, 5)),
    ("route 80 stops, 6 vans", route(80, 6)),
    ("schedule 6 jobs x 6 machines", schedule(6, 6)), ("schedule 10 jobs x 10 machines", schedule(10, 10)),
    ("assign 60 items to 8 groups", assign(60, 8)), ("assign 200 items to 20 groups", assign(200, 20)),
]

if __name__ == "__main__":
    for name, p in CASES:
        res = solve(p, time_limit=10)
        proven = ", ".join(f"{g['goal']}{'' if g['proven'] else '?'}" for g in res.get("goals", []))
        extra = f"driving {res['info']['driving_minutes']}" if p["kind"] == "route" and "info" in res else ""
        print(f"{name:34} {res['status']:10} {res['seconds']:6.2f}s  {proven}  {extra}", flush=True)
