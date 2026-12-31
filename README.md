# feasibly

**Rosters, routes, schedules and other plans that hold up.** A solver your agent can call. It finds the best plan that follows every rule, and when no plan fits, it says why and offers fixes it has already tested.

![A week's cafe roster drawn by feasibly](https://raw.githubusercontent.com/jskinner-bizai/feasibly/main/docs/roster.png)

- **Written for agents.** Plain JSON in, plain JSON out. No modelling language, no API key, no network, no prompts to hang on.
- **Dead ends come with a way out.** You get the rules that collide and up to three small changes. Each one was applied and solved before you see it.
- **Re-plans without the reshuffle.** Someone calls in sick? Pass the old plan and it moves as few people as possible.
- **Never hands back a broken plan.** A separate checker tests every result first.

## Try it

A cafe needs a key holder on every shift, two shifts a day. Two of its three key holders want Sunday off:

```sh
uv tool install "feasibly[mcp]"        # or: pip install "feasibly[mcp]"
feasibly example impossible > problem.json
feasibly solve problem.json -o result.json
```

```
{"status": "infeasible",
 "kind": "roster",
 "why": [["Sunday 2027-01-10 needs 2 people and only 1 is free"], ...],
 "fixes": [{"do": ["Ask Cal to work despite being unavailable (sun)"],
            "patch": [{"op": "remove", "path": "/people/2/unavailable/1"}]},
           {"do": ["Ask Ben to work despite being unavailable (sun)"],
            "patch": [{"op": "remove", "path": "/people/1/unavailable/0"}]}],
 "seconds": 0.1}
```

It exits with 3, which means "no plan exists", not a crash (`feasibly --help` lists every code). Needs Python 3.10 to 3.14. Take the first fix, solve again, and draw the week:

```sh
feasibly apply problem.json result.json --fix 1 > fixed.json
feasibly solve fixed.json -o result.json
feasibly view fixed.json result.json -o plan.html
```

The patches are ordinary [JSON Patch](https://www.rfc-editor.org/rfc/rfc6902). Use `may_bend` to say which rules a fix may touch, for example when hours are a legal limit.

## Give it to your agent

```sh
npx skills add jskinner-bizai/feasibly      # as a skill
claude mcp add feasibly -- feasibly mcp     # as an MCP server
```

Any MCP client works: the command is `feasibly mcp`. Three tools: `planning_guide`, `solve_plan`, `check_plan`. `feasibly mcp --http 127.0.0.1:8000` serves the same over HTTP. It only answers requests addressed to localhost unless you add `--allow-host`. That stops web pages from reaching it, but it is not a login, so keep it on 127.0.0.1 or put a proxy with a login in front.

## What it plans

| Kind | For | Knows about |
|---|---|---|
| `roster` | shifts and staff | skills, availability, hours, rest, days in a row, requests, fairness, pay |
| `route` | deliveries, field visits | time windows, capacity, skills, working hours, optional stops |
| `schedule` | tasks, rooms, machines | dependencies, shared resources, deadlines, blocked times |
| `assign` | seating, teams, packing | capacity, keep together, keep apart, mix of tags, scores |
| `select` | budgets, backlogs, offers | several budgets at once, must-haves, exclusions, limits per group |

`feasibly guide <kind>` prints every field with an example.

<img src="https://raw.githubusercontent.com/jskinner-bizai/feasibly/main/docs/route.png" width="560" alt="Delivery routes for 16 stops around Detroit">

`feasibly view problem.json result.json -o plan.html` draws any plan as a single HTML page.

## Do agents need this?

Not to get a valid answer, on jobs this size. We tested it rather than assume. A small model (Claude Haiku) got four rostering jobs in plain English: with feasibly, free to write its own code, and by reasoning alone. One run each:

| Job | feasibly | own code | reasoning alone |
|---|---|---|---|
| 10 people, 1 week | valid, 39 s | valid, 65 s | valid, 195 s |
| Same week, one sick call | fewest changes, 49 s | fewest changes, 66 s | fewest changes, 146 s |
| Impossible week, find 3 ways out | 3 of 3 work, 122 s | 3 of 3 work, 139 s | not run |
| 24 nurses, 2 weeks | valid, 61 s | valid, 53 s | valid, 375 s |

Every answer was right. So reach for feasibly when:

- the agent **cannot run code**, as in many chat apps, and minutes of reasoning per plan is too slow or too expensive
- the same kind of plan gets made **every week**, and you want one tested tool instead of fresh code each time
- someone will ask **"are you sure?"** and you want proof it is the best plan, a checker, or a list of exactly what changed

The jobs, every answer and the grader are in [`bench/agents`](https://github.com/jskinner-bizai/feasibly/tree/main/bench/agents). The answers for the impossible week are prose, so the grader can't score them. Each suggested way out was rebuilt by hand and solved. Times were noted during the runs and are not in the repo. Harder jobs that break any column are very welcome.

## How we know it is right

- **Brute force.** For thousands of small random problems, the tests list every possible plan and confirm the solver agrees on whether one exists and what the best score is.
- **Two implementations.** The solver and the checker are written separately, and each tests the other. They share only the code that reads your input, which has its own hand-written tests.
- **Regressions.** Every bug found in review before the first release has a test, in [`tests/test_regressions.py`](https://github.com/jskinner-bizai/feasibly/blob/main/tests/test_regressions.py).
- **Fuzzing.** Randomly corrupted input must give a clear error or a correct answer, never a crash.
- **Every fix is re-solved** in the tests, as it is at run time.

## Limits

- Times are local, with no time zones or daylight saving.
- Amounts are exact, up to 6 decimal places. Anything finer is refused rather than rounded.
- Hours per week split at midnight on Sunday. Days in a row and shifts per day go by the day a shift starts.
- Route times are straight-line estimates unless you pass `travel.minutes` from a maps service. Results say so.
- A roster knows nothing about the days before it starts, so check rest and days in a row across the seam.
- Rough sizes on two CPU cores in 10 seconds: 50 people for 4 weeks and 80 stops with 6 vans give valid plans, not proven best. Up to about 10 stops, routes are proven best. Much larger problems are refused with a hint to split them. `python bench/sizes.py` measures your machine.
- It follows the rules you give it. It does not know labour law.

## Also worth a look

[OR-Tools](https://developers.google.com/optimization) does the solving here. If you need custom constraints, use it directly, or try [MCP Solver](https://github.com/szeider/mcp-solver), which lets a model write MiniZinc, SAT and SMT itself. [Timefold](https://github.com/TimefoldAI/timefold-solver) and [cuOpt](https://github.com/NVIDIA/cuopt) are built for far larger problems.

## Contributing

New kinds, clearer messages and problems it gets wrong are all welcome. Start with [AGENTS.md](https://github.com/jskinner-bizai/feasibly/blob/main/AGENTS.md), which is for people too. Apache-2.0.
