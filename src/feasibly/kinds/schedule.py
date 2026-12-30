"""Task schedules: when each task runs and what it runs on."""

from __future__ import annotations

from types import SimpleNamespace as NS

from ..model import Model, Rule
from ..patch import drop, put
from ..spec import F, Problems, cost_fits, dec, last_time, parse_time, scale, show_time, up
from .base import Built, ids, join, known, plural, small_enough, top

NAME = "schedule"
BLURB = "When each task runs and on what: dependencies, shared resources, deadlines."
BEND = ("deadline", "earliest", "capacity", "blocked", "at", "start")
NEVER = ("after", "horizon")
GOALS = ("finish", "early", "cost")
YEAR = 366 * 1440

FIELDS = top({
    "start": F("time", "nothing starts before this", req=True),
    "deadline": F("time", "everything is done by this"),
    "resources": F("list", "people, rooms, machines", default=list, of=F("obj", fields={
        "id": F("str", req=True),
        "capacity": F("int", "how much can run at once", default=1, lo=1),
        "blocked": F("list", "[from, to] windows when it cannot be used", default=list,
                     of=F("list", of=F("time"), size=2)),
        "rate": F("num", "cost per unit per hour in use, for the cost goal", lo=0, exact=True),
    })),
    "tasks": F("list", req=True, of=F("obj", fields={
        "id": F("str", req=True),
        "minutes": F("int", req=True, lo=1, hi=YEAR),
        "uses": F("any", "resources it needs: ['oven'] or {oven: 1}", default=list,
                  alts=[F("list", of=F("str")), F("map", of=F("int", lo=1))]),
        "one_of": F("list", "pick exactly one of these resources, using 1 unit", of=F("str")),
        "after": F("list", "tasks that must finish first: 'mix' or {task: 'mix', gap: 30}", default=list,
                   of=F("any", alts=[F("str"), F("obj", fields={
                       "task": F("str", req=True), "gap": F("int", "minutes to wait after it", default=0, lo=0, hi=YEAR),
                       "max_gap": F("int", "start within this many minutes of it", lo=0, hi=YEAR)})])),
        "earliest": F("time"), "deadline": F("time"),
        "at": F("time", "must start exactly then"),
    })),
}, NAME, GOALS, ["finish", "early"], BEND, NEVER)

EXAMPLE = {
    "kind": "schedule",
    "start": "06:00", "deadline": "10:00",
    "resources": [{"id": "oven", "capacity": 2, "blocked": [["07:00", "07:15"]]}, {"id": "Mia"}, {"id": "Lou"}],
    "tasks": [
        {"id": "mix bread", "minutes": 30, "one_of": ["Mia", "Lou"]},
        {"id": "proof bread", "minutes": 60, "after": ["mix bread"]},
        {"id": "bake bread", "minutes": 45, "uses": ["oven"], "after": [{"task": "proof bread", "max_gap": 20}]},
        {"id": "mix cookies", "minutes": 20, "one_of": ["Mia", "Lou"]},
        {"id": "bake cookies", "minutes": 25, "uses": ["oven"], "after": ["mix cookies"]},
        {"id": "pack", "minutes": 20, "one_of": ["Mia"], "after": ["bake bread", "bake cookies"], "deadline": "09:30"},
    ],
}


