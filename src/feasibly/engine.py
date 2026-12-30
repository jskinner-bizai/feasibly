"""solve, check, explain. The three things an agent needs from a planner."""

from __future__ import annotations

import decimal
import functools
import time
from typing import Any

from .kinds import KINDS
from .model import Model, run
from .patch import PatchError, apply_patch, order
from .spec import F, InputError, Problems, validate

#: Search time is shared: this much of the budget may go on explaining a dead end.
_EXPLAIN_SHARE = 0.6


def _open(problem: Any):
    """Validate and cross-check a problem. Raises InputError listing everything wrong with it."""
    if not isinstance(problem, dict):
        raise InputError([{"path": "/", "message": "the problem must be a JSON object"}])
    name = problem.get("kind")
    if not isinstance(name, str) or name not in KINDS:
        raise InputError([{"path": "/kind", "message": "missing `kind`" if name is None else f"unknown kind {name!r}",
                           "hint": "one of: " + ", ".join(KINDS)}])
    kind, errs = KINDS[name], Problems()
    try:
        clean = validate(problem, kind.FIELDS, "", errs)
        errs.raise_if_any()
        p = kind.prepare(problem, clean, errs)
    except RecursionError:
        raise InputError([{"path": "/", "message": "the problem is nested too deeply"}]) from None
    errs.raise_if_any()
    return kind, p


def _read_plan(kind, plan: Any, at: str) -> dict:
    """Accept either a bare plan or a whole solve result."""
    if isinstance(plan, dict) and isinstance(plan.get("plan"), dict):
        plan = plan["plan"]
    errs = Problems()
    clean = validate(plan, F("obj", fields=kind.PLAN.fields), at, errs)
    errs.raise_if_any()
    return clean


def _optimise(kind, p, keep: dict | None, seconds: float, workers: int):
    """Work through the goals in order, locking in each one before the next."""
    end = time.monotonic() + seconds
    mo = Model()
    p.keep = keep
    b = kind.build(mo, p)
    m, stages = mo.m, []
    if keep is not None:
        stages += [(name, expr, "min") for name, expr in b.distance(keep)]
    stages += [(g, *b.goals[g]) for g in p.goal if g in b.goals and not isinstance(b.goals[g][0], int)]
    best, report, every = None, [], list(range(len(m.proto.variables)))
    if b.seed:
        b.seed(min(seconds * 0.35, 0.05 * len(m.proto.variables) ** 0.5))
        if len(m.proto.solution_hint.vars) >= len(every) * 0.9:
            status, s = run(m, 1.0, 1, just_hint=True)
            if status in ("optimal", "feasible"):
                best = list(s.response_proto.solution)
    for n, (name, expr, sense) in enumerate(stages or [("any", None, None)]):
        if expr is not None:
            m.minimize(expr) if sense == "min" else m.maximize(expr)
        left = end - time.monotonic()
        # The first pass has to find a plan at all, so it may use half the time even with goals to come.
        share = max(left / (len(stages) - n or 1), left / 2 if n == 0 else 0)
        status, s = run(m, share, workers)
        if status == "infeasible" and n == 0 and best is None:
            return "infeasible", None, []
        if status not in ("optimal", "feasible"):
            if best is None:
                return "unknown", None, []
            report += [{"goal": g, "proven": False} for g, *_ in stages[n:]]
            break
        best = list(s.response_proto.solution)
        if expr is None:
            break
        got = s.value(expr)  # exact; the reported objective is a float
        report.append({"goal": name, "proven": status == "optimal" and name not in b.rough})
        m.clear_objective()
        m.add(expr <= got) if sense == "min" else m.add(expr >= got)
        m.clear_hints()
        for i in every:
            m.add_hint(m.get_int_var_from_proto_index(i), best[i])
        if n + 1 < len(stages) and time.monotonic() >= end:
            report += [{"goal": g, "proven": False} for g, *_ in stages[n + 1:]]
            break

    def value(v) -> int:
        return int(best[v.index]) if v.index >= 0 else 1 - int(best[-v.index - 1])

    plan = kind.extract(value, b, p)
    done = all(r["proven"] for r in report)
    return ("optimal" if done else "feasible"), plan, report


def _exactly(fn):
    """Amounts stay exact whatever decimal precision the calling program has set for itself."""
    @functools.wraps(fn)
    def run_exactly(*args, **kwargs):
        with decimal.localcontext(decimal.Context(prec=60)):
            return fn(*args, **kwargs)
    return run_exactly


