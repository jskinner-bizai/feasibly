"""Bugs found in review before the first release. Each of these once gave a wrong answer or a crash."""

import decimal
import itertools
import json
import math
import random
from fractions import Fraction

import pytest

from feasibly import InputError, apply_patch, check, solve
from feasibly.patch import PatchError
from feasibly.view import page

SPOT = {"lat": 0, "lng": 0}
VAN = {"id": "v", "start": "09:00", "end": "17:00"}
STOP = {"id": "s", **SPOT, "minutes": 30}


def route(stop=None, van=None, **over):
    return {"kind": "route", "depot": SPOT, "vehicles": [{**VAN, **(van or {})}], "stops": [{**STOP, **(stop or {})}], **over}


def schedule(*tasks, **over):
    return {"kind": "schedule", "start": "09:00", "tasks": [{"id": "abcdef"[i], "minutes": 60, **t} for i, t in enumerate(tasks)], **over}


def roster(shifts, people, **over):
    return {"kind": "roster", "shifts": shifts, "people": people, **over}


def select(limits, *options, **over):
    return {"kind": "select", "limits": limits, "options": [{"id": "abcdef"[i], **o} for i, o in enumerate(options)], **over}


def works(problem):
    """Every suggested fix has to solve again, exactly as the caller would run it."""
    r = solve(problem)
    assert r["status"] == "infeasible" and r["why"] and all(r["why"]) and r["fixes"], r
    for f in r["fixes"]:
        assert solve(apply_patch(problem, f["patch"]))["status"] == "optimal", f
    return r


def refused(problem, words):
    with pytest.raises(InputError, match=words):
        solve(problem)


# Routes

def test_a_skipped_stop_does_not_have_to_meet_its_window():
    r = solve(route({"optional": True, "window": ["07:00", "08:00"]}))
    assert (r["status"], r["plan"]["skipped"]) == ("optimal", ["s"])


@pytest.mark.parametrize("n", [1, 12])
def test_windows_after_hours_with_and_without_a_starting_plan(n):
    p = route(stops=[{**STOP, "id": str(i), "minutes": 5} for i in range(n)] + [{**STOP, "optional": True, "window": ["20:00", "21:00"]}])
    r = solve(p, time_limit=3)
    assert r["plan"]["skipped"] == ["s"]


def test_an_old_plan_never_makes_a_route_impossible():
    p = route(van={"start": "2027-01-11T09:00", "end": "2027-01-11T17:00"})
    r = solve(p, keep={"routes": {"v": [{"stop": "s", "start": "2027-01-04T09:00"}]}})
    assert r["status"] == "optimal" and r["changes"][0]["was"] == "v at 2027-01-04T09:00"


def test_a_van_can_be_told_to_start_earlier():
    r = works(route({"window": ["08:30", "08:30"]}, may_bend=["shift"]))
    assert r["fixes"][0]["do"] == ["Start v at 08:30 instead of 09:00"]


@pytest.mark.parametrize("row,skipped", [
    ({"arrive": "12:00"}, []), ({"leave": "08:00"}, []), ({"arrive": "08:59"}, []), ({}, ["s"]), ({}, ["ghost"]),
])
def test_contradictory_routes_are_not_valid(row, skipped):
    plan = {"routes": {"v": [{"stop": "s", "start": "09:00", **row}]}, "skipped": skipped}
    assert not check(route(), plan)["valid"]
    assert "Every rule holds" not in page(route(), plan)


def test_a_route_plan_may_leave_out_the_extras():
    assert check(route(), {"routes": {"v": [{"stop": "s", "start": "09:00"}]}})["valid"]
    assert not check(route({"optional": True}), {"routes": {"v": []}, "skipped": []})["valid"]


def test_units_have_to_match():
    refused(route({"size": {"kgs": 5}}, {"capacity": {"kg": 10}}), "no vehicle has a capacity called 'kgs'")
    refused(route({"size": {"kg": 5}}, {"capacity": 10}), "no vehicle has a capacity called 'kg'")
    refused(route({"size": 5}, {"capacity": {"kg": 10, "boxes": 2}}), "size must name them")
    # One named limit and a bare number can only mean one thing.
    assert solve(route({"size": 100}, {"capacity": {"kg": 1}}))["status"] == "infeasible"
    p = {"kind": "assign", "groups": [{"id": "g", "capacity": {"kg": 1}}], "items": [{"id": "i", "size": {"kgs": 100}}]}
    refused(p, "no group has a capacity called 'kgs'")


