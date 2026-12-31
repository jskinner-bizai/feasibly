"""Command line. JSON when piped, a readable summary in a terminal. Never prompts."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

from . import __version__
from .engine import check, solve
from .guide import IMPOSSIBLE, guide, kinds_text
from .kinds import KINDS
from .patch import PatchError, apply_patch
from .spec import InputError, Written, to_schema, unknown, written

OK, BAD_INPUT, NO_PLAN, NO_ANSWER, BROKEN_RULES = 0, 2, 3, 4, 5

HELP = """\
Rosters, routes, schedules and other plans that hold up.

  feasibly kinds                         what it can plan
  feasibly guide roster                  every field for one kind, plus an example
  feasibly example roster                a problem to start from (`example impossible` is one with no answer)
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
        raise Usage(f"{what}: cannot read {path!r}: {'that is a folder' if os.path.isdir(path) else e.strerror}") from None
    except UnicodeDecodeError:
        raise Usage(f"{what}: {path!r} is not UTF-8 text") from None
    if not text.strip():
        raise Usage(f"{what}: {'standard input' if path == '-' else repr(path)} is empty")
    try:
        out = json.loads(text, object_pairs_hook=_once, parse_float=written)
        if "\\u" in text:
            json.dumps(out, ensure_ascii=False).encode()
        return out
    except json.JSONDecodeError as e:
        raise Usage(f"{what}: {path!r} is not valid JSON: {e.msg} at line {e.lineno}, column {e.colno}") from None
    except RecursionError:
        raise Usage(f"{what}: {path!r} is nested too deeply") from None
    except UnicodeEncodeError:
        raise Usage(f"{what}: {path!r} contains a broken Unicode character") from None
    except ValueError as e:
        raise Usage(f"{what}: {path!r} cannot be read: {str(e).split(';')[0]}") from None


def _once(pairs: list) -> dict:
    """JSON lets a key repeat and keeps the last one. In a plan that is always a mistake."""
    out = dict(pairs)
    if len(out) < len(pairs):
        names = [k for k, _ in pairs]
        raise ValueError(f"the key {next(k for k in names if names.count(k) > 1)!r} appears twice in one object")
    return out


def _save(path: str, text: str) -> None:
    """Write all of it or none of it."""
    try:
        if os.path.exists(path) and not os.path.isfile(path):  # such as /dev/null
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return
        fd, part = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".feasibly-")
        try:
            with open(fd, "w", encoding="utf-8") as f:
                f.write(text)
            if os.name == "posix":
                os.chmod(part, os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o666 & ~_umask())
            os.replace(part, path)
        except BaseException:
            os.unlink(part)
            raise
    except OSError as e:
        raise Usage(f"--out: cannot write {path!r}: {'that is a folder' if os.path.isdir(path) else e.strerror}") from None


def _umask() -> int:
    now = os.umask(0)
    os.umask(now)
    return now


def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _utf8() -> bool:
    return (getattr(sys.stdout, "encoding", None) or "").lower().replace("-", "") in ("utf8", "utf8sig")


def dump(obj: dict, plain: bool | None = None) -> str:
    """One top-level key per line: easy to skim, light on tokens. Escapes to ASCII where the output cannot carry more."""
    plain = not _utf8() if plain is None else plain
    return "{" + ",\n ".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=plain)}" for k, v in obj.items()) + "}"


def _json(v, plain: bool, pad: str = "") -> str:
    """Indented JSON that writes every number back with the digits it came with."""
    if isinstance(v, Written):
        return v.text
    if isinstance(v, (dict, list)) and v:
        inner = pad + "  "
        rows = [f"{json.dumps(k, ensure_ascii=plain)}: {_json(x, plain, inner)}" for k, x in v.items()] if isinstance(v, dict) \
            else [_json(x, plain, inner) for x in v]
        a, b = "{}" if isinstance(v, dict) else "[]"
        return f"{a}\n{inner}" + f",\n{inner}".join(rows) + f"\n{pad}{b}"
    return json.dumps(v, ensure_ascii=plain)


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
    s.add_argument("--time", type=float, default=10, metavar="SECONDS",
                   help="search limit (default 10). Explaining a dead end can take 60%% more")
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
    s = cmd("mcp", "serve the same tools over MCP (needs: pip install 'mcp>=2')")
    s.add_argument("--http", metavar="HOST:PORT", help="serve over HTTP at /mcp instead of standard input. No login: put it "
                   "behind your own proxy before opening it to the internet")
    s.add_argument("--allow-host", action="append", default=[], metavar="NAME",
                   help="with --http: also answer requests sent to this host name. Only localhost is answered by default")
    return ap