@_exactly
def solve(problem: dict, keep: dict | None = None, time_limit: float = 10.0, explain: bool = True,
          workers: int = 8) -> dict:
    """Find the best plan for `problem`.

    keep: an earlier plan (or solve result). The new plan changes as little of it as possible.
    time_limit: seconds to search. Explaining a dead end can add up to 60% more.
    Returns a dict whose `status` is optimal, feasible, infeasible or unknown.
    Raises InputError when the problem itself is malformed.
    """
    t0 = time.monotonic()
    if not 0 < time_limit <= 3600:
        raise ValueError("time_limit must be above 0 and at most 3600 seconds")
    kind, p = _open(problem)
    old = _read_plan(kind, keep, "/keep") if keep is not None else None
    status, plan, report = _optimise(kind, p, old, time_limit, workers)
    out: dict = {"status": status, "kind": kind.NAME}
    if plan is not None:
        bad, facts = kind.check(p, _read_plan(kind, plan, "/plan"))
        if bad:
            raise RuntimeError("internal error: the solver's plan failed the independent check: "
                               + "; ".join(b["text"] for b in bad[:5]))
        out["plan"] = plan
        if old is not None:
            out["changes"] = kind.changes(p, old, plan)
        out["info"] = facts["info"]
        out["goals"] = report
        out["checked"] = True
        if facts["notes"]:
            out["notes"] = facts["notes"]
    elif status == "infeasible" and explain:
        out.update(_explain(kind, p, problem, max(0.5, time_limit * _EXPLAIN_SHARE), workers))
    elif status == "unknown":
        out["notes"] = [f"No plan found in {time_limit:g}s, and no proof that none exists. Raise the time limit "
                        "or split the problem."]
    out["seconds"] = round(time.monotonic() - t0, 2)
    return out


@_exactly
def check(problem: dict, plan: dict) -> dict:
    """Test any plan against the problem's rules without using the solver."""
    kind, p = _open(problem)
    bad, facts = kind.check(p, _read_plan(kind, plan, "/plan"))
    out = {"valid": not bad, "violations": bad, "info": facts["info"]}
    if facts["notes"]:
        out["notes"] = facts["notes"]
    return out


def _explain(kind, p, problem: dict, seconds: float, workers: int) -> dict:
    """Why nothing works, and the cheapest changes that do. Each fix is solved before it is offered."""
    end = time.monotonic() + seconds
    mo = Model(relax=True)
    kind.build(mo, p)
    m, rules = mo.m, mo.rules
    # Plain arithmetic first, then the smaller clashes the solver finds. Long ones only restate the arithmetic.
    heads = [[h] for h in (kind.headline(p) if hasattr(kind, "headline") else [])]
    clashes = _clashes(mo, end - seconds * 0.6)
    out: dict = {"why": heads[:8] + [c for c in clashes if not heads or len(c) <= 7], "fixes": []}

    bendable = [i for i, r in enumerate(rules) if r.kind in p.bend and r.fix]
    can = set(bendable)
    for i, t in enumerate(mo.tight):
        if i not in can:
            m.add(t == 1)
    m.minimize(sum(rules[i].base * (1 - mo.tight[i]) + rules[i].unit * mo.slacks[i] for i in bendable))
    seen: set[tuple] = set()
    tries = 0
    while bendable and len(out["fixes"]) < 3 and tries < 7 and time.monotonic() < end:
        tries += 1
        status, s = run(m, min(2.0, max(0.2, end - time.monotonic())), workers)
        if status not in ("optimal", "feasible"):
            break
        bent = [(i, s.value(mo.slacks[i])) for i in bendable if s.value(mo.slacks[i]) > 0]
        if not bent:
            break
        if status == "feasible":
            bent = _trim(problem, rules, bent, end, workers)
        for more in range(max(rules[i].tries for i, _ in bent)):
            if more and time.monotonic() >= end:
                break
            says, ops = _spell(rules, bent, more)
            sig = tuple(sorted(says))
            if sig in seen:
                continue
            seen.add(sig)
            if _works(problem, ops, max(0.5, min(3.0, end - time.monotonic())), workers) and _replays(problem, ops, workers):
                out["fixes"].append({"do": says, "patch": ops})
                break
        # Next time, leave the biggest of these rules alone so the alternatives are really different.
        worst = max(bent, key=lambda b: rules[b[0]].base + rules[b[0]].unit * b[1])[0]
        m.add(mo.tight[worst] == 1)
    if not out["fixes"]:
        out["notes"] = ["Found no small change to the rules in `may_bend` that works. Look at `why`, or widen `may_bend`."
                        if time.monotonic() < end else "Ran out of time looking for fixes. Raise the time limit."]
    if not out["why"]:
        out.setdefault("notes", []).append("No plan exists, but the reason could not be narrowed down in the time given.")
    return out


