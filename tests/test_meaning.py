"""What the input means. Solver and checker share the reader, so brute force cannot catch a misreading here."""

import copy

import pytest

from feasibly import KINDS, InputError, apply_patch, check, solve
from feasibly.engine import _open


def roster(**over):
    p = {
        "kind": "roster",
        "shifts": [{"id": "day", "start": "09:00", "end": "17:00", "dates": "2027-01-08/2027-01-11"},
                   {"id": "night", "start": "22:00", "end": "06:00", "dates": "2027-01-08/2027-01-11"}],
        "people": [{"id": "Ana"}, {"id": "Ben"}],
    }
    return {**p, **over}


def blocked(entry):
    p = roster(people=[{"id": "Ana", "unavailable": [entry]}, {"id": "Ben"}])
    q = _open(p)[1]
    return [q.shifts[j].id for j in q.people[0].off[0][2]]


@pytest.mark.parametrize("entry,expected", [
    ("day@2027-01-09", ["day@2027-01-09"]),
    ("day", [f"day@2027-01-{d:02d}" for d in (8, 9, 10, 11)]),
    # Saturday 9 January: the Friday night shift runs into it, so it is blocked too.
    ("sat", ["day@2027-01-09", "night@2027-01-08", "night@2027-01-09"]),
    ("2027-01-09", ["day@2027-01-09", "night@2027-01-08", "night@2027-01-09"]),
    ("2027-01-10/2027-01-11", ["day@2027-01-10", "day@2027-01-11", "night@2027-01-09", "night@2027-01-10",
                               "night@2027-01-11"]),
    # Windows are half-open: free at 09:00 means free for a shift that starts at 09:00.
    ({"start": "2027-01-09T06:00", "end": "2027-01-09T09:00"}, []),
    ({"start": "2027-01-09T05:59", "end": "2027-01-09T09:01"}, ["day@2027-01-09", "night@2027-01-08"]),
])
def test_unavailable_covers_the_right_shifts(entry, expected):
    assert blocked(entry) == expected


def test_preferences_go_by_start_date():
    q = _open(roster(people=[{"id": "Ana", "prefers": ["sat"]}]))[1]
    assert [q.shifts[j].id for j in q.people[0].likes] == ["day@2027-01-09", "night@2027-01-09"]


def test_dates_weekdays_and_overrides():
    p = roster(shifts=[{"id": "s", "start": "09:00", "end": "12:30", "dates": "2027-01-04/2027-01-17",
                        "on": ["mon", "sat"], "need": 2,
                        "overrides": {"2027-01-09": {"need": 1}, "2027-01-11": {"closed": True}}}])
    q = _open(p)[1]
    assert [(s.date, s.need, s.mins) for s in q.shifts] == [
        ("2027-01-04", 2, 210), ("2027-01-09", 1, 210), ("2027-01-16", 2, 210)]


def test_rest_is_measured_end_to_start():
    p = roster(shifts=[{"id": "a", "start": "2027-01-08T14:00", "end": "2027-01-08T22:00"},
                       {"id": "b", "start": "2027-01-09T09:00", "end": "2027-01-09T17:00"}], people=[{"id": "Ana"}])
    assert solve({**p, "rules": {"min_rest_hours": 11}})["status"] == "optimal"
    r = solve({**p, "rules": {"min_rest_hours": 11.25}})
    assert r["status"] == "infeasible"
    assert ["a needs 1 person", "b needs 1 person", "Ana cannot work both a and b: only 11h rest between them"] in r["why"]


def test_weekly_hours_reset_on_monday():
    # Fri 8, Sat 9, Sun 10 | Mon 11: 24 hours in the first week, 8 in the second.
    p = roster(shifts=[{"id": "day", "start": "09:00", "end": "17:00", "dates": "2027-01-08/2027-01-11"}],
               people=[{"id": "Ana", "max_hours_per_week": 24}])
    assert solve(p)["status"] == "optimal"
    p["people"][0]["max_hours"] = 24
    assert solve(p)["status"] == "infeasible"


def test_hours_are_shared_in_proportion_to_limits():
    p = roster(shifts=[{"id": "d", "start": "09:00", "end": "13:00", "dates": "2027-01-04/2027-01-15"}],
               people=[{"id": "Full", "max_hours": 40}, {"id": "Half", "max_hours": 20}])
    assert solve(p)["info"]["hours"] == {"Full": 32, "Half": 16}


