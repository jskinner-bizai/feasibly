"""Command line. JSON when piped, a readable summary in a terminal. Never prompts."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .engine import check, solve
from .guide import guide, kinds_text
from .kinds import KINDS
from .patch import apply_patch
from .spec import InputError, to_schema, unknown

OK, BAD_INPUT, NO_PLAN, NO_ANSWER, BROKEN_RULES = 0, 2, 3, 4, 5

HELP = """\
Rosters, routes, schedules and other plans that hold up.

  feasibly kinds                         what it can plan
  feasibly guide roster                  every field for one kind, plus an example
  feasibly solve problem.json -o result.json         find the best plan
  feasibly solve problem.json --keep result.json     re-plan, changing as little as possible
  feasibly check problem.json plan.json  test a plan from anywhere, without solving
  feasibly apply problem.json result.json --fix 1    take a suggested fix, print the new problem
  feasibly view problem.json result.json -o plan.html
  feasibly mcp                           run as an MCP server

Use - to read a file argument from standard input.
Exit codes: 0 plan found or valid, 2 bad input, 3 no plan exists (see why and fixes),
4 ran out of time, 5 the checked plan breaks rules.
"""


class Usage(Exception):
    pass


def _load(path: str, what: str):
    try:
        if path == "-":
            if sys.stdin.isatty():
                raise Usage(f"{what}: nothing on standard input")
            text = sys.stdin.read()
        else:
            with open(path, "rb") as f:
                raw = f.read()
            # Windows PowerShell's > writes UTF-16.
            text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except OSError as e:
        raise Usage(f"{what}: cannot read {path!r}: {e.strerror}") from None
    except UnicodeDecodeError:
        raise Usage(f"{what}: {path!r} is not UTF-8 text") from None
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise Usage(f"{what}: {path!r} is not valid JSON: {e.msg} at line {e.lineno}, column {e.colno}") from None


def _save(path: str, text: str) -> None:
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError as e:
        raise Usage(f"--out: cannot write {path!r}: {e.strerror}") from None


def dump(obj: dict) -> str:
    """One top-level key per line: easy to skim, light on tokens."""
    return "{" + ",\n ".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in obj.items()) + "}"


def _pretty(problem: dict, r: dict) -> str:
    from .engine import _open

    kind, p = _open(problem)
    lines = []
    if "plan" in r:
        best = "best possible" if r["status"] == "optimal" else "valid, not proven best"
        lines += [f"Plan found in {r['seconds']}s ({best}).", ""] + kind.table(p, r["plan"])
        if r.get("changes") is not None:
            lines += ["", f"Changes from the previous plan: {len(r['changes'])}"]
            lines += ["  " + ", ".join(f"{k}: {', '.join(v) if isinstance(v, list) else v}" for k, v in c.items() if v)
                      for c in r["changes"]]
        lines += [""] + [f"{k.replace('_', ' ')}: " + (", ".join(f"{a} {b}" for a, b in v.items())
                         if isinstance(v, dict) and not any(isinstance(x, dict) for x in v.values()) else str(v))
                         for k, v in r["info"].items() if k != "by_vehicle"]
    elif r["status"] == "infeasible":
        lines += ["No plan can satisfy all of this."]
        for group in r.get("why", []):
            lines += [f"  - {group[0]}"] if len(group) == 1 else ["  - These rules cannot all hold:"] + [f"      {w}" for w in group]
        for n, f in enumerate(r.get("fixes", []), 1):
            lines += ["", f"Fix {n} (tested, works):"] + [f"  - {d}" for d in f["do"]]
    return "\n".join(lines + [""] * bool(r.get("notes")) + [f"Note: {n}" for n in r.get("notes", [])])


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="feasibly", description=HELP, add_help=True,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"feasibly {__version__}")
    sub = ap.add_subparsers(dest="cmd", metavar="command")

    def cmd(name, text):
        s = sub.add_parser(name, help=text, description=text)
        return s

    def fmt(s):
        g = s.add_mutually_exclusive_group()
        g.add_argument("--json", action="store_true", help="JSON even in a terminal")
        g.add_argument("--text", action="store_true", help="readable summary even when piped")

    s = cmd("solve", "find the best plan, or explain why there is none")
    s.add_argument("problem")
    s.add_argument("--keep", metavar="PLAN", help="an earlier plan or result; change as little of it as possible")
    s.add_argument("--time", type=float, default=10, metavar="SECONDS", help="search limit (default 10)")
    s.add_argument("--no-explain", action="store_true", help="skip why and fixes when there is no plan")
    s.add_argument("-o", "--out", metavar="FILE", help="also write the JSON result to a file")
    fmt(s)
    s = cmd("check", "test a plan against every rule")
    s.add_argument("problem")
    s.add_argument("plan")
    fmt(s)
    s = cmd("apply", "print the problem with one suggested fix applied")
    s.add_argument("problem")
    s.add_argument("result")
    s.add_argument("--fix", type=int, default=1, metavar="N")
    cmd("kinds", "list what can be planned")
    for name, text in (("guide", "fields and an example for one kind"), ("example", "a ready-to-run problem"),
                       ("schema", "JSON Schema for one kind")):
        cmd(name, text).add_argument("kind")
    s = cmd("view", "draw a plan as a self-contained HTML page")
    s.add_argument("problem")
    s.add_argument("plan")
    s.add_argument("-o", "--out", default="-", metavar="FILE")
    s = cmd("mcp", "serve the same tools over MCP (needs: pip install 'feasibly[mcp]')")
    s.add_argument("--http", metavar="HOST:PORT", help="serve over HTTP at /mcp instead of standard input. No login: put it "
                   "behind your own proxy before opening it to the internet")
    return ap


def _run(a: argparse.Namespace) -> int:
    if a.cmd in ("guide", "example", "schema") and a.kind not in KINDS:
        raise InputError([{"path": "/kind", "message": f"unknown kind {a.kind!r}", "hint": unknown(a.kind, KINDS) or ""}])
    if a.cmd == "kinds":
        print(kinds_text())
    elif a.cmd == "guide":
        print(guide(a.kind))
    elif a.cmd == "example":
        print(json.dumps(KINDS[a.kind].EXAMPLE, indent=2))
    elif a.cmd == "schema":
        print(json.dumps(to_schema(KINDS[a.kind].FIELDS)))
    elif a.cmd == "mcp":
        from .mcp import serve

        if a.http and not a.http.rpartition(":")[2].isdigit():
            raise Usage("--http needs HOST:PORT, for example 127.0.0.1:8000")
        serve(a.http)
    elif a.cmd == "apply":
        problem, r = _load(a.problem, "problem"), _load(a.result, "result")
        fixes = r.get("fixes") if isinstance(r, dict) else None
        if not fixes or not 1 <= a.fix <= len(fixes):
            raise Usage(f"--fix {a.fix}: the result has {len(fixes or [])} fixes")
        print(json.dumps(apply_patch(problem, fixes[a.fix - 1]["patch"]), indent=2, ensure_ascii=False))
    elif a.cmd == "view":
        from .view import page

        html = page(_load(a.problem, "problem"), _load(a.plan, "plan"))
        if a.out == "-":
            print(html)
        else:
            _save(a.out, html)
            print(json.dumps({"wrote": a.out}))
    elif a.cmd == "check":
        r = check(_load(a.problem, "problem"), _load(a.plan, "plan"))
        if a.text or (sys.stdout.isatty() and not a.json):
            print("Valid: every rule holds." if r["valid"] else
                  "Not valid:\n" + "\n".join(f"  - {v['text']}" for v in r["violations"]))
        else:
            print(dump(r))
        return OK if r["valid"] else BROKEN_RULES
    elif a.cmd == "solve":
        if a.time <= 0:
            raise Usage("--time must be above zero")
        problem = _load(a.problem, "problem")
        keep = _load(a.keep, "--keep") if a.keep else None
        r = solve(problem, keep=keep, time_limit=a.time, explain=not a.no_explain)
        if a.out:
            _save(a.out, dump(r) + "\n")
        print(_pretty(problem, r) if a.text or (sys.stdout.isatty() and not a.json) else dump(r))
        return {"infeasible": NO_PLAN, "unknown": NO_ANSWER}.get(r["status"], OK)
    return OK


def main(argv: list[str] | None = None) -> int:
    ap = _parser()
    a = ap.parse_args(argv)
    if not a.cmd:
        print(HELP, end="")
        return OK
    try:
        return _run(a)
    except InputError as e:
        print(dump({"status": "bad_input", "errors": e.errors, "help": "feasibly guide <kind> lists every field"}))
        return BAD_INPUT
    except Usage as e:
        print(dump({"status": "bad_input", "errors": [{"message": str(e)}]}))
        return BAD_INPUT
    except BrokenPipeError:
        sys.stderr.close()
        return OK


if __name__ == "__main__":
    sys.exit(main())