def prepare(raw: dict, c: dict, errs: Problems) -> NS:
    rid, tid = ids(c["resources"], "/resources", errs), ids(c["tasks"], "/tasks", errs)
    style, t0 = parse_time(c["start"])

    def tm(v, path):
        if v is None:
            return None
        s, x = parse_time(v)
        if s != style:
            errs.add(path, "mixes HH:MM with full dates", "use the same style as `start`")
        return x

    end = tm(c["deadline"], "/deadline")
    if end is not None and end <= t0:
        errs.add("/deadline", "deadline is not after start")
    R = []
    for i, r in enumerate(c["resources"]):
        blocks = []
        for k, (a, b) in enumerate(r["blocked"]):
            a, b = tm(a, f"/resources/{i}/blocked/{k}/0"), tm(b, f"/resources/{i}/blocked/{k}/1")
            if b <= a:
                errs.add(f"/resources/{i}/blocked/{k}", "window ends before it starts")
            blocks.append((k, a, b))
        R.append(NS(id=r["id"], i=i, cap=r["capacity"], blocks=blocks, rate=r["rate"] or 0))
    T = []
    for i, t in enumerate(c["tasks"]):
        at = f"/tasks/{i}"
        uses = t["uses"] if isinstance(t["uses"], dict) else {u: 1 for u in t["uses"]}
        good = {}
        for u, n in uses.items():
            if known(u, rid, f"{at}/uses", "resource", errs):
                good[rid[u]] = n
                if n > R[rid[u]].cap:
                    errs.add(f"{at}/uses", f"{t['id']!r} needs {n} of {u!r} but its capacity is {R[rid[u]].cap}")
        opts = [rid[u] for k, u in enumerate(t["one_of"] or []) if known(u, rid, f"{at}/one_of/{k}", "resource", errs)]
        opts = list(dict.fromkeys(opts))
        if t["one_of"] is not None and not t["one_of"]:
            errs.add(f"{at}/one_of", "is empty")
        if set(opts) & set(good):
            errs.add(f"{at}/one_of", "lists a resource that `uses` already takes")
        T.append(NS(id=t["id"], i=i, mins=t["minutes"], uses=good, opts=opts, after=[],
                    earliest=tm(t["earliest"], at + "/earliest"), deadline=tm(t["deadline"], at + "/deadline"),
                    at=tm(t["at"], at + "/at")))
    for i, t in enumerate(c["tasks"]):
        for k, a in enumerate(t["after"]):
            a = a if isinstance(a, dict) else {"task": a, "gap": 0, "max_gap": None}
            path = f"/tasks/{i}/after/{k}"
            if a.get("task") == t["id"]:
                errs.add(path, "a task cannot come after itself")
            elif known(a.get("task"), tid, path, "task", errs):
                T[i].after.append((k, tid[a["task"]], a["gap"], a["max_gap"]))
    cost_fits([(R[r].rate, t.mins) for t in T for r in t.opts], "/resources", errs)
    small_enough(len(T), 2000, "/tasks", f"{len(T)} tasks", errs)
    ring = _cycle(T)
    if ring:
        errs.add("/tasks", "these tasks wait for each other in a circle: " + " > ".join(ring))
    return NS(raw=raw, R=R, T=T, rid=rid, tid=tid, style=style, t0=t0, end=end, goal=c["goal"], bend=c["may_bend"])


def _cycle(T) -> list[str] | None:
    """One circle of tasks that wait for each other, or None. No recursion, so long chains are fine."""
    done: set[int] = set()
    for first in range(len(T)):
        trail, at = [first], {first: 0}
        nexts = [iter(T[first].after)]
        while trail and first not in done:
            step = next(nexts[-1], None)
            if step is None:
                i = trail.pop()
                nexts.pop()
                del at[i]
                done.add(i)
            elif step[1] in at:
                return [T[j].id for j in reversed(trail[at[step[1]]:] + [step[1]])]
            elif step[1] not in done:
                at[step[1]] = len(trail)
                trail.append(step[1])
                nexts.append(iter(T[step[1]].after))
    return None


def _too_late(p: NS) -> str:
    end = show_time(last_time(p.style), p.style)
    return f"HH:MM times stop at {end}; use full dates for longer plans" if p.style == "clock" else f"dates stop at {end}"


