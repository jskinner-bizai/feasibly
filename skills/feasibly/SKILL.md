---
name: feasibly
description: Make or fix plans that must satisfy hard rules, using a solver instead of reasoning. Use for staff rosters and shift swaps, delivery or service routes, task and room schedules, seating charts, team or workload assignment, packing, and picking options under a budget. Also use to check whether an existing plan breaks any rule, or to find out why no plan fits.
---

# Planning with feasibly

Working out rosters, routes, schedules or assignments by reasoning is slow and leaves no proof. `feasibly` finds
the best plan in seconds, checks every rule, and says what to change when nothing fits.

Everything is JSON in, JSON out, offline, no key. If `feasibly --version` fails, install it with
`uv tool install feasibly` or `pip install feasibly` (Python 3.10 to 3.14).

## Steps

1. Pick the kind: `roster`, `route`, `schedule`, `assign` or `select` (`feasibly kinds`).
2. Read `feasibly guide <kind>` once. It lists every field and shows an example. Misspelled fields are errors.
   `feasibly example <kind>` prints a problem to start from.
3. Write `problem.json`. Put in every rule the person gave you, including the ones that seem obvious.
4. `feasibly solve problem.json -o result.json`, then read `status`:
   - `optimal`: best possible. `feasible`: valid, but the time limit hit before it was proven best.
     Either way the answer is in `plan`, with totals such as hours and cost in `info`.
   - `infeasible` (exit 3): nothing fits. `why` lists the rules that collide, `fixes` lists changes that were
     tested and work. These are the person's decisions, so show them the options and ask. Then
     `feasibly apply problem.json result.json --fix N` prints the changed problem; save it and solve again.
   - `unknown` (exit 4): ran out of time without an answer. This does not mean impossible. Raise `--time` or split the problem.
   - `bad_input` (exit 2): fix the listed paths. There is no plan, so do not reuse one from an earlier run.
5. Read `notes`. They flag guesses, such as estimated travel times.

## When something changes

Sick call, late order, room gone: edit the problem and pass the old plan.
`feasibly solve problem.json --keep result.json` changes as little as possible and lists what moved in `changes`.
It counts changes first, then how far things move in time, and only then looks at the goals. `goals` lists each step.
Do not solve from scratch, or everyone's week gets reshuffled.

## Checking someone else's plan

`feasibly check problem.json plan.json` tests any plan, including one a person wrote or you edited by hand.
The second file can be a bare plan or a whole result.
Exit 0 means every rule holds, exit 5 means some are broken and lists them. Always run it after a manual edit.

## Good habits

- `goal` is a strict order: `["requests", "fair"]` never trades a request for fairness.
- `fair` keeps everyone close to an equal share of the hours, in proportion to how much each person can work.
- `may_bend` limits which rules fixes may touch. If hours are a legal limit, leave `max_hours` out of it.
- Repeat a shift with `dates` and `overrides` instead of listing every day.
- A driver's break is a stop: give it a `window`, its `minutes`, a `vehicle` and a location near the route.
- For routes, straight-line estimates are fine for a first look. Use `travel.minutes` for real driving times.
- Tell the person which rules you encoded, so they can spot one you missed.
- `feasibly view problem.json result.json -o plan.html` makes a page for people.
- Working in a client without a command line? `pip install "feasibly[mcp]"` adds the same solver as an MCP server, `feasibly mcp`.
