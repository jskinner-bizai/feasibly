"""Corrupt valid problems at random. Anything but a clear answer or an InputError is a bug."""

import copy
import os
import random

import pytest

from feasibly import KINDS, InputError, apply_patch, check, solve

JUNK = [None, True, 0, -1, 3, 2.5, 1e18, float("nan"), "", "x", "09:00", "2027-01-05", "2027-01-05T09:00", "25:99", [], {},
        ["sat"], [[]], {"id": "z"}, {"min": 2}, [{"start": "09:00"}]]


def spots(v, path=()):
    yield path
    for k, x in v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ():
        yield from spots(x, (*path, k))


def corrupt(p, r):
    p = copy.deepcopy(p)
    for _ in range(r.randint(1, 2)):
        path = r.choice([s for s in spots(p) if s] or [None])
        if path is None:
            break
        at = p
        for k in path[:-1]:
            at = at[k]
        what = r.random()
        if what < 0.25:
            del at[path[-1]]
        elif what < 0.4 and isinstance(at, list):
            at.append(copy.deepcopy(at[path[-1]]))
        elif what < 0.55 and isinstance(at[path[-1]], (int, float)):
            at[path[-1]] = at[path[-1]] * r.choice([0, 0.1, 3, 100])
        else:
            at[path[-1]] = copy.deepcopy(r.choice(JUNK))
    return p


@pytest.mark.parametrize("kind", KINDS)
def test_corrupted_problems(kind):
    r = random.Random(kind)
    seen = {}
    for _ in range(int(os.environ.get("FEASIBLY_FUZZ", "150"))):
        p = corrupt(KINDS[kind].EXAMPLE, r)
        before = copy.deepcopy(p)
        try:
            out = solve(p, time_limit=2)
        except InputError as e:
            assert e.errors and all(x["message"] for x in e.errors)
            seen["bad_input"] = seen.get("bad_input", 0) + 1
            continue
        assert repr(p) == repr(before), "the caller's problem must not be modified"
        seen[out["status"]] = seen.get(out["status"], 0) + 1
        if "plan" in out:
            assert check(p, out["plan"])["valid"]
        for f in out.get("fixes", []):
            assert solve(apply_patch(p, f["patch"]), time_limit=5, explain=False)["status"] in ("optimal", "feasible")
    assert seen["bad_input"] and seen["optimal"], seen


@pytest.mark.parametrize("kind", KINDS)
def test_corrupted_plans(kind):
    r = random.Random(kind)
    p = KINDS[kind].EXAMPLE
    good = solve(p)["plan"]
    caught = 0
    for _ in range(int(os.environ.get("FEASIBLY_FUZZ", "150")) // 3):
        plan = corrupt(good, r)
        try:
            c = check(p, plan)
            assert c["valid"] == (not c["violations"])
            caught += not c["valid"]
            assert solve(p, keep=plan)["status"] == "optimal"
        except InputError:
            caught += 1
    assert caught