def build(mo: Model, p: NS) -> Built:
    m, raw = mo.m, p.raw
    show = lambda x: show_time(x, p.style)  # noqa: E731
    given = [x for t in p.T for x in (t.earliest, t.at, t.deadline) if x is not None]
    if getattr(p, "keep", None):
        # An earlier plan may sit later than anything the problem mentions. It has to stay reachable.
        times = [parse_time(row["start"]) for t, row in p.keep["tasks"].items() if t in p.tid]
        given += [x for style, x in times if style == p.style and x > p.t0]
    late = max([p.t0] + [b for r in p.R for _, _, b in r.blocks] + given)
    hi = late + sum(t.mins + max([g for _, _, g, _ in t.after], default=0) for t in p.T)
    lo = p.t0
    last = last_time(p.style)
    if mo.relax:
        lo = min([p.t0] + [t.at for t in p.T if t.at is not None] + [t.deadline - t.mins for t in p.T if t.deadline is not None]) - 1440
        lo = max(0, lo) if p.style == "clock" else lo
    s = [mo.num(lo, hi, "s") for _ in p.T]
    e = [x + t.mins for x, t in zip(s, p.T)]
    if mo.relax and p.t0 > lo:
        early = mo.give(Rule("start", f"nothing starts before {show(p.t0)}", 15000, 50, lambda a: (
            f"Start at {show(p.t0 - a)} instead of {show(p.t0)}", [put(raw, "/start", show(p.t0 - a))])), p.t0 - lo)
        for x in s:
            m.add(x >= p.t0 - early)
    if hi > last:
        over = mo.give(Rule("horizon", _too_late(p), 90000), hi)
        for x in e:
            m.add(x <= last + over)
    pick = {(i, r): mo.flag("pick") for i, t in enumerate(p.T) for r in t.opts}
    span = hi - lo
    demand: dict[int, list] = {k: [] for k in range(len(p.R))}
    for i, t in enumerate(p.T):
        at = f"/tasks/{t.i}"
        if t.opts:
            m.add_exactly_one(pick[i, r] for r in t.opts)
        for r, n in t.uses.items():
            demand[r].append((m.new_fixed_size_interval_var(s[i], t.mins, f"u{i}_{r}"), n, i, None))
        for r in t.opts:
            demand[r].append((m.new_optional_fixed_size_interval_var(s[i], t.mins, pick[i, r], f"o{i}_{r}"), 1, i, pick[i, r]))
        if t.earliest is not None:
            m.add(s[i] >= t.earliest - mo.give(Rule(
                "earliest", f"{t.id} cannot start before {show(t.earliest)}", 12000, 50, lambda a, t=t, at=at: (
                    f"Let {t.id} start at {show(t.earliest - a)} instead of {show(t.earliest)}",
                    [put(raw, at + "/earliest", show(t.earliest - a))]), step=5), max(5, t.earliest - lo)))
        if t.deadline is not None:
            m.add(e[i] <= t.deadline + mo.give(Rule(
                "deadline", f"{t.id} must finish by {show(t.deadline)}", 10000, 50, lambda a, t=t, at=at: (
                    f"Let {t.id} finish at {show(min(last, t.deadline + a))} instead of {show(t.deadline)}",
                    [put(raw, at + "/deadline", show(min(last, t.deadline + a)))]), step=5), span))
        if t.at is not None:
            off = mo.give(Rule("at", f"{t.id} must start at {show(t.at)}", 18000, 0, lambda _, t=t, at=at: (
                f"Let {t.id} start at a time other than {show(t.at)}", [drop(at + "/at")])), span)
            m.add(s[i] <= t.at + off)
            m.add(s[i] >= t.at - off)
        for k, j, gap, most in t.after:
            wait = f" plus {plural(gap, 'minute')}" if gap else ""
            m.add(s[i] >= e[j] + gap - mo.give(Rule(
                "after", f"{t.id} waits for {p.T[j].id}{wait}", 60000, 50, lambda _, t=t, j=j, k=k, at=at: (
                    f"Let {t.id} start without waiting for {p.T[j].id}", [drop(f"{at}/after/{k}")])), span))
            if most is not None:
                m.add(s[i] <= e[j] + most + mo.give(Rule(
                    "after", f"{t.id} starts within {plural(most, 'minute')} of {p.T[j].id} finishing", 40000, 50,
                    lambda a, t=t, j=j, k=k, at=at, most=most: (
                        f"Allow {most + a} minutes between {p.T[j].id} and {t.id} instead of {most}",
                        [put(raw, f"{at}/after/{k}/max_gap", most + a)]), step=5), span))
    if p.end is not None:
        slack = mo.give(Rule("deadline", f"everything must finish by {show(p.end)}", 10000, 50, lambda a: (
            f"Finish at {show(min(last, p.end + a))} instead of {show(p.end)}",
            [put(raw, "/deadline", show(min(last, p.end + a)))]), step=5), span)
        for x in e:
            m.add(x <= p.end + slack)
    for k, r in enumerate(p.R):
        rows = demand[k]
        if not rows:
            continue
        total = sum(n for _, n, _, _ in rows)
        if total > r.cap:
            m.add_cumulative([iv for iv, *_ in rows], [n for _, n, _, _ in rows], r.cap + mo.give(Rule(
                "capacity", f"{r.id} handles {plural(r.cap, 'thing')} at a time" if r.cap > 1 else
                f"{r.id} does one thing at a time", 20000, 5000, lambda a, r=r: (
                    f"Get {plural(a, 'more')} {r.id} ({r.cap + a} at once instead of {r.cap})".replace("mores", "more"),
                    [put(raw, f"/resources/{r.i}/capacity", r.cap + a)])), total - r.cap))
        for b, since, until in r.blocks:
            bent = mo.give(Rule("blocked", f"{r.id} is not available {show(since)} to {show(until)}", 16000, 0,
                                lambda _, r=r, b=b, since=since, until=until: (
                f"Make {r.id} available {show(since)} to {show(until)}", [drop(f"/resources/{r.i}/blocked/{b}")])), 1)
            for _, _, i, lit in rows:
                before, after = mo.flag("before"), mo.flag("after")
                m.add(e[i] <= since).only_enforce_if(before)
                m.add(s[i] >= until).only_enforce_if(after)
                m.add(before + after + (1 - lit if lit is not None else 0) + bent >= 1)
    goals = {}
    if p.T:
        done = mo.num(lo, hi + max(t.mins for t in p.T), "done")
        m.add_max_equality(done, e)
        goals = {"finish": (done - p.t0, "min"), "early": (sum(s) - p.t0 * len(s), "min")}
    if any(r.rate for r in p.R):
        # What a task always uses costs the same in every plan, so only the choices matter here.
        f = scale([p.R[r].rate for _, r in pick])
        goals["cost"] = (sum(lit * up(p.R[r].rate, f) * p.T[i].mins for (i, r), lit in pick.items()), "min")

    def distance(prev):
        """A task has changed when its start or its resources differ. Then: how many minutes things moved."""
        changed, moves = [], []
        for name, row in prev["tasks"].items():
            at, i = parse_time(row["start"]), p.tid.get(name)
            if i is None or at[0] != p.style:
                continue
            t, was = p.T[i], None if row["on"] is None else set(row["on"])
            moved, d = mo.flag("changed"), mo.num(0, abs(at[1] - p.t0) + span, "moved")
            m.add(d >= s[i] - at[1])
            m.add(d >= at[1] - s[i])
            m.add(d == 0).only_enforce_if(~moved)
            if was is not None:
                fixed, free = {p.R[r].id for r in t.uses}, {p.R[r].id for r in t.opts}
                if not fixed <= was or not was <= fixed | free or len(was - fixed) != bool(t.opts):
                    m.add(moved == 1)
                for r in t.opts:
                    m.add_implication(~pick[i, r] if p.R[r].id in was else pick[i, r], moved)
            changed.append(moved)
            moves.append(d)
        return [("fewest changes", sum(changed)), ("smallest moves", sum(moves))] if changed else []

    return Built(NS(s=s, pick=pick), goals, distance)