def test_a_missing_limit_is_pointed_out():
    p = route({"size": {"kg": 5}}, {"capacity": {"kg": 9}})
    p["vehicles"].append({**VAN, "id": "w", "capacity": {"boxes": 3}})
    assert "w has no limit for kg, so any amount fits" in solve(p)["notes"]


def test_empty_route_can_be_drawn():
    p = {"kind": "route", "depot": SPOT, "vehicles": [], "stops": []}
    assert "<svg" not in page(p, solve(p))


def test_times_are_shown_the_same_way_however_they_are_written():
    p = route(van={"start": "2027-04-05 09:00", "end": "2027-04-05T17:00:00"})
    plan = {"routes": {"v": [{"stop": "s", "start": "2027-04-05T10:30:00"}]}}
    assert "10:30 " in page(p, plan)
    assert solve(p, keep=plan)["changes"] == []


# Rosters

def test_shift_length_is_never_negative():
    refused(roster([{"id": "a", "start": "26:00", "end": "01:00", "dates": ["2027-01-11"]}], [{"id": "E"}]), "before 24:00")


SUN_NIGHT = {"id": "a", "start": "2027-01-10T22:00", "end": "2027-01-11T06:00"}


def test_a_week_ends_on_sunday_at_midnight():
    monday = {"id": "b", "start": "2027-01-11T10:00", "end": "2027-01-11T18:00"}
    assert solve(roster([SUN_NIGHT, monday], [{"id": "E", "max_hours_per_week": 8}]))["status"] == "infeasible"
    assert solve(roster([SUN_NIGHT, monday], [{"id": "E", "max_hours_per_week": 14}]))["status"] == "optimal"
    # Two hours fall in the first week and six in the second.
    assert solve(roster([SUN_NIGHT], [{"id": "E", "max_hours_per_week": 6}]))["status"] == "optimal"
    assert solve(roster([SUN_NIGHT], [{"id": "E", "max_hours_per_week": 5}]))["status"] == "infeasible"


def test_a_day_off_in_the_middle_of_a_long_shift_counts():
    long = {**SUN_NIGHT, "end": "2027-01-12T01:00"}
    for day in ("sun", "2027-01-11", "monday", "tue"):
        assert solve(roster([long], [{"id": "E", "unavailable": [day]}]))["status"] == "infeasible", day
    assert solve(roster([long], [{"id": "E", "unavailable": ["wed"]}]))["status"] == "optimal"
    refused(roster([long], [{"id": "E", "unavailable": ["sunset"]}]), "cannot match 'sunset'")


def test_limits_are_not_rounded_in_anyones_favour():
    four = {"id": "a", "start": "2027-01-11T09:00", "end": "2027-01-11T13:00"}
    assert solve(roster([four], [{"id": "E", "max_hours": 3.999}]))["status"] == "infeasible"
    assert solve(roster([four], [{"id": "E", "min_hours": 4.001}]))["status"] == "infeasible"
    assert solve(roster([four], [{"id": "E", "max_hours": 4, "min_hours": 4}]))["status"] == "optimal"


def test_overrides_are_applied_or_refused():
    rep = {"id": "a", "start": "09:00", "end": "17:00", "dates": ["2027-01-11"]}
    two = {"overrides": {"2027-01-11": {"need": 2}}}
    assert solve(roster([{**rep, **two}], [{"id": "E"}]))["status"] == "infeasible"
    refused(roster([{"id": "a", "start": "2027-01-11T09:00", "end": "2027-01-11T17:00", **two}], [{"id": "E"}]), "only works with `dates`")
    refused(roster([{**rep, "overrides": {"2027-01-12": {"need": 2}}}], [{"id": "E"}]), "does not run on 2027-01-12")
    # An empty skill list on one date means no skills are needed that day.
    none = {"skills": {"keys": 1}, "overrides": {"2027-01-11": {"skills": {}}}}
    p = roster([{**rep, **none}], [{"id": "E"}, {"id": "F", "skills": ["keys"], "unavailable": ["mon"]}])
    assert solve(p)["status"] == "optimal"


def test_the_same_date_twice_is_an_error():
    rep = {"id": "a", "start": "09:00", "end": "17:00", "dates": ["2027-01-11", "2027-01-11"]}
    refused(roster([rep], [{"id": "E"}, {"id": "F"}]), "lists 2027-01-11 twice")