def _run(a: argparse.Namespace) -> int:
    if a.cmd == "example" and a.kind == "impossible":
        print(json.dumps(IMPOSSIBLE, indent=2))
        return OK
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
        if a.http and (bad := [h for h in a.allow_host if "/" in h or not h]):
            raise Usage(f"--allow-host takes a host name, without https:// or a path, not {bad[0]!r}")
        serve(a.http, a.allow_host)
    elif a.cmd == "apply":
        problem, r = _load(a.problem, "problem"), _load(a.result, "result")
        fixes = r.get("fixes") if isinstance(r, dict) else None
        fixes = fixes if isinstance(fixes, list) else []
        if not 1 <= a.fix <= len(fixes):
            raise Usage(f"--fix {a.fix}: the result has {len(fixes)} fixes" + (f", so use 1 to {len(fixes)}" if fixes else ""))
        fix = fixes[a.fix - 1]
        try:
            fixed = apply_patch(problem, fix.get("patch") if isinstance(fix, dict) else None)
        except PatchError as e:
            raise Usage(f"--fix {a.fix} does not fit this problem: {e}") from None
        print(_json(fixed, plain=not _utf8()))
    elif a.cmd == "view":
        from .view import page

        if a.out != "-" and any(f != "-" and _same_file(f, a.out) for f in (a.problem, a.plan)):
            raise Usage("--out is one of the input files, choose another name")
        html = page(_load(a.problem, "problem"), _load(a.plan, "plan"))
        if a.out == "-":
            print(html if _utf8() else html.encode("ascii", "xmlcharrefreplace").decode())
        else:
            _save(a.out, html)
            print(json.dumps({"wrote": a.out}))
    elif a.cmd == "check":
        problem, plan = _load(a.problem, "problem"), _load(a.plan, "plan")
        if isinstance(problem, dict) and "status" in problem and isinstance(plan, dict) and "status" not in plan and "kind" in plan:
            raise Usage("the first file is a result and the second is a problem: swap them")
        r = check(problem, plan)
        if a.text or (sys.stdout.isatty() and not a.json):
            print("Valid: every rule holds." if r["valid"] else
                  "Not valid:\n" + "\n".join(f"  - {v['text']}" for v in r["violations"]))
        else:
            print(dump(r))
        return OK if r["valid"] else BROKEN_RULES
    elif a.cmd == "solve":
        if not 0 < a.time <= 3600:
            raise Usage("--time must be above zero and at most 3600")
        if a.out and a.problem != "-" and _same_file(a.problem, a.out):
            raise Usage("--out is the problem file itself, choose another name")
        problem = _load(a.problem, "problem")
        keep = _load(a.keep, "--keep") if a.keep else None
        r = solve(problem, keep=keep, time_limit=a.time, explain=not a.no_explain)
        if a.out and "plan" not in r and a.keep and a.keep != "-" and _same_file(a.keep, a.out):
            r.setdefault("notes", []).append(f"No plan was found, so {a.out} still holds the previous one.")
        elif a.out:
            _save(a.out, dump(r, plain=False) + "\n")
        print(_pretty(problem, r) if a.text or (sys.stdout.isatty() and not a.json) else dump(r))
        return {"infeasible": NO_PLAN, "unknown": NO_ANSWER}.get(r["status"], OK)
    return OK


def _replace_old_answer(a: argparse.Namespace, err: dict) -> None:
    """An old plan left in the output file would look like the answer. A file that is also an input stays as it is."""
    if a.cmd != "solve" or not a.out or any(f and f != "-" and _same_file(f, a.out) for f in (a.problem, a.keep)):
        return
    try:
        _save(a.out, dump(err, plain=False) + "\n")
    except Usage as also:
        if str(also) != err["errors"][0].get("message"):
            err["errors"].append({"message": str(also)})


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = _parser()
    a = ap.parse_args(argv)
    if not a.cmd:
        print(HELP, end="")
        return OK
    try:
        return _run(a)
    except BrokenPipeError:
        sys.stderr.close()
        return OK
    except Exception as e:
        known = isinstance(e, (InputError, Usage))
        err = {"status": "bad_input", "errors": [{"message": str(e)}]}
        if isinstance(e, InputError):
            err = {"status": "bad_input", "errors": e.errors, "help": "feasibly guide <kind> lists every field"}
        elif not known:
            err = {"status": "error", "errors": [{"message": f"{type(e).__name__}: {e}"}],
                   "help": "this is a bug in feasibly: please report it with the problem file"}
        _replace_old_answer(a, err)
        print(dump(err))
        return BAD_INPUT if known else 1


if __name__ == "__main__":
    sys.exit(main())