def test_missing_rest_rule_is_pointed_out():
    p = roster(shifts=[{"id": "late", "start": "2027-01-08T15:00", "end": "2027-01-08T23:00"},
                       {"id": "early", "start": "2027-01-09T07:00", "end": "2027-01-09T15:00"}], people=[{"id": "Ana"}])
    assert "min_rest_hours is not set and Ana gets 8h between late and early" in solve(p)["notes"][0]


def test_travel_estimate_and_real_minutes():
    # One degree of latitude is about 111.2 km: at 60 km/h with no detour, 112 minutes rounded up.
    p = {"kind": "route", "depot": {"lat": 42, "lng": -83}, "vehicles": [{"id": "v", "start": "08:00", "end": "18:00"}],
         "stops": [{"id": "a", "lat": 43, "lng": -83}], "travel": {"speed_kmh": 60, "detour": 1}}
    r = solve(p)
    assert r["info"]["driving_minutes"] == 224 and "estimates" in r["notes"][0]
    q = {**p, "depot": {"place": "D"}, "stops": [{"id": "a", "place": "A"}],
         "travel": {"minutes": {"D": {"A": 10}, "A": {"D": 25}}}}
    r = solve(q)
    assert r["info"]["driving_minutes"] == 35 and "notes" not in r
    assert r["plan"]["routes"]["v"][0]["start"] == "08:10"


def test_fixes_change_only_one_date_of_a_repeated_shift():
    p = roster(shifts=[{"id": "d", "start": "09:00", "end": "17:00", "dates": "2027-01-08/2027-01-10", "need": 2}],
               people=[{"id": "Ana"}, {"id": "Ben", "unavailable": ["sun"]}], may_bend=["need"])
    r = solve(p)
    assert r["fixes"] == [{"do": ["Run d@2027-01-10 with 1 instead of 2"], "patch": [
        {"op": "add", "path": "/shifts/0/overrides", "value": {"2027-01-10": {"need": 1}}}]}]
    assert len(solve(apply_patch(p, r["fixes"][0]["patch"]))["plan"]["assignments"]["d@2027-01-09"]) == 2


def test_may_bend_is_respected():
    p = copy.deepcopy(KINDS["roster"].EXAMPLE)
    p["people"][0]["unavailable"] = p["people"][1]["unavailable"] = ["sun"]
    r = solve({**p, "may_bend": ["max_hours"]})
    assert r["status"] == "infeasible" and r["fixes"] == [] and r["notes"]


def test_separate_problems_are_all_reported():
    p = roster(shifts=[{"id": "d", "start": "09:00", "end": "17:00", "dates": "2027-01-08/2027-01-10", "skills": {"keys": 1}}],
               people=[{"id": "Ana", "skills": ["keys"], "max_hours": 16, "unavailable": ["sat"]}, {"id": "Ben", "max_hours": 8}])
    why = [w for g in solve(p)["why"] for w in g]
    assert "Shifts need 24h from people with keys, who can give at most 16h" in why
    assert "d@2027-01-09 needs 1 with keys and nobody with keys is free" in why
    q = {"kind": "select", "limits": {"usd": 5, "hrs": 5}, "options": [
        {"id": "a", "uses": {"usd": 9}, "must": True}, {"id": "b", "uses": {"hrs": 9}, "must": True}]}
    assert sorted(solve(q)["why"]) == [["hrs is limited to 5", "b has to be picked"], ["usd is limited to 5", "a has to be picked"]]


def test_sick_call_moves_as_little_as_possible():
    p = copy.deepcopy(KINDS["roster"].EXAMPLE)
    before = solve(p)
    victim = before["plan"]["assignments"]["close@2027-01-05"][0]
    for q in p["people"]:
        if q["id"] == victim:
            q["unavailable"] = q.get("unavailable", []) + ["2027-01-05"]
    after = solve(p, keep=before)
    assert [c["shift"] for c in after["changes"]] == ["close@2027-01-05"]


def test_route_keeps_promised_times():
    p = copy.deepcopy(KINDS["route"].EXAMPLE)
    before = solve(p)
    p["stops"].append({"id": "Berkley", "lat": 42.503, "lng": -83.183, "minutes": 5, "size": 1})
    after = solve(p, keep=before)
    moved = [c["stop"] for c in after["changes"]]
    assert "Berkley" in moved and len(moved) <= 2