def test_fixes_go_far_enough_and_combine():
    rep = {"id": "am", "start": "09:00", "end": "17:00", "dates": "2027-01-11/2027-01-13"}
    r = works(roster([rep], [{"id": "E"}], rules={"max_days_in_row": 1}, may_bend=["max_days_in_row"]))
    assert r["fixes"][0]["do"] == ["Allow 3 days in a row"]
    both = roster([{**rep, "dates": ["2027-01-11"], "skills": {"till": 1, "keys": 1}}],
                  [{"id": "E", "skills": ["till", "keys"], "unavailable": ["mon"]}, {"id": "F"}], may_bend=["skill"])
    works(both)


def test_fixes_only_describe_what_the_patch_does():
    rep = {"id": "am", "start": "09:00", "end": "17:00", "dates": ["2027-01-04", "2027-01-11"]}
    odd = {"id": "pm", "start": "18:00", "end": "20:00", "dates": ["2027-01-11"]}
    r = works(roster([rep, odd], [{"id": "E", "max_hours_per_week": 6}], may_bend=["max_hours"]))
    assert r["fixes"][0]["do"] == ["Let E work 10h a week instead of 6h"]


# Schedules

def test_required_resources_cost_money():
    p = schedule({"uses": {"room": 2}}, resources=[{"id": "room", "rate": 30, "capacity": 2}], goal=["cost"])
    assert solve(p)["info"]["cost"] == 60


def test_cost_is_compared_exactly():
    rates = [{"id": "x", "rate": 20.08, "capacity": 4}, {"id": "y", "rate": 20, "capacity": 1}]
    p = schedule(*[{"minutes": 1, "one_of": ["x", "y"]}] * 4, resources=rates, goal=["cost", "finish"])
    r = solve(p)
    assert all(t["on"] == ["y"] for t in r["plan"]["tasks"].values()), r


def test_the_same_choice_twice_is_one_choice():
    assert solve(schedule({"one_of": ["room", "room"]}, resources=[{"id": "room"}]))["status"] == "optimal"


def test_a_task_fixed_before_the_start():
    r = works(schedule({"at": "06:00"}))
    assert {"Let a start at a time other than 06:00", "Start at 06:00 instead of 09:00"} == {f["do"][0] for f in r["fixes"]}


def test_midnight_on_the_internal_day_zero():
    p = schedule({"at": "2000-01-03T00:00"}, start="2000-01-02T00:00")
    assert solve(p)["plan"]["tasks"]["a"]["start"] == "2000-01-03T00:00"


def test_long_plans_with_clock_times():
    assert solve(schedule({"minutes": 2400}))["plan"]["tasks"]["a"]["end"] == "49:00"
    r = solve(schedule({"minutes": 6000}))
    assert r["status"] == "infeasible" and "use full dates" in str(r["why"])


def test_long_chains_and_circles():
    n = 1100
    chain = [{"id": str(i), "minutes": 1, "after": [str(i + 1)] if i + 1 < n else []} for i in range(n)]
    assert solve({"kind": "schedule", "start": "2027-01-04T09:00", "tasks": chain}, time_limit=20)["status"] in ("optimal", "feasible")
    chain[-1]["after"] = ["0"]
    refused({"kind": "schedule", "start": "09:00", "tasks": chain}, "in a circle")


def test_fewest_changes_counts_tasks_before_minutes():
    p = schedule({}, {}, start="2027-01-04T09:00", resources=[{"id": "r", "blocked": [["2027-01-04T09:00", "2027-01-12T09:00"]]}])
    p["tasks"][0]["uses"] = ["r"]
    old = {"tasks": {"a": {"start": "2027-01-04T09:00", "on": ["r"]}, "b": {"start": "2027-01-04T10:00"}}}
    assert [c["task"] for c in solve(p, keep=old)["changes"]] == ["a"]


# Amounts

def test_decimals_add_up_exactly():
    two = [{"must": True, "uses": {"x": 0.0006}}] * 2
    assert solve(select({"x": 0.0012}, *two))["status"] == "optimal"
    assert solve(select({"x": 0.001199}, *two))["status"] == "infeasible"
    assert solve(select({"x": 0.3}, {"must": True, "uses": {"x": 0.1}}, {"must": True, "uses": {"x": 0.2}}))["status"] == "optimal"
    assert solve(select({"x": 0}, {"must": True, "uses": {"x": 0.000001}}))["status"] == "infeasible"
    assert solve(route({"size": 1.0004}, {"capacity": 1.0003}))["status"] == "infeasible"
    assert solve(route({"size": 1.0004}, {"capacity": 1.0004}))["status"] == "optimal"