def _spell(rules, bent, more: int = 0) -> tuple[list[str], list[dict]]:
    parts = [rules[i].fix(amount + min(more, rules[i].tries - 1)) for i, amount in bent]
    ops = _merge([op for _, patch in parts for op in patch])
    final = {(op["op"], op["path"]): op.get("value") for op in ops}
    # When two rules change the same field, only describe the change that was kept.
    says = [text for text, patch in parts if all(isinstance(op.get("value"), dict) or final[op["op"], op["path"]] == op.get("value")
                                                 for op in patch)]
    return list(dict.fromkeys(says)), order(ops)


def _trim(problem, rules, bent, end: float, workers: int):
    """The search ran out of time before proving this fix is the smallest, so drop what it does not need."""
    n = 0
    while n < len(bent) and len(bent) > 1 and time.monotonic() < end - 1:
        fewer = bent[:n] + bent[n + 1:]
        if _works(problem, _spell(rules, fewer)[1], 0.5, workers):
            bent = fewer
        else:
            n += 1
    return bent


def _merge(ops: list[dict]) -> list[dict]:
    """Two rules can bend the same field by different amounts; the larger change covers both."""
    best: dict[tuple, dict] = {}
    for op in ops:
        key = (op["op"], op["path"])
        old = best.get(key)
        if old is None:
            best[key] = dict(op)
        elif isinstance(op.get("value"), dict) and isinstance(old["value"], dict):
            old["value"] = _deep(old["value"], op["value"])
        elif isinstance(op.get("value"), (int, float)) and not isinstance(op["value"], bool):
            lower = op["path"].endswith(("/need", "/min", "min_hours", "min_rest_hours"))
            old["value"] = (min if lower else max)(old["value"], op["value"])
        elif isinstance(op.get("value"), str):
            old["value"] = (min if op["path"].endswith(("/start", "/earliest", "/window/0")) else max)(
                old["value"], op["value"])
    return list(best.values())


def _deep(a: dict, b: dict) -> dict:
    """Both changes at once. `max` goes to the higher value; `need` and skill counts go to the lower one."""
    out = {**a, **b}
    for k in a.keys() & b.keys():
        if isinstance(a[k], dict) and isinstance(b[k], dict):
            out[k] = _deep(a[k], b[k])
        else:
            out[k] = (max if k == "max" else min)(a[k], b[k])
    return out


def _works(problem: dict, ops: list[dict], seconds: float, workers: int) -> bool:
    try:
        r = solve({**apply_patch(problem, ops), "goal": []}, time_limit=seconds, explain=False, workers=workers)
    except (InputError, PatchError):
        return False
    return r["status"] in ("optimal", "feasible")


def _replays(problem: dict, ops: list[dict], workers: int) -> bool:
    """One more run exactly as the caller will do it, with their goals. A second is enough to catch a contradiction."""
    return solve(apply_patch(problem, ops), time_limit=1.0, explain=False, workers=workers)["status"] in ("optimal", "feasible")


def _clashes(mo: Model, end: float) -> list[list[str]]:
    """Up to three separate reasons nothing works. Each is minimal: drop any one rule and the rest fit together."""
    m, rules = mo.m, mo.rules
    index = {t.index: i for i, t in enumerate(mo.tight)}

    def clash(idx: list[int], cap: float) -> list[int] | None:
        """A subset of `idx` that cannot all hold, or None when they can (or time runs out)."""
        m.clear_assumptions()
        m.add_assumptions([mo.tight[i] for i in idx])
        status, s = run(m, cap, 1)
        if status != "infeasible":
            return None
        named = {index[v] for v in s.sufficient_assumptions_for_infeasibility() if v in index}
        return [i for i in idx if i in named] or idx

    found: list[list[str]] = []
    pool = list(range(len(rules)))
    while pool and len(found) < 3 and time.monotonic() < end:
        core = clash(pool, max(0.3, end - time.monotonic()))
        if core is None:
            break
        n = 0
        while n < len(core) and time.monotonic() < end:
            smaller = clash(core[:n] + core[n + 1:], max(0.1, min(1.0, end - time.monotonic())))
            if smaller is None:
                n += 1
            else:
                core = smaller
                n = min(n, len(core))
        if not core:
            break
        says = list(dict.fromkeys(rules[i].text for i in sorted(core)))
        found.append(says[:15] + ([f"and {len(says) - 15} more rules"] if len(says) > 15 else []))
        pool = [i for i in pool if i not in set(core)]
    m.clear_assumptions()
    return found