def test_goals_are_strict_priorities():
    p = {"kind": "select", "limits": {"usd": 10}, "options": [
        {"id": "big", "value": 10, "uses": {"usd": 10}}, {"id": "a", "value": 5, "uses": {"usd": 3}},
        {"id": "b", "value": 5, "uses": {"usd": 3}}]}
    assert solve({**p, "goal": ["value", "fewest"]})["plan"]["picked"] == ["big"]
    assert solve({**p, "goal": ["value", "spend"]})["plan"]["picked"] == ["a", "b"]


@pytest.mark.parametrize("change,path,words", [
    (lambda p: p.pop("people"), "/", "missing required field 'people'"),
    (lambda p: p["people"][0].update(max_hour=3), "/people/0/max_hour", "unknown field"),
    (lambda p: p["shifts"][0].update(skills={"kees": 1}), "/shifts/0/skills/kees", "kees"),
    (lambda p: p["shifts"][0].update(start="9am"), "/shifts/0/start", "expected a time"),
    (lambda p: p["people"].append({"id": "Ana"}), "/people/4/id", "duplicate id"),
    (lambda p: p["people"][0].update(unavailable=["opne"]), "/people/0/unavailable/0", "cannot match"),
    (lambda p: p["people"][0].update(unavailable=["2027-13-01"]), "/people/0/unavailable/0", "cannot match"),
    (lambda p: p.update(goal=["fairness"]), "/goal/0", "not one of"),
    (lambda p: p["people"][0].update(max_hours=True), "/people/0/max_hours", "expected a number"),
    (lambda p: p.update(fixed=[{"person": "Ana", "shift": "open"}]), "/fixed/0/shift", "no shift called"),
])
def test_bad_input_says_where_and_what(change, path, words):
    p = copy.deepcopy(KINDS["roster"].EXAMPLE)
    change(p)
    with pytest.raises(InputError) as e:
        solve(p)
    assert any(x["path"] == path and words in x["message"] for x in e.value.errors), e.value.errors


def test_all_mistakes_are_reported_at_once():
    p = copy.deepcopy(KINDS["roster"].EXAMPLE)
    p["people"][0]["skils"] = []
    p["shifts"][1]["end"] = 22
    with pytest.raises(InputError) as e:
        solve(p)
    assert len(e.value.errors) == 2
    assert {x.get("hint") for x in e.value.errors} >= {"did you mean 'skills'?"}


def test_waiting_in_a_circle_is_explained():
    p = {"kind": "schedule", "start": "08:00", "tasks": [
        {"id": "a", "minutes": 5, "after": ["b"]}, {"id": "b", "minutes": 5, "after": ["a"]}]}
    with pytest.raises(InputError, match="wait for each other in a circle"):
        solve(p)


@pytest.mark.parametrize("junk", [None, [], "x", 3, {}, {"kind": "rooster"}, {"kind": "roster"}, {"kind": ["roster"]},
                                  {"kind": "roster", "shifts": {}, "people": []}, {"kind": "roster", "shifts": [3], "people": [None]}])
def test_junk_never_crashes(junk):
    with pytest.raises(InputError):
        solve(junk)


@pytest.mark.parametrize("kind", KINDS)
def test_empty_problems(kind):
    base = {"roster": {"shifts": [], "people": []}, "route": {"depot": {"lat": 1, "lng": 1}, "vehicles": [], "stops": []},
            "schedule": {"start": "08:00", "tasks": []}, "assign": {"groups": [], "items": []}, "select": {"options": []}}[kind]
    assert solve({"kind": kind, **base})["status"] == "optimal"


@pytest.mark.parametrize("kind", KINDS)
def test_same_question_same_answer(kind):
    a, b = solve(KINDS[kind].EXAMPLE), solve(KINDS[kind].EXAMPLE)
    assert a["status"] == "optimal" and a["plan"] == b["plan"]


def test_check_catches_a_hand_made_plan():
    p = KINDS["roster"].EXAMPLE
    good = solve(p)
    bad = copy.deepcopy(good["plan"])
    bad["assignments"]["open@2027-01-10"] = ["Ana"]
    c = check(p, bad)
    assert not c["valid"] and "Ana works open@2027-01-10 but is unavailable (sun)" in [v["text"] for v in c["violations"]]
    assert check(p, good)["valid"], "a whole solve result is accepted too"
