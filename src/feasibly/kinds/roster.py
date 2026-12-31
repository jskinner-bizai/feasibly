"""Staff rosters: who works which shift."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace as NS

from ..model import Model, Rule
from ..patch import drop, put
from ..spec import F, Problems, cost_fits, day_of, dec, esc, minutes, minutes_at, nice, parse_date, parse_time, scale, show_time, up, whole
from .base import Built, ids, join, known, plural, small_enough, top

NAME = "roster"
BLURB = "Who works which shift: availability, skills, hours, rest, fairness."
BEND = ("need", "max_hours", "min_hours", "unavailable", "max_shifts_per_day", "together", "apart", "fixed")
NEVER = ("skill", "rest", "overlap", "max_days_in_row")
GOALS = ("requests", "fair", "cost")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

_when = "shift id, date, 'date/date' range, weekday such as 'sat', or {start, end}"
_skills = F("map", "at least this many people with each skill", of=F("int", lo=0))

FIELDS = top({
    "shifts": F("list", req=True, of=F("obj", fields={
        "id": F("str", req=True),
        "start": F("time", "ISO time, or HH:MM when `dates` is given", req=True),
        "end": F("time", "an HH:MM end at or before the start means the next day", req=True),
        "need": F("int", "people on the shift: exactly this many, unless `max` is higher", default=1, lo=0, hi=10000),
        "max": F("int", "allow up to this many", lo=0),
        "skills": _skills,
        "dates": F("any", "repeat this shift: a list of dates or 'first/last'. Ids become id@date",
                   alts=[F("str"), F("list", of=F("date"))]),
        "on": F("list", "keep only these weekdays of `dates`", of=F("str", enum=DAYS)),
        "overrides": F("map", "changes on one date, keyed by date. Fields left out keep the shift's value", of=F("obj", fields={
            "need": F("int", lo=0), "max": F("int", lo=0), "skills": _skills,
            "closed": F("bool", "drop the shift on this date")})),
    })),
    "people": F("list", req=True, of=F("obj", fields={
        "id": F("str", req=True),
        "skills": F("list", of=F("str"), default=list),
        "max_hours": F("num", "over the whole roster", lo=0),
        "max_hours_per_week": F("num", "Monday to Sunday. A shift over midnight on Sunday counts in both weeks", lo=0, hi=168),
        "min_hours": F("num", "over the whole roster", lo=0),
        "unavailable": F("list", _when + ". A day also blocks a shift that runs into it",
                         of=F("any"), default=list),
        "prefers": F("list", _when, of=F("any"), default=list),
        "avoids": F("list", _when, of=F("any"), default=list),
        "rate": F("num", "pay per hour, used by the cost goal", lo=0, exact=True),
    })),
    "rules": F("obj", fields={
        "min_rest_hours": F("num", "between the end of one shift and the start of the next", default=0, lo=0),
        "max_days_in_row": F("int", "a shift counts on the day it starts", lo=1),
        "max_shifts_per_day": F("int", "a shift counts on the day it starts", lo=1),
    }, default=lambda: {"min_rest_hours": 0, "max_days_in_row": None, "max_shifts_per_day": None}),
    "fixed": F("list", "assignments already promised", default=list, of=F("obj", fields={
        "person": F("str", req=True), "shift": F("str", req=True)})),
    "together": F("list", "these people only work a shift together", default=list, of=F("list", of=F("str"))),
    "apart": F("list", "these people never share a shift", default=list, of=F("list", of=F("str"))),
}, NAME, GOALS, ["requests", "fair"], BEND, NEVER)

EXAMPLE = {
    "kind": "roster",
    "shifts": [
        {"id": "open", "start": "07:00", "end": "15:00", "dates": "2027-01-04/2027-01-10", "need": 1,
         "skills": {"keys": 1}},
        {"id": "close", "start": "14:00", "end": "22:00", "dates": "2027-01-04/2027-01-10", "need": 1,
         "overrides": {"2027-01-09": {"need": 2}}},
    ],
    "people": [
        {"id": "Ana", "skills": ["keys"], "max_hours": 40, "unavailable": ["sun"], "prefers": ["open"]},
        {"id": "Ben", "skills": ["keys"], "max_hours": 40, "unavailable": ["2027-01-06"]},
        {"id": "Cal", "max_hours": 32, "avoids": ["sat"]},
        {"id": "Dee", "max_hours": 24},
    ],
    "rules": {"min_rest_hours": 11, "max_days_in_row": 5},
}


def _dates(v, path: str, errs: Problems) -> list[dt.date]:
    if isinstance(v, list):
        return [d for d in map(parse_date, v) if d]
    a, _, b = v.partition("/")
    first, last = parse_date(a), parse_date(b or a)
    if not first or not last or last < first:
        errs.add(path, f"cannot read {v!r} as dates", "use '2027-01-04/2027-01-10' or a list of dates")
        return []
    if (last - first).days > 370:
        errs.add(path, "more than a year of dates", "solve a few weeks at a time")
        return []
    return [first + dt.timedelta(days=i) for i in range((last - first).days + 1)]


def prepare(raw: dict, c: dict, errs: Problems) -> NS:
    tmpl = ids(c["shifts"], "/shifts", errs)
    who = ids(c["people"], "/people", errs)
    shifts: list[NS] = []
    for i, s in enumerate(c["shifts"]):
        at = f"/shifts/{i}"
        a, b = parse_time(s["start"]), parse_time(s["end"])
        rows = []
        if s["dates"] is not None:
            if a[0] != "clock" or b[0] != "clock":
                errs.add(at, "with `dates`, start and end must be HH:MM")
                continue
            if a[1] >= 1440:
                errs.add(at + "/start", "with `dates`, start must be before 24:00", "move the date on by a day instead")
                continue
            days = _dates(s["dates"], at + "/dates", errs)
            for d in sorted({d for d in days if days.count(d) > 1}):
                errs.add(at + "/dates", f"lists {d} twice")
            for d in dict.fromkeys(days):
                if s["on"] and DAYS[d.weekday()] not in s["on"]:
                    continue
                iso, o = d.isoformat(), (s["overrides"] or {}).get(d.isoformat()) or {}
                if o.get("closed"):
                    continue
                end = b[1] if b[1] > a[1] else b[1] + 1440
                need = o["need"] if o.get("need") is not None else s["need"]
                cap = o["max"] if o.get("max") is not None else s["max"] if s["max"] is not None else None
                rows.append(NS(id=f"{s['id']}@{iso}", t=s["id"], i=i, date=iso, start=minutes_at(d, a[1]),
                               end=minutes_at(d, end), need=need, cap=cap,
                               skills=o["skills"] if o.get("skills") is not None else s["skills"] or {}))
            for k in s["overrides"] or {}:
                if parse_date(k) is None:
                    errs.add(f"{at}/overrides/{esc(k)}", "override keys must be dates")
                elif parse_date(k) not in days:
                    errs.add(f"{at}/overrides/{esc(k)}", f"shift {s['id']!r} does not run on {k}")
        else:
            if a[0] != "date" or b[0] != "date":
                errs.add(at, "start and end need a date as well as a time",
                         "use '2027-01-04T07:00', or add `dates` to repeat an HH:MM shift")
                continue
            for f in ("overrides", "on"):
                if s[f]:
                    errs.add(f"{at}/{f}", f"`{f}` only works with `dates`", "change the shift itself instead")
            if b[1] <= a[1]:
                errs.add(at, f"shift {s['id']!r} ends before it starts")
                continue
            rows.append(NS(id=s["id"], t=s["id"], i=i, date=None, start=a[1], end=b[1], need=s["need"],
                           cap=s["max"], skills=s["skills"] or {}))
        for r in rows:
            r.mins = r.end - r.start
            r.weeks = _by_week(r.start, r.end)
            r.cap = r.need if r.cap is None else r.cap
            if r.cap < r.need:
                errs.add(at, f"{r.id}: max {r.cap} is below need {r.need}")
            for k, n in r.skills.items():
                if n > r.cap:
                    errs.add(at + "/skills", f"{r.id}: wants {n} with skill {k!r} but at most {r.cap} people")
        shifts += rows
    small_enough(len(c["people"]) * len(shifts), 40_000, "/shifts", f"{len(shifts)} shifts for {len(c['people'])} people", errs)
    known_skills = {k for p in c["people"] for k in p["skills"]}
    for i, s in enumerate(c["shifts"]):
        for k in s["skills"] or {}:
            if k not in known_skills:
                known(k, known_skills, f"/shifts/{i}/skills/{esc(k)}", "person with the skill", errs)
    by_id: dict[str, int] = {}
    for j, s in enumerate(shifts):
        if s.id in by_id:
            errs.add(f"/shifts/{s.i}/id", f"two shifts end up with the id {s.id!r}")
        by_id[s.id] = j

    def hits(e, path: str, touch: bool) -> list[int]:
        """Shift indexes an availability or preference entry covers."""
        if isinstance(e, dict):
            a, b = parse_time(e.get("start")), parse_time(e.get("end"))
            if set(e) != {"start", "end"} or not a or not b or a[0] != "date" or b[0] != "date" or b[1] <= a[1]:
                errs.add(path, "a window needs ISO `start` and `end`, start first")
                return []
            return [j for j, s in enumerate(shifts) if s.start < b[1] and a[1] < s.end]
        if isinstance(e, str):
            named = [n for n, name in enumerate(_NAMES) if len(e) >= 3 and name.startswith(e.lower())]
            if (named or parse_date(e)) and (e in by_id or e in tmpl):
                errs.add(path, f"{e!r} is both a {'weekday' if named else 'date'} and a shift", "rename the shift")
                return []
            if e in by_id:
                return [by_id[e]]
            if e in tmpl:
                return [j for j, s in enumerate(shifts) if s.t == e]
            days = None
            if named:
                want = named[0]
                days = lambda d: d.weekday() == want  # noqa: E731
            elif parse_date(e.split("/")[0]):
                span = set(_dates(e, path, errs))
                days = lambda d: d in span  # noqa: E731
            if days:
                return [j for j, s in enumerate(shifts) if any(map(days, _days(s) if touch else [day_of(s.start)]))]
        errs.add(path, f"cannot match {e!r} to a shift, date, weekday or window",
                 (lambda h: h and f"did you mean {h!r}?")(__import__("difflib").get_close_matches(
                     str(e), list(tmpl) + list(by_id), n=1, cutoff=0.55) or None) if isinstance(e, str) else None)
        return []

    cost_fits([(p["rate"] or 0, sum(s.mins for s in shifts)) for p in c["people"]], "/people", errs)
    people = []
    for i, p in enumerate(c["people"]):
        at = f"/people/{i}"
        people.append(NS(
            id=p["id"], i=i, skills=set(p["skills"]),
            max=None if p["max_hours"] is None else minutes(p["max_hours"]),
            week=None if p["max_hours_per_week"] is None else minutes(p["max_hours_per_week"]),
            min=None if p["min_hours"] is None else minutes(p["min_hours"], promise=True), rate=p["rate"] or 0,
            off=[(k, e, hits(e, f"{at}/unavailable/{k}", True)) for k, e in enumerate(p["unavailable"])],
            likes=sorted({j for k, e in enumerate(p["prefers"]) for j in hits(e, f"{at}/prefers/{k}", False)}),
            dislikes=sorted({j for k, e in enumerate(p["avoids"]) for j in hits(e, f"{at}/avoids/{k}", False)})))
    fixed = []
    for k, f in enumerate(c["fixed"]):
        ok = known(f["person"], who, f"/fixed/{k}/person", "person", errs)
        if known(f["shift"], by_id, f"/fixed/{k}/shift", "shift", errs) and ok:
            fixed.append((k, who[f["person"]], by_id[f["shift"]]))
    for k, names in enumerate(c["apart"]):
        if len(set(names)) < len(names):
            errs.add(f"/apart/{k}", "lists the same name twice, and nobody can be kept apart from themselves")
    groups = {}
    for g in ("together", "apart"):
        groups[g] = []
        for k, names in enumerate(c[g]):
            good = [n for j, n in enumerate(names) if known(n, who, f"/{g}/{k}/{j}", "person", errs)]
            groups[g].append((k, [who[n] for n in good]))
    r = c["rules"]
    return NS(raw=raw, shifts=shifts, people=people, who=who, by_id=by_id, fixed=fixed, groups=groups,
              rest=minutes(r["min_rest_hours"], promise=True), row=r["max_days_in_row"], per_day=r["max_shifts_per_day"],
              goal=c["goal"], bend=c["may_bend"])


def _floor2(m: int):
    """Minutes as hours with two decimals, rounded down so the result never asks for more than `m`."""
    return whole(m * 100 // 60 / 100)


def _hrs(m: int) -> str:
    return nice(round(m / 60, 2)) + "h"


def _week(m: int) -> dt.date:
    d = day_of(m)
    return d - dt.timedelta(days=d.weekday())


def _days(s) -> list[dt.date]:
    """Every calendar day a shift touches."""
    first = day_of(s.start)
    return [first + dt.timedelta(days=n) for n in range((day_of(s.end - 1) - first).days + 1)]


def _by_week(start: int, end: int) -> dict[dt.date, int]:
    """Minutes of a shift that fall in each Monday-to-Sunday week."""
    out = {}
    while start < end:
        monday = _week(start)
        cut = min(end, minutes_at(monday + dt.timedelta(days=7), 0))
        out[monday] = cut - start
        start = cut
    return out


def _say(e) -> str:
    return f"{e['start']} to {e['end']}" if isinstance(e, dict) else str(e)


def _targets(p: NS) -> list[int]:
    """A fair share of the hours for each person, in proportion to how much they can work."""
    weeks = len({w for s in p.shifts for w in s.weeks}) or 1
    caps = [q.max if q.max is not None else q.week * weeks if q.week is not None else None for q in p.people]
    top_cap = max([c for c in caps if c] or [1])
    caps = [top_cap if c is None else c for c in caps]
    total = sum(s.need * s.mins for s in p.shifts)
    return [round(total * c / (sum(caps) or 1)) for c in caps]


def build(mo: Model, p: NS) -> Built:
    m, S, P = mo.m, p.shifts, p.people
    x = {(i, j): mo.flag("x") for i in range(len(P)) for j in range(len(S))}
    raw = p.raw

    def need_patch(s, fld, value):
        if s.date is None:
            return [put(raw, f"/shifts/{s.i}/{fld}", value)]
        base, src = f"/shifts/{s.i}/overrides", raw["shifts"][s.i].get("overrides")
        if not src:
            return [{"op": "add", "path": base, "value": {s.date: {fld: value}}}]
        if s.date not in src:
            return [{"op": "add", "path": f"{base}/{s.date}", "value": {fld: value}}]
        return [put(raw, f"{base}/{s.date}/{fld}", value)]

    for j, s in enumerate(S):
        got = sum(x[i, j] for i in range(len(P)))
        if s.need:
            m.add(got >= s.need - mo.give(Rule(
                "need", f"{s.id} needs {plural(s.need, 'person', 'people')}", 30000, 10000,
                lambda a, s=s: (f"Run {s.id} with {s.need - a} instead of {s.need}", need_patch(s, "need", s.need - a))),
                s.need))
        m.add(got <= s.cap + mo.give(Rule(
            "need", f"{s.id} takes at most {plural(s.cap, 'person', 'people')}", 30000, 10000,
            lambda a, s=s: (f"Allow {s.cap + a} people on {s.id} instead of {s.cap}", need_patch(s, "max", s.cap + a))),
            len(P)))
        for k, n in s.skills.items():
            if n:
                have = [i for i, q in enumerate(P) if k in q.skills]
                m.add(sum(x[i, j] for i in have) >= n - mo.give(Rule(
                    "skill", f"{s.id} needs {n} with {k} ({join(P[i].id for i in have)} {'has' if len(have) == 1 else 'have'} it)",
                    90000, 20000, lambda a, s=s, k=k, n=n: (
                        f"Run {s.id} with {n - a} {k} instead of {n}",
                        need_patch(s, "skills", {**s.skills, k: n - a}))), n))

    order = sorted(range(len(S)), key=lambda j: (S[j].start, S[j].end))
    clash = []
    for a, j in enumerate(order):
        for k in order[a + 1:]:
            gap = S[k].start - S[j].end
            if gap < 0:
                clash.append((j, k, "overlap", gap))
            elif gap < p.rest:
                clash.append((j, k, "rest", gap))
            else:
                break  # sorted by start, so every later shift is further away still
    dates = sorted({day_of(s.start) for s in S})
    weeks = sorted({w for s in S for w in s.weeks})
    for i, q in enumerate(P):
        at = f"/people/{q.i}"
        for k, e, js in q.off:
            if js:
                m.add(sum(x[i, j] for j in js) <= mo.give(Rule(
                    "unavailable", f"{q.id} is unavailable: {_say(e)}", 15000, 4000,
                    lambda a, q=q, e=e, at=at, k=k: (f"Ask {q.id} to work despite being unavailable ({_say(e)})",
                                                     [drop(f"{at}/unavailable/{k}")])), len(js)))
        for j, k, why, gap in clash:
            text = (f"{q.id} cannot work both {S[j].id} and {S[k].id}: "
                    + ("they overlap" if why == "overlap" else f"only {_hrs(gap)} rest between them"))
            m.add(x[i, j] + x[i, k] <= 1 + mo.give(Rule(why, text, 60000, 0, None if why == "overlap" else (
                lambda a, gap=gap: (f"Lower min_rest_hours to {nice(_floor2(gap))}",
                                    [put(raw, "/rules/min_rest_hours", _floor2(gap))]))), 1))
        hours = sum(x[i, j] * s.mins for j, s in enumerate(S))
        total = sum(s.mins for s in S)

        def raise_to(cap, a):
            return whole(-(-(cap + a) // 15) * 15 / 60)

        if q.max is not None:
            m.add(hours <= q.max + mo.give(Rule(
                "max_hours", f"{q.id} works at most {_hrs(q.max)}", 10000, 10,
                lambda a, q=q, at=at: (f"Let {q.id} work {nice(raise_to(q.max, a))}h instead of {_hrs(q.max)}",
                                       [put(raw, at + "/max_hours", raise_to(q.max, a))])), total))
        if q.week is not None:
            for w in weeks:
                m.add(sum(x[i, j] * s.weeks[w] for j, s in enumerate(S) if w in s.weeks) <= q.week + mo.give(Rule(
                    "max_hours", f"{q.id} works at most {_hrs(q.week)} in the week of {w}", 10000, 10,
                    lambda a, q=q, at=at: (
                        f"Let {q.id} work {nice(raise_to(q.week, a))}h a week instead of {_hrs(q.week)}",
                        [put(raw, at + "/max_hours_per_week", raise_to(q.week, a))])), total))
        if q.min:
            m.add(hours >= q.min - mo.give(Rule(
                "min_hours", f"{q.id} is promised at least {_hrs(q.min)}", 8000, 10,
                lambda a, q=q, at=at: (f"Give {q.id} {_hrs((q.min - a) // 15 * 15)} instead of the promised {_hrs(q.min)}",
                                       [put(raw, at + "/min_hours", whole((q.min - a) // 15 * 15 / 60))])), q.min))
        if p.per_day:
            for d in dates:
                js = [j for j, s in enumerate(S) if day_of(s.start) == d]
                if len(js) > p.per_day:
                    m.add(sum(x[i, j] for j in js) <= p.per_day + mo.give(Rule(
                        "max_shifts_per_day", f"{q.id} works at most {plural(p.per_day, 'shift')} on {d}", 20000, 5000,
                        lambda a: (f"Allow {p.per_day + a} shifts a day",
                                   [put(raw, "/rules/max_shifts_per_day", p.per_day + a)])), len(js)))
        if p.row and len(dates) > p.row:
            on = {}
            for d in dates:
                on[d] = mo.flag("day")
                for j, s in enumerate(S):
                    if day_of(s.start) == d:
                        m.add(on[d] >= x[i, j])
            for d in dates:
                run = [d + dt.timedelta(days=n) for n in range(p.row + 1)]
                if all(r in on for r in run):
                    m.add(sum(on[r] for r in run) <= p.row + mo.give(Rule(
                        "max_days_in_row", f"{q.id} works at most {p.row} days in a row (from {d})", 50000, 0,
                        lambda a: (f"Allow {p.row + a} days in a row",
                                   [put(raw, "/rules/max_days_in_row", p.row + a)]), tries=min(31, len(dates))), 1))
    for k, i, j in p.fixed:
        m.add(x[i, j] >= 1 - mo.give(Rule(
            "fixed", f"{P[i].id} is already promised {S[j].id}", 25000, 0,
            lambda a, k=k, i=i, j=j: (f"Take {P[i].id} off {S[j].id}", [drop(f"/fixed/{k}")])), 1))
    for k, g in p.groups["together"]:
        for a, b in zip(g, g[1:]):
            bad = []
            for j in range(len(S)):
                d = mo.flag("diff")
                m.add(d >= x[a, j] - x[b, j])
                m.add(d >= x[b, j] - x[a, j])
                bad.append(d)
            m.add(sum(bad) <= mo.give(Rule(
                "together", f"{P[a].id} and {P[b].id} only work together", 20000, 2000,
                lambda _, k=k, g=g: (f"Let {join(P[n].id for n in g)} work separately", [drop(f"/together/{k}")])), len(S)))
    for k, g in p.groups["apart"]:
        for j in range(len(S)):
            m.add(sum(x[i, j] for i in g) <= 1 + mo.give(Rule(
                "apart", f"{join(P[n].id for n in g)} never share a shift ({S[j].id})", 20000, 2000,
                lambda _, k=k, g=g: (f"Let {join(P[n].id for n in g)} share a shift", [drop(f"/apart/{k}")])), len(g)))

    goals = {}
    wish = [x[i, j] for i, q in enumerate(P) for j in q.likes]
    dread = [x[i, j] for i, q in enumerate(P) for j in q.dislikes]
    if wish or dread:
        goals["requests"] = (sum(wish) - sum(dread), "max")
    if len(P) > 1:
        worst, devs = mo.num(0, 10**7), []
        for i, (q, t) in enumerate(zip(P, _targets(p))):
            d = mo.num(0, 10**7)
            h = sum(x[i, j] * s.mins for j, s in enumerate(S))
            m.add(d >= h - t)
            m.add(d >= t - h)
            m.add(worst >= d)
            devs.append(d)
        goals["fair"] = (worst * len(P) + sum(devs), "min")
    if any(q.rate for q in P):
        f = scale([q.rate for q in P])
        goals["cost"] = (sum(x[i, j] * up(q.rate, f) * s.mins for i, q in enumerate(P) for j, s in enumerate(S)), "min")

    def distance(prev):
        old = {p.by_id[s]: {p.who[n] for n in names if n in p.who} for s, names in prev["assignments"].items() if s in p.by_id}
        return [("fewest changes", sum((1 - v) if i in old.get(j, ()) else v for (i, j), v in x.items()))] if x else []

    return Built(x, goals, distance)


def extract(value, b: Built, p: NS) -> dict:
    return {"assignments": {s.id: [q.id for i, q in enumerate(p.people) if value(b.vars[i, j])]
                            for j, s in enumerate(p.shifts)}}


PLAN = F("obj", fields={"assignments": F("map", "shift id -> people", req=True, of=F("list", of=F("str")))})


def check(p: NS, plan: dict) -> tuple[list[dict], dict]:
    """Re-derive every rule from the problem text. Deliberately shares no code with build()."""
    bad: list[dict] = []

    def no(rule, text):
        bad.append({"rule": rule, "text": text})

    on: dict[str, list[NS]] = {q.id: [] for q in p.people}
    got = plan["assignments"]
    for sid in got:
        if sid not in p.by_id:
            no("unknown", f"plan mentions shift {sid!r}, which is not in the problem")
    for s in p.shifts:
        names = got.get(s.id, [])
        if len(set(names)) != len(names):
            no("overlap", f"{s.id} lists someone twice")
        names = list(dict.fromkeys(names))
        for n in names:
            if n in on:
                on[n].append(s)
            else:
                no("unknown", f"{s.id} has {n!r}, who is not in the problem")
        real = [n for n in names if n in on]
        if len(real) < s.need:
            no("need", f"{s.id} has {len(real)} of the {s.need} people it needs")
        if len(real) > s.cap:
            no("need", f"{s.id} has {len(real)} people, more than {s.cap}")
        for k, n in s.skills.items():
            have = sum(k in p.people[p.who[r]].skills for r in real)
            if have < n:
                no("skill", f"{s.id} has {have} with {k}, needs {n}")
        for _, g in p.groups["apart"]:
            both = [p.people[i].id for i in g if p.people[i].id in real]
            if len(both) > 1:
                no("apart", f"{join(both)} share {s.id}")
        for _, g in p.groups["together"]:
            here = [p.people[i].id for i in g if p.people[i].id in real]
            if here and len(here) < len(g):
                no("together", f"{join(here)} on {s.id} without the rest of the group")
    for _, i, j in p.fixed:
        if p.people[i].id not in got.get(p.shifts[j].id, []):
            no("fixed", f"{p.people[i].id} was promised {p.shifts[j].id}")
    hours, honoured, avoided, cost, tight_rest = {}, 0, 0, dec(0), []
    for q in p.people:
        mine = sorted(on[q.id], key=lambda s: s.start)
        index = {p.by_id[s.id] for s in mine}
        t = sum(s.mins for s in mine)
        hours[q.id] = whole(round(t / 60, 2))
        cost += t * dec(q.rate) / 60
        honoured += len(index & set(q.likes))
        avoided += len(index & set(q.dislikes))
        for _, e, js in q.off:
            for j in js:
                if j in index:
                    no("unavailable", f"{q.id} works {p.shifts[j].id} but is unavailable ({_say(e)})")
        for a, b in zip(mine, mine[1:]):
            if b.start < a.end:
                no("overlap", f"{q.id} works {a.id} and {b.id}, which overlap")
            elif b.start - a.end < p.rest:
                no("rest", f"{q.id} has {_hrs(b.start - a.end)} rest between {a.id} and {b.id}")
            elif not p.rest and b.start - a.end < 600:
                tight_rest.append(f"{q.id} gets {_hrs(b.start - a.end)} between {a.id} and {b.id}")
        if q.max is not None and t > q.max:
            no("max_hours", f"{q.id} works {_hrs(t)}, over {_hrs(q.max)}")
        if q.min and t < q.min:
            no("min_hours", f"{q.id} works {_hrs(t)}, under the promised {_hrs(q.min)}")
        per_week: dict = {}
        per_day: dict = {}
        for s in mine:
            # Walk the shift hour by hour, so this does not repeat how build() splits weeks.
            for a in range(s.start, s.end, 60):
                w = _week(a)
                b = min(a + 60, s.end)
                turn = minutes_at(w + dt.timedelta(days=7), 0)
                per_week[w] = per_week.get(w, 0) + min(b, turn) - a
                if b > turn:
                    per_week[_week(turn)] = per_week.get(_week(turn), 0) + b - turn
            per_day[day_of(s.start)] = per_day.get(day_of(s.start), 0) + 1
        if q.week is not None:
            for w, v in per_week.items():
                if v > q.week:
                    no("max_hours", f"{q.id} works {_hrs(v)} in the week of {w}, over {_hrs(q.week)}")
        if p.per_day:
            for d, v in per_day.items():
                if v > p.per_day:
                    no("max_shifts_per_day", f"{q.id} works {v} shifts on {d}")
        if p.row:
            streak, prev = 0, None
            for d in sorted(per_day):
                streak = streak + 1 if prev and (d - prev).days == 1 else 1
                if streak == p.row + 1:
                    no("max_days_in_row", f"{q.id} works more than {p.row} days in a row, reached on {d}")
                prev = d
    info = {"hours": hours}
    if any(q.likes for q in p.people):
        info["preferred_shifts_given"] = honoured
    if any(q.dislikes for q in p.people):
        info["avoided_shifts_given"] = avoided
    if any(q.rate for q in p.people):
        info["cost"] = round(float(cost), 2)
    notes = []
    if tight_rest and not bad:
        notes.append("min_rest_hours is not set and " + tight_rest[0]
                     + (f" ({len(tight_rest) - 1} more like it)" if len(tight_rest) > 1 else "")
                     + ". Set rules.min_rest_hours if that matters.")
    return bad, {"info": info, "notes": notes}


def changes(p: NS, old: dict, new: dict) -> list[dict]:
    out = []
    for s in p.shifts:
        a, b = set(old["assignments"].get(s.id, [])), set(new["assignments"].get(s.id, []))
        if a != b:
            out.append({"shift": s.id, "off": sorted(a - b), "on": sorted(b - a)})
    return out + [{"shift": s, "off": sorted(names), "on": [], "note": "no longer in the problem"}
                  for s, names in old["assignments"].items() if s not in p.by_id and names]


def table(p: NS, plan: dict) -> list[str]:
    w = max([len(s.id) for s in p.shifts] + [5])
    return [f"{s.id:<{w}}  {show_time(s.start, 'date').replace('T', ' ')} to {show_time(s.end, 'date')[11:]}  "
            + (", ".join(plan["assignments"].get(s.id, [])) or "-") for s in p.shifts]


def headline(p: NS) -> list[str]:
    """Shortfalls that show up in plain arithmetic."""
    out = []
    weeks = len({w for s in p.shifts for w in s.weeks}) or 1

    def can(q, js):
        """Most minutes q could give to these shifts, ignoring clashes."""
        off = {j for _, _, hit in q.off for j in hit}
        caps = [sum(p.shifts[j].mins for j in js if j not in off)]
        caps += [q.max] if q.max is not None else []
        caps += [q.week * weeks] if q.week is not None else []
        return min(caps)

    every = range(len(p.shifts))
    need, have = sum(s.need * s.mins for s in p.shifts), sum(can(q, every) for q in p.people)
    if need > have:
        out.append(f"The shifts need {_hrs(need)} of work and these people can give at most {_hrs(have)}")
    for k in sorted({k for s in p.shifts for k in s.skills}):
        js = [j for j in every if p.shifts[j].skills.get(k)]
        need = sum(p.shifts[j].skills[k] * p.shifts[j].mins for j in js)
        have = sum(can(q, js) for q in p.people if k in q.skills)
        if need > have:
            out.append(f"Shifts need {_hrs(need)} from people with {k}, who can give at most {_hrs(have)}")
    free = [[q for q in p.people if not any(j in hit for _, _, hit in q.off)] for j in every]
    for j, s in enumerate(p.shifts):
        if len(free[j]) < s.need:
            out.append(f"{s.id} needs {s.need} and only {plural(len(free[j]), 'person is', 'people are')} free")
        for k, n in s.skills.items():
            have = [q.id for q in free[j] if k in q.skills]
            if len(have) < n:
                out.append(f"{s.id} needs {n} with {k} and {join(have) if have else 'nobody'} "
                           f"with {k} {'is' if len(have) < 2 else 'are'} free")
    for d in sorted({day_of(s.start) for s in p.shifts}):
        js = [j for j in every if day_of(p.shifts[j].start) == d]
        # Only a fair count when nobody could work two of that day's shifts.
        solo = p.per_day == 1 or all(p.shifts[a].start < p.shifts[b].end + p.rest and p.shifts[b].start < p.shifts[a].end + p.rest
                                     for a in js for b in js if a < b)
        need, have = sum(p.shifts[j].need for j in js), len({q.id for j in js for q in free[j]})
        if len(js) > 1 and solo and need > have:
            out.append(f"{d:%A} {d} needs {need} people and only {plural(have, 'is', 'are')} free")
    return out