def test_small_differences_in_value_count():
    p = select({"x": 1}, {"value": 1.0004, "uses": {"x": 1}}, {"value": 1, "uses": {"x": 0}}, pick={"max": 1})
    assert solve(p)["plan"]["picked"] == ["a"]
    big = [{"value": 95000, "must": True}] * 4 + [{"value": 1.001, "uses": {"x": 1}}, {"value": 1.0, "uses": {"x": 0}}]
    r = solve(select({"x": 1}, *big, pick={"max": 5}))
    assert "e" in r["plan"]["picked"]


def test_fixes_show_the_real_number():
    r = works(select({"x": 1}, {"must": True, "uses": {"x": 1.001}}))
    assert ["Raise x to 1.001 from 1"] in [f["do"] for f in r["fixes"]]


def test_fixes_survive_the_callers_own_goals():
    p = select({"h": 1, "usd": 1}, {"must": True, "uses": {"h": 2}}, {"value": 5, "uses": {"usd": 1.0004}}, may_bend=["limit"])
    works(p)


def test_numbers_that_cannot_be_exact_are_refused():
    refused(select({"x": 1}, {"uses": {"x": 0.1234567}}), "more than 6 decimal places")
    refused(select({"x": 900000000}, {"uses": {"x": 0.000001}}), "too large and too precise")
    refused(schedule({"minutes": 10**25}), "too large")
    refused(select({"x": math.nan}, {}), "expected a number")


# Keeping an old plan

def test_an_empty_old_plan_is_still_a_plan():
    rep = {"id": "a", "start": "2027-01-11T09:00", "end": "2027-01-11T17:00", "need": 0, "max": 1}
    p = roster([rep], [{"id": "E", "prefers": ["a"]}])
    assert solve(p, keep={"assignments": {"a": []}})["changes"] == []
    assert solve(select({}, {"value": 1}), keep={"picked": []})["changes"] == []
    p = {"kind": "assign", "groups": [{"id": "g"}], "items": [{"id": "i", "optional": True, "scores": {"g": 5}}]}
    assert solve(p, keep={"assignments": {}, "left_out": ["i"]})["changes"] == []
    assert solve(route({"optional": True}), keep={"routes": {}, "skipped": ["s"]})["changes"] == []


def test_dropped_work_is_listed():
    p = roster([SUN_NIGHT], [{"id": "E"}])
    r = solve(p, keep={"assignments": {"a": ["E"], "gone": ["E"]}})
    assert r["changes"] == [{"shift": "gone", "off": ["E"], "on": [], "note": "no longer in the problem"}]


def test_left_out_has_to_match():
    p = {"kind": "assign", "groups": [{"id": "g"}], "items": [{"id": "i"}]}
    assert check(p, {"assignments": {"i": "g"}})["valid"]
    assert not check(p, {"assignments": {"i": "g"}, "left_out": ["i"]})["valid"]
    assert not check(p, {"assignments": {"i": "g"}, "left_out": ["ghost"]})["valid"]


# Limits on work, and bad input

def test_huge_problems_are_refused_quickly():
    refused(route(stops=[{**STOP, "id": str(i)} for i in range(700)]), "too big to solve in one go")
    with pytest.raises(ValueError):
        solve(route(), time_limit=math.nan)


def test_patches_only_do_what_they_say():
    doc = {"kind": "x", "list": [1]}
    for bad in ([{"op": "test", "path": "/kind", "value": "y"}], [{"op": "remove", "path": "/list/9"}], [{"op": "remove", "path": "/list/-1"}],
                [{"op": "replace", "path": "/nope", "value": 1}], [{"op": "add", "path": "/a/b/c", "value": 1}], [{"op": "add", "path": "/a"}],
                [{"op": "add", "path": "list", "value": 1}], None, [None]):
        with pytest.raises(PatchError):
            apply_patch(doc, bad)
    assert doc == {"kind": "x", "list": [1]}


def test_broken_text_is_reported():
    refused(json.loads('{"kind": "select", "options": [{"id": "\\ud800", "value": 1}]}'), "broken Unicode")


# Found by the second review

def test_two_large_budgets_are_weighed_exactly():
    p = select({"x": 400000, "y": 300000}, {"uses": {"x": 200000, "y": 260000}}, {"uses": {"x": 399000, "y": 140000}},
               pick={"min": 1, "max": 1}, goal=["spend"])
    assert solve(p)["plan"]["picked"] == ["a"]
    p["limits"] = {"x": 400000.000001, "y": 300000.000001}
    assert solve(p)["plan"]["picked"] == ["a"]


