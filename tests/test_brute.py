"""The solver and the checker are written separately. These tests make each one prove the other."""

import os

import pytest
from gen import GEN, make

from feasibly import apply_patch, check, solve

N = int(os.environ.get("FEASIBLY_SEEDS", "40"))


@pytest.mark.parametrize("kind", GEN)
def test_matches_brute_force(kind):
    counts = {"optimal": 0, "infeasible": 0}
    for seed in range(N):
        p, plans, score = make(kind, seed)
        best = None
        for plan in plans():
            c = check(p, plan)
            if c["valid"]:
                s = score(c["info"])
                best = s if best is None else max(best, s)
        r = solve(p, time_limit=20)
        counts[r["status"]] += 1
        if best is None:
            assert r["status"] == "infeasible", (seed, p, r)
            assert r["why"], (seed, p)
            for f in r["fixes"]:
                again = solve(apply_patch(p, f["patch"]), explain=False)
                assert again["status"] == "optimal", (seed, p, f)
        else:
            assert r["status"] == "optimal", (seed, p, r)
            assert check(p, r["plan"])["valid"]
            assert abs(score(r["info"]) - best) < 1e-6, (seed, p, r, best)
    # The generator has to exercise both outcomes or this proves very little.
    assert counts["optimal"] >= N // 5 and counts["infeasible"] >= max(1, N // 20), counts


@pytest.mark.parametrize("kind", GEN)
def test_keep_makes_the_fewest_changes(kind):
    """Re-solving with the plan you already have changes nothing, even when goals would allow a different tie."""
    for seed in range(N // 2):
        p, _, _ = make(kind, seed)
        first = solve(p, explain=False)
        if first["status"] == "optimal":
            again = solve(p, keep=first)
            assert again["changes"] == [], (seed, p, first["plan"], again["plan"])