def extract(value, b: Built, p: NS) -> dict:
    out = {}
    for i, t in enumerate(p.T):
        st = value(b.vars.s[i])
        on = [p.R[r].id for r in t.uses] + [p.R[r].id for r in t.opts if value(b.vars.pick[i, r])]
        out[t.id] = {"start": show_time(st, p.style), "end": show_time(st + t.mins, p.style), "on": on}
    return {"tasks": dict(sorted(out.items(), key=lambda kv: kv[1]["start"]))}


PLAN = F("obj", fields={"tasks": F("map", req=True, of=F("obj", fields={
    "start": F("time", req=True), "end": F("time"), "on": F("list", "leave out when unknown", of=F("str"))}))})


def check(p: NS, plan: dict) -> tuple[list[dict], dict]:
    bad: list[dict] = []

    def no(rule, text):
        bad.append({"rule": rule, "text": text})

    show = lambda x: show_time(x, p.style)  # noqa: E731
    st: dict[int, int] = {}
    on: dict[int, list[int]] = {}
    for tid, row in plan["tasks"].items():
        if tid not in p.tid:
            no("unknown", f"no task called {tid!r}")
            continue
        i, (style, at) = p.tid[tid], parse_time(row["start"])
        if style != p.style:
            no("unknown", f"{tid}: time style does not match the problem")
            continue
        st[i] = at
        if row.get("end") and parse_time(row["end"]) != (style, at + p.T[i].mins):
            no("minutes", f"{tid} takes {p.T[i].mins} minutes, so it ends at {show(at + p.T[i].mins)}, not {row['end']}")
        named = []
        for r in row.get("on") or []:
            if r in p.rid:
                named.append(p.rid[r])
            else:
                no("unknown", f"{tid} is on {r!r}, which is not a resource")
        t = p.T[i]
        chosen = [r for r in named if r in t.opts]
        if t.opts and len(chosen) != 1:
            no("choice", f"{tid} needs exactly one of {join(p.R[r].id for r in t.opts)}")
        for r in named:
            if r not in t.opts and r not in t.uses:
                no("choice", f"{tid} cannot run on {p.R[r].id}")
        on[i] = list(t.uses) + chosen[:1]
    for i, t in enumerate(p.T):
        if i not in st:
            no("missing", f"{t.id} is not scheduled")
            continue
        a, b = st[i], st[i] + t.mins
        if b > last_time(p.style):
            no("horizon", f"{t.id} ends too late: {_too_late(p)}")
        if a < p.t0:
            no("start", f"{t.id} starts at {show(a)}, before {show(p.t0)}")
        if p.end is not None and b > p.end:
            no("deadline", f"{t.id} finishes at {show(b)}, after {show(p.end)}")
        if t.earliest is not None and a < t.earliest:
            no("earliest", f"{t.id} starts at {show(a)}, before {show(t.earliest)}")
        if t.deadline is not None and b > t.deadline:
            no("deadline", f"{t.id} finishes at {show(b)}, after {show(t.deadline)}")
        if t.at is not None and a != t.at:
            no("at", f"{t.id} starts at {show(a)}, not {show(t.at)}")
        for _, j, gap, most in t.after:
            if j in st:
                free = st[j] + p.T[j].mins
                if a < free + gap:
                    no("after", f"{t.id} starts at {show(a)} but has to wait for {p.T[j].id} until {show(free + gap)}")
                if most is not None and a > free + most:
                    no("after", f"{t.id} starts {a - free} minutes after {p.T[j].id}, more than {most}")
    busy, cost = {}, dec(0)
    for k, r in enumerate(p.R):
        rows = [(st[i], st[i] + p.T[i].mins, p.T[i].uses.get(k, 1), i) for i in on if k in on[i]]
        busy[r.id] = sum((b - a) * n for a, b, n, _ in rows)
        cost += busy[r.id] * dec(r.rate) / 60
        for a, _, _, i in rows:
            live = [(x, n) for lo, up, n, x in rows if lo <= a < up]
            if sum(n for _, n in live) > r.cap:
                no("capacity", f"{r.id} is over its limit of {r.cap} at {show(a)}: {join(p.T[x].id for x, _ in live)}")
        for _, since, until in r.blocks:
            for a, b, _, i in rows:
                if a < until and since < b:
                    no("blocked", f"{p.T[i].id} uses {r.id} while it is unavailable ({show(since)} to {show(until)})")
    uniq = list({(x["rule"], x["text"]): x for x in bad}.values())
    info: dict = {"busy_minutes": busy}
    if st:
        info = {"finishes": show(max(st[i] + p.T[i].mins for i in st)), **info}
    if any(r.rate for r in p.R):
        info["cost"] = round(float(cost), 2)
    return uniq, {"info": info, "notes": []}


def changes(p: NS, old: dict, new: dict) -> list[dict]:
    out = []
    say = lambda r: f"{r['start']} on {join(r['on'])}" if r and r.get("on") else r["start"] if r else "not scheduled"  # noqa: E731
    for t in p.T:
        a, b = old["tasks"].get(t.id), new["tasks"].get(t.id)
        if a is None or b is None or a["start"] != b["start"] or (a["on"] is not None and set(a["on"]) != set(b["on"])):
            out.append({"task": t.id, "was": say(a), "now": say(b)})
    return out + [{"task": t, "was": say(r), "now": "no longer in the problem"} for t, r in old["tasks"].items() if t not in p.tid]


def table(p: NS, plan: dict) -> list[str]:
    w = max([len(t.id) for t in p.T] + [4])
    return [f"{k:<{w}}  {r['start'].replace('T', ' ')} to {r['end'][-5:]}" + (f"  {', '.join(r['on'])}" if r["on"] else "")
            for k, r in plan["tasks"].items()]