@pytest.mark.parametrize("seed", range(60))
def test_two_budgets_match_brute_force(seed):
    r = random.Random(seed)
    unit = r.choice([1, 1000, 0.01, 0.000001])
    n = r.randint(2, 6)
    uses = [{d: Fraction(str(unit)) * r.randint(0, r.choice([9, 99_999])) for d in "xy"} for _ in range(n)]
    total = {d: sum(u[d] for u in uses) for d in "xy"}
    limits = {d: total[d] * Fraction(3, 4) // Fraction(str(unit)) * Fraction(str(unit)) for d in "xy"}
    k = r.randint(1, n - 1)

    def cost(some):
        return sum(sum(uses[i][d] for i in some) / total[d] for d in "xy" if total[d])

    fine = [cost(c) for size in range(k, n + 1) for c in itertools.combinations(range(n), size)
            if all(sum(uses[i][d] for i in c) <= limits[d] for d in "xy")]
    got = solve(select({d: float(v) for d, v in limits.items()}, *[{"uses": {d: float(v) for d, v in u.items()}} for u in uses],
                       pick={"min": k}, goal=["spend"]), explain=False)
    if not fine:
        assert got["status"] == "infeasible"
    elif any(total.values()):
        best = cost(["abcdef".index(o) for o in got["plan"]["picked"]])
        assert best == min(fine) or got["status"] == "feasible"


def test_a_goal_too_fine_to_prove_says_so():
    big = [{"uses": {d: 100_003 + 7 * i + 11 * j for j, d in enumerate("uvwxyz")}} for i in range(3)]
    r = solve(select(dict.fromkeys("uvwxyz", 400_000), *big, pick={"min": 1}, goal=["spend"]))
    assert r["status"] == "feasible" and r["goals"] == [{"goal": "spend", "proven": False}]


def test_rates_that_would_overflow_are_refused():
    long = {"id": "s", "start": "2027-01-11T00:00", "end": "2027-01-21T10:00"}
    refused(roster([long], [{"id": "dear", "rate": 999999999}, {"id": "cheap", "rate": 0.000001}], goal=["cost"]), "too large and too precise")
    r = solve(roster([long], [{"id": "dear", "rate": 900}, {"id": "cheap", "rate": 0.01}], goal=["cost"]))
    assert r["plan"]["assignments"]["s"] == ["cheap"]


def test_only_plain_dates_are_dates():
    day = {"id": "a", "start": "08:00", "end": "10:00", "dates": ["2027-01-11"]}
    refused(roster([{**day, "overrides": {"2027-W02-1": {"need": 2}}}], [{"id": "P"}]), "2027-W02-1")
    refused(roster([{**day, "dates": ["9999-12-31"]}], [{"id": "P"}]), "1970 to 2199")


def test_moving_a_late_plan_forward_is_a_change():
    r = solve(schedule({}), keep={"tasks": {"a": {"start": "15:00"}}})
    assert r["plan"]["tasks"]["a"]["start"] == "15:00" and r["changes"] == []


def test_one_moved_task_beats_two():
    p = {"kind": "schedule", "start": "09:00", "deadline": "09:12",
         "tasks": [{"id": "A", "minutes": 2, "one_of": ["x", "y"]}, {"id": "B", "minutes": 1, "uses": ["x"]}],
         "resources": [{"id": "x", "blocked": [["09:00", "09:01"], ["09:04", "09:12"]]}, {"id": "y", "blocked": [["09:00", "09:10"]]}]}
    r = solve(p, keep={"tasks": {"A": {"start": "09:00", "on": ["x"]}, "B": {"start": "09:02", "on": ["x"]}}})
    assert r["status"] == "optimal" and [c["task"] for c in r["changes"]] == ["A"]


def test_checker_and_solver_agree_on_the_last_minute():
    p = schedule({"minutes": 10}, start="99:50")
    assert solve(p)["status"] == "infeasible"
    assert not check(p, {"tasks": {"a": {"start": "99:50"}}})["valid"]
    p = schedule({"minutes": 9}, start="99:50")
    assert check(p, solve(p)["plan"])["valid"]


@pytest.mark.parametrize("problem", [
    schedule({"minutes": 9}, start="99:50", deadline="99:58", may_bend=["deadline"]),
    schedule({"deadline": "05:00"}, start="60:00", may_bend=["start"]),
    route({"minutes": 9, "window": ["99:50", "99:50"]}, {"start": "99:50", "end": "99:58"}, may_bend=["shift"]),
    route({"minutes": 5, "window": ["40:00", "40:00"]}, {"end": "10:00"}, may_bend=["shift"]),
    roster([{"id": "s", "start": "2027-01-01T09:00", "end": "2027-01-01T10:00"},
            {"id": "t", "start": "2027-01-01T10:01", "end": "2027-01-01T11:00"}], [{"id": "A"}], rules={"min_rest_hours": 1}, may_bend=["rest"]),
    roster([{"id": "s", "dates": "2027-01-01/2027-01-09", "start": "08:00", "end": "10:00"}], [{"id": "P"}],
           rules={"max_days_in_row": 1}, may_bend=["max_days_in_row"]),
    select({"²": 0}, {"must": True, "uses": {"²": 1}}),
])
def test_repairs_at_the_edges_work(problem):
    works(problem)


def test_an_empty_roster_is_still_a_roster_to_keep():
    p = roster([{"id": "x", "start": "09:00", "end": "10:00", "dates": ["2027-01-11"], "need": 0, "max": 1}], [{"id": "A", "prefers": ["x"]}])
    r = solve(p, keep={"assignments": {}})
    assert r["plan"]["assignments"] == {"x@2027-01-11": []} and r["changes"] == []


def test_every_dropped_piece_is_listed():
    assert solve(schedule({}), keep={"tasks": {"old": {"start": "09:00"}}})["changes"][-1]["task"] == "old"
    p = {"kind": "assign", "groups": [{"id": "g"}], "items": [{"id": "i"}]}
    assert any(c["item"] == "old" for c in solve(p, keep={"assignments": {"old": "g"}})["changes"])


def test_a_shift_named_like_a_weekday_is_not_guessed():
    p = roster([{"id": "mon", "dates": ["2027-01-10"], "start": "08:00", "end": "10:00"}], [{"id": "P", "unavailable": ["mon"]}])
    refused(p, "both a weekday and a shift")


def test_empty_names_are_refused():
    refused({"kind": "assign", "groups": [{"id": "g", "capacity": {"": 1}}], "items": [{"id": "i", "size": 100}]}, "empty name")
    refused(select({}, {"id": " "}), "is empty")


def test_strange_patch_positions_are_refused():
    for at in ("00", "²", "9" * 4400):
        with pytest.raises(PatchError):
            apply_patch({"list": [1]}, [{"op": "remove", "path": f"/list/{at}"}])


def test_a_route_past_midnight_shows_its_date():
    p = route({"window": ["2027-04-11T00:30", "2027-04-11T00:35"], "minutes": 5}, {"start": "2027-04-10T23:00", "end": "2027-04-11T01:00"})
    assert "04-11 00:30" in page(p, solve(p))


# Found by the third review

def test_a_task_forced_onto_new_equipment_is_one_change():
    p = schedule({"minutes": 10, "one_of": ["x"]}, {"minutes": 30, "one_of": ["x"]}, resources=[{"id": "x"}, {"id": "y"}])
    r = solve(p, keep={"tasks": {"a": {"start": "09:00", "on": ["y"]}, "b": {"start": "09:00", "on": ["x"]}}})
    assert [c["task"] for c in r["changes"]] == ["a"] and r["info"]["finishes"] == "09:40"


@pytest.mark.parametrize("seed", range(60))
def test_replanning_matches_brute_force(seed):
    """Fewest changed tasks, then fewest minutes moved, then the goal. Every start on a small clock is tried."""
    r = random.Random(seed)
    names, slots = "abc"[:r.randint(1, 3)], range(540, 552)
    tasks = [{"minutes": r.randint(1, 4), "one_of": r.sample("xy", r.randint(1, 2))} for _ in names]
    blocked = {d: sorted(r.sample(slots, 2)) for d in "xy"}
    was = {n: (r.choice(slots), r.choice("xyz")) for n in names if r.random() < 0.8}

    def clock(m):
        return f"{m // 60:02d}:{m % 60:02d}"

    p = schedule(*tasks, deadline=clock(552), goal=["finish"],
                 resources=[{"id": d, "blocked": [[clock(b) for b in blocked[d]]]} for d in "xy"])
    best = None
    for plan in itertools.product(*[[(s, d) for d in t["one_of"] for s in slots if s + t["minutes"] <= 552
                                     and not (s < blocked[d][1] and blocked[d][0] < s + t["minutes"])] for t in tasks]):
        rows = [(s, s + t["minutes"], d) for (s, d), t in zip(plan, tasks)]
        if any(a[2] == b[2] and a[0] < b[1] and b[0] < a[1] for a, b in itertools.combinations(rows, 2)):
            continue
        new = dict(zip(names, plan))
        score = (sum(new[n] != w for n, w in was.items()), sum(abs(new[n][0] - w[0]) for n, w in was.items()), max(e for _, e, _ in rows))
        best = min(best or score, score)
    got = solve(p, keep={"tasks": {n: {"start": clock(s), "on": [d]} for n, (s, d) in was.items()}}, explain=False)
    if best is None:
        assert got["status"] == "infeasible"
        return
    new = {n: (int(t["start"][:2]) * 60 + int(t["start"][3:]), t["on"][0]) for n, t in got["plan"]["tasks"].items()}
    assert got["status"] == "optimal"
    assert (sum(new[n] != w for n, w in was.items()), sum(abs(new[n][0] - w[0]) for n, w in was.items())) == best[:2]
    assert got["info"]["finishes"] == clock(best[2])


def test_ordinary_wages_and_rentals_are_accepted():
    people = [{"id": str(i), "rate": 80 if i else 80.288462} for i in range(80)]
    week = [{"id": f"s{i}", "dates": "2027-01-04/2027-01-31", "start": "08:00", "end": "16:00"} for i in range(3)]
    assert solve(roster(week, people, goal=["cost"]))["info"]["cost"] == 3 * 28 * 8 * 80
    jobs = [{"id": f"j{i}", "minutes": 480, "one_of": ["big", "metered"]} for i in range(20)]
    p = {"kind": "schedule", "start": "2027-01-04T09:00", "tasks": jobs, "goal": ["cost"],
         "resources": [{"id": "big", "capacity": 256, "rate": 47.5}, {"id": "metered", "rate": 0.123456}]}
    assert solve(p)["info"]["cost"] == pytest.approx(20 * 8 * 0.123456, abs=0.01)


def test_big_costs_are_exact_or_refused():
    long = [{"id": "run", "minutes": 15000, "one_of": ["dear", "cheap"]}]
    kit = [{"id": "dear", "rate": 999999999}, {"id": "cheap", "rate": 0.000001}, {"id": "spare", "rate": 0.1, "capacity": 3}]
    refused({"kind": "schedule", "start": "2027-01-11T00:00", "goal": ["cost"], "tasks": long, "resources": kit}, "too large and too precise")
    kit[0]["rate"] = 6_000_000
    r = solve({"kind": "schedule", "start": "2027-01-11T00:00", "goal": ["cost"], "tasks": long, "resources": kit})
    assert r["plan"]["tasks"]["run"]["on"] == ["cheap"]


def test_starting_over_still_counts_changes():
    p = roster([{"id": "AM", "start": "2027-01-04T09:00", "end": "2027-01-04T17:00", "need": 0, "max": 1}], [{"id": "J", "prefers": ["AM"]}])
    assert solve(p, keep={"assignments": {"PM": ["J"]}})["plan"]["assignments"] == {"AM": []}


def test_a_shift_named_like_a_date_is_not_guessed():
    shifts = [{"id": "AM", "start": "2027-01-04T09:00", "end": "2027-01-04T17:00"},
              {"id": "2027-01-04", "start": "2027-01-04T17:00", "end": "2027-01-04T18:00", "need": 0}]
    refused(roster(shifts, [{"id": "Z", "unavailable": ["2027-01-04"]}]), "both a date and a shift")


def test_names_that_are_not_text_are_reported():
    refused({"kind": "select", "limits": {2027: 100}, "options": []}, "expected text")


def test_hours_typed_as_a_fraction_are_whole_minutes():
    shift = [{"id": "s", "start": "2027-01-04T08:00", "end": "2027-01-04T16:10"}]
    assert solve(roster(shift, [{"id": "L", "max_hours": 490 / 60}]))["status"] == "optimal"
    assert solve(roster(shift, [{"id": "L", "max_hours": 8.16}]))["status"] == "infeasible"


@pytest.mark.parametrize("problem", [
    schedule({"minutes": 30, "at": "07:00", "earliest": "08:00"}, may_bend=["earliest", "start"]),
    {"kind": "assign", "groups": [{"id": "g"}], "items": [{"id": "i", "not": ["g", "g"]}], "may_bend": ["not"]},
])
def test_repairs_that_need_two_edits_work(problem):
    works(problem)


def test_no_equipment_is_not_the_same_as_unknown_equipment():
    p = schedule({"minutes": 10, "one_of": ["x"]}, {"minutes": 30, "one_of": ["x"]}, resources=[{"id": "x"}])
    was = {"a": {"start": "09:00", "on": []}, "b": {"start": "09:00", "on": ["x"]}}
    assert [c["task"] for c in solve(p, keep={"tasks": was})["changes"]] == ["a"]
    r = solve(schedule({"one_of": ["x"]}, resources=[{"id": "x"}]), keep={"tasks": {"a": {"start": "09:00"}}})
    assert r["changes"] == []
    assert not check(p, {"tasks": {"a": {"start": "09:00"}, "b": {"start": "09:00"}}})["valid"]


@pytest.mark.parametrize("seed", range(40))
def test_rerouting_matches_brute_force(seed):
    """Fewest stops on another van, then fewest minutes moved, then the goal, over every order and every minute."""
    r = random.Random(seed)
    n, first, last = r.randint(1, 3), 540, 553
    names, spots = "abc"[:n], "abc"[:n] + "h"
    drive = {i: {j: r.randint(1, 3) for j in spots if j != i} for i in spots}
    stops = [{"id": s, "place": s, "minutes": r.randint(1, 2), "optional": r.random() < 0.4} for s in names]
    was = {s: (r.choice("vw"), r.randint(first, last)) for s in names if r.random() < 0.85}
    gone = [s for s in names if s not in was]

    def clock(m):
        return f"{m // 60:02d}:{m % 60:02d}"

    p = {"kind": "route", "depot": {"place": "h"}, "travel": {"minutes": drive}, "goal": ["finish"], "stops": stops,
         "vehicles": [{"id": v, "start": clock(first), "end": clock(last)} for v in "vw"]}
    best = None
    for vans in itertools.product(*[("v", "w", None) if s["optional"] else ("v", "w") for s in stops]):
        for at in itertools.product(*[range(first, last) if v else (0,) for v in vans]):
            finish = first
            for v in "vw":
                here, now = "h", first
                for start, i in sorted((at[i], i) for i in range(n) if vans[i] == v):
                    if start < now + drive[here][names[i]]:
                        break
                    here, now = names[i], start + stops[i]["minutes"]
                else:
                    if here != "h":
                        finish = max(finish, now + drive[here]["h"])
                        if now + drive[here]["h"] > last:
                            break
                    continue
                break
            else:
                new = dict(zip(names, zip(vans, at)))
                score = (sum(new[s][0] != v for s, (v, _) in was.items()) + sum(new[s][0] is not None for s in gone),
                         sum(abs(new[s][1] - m) for s, (_, m) in was.items() if new[s][0]), finish)
                best = min(best or score, score)
    keep = {"routes": {v: [{"stop": s, "start": clock(m)} for s, (x, m) in was.items() if x == v] for v in "vw"}, "skipped": gone}
    got = solve(p, keep=keep, explain=False)
    if best is None:
        assert got["status"] == "infeasible"
        return
    new = {x["stop"]: (v, int(x["start"][:2]) * 60 + int(x["start"][3:])) for v, rows in got["plan"]["routes"].items() for x in rows}
    assert got["status"] == "optimal"
    assert (sum(new.get(s, (None,))[0] != v for s, (v, _) in was.items()) + sum(s in new for s in gone),
            sum(abs(new[s][1] - m) for s, (_, m) in was.items() if s in new)) == best[:2]


def test_the_callers_decimal_settings_do_not_matter():
    p = select({"usd": 12345.44}, {"must": True, "uses": {"usd": 12345.45}})
    with decimal.localcontext(decimal.Context(prec=6)):
        assert solve(p, explain=False)["status"] == "infeasible"
        assert not check(p, {"picked": ["a"]})["valid"]
        p["limits"]["usd"] = 12345.45
        assert solve(p)["info"]["left"]["usd"] == 0


def test_impossible_limits_are_questioned():
    shift = [{"id": "s", "start": "2027-01-04T08:00", "end": "2027-01-04T16:00", "need": 0}]
    refused(roster(shift, [{"id": "A", "max_hours_per_week": 2400}]), "the most is 168")
    refused(roster(shift, [{"id": "A"}], apart=[["A", "A"]]), "apart from themselves")
    refused({"kind": "assign", "groups": [{"id": "g"}], "items": [{"id": "i"}], "apart": [["i", "i"]]}, "apart from themselves")
