"""The command line, the MCP server and the HTML view, used the way a caller would."""

import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

from feasibly import KINDS, solve
from feasibly.view import page

ROOT = pathlib.Path(__file__).parent.parent


def cli(*args, stdin=None):
    r = subprocess.run([sys.executable, "-m", "feasibly", *args], input=stdin, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout, r.stderr


@pytest.mark.parametrize("kind", KINDS)
def test_round_trip(kind, tmp_path):
    prob, res, html = tmp_path / "p.json", tmp_path / "r.json", tmp_path / "v.html"
    code, out, _ = cli("example", kind)
    assert code == 0
    prob.write_text(out)
    code, out, err = cli("solve", str(prob))
    assert (code, err) == (0, "") and json.loads(out)["status"] == "optimal"
    res.write_text(out)
    assert cli("check", str(prob), str(res))[0] == 0
    assert cli("view", str(prob), str(res), "-o", str(html))[0] == 0 and "Every rule holds" in html.read_text()
    assert json.loads(cli("solve", str(prob), "--keep", str(res))[1])["changes"] == []
    assert cli("solve", str(prob), "--text")[1].startswith("Plan found")
    assert json.loads(cli("schema", kind)[1])["required"]


def test_dead_end_then_fix(tmp_path):
    p = json.loads(json.dumps(KINDS["select"].EXAMPLE))
    p["options"][0]["must"] = p["options"][3]["must"] = True
    prob, res = tmp_path / "p.json", tmp_path / "r.json"
    prob.write_text(json.dumps(p))
    code, out, _ = cli("solve", str(prob))
    assert code == 3 and json.loads(out)["fixes"]
    res.write_text(out)
    code, fixed, _ = cli("apply", str(prob), str(res), "--fix", "1")
    assert code == 0 and cli("solve", "-", stdin=fixed)[0] == 0
    assert cli("apply", str(prob), str(res), "--fix", "9")[0] == 2


@pytest.mark.parametrize("args,stdin,words", [
    (("solve", "nope.json"), None, "cannot read"), (("solve", "-"), "{oops", "not valid JSON"),
    (("solve", "-"), "[]", "must be a JSON object"), (("guide", "rooster"), None, "did you mean 'roster'?"),
])
def test_errors_are_json_on_stdout(args, stdin, words):
    code, out, err = cli(*args, stdin=stdin)
    assert code == 2 and err == "" and json.loads(out)["status"] == "bad_input" and words in out


def test_check_exit_code(tmp_path):
    code, out, _ = cli("check", "-", str(_write(tmp_path, {"picked": ["trade show", "new landing page"]})),
                       stdin=json.dumps(KINDS["select"].EXAMPLE))
    assert code == 5 and json.loads(out)["violations"][0]["text"] == "uses 10500 usd, over 10000"


def _write(tmp_path, obj):
    f = tmp_path / "x.json"
    f.write_text(json.dumps(obj))
    return f


def test_out_file_and_powershell_encoding(tmp_path):
    prob, res = tmp_path / "p.json", tmp_path / "r.json"
    prob.write_bytes(json.dumps(KINDS["select"].EXAMPLE).encode("utf-16"))
    code, out, _ = cli("solve", str(prob), "-o", str(res))
    assert code == 0 and json.loads(out) == json.loads(res.read_text())
    assert cli("solve", str(prob), "-o", str(tmp_path / "no" / "r.json"))[0] == 2


def test_view_escapes_names():
    p = {"kind": "select", "name": "<script>x</script>", "options": [{"id": "<img onerror=x>", "value": 1}]}
    html = page(p, solve(p))
    assert "<script" not in html and "<img" not in html


@pytest.mark.parametrize("kind", KINDS)
def test_guide_mentions_every_field(kind):
    text = cli("guide", kind)[1]

    def names(f):
        for k, x in (f.fields or {}).items():
            yield k
            for y in [x, x.of, *(x.alts or []), *((x.of.alts if x.of else None) or [])]:
                if y:
                    yield from names(y)

    for n in set(names(KINDS[kind].FIELDS)):
        assert re.search(rf"^\s*{n}\*?: ", text, re.M), n


def test_mcp_session():
    pytest.importorskip("mcp.server.mcpserver")
    import asyncio

    from mcp import Client, StdioServerParameters

    async def go():
        async with Client(StdioServerParameters(command=sys.executable, args=["-m", "feasibly", "mcp"])) as c:
            tools = (await c.list_tools()).tools
            assert {t.name for t in tools} == {"planning_guide", "solve_plan", "check_plan"}
            guide = await c.call_tool("planning_guide", {"kind": "route"})
            assert "vehicles*" in guide.content[0].text
            r = await c.call_tool("solve_plan", {"problem": KINDS["route"].EXAMPLE})
            assert r.structured_content["status"] == "optimal"
            ok = await c.call_tool("check_plan", {"problem": KINDS["route"].EXAMPLE, "plan": r.structured_content})
            assert ok.structured_content["valid"]
            bad = await c.call_tool("solve_plan", {"problem": {"kind": "rooster"}})
            assert bad.structured_content["status"] == "bad_input" and not bad.is_error

    asyncio.run(go())


def test_mcp_over_http():
    pytest.importorskip("mcp.server.mcpserver")
    import asyncio
    import socket
    import time

    from mcp import Client

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen([sys.executable, "-m", "feasibly", "mcp", "--http", f"127.0.0.1:{port}"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)

        async def go():
            async with Client(f"http://127.0.0.1:{port}/mcp") as c:
                r = await c.call_tool("solve_plan", {"problem": KINDS["assign"].EXAMPLE})
                assert r.structured_content["status"] == "optimal"

        asyncio.run(go())
    finally:
        server.terminate()
        server.wait(10)
    assert cli("mcp", "--http", "nope")[0] == 2


# Found in review before the first release

@pytest.mark.parametrize("text,words", [
    ('{"kind": "roster", "shifts": [], "people": [{"id": "a", "prefers": [' + "[" * 100_000 + "]" * 100_000 + "]}]}", "nested too deeply"),
    ("1" * 5000, "cannot be read"),
    ('{"kind": "select", "options": [{"id": "\\ud800", "value": 1}]}', "broken Unicode"),
    ('{"kind": "select", "options": [], "pick": {"min": 1, "min": 0}}', "appears twice"),
    ('{"kind": "select", "options": [{"id": "a", "value": NaN}]}', "expected a number"),
])
def test_odd_json_gets_a_plain_error(text, words):
    code, out, err = cli("solve", "-", stdin=text)
    assert code == 2 and err == "" and words in out


@pytest.mark.parametrize("seconds", ["nan", "0", "-1", "inf"])
def test_odd_time_limits(seconds):
    assert cli("solve", "-", "--time", seconds, stdin=json.dumps(KINDS["select"].EXAMPLE))[0] == 2


def test_a_failed_solve_does_not_leave_an_old_answer_behind(tmp_path):
    good, bad, out = _write(tmp_path, KINDS["select"].EXAMPLE), tmp_path / "bad.json", tmp_path / "r.json"
    bad.write_text('{"kind": "select"}')
    assert cli("solve", str(good), "-o", str(out))[0] == 0
    assert cli("solve", str(bad), "-o", str(out))[0] == 2 and json.loads(out.read_text())["status"] == "bad_input"
    # Unless that file is also the plan being kept: then it is input, and stays.
    assert cli("solve", str(good), "-o", str(out))[0] == 0
    assert cli("solve", str(bad), "--keep", str(out), "-o", str(out))[0] == 2 and json.loads(out.read_text())["status"] == "optimal"
    assert [f.name for f in tmp_path.iterdir() if f.name.startswith(".")] == []


@pytest.mark.parametrize("fix", [{}, 7, {"patch": [{"op": "test", "path": "/kind", "value": "x"}]},
                                 {"patch": [{"op": "remove", "path": "/people/99"}]}])
def test_apply_refuses_patches_it_does_not_understand(fix, tmp_path):
    prob, res = _write(tmp_path, KINDS["roster"].EXAMPLE), tmp_path / "r.json"
    res.write_text(json.dumps({"fixes": [fix]}))
    code, out, err = cli("apply", str(prob), str(res))
    assert code == 2 and err == "" and json.loads(out)["status"] == "bad_input"


def test_the_readme_walkthrough(tmp_path):
    """Every step the README shows, with the output it promises."""
    prob, res, new, html = (tmp_path / n for n in ("problem.json", "result.json", "fixed.json", "plan.html"))
    prob.write_text(cli("example", "impossible")[1])
    code, out, _ = cli("solve", str(prob), "-o", str(res))
    # Both are equally good, so the order can differ between solver versions.
    assert code == 3 and sorted(f["do"] for f in json.loads(out)["fixes"]) == [
        ["Ask Ben to work despite being unavailable (sun)"], ["Ask Cal to work despite being unavailable (sun)"]]
    new.write_text(cli("apply", str(prob), str(res), "--fix", "1")[1])
    assert cli("solve", str(new), "-o", str(res))[0] == 0
    assert cli("view", str(new), str(res), "-o", str(html))[0] == 0 and "Every rule holds" in html.read_text()


def test_http_only_answers_known_hosts(monkeypatch):
    pytest.importorskip("mcp.server.mcpserver")
    from starlette.testclient import TestClient

    from feasibly.mcp import build, guard

    ask = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
           "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}

    def codes(names):
        app = build().streamable_http_app(host="0.0.0.0", stateless_http=True, json_response=True, transport_security=guard(names))
        with TestClient(app) as c:
            for host, origin in [("127.0.0.1:8000", None), ("localhost", "http://localhost:3000"), ("evil.test", None),
                                 ("127.0.0.1:8000", "https://evil.test"), ("plans.example.com", "https://plans.example.com")]:
                h = {"Host": host, "Accept": "application/json, text/event-stream", **({"Origin": origin} if origin else {})}
                yield c.post("/mcp", headers=h, json=ask).status_code

    assert list(codes([])) == [200, 200, 421, 403, 421]
    assert list(codes(["plans.example.com"])) == [200, 200, 421, 403, 200]


def test_digits_are_not_lost_on_the_way_in():
    many = "too many digits"
    for limit, use, words in ((1, "1.0000000000000000000000000001", "decimal places"), (0, "1e-40", "decimal places"), (0, "1e-400", many),
                              (0, "1e-9999999999999999999999", many), (1, "1." + "0" * 60 + "1", many)):
        text = '{"kind": "select", "limits": {"x": %s}, "options": [{"id": "a", "must": true, "uses": {"x": %s}}]}' % (limit, use)
        code, out, _ = cli("solve", "-", stdin=text)
        assert code == 2 and words in out


def test_names_survive_an_old_console(tmp_path):
    f = tmp_path / "p.json"
    f.write_text('{"kind": "select", "options": [{"id": "東京", "value": 1}]}', encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "feasibly", "solve", str(f)], capture_output=True,
                       env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"})
    assert r.returncode == 0 and json.loads(r.stdout)["plan"]["picked"] == ["東京"]


def test_a_broken_key_gets_a_plain_error():
    code, out, _ = cli("solve", "-", stdin='{"kind": "select", "options": [{"id": "a"}], "\\ud800": 1}')
    assert code == 2 and "broken Unicode" in out


def test_the_previous_plan_is_never_overwritten_by_an_error(tmp_path):
    keep, link = tmp_path / "LastPlan.json", tmp_path / "other.json"
    keep.write_text('{"picked": []}')
    try:
        os.link(keep, link)
    except OSError:
        pytest.skip("no hard links here")
    names = [link] + ([tmp_path / "lastplan.json"] if (tmp_path / "lastplan.json").exists() else [])
    for name in names:
        assert cli("solve", "-", "--keep", str(keep), "-o", str(name), stdin='{"kind": "nope"}')[0] == 2
        assert keep.read_text() == '{"picked": []}'


def test_no_plan_never_replaces_the_previous_one(tmp_path):
    keep = tmp_path / "plan.json"
    keep.write_text('{"picked": []}')
    impossible = '{"kind": "select", "options": [{"id": "a"}], "pick": {"min": 2}}'
    code, out, _ = cli("solve", "-", "--keep", str(keep), "-o", str(keep), stdin=impossible)
    assert code == 3 and keep.read_text() == '{"picked": []}' and "still holds the previous" in out
    problem = _write(tmp_path, KINDS["select"].EXAMPLE)
    before = problem.read_text()
    assert cli("solve", str(problem), "-o", str(problem))[0] == 2 and problem.read_text() == before


def test_a_fix_leaves_every_other_number_alone(tmp_path):
    """8.1666666666666667 hours is 490 minutes. Rewriting it as 8.166666666666666 once made it 489."""
    problem, result = tmp_path / "p.json", tmp_path / "r.json"
    problem.write_text('{"kind": "roster", "people": [{"id": "Lee", "max_hours": 8.1666666666666667}], "may_bend": ["need"], '
                       '"shifts": [{"id": "AM", "start": "2027-01-04T08:00", "end": "2027-01-04T16:10", "need": 2}]}')
    assert cli("solve", str(problem), "-o", str(result))[0] == 3
    code, fixed, _ = cli("apply", str(problem), str(result))
    assert code == 0 and '"max_hours": 8.1666666666666667' in fixed
    assert json.loads(fixed)["shifts"][0]["need"] == 1
    assert cli("solve", "-", stdin=fixed)[0] == 0


def test_a_picture_never_replaces_the_problem_or_the_plan(tmp_path):
    problem, plan = _write(tmp_path, KINDS["select"].EXAMPLE), tmp_path / "plan.json"
    assert cli("solve", str(problem), "-o", str(plan))[0] == 0
    for f in (problem, plan):
        before = f.read_text()
        assert cli("view", str(problem), str(plan), "-o", str(f))[0] == 2 and f.read_text() == before


def test_plain_words_for_common_slips(tmp_path):
    problem, result = _write(tmp_path, KINDS["roster"].EXAMPLE), tmp_path / "r.json"
    assert cli("solve", str(problem), "-o", str(result))[0] == 0
    for args, stdin, words in [
        (("solve", str(tmp_path)), None, "that is a folder"), (("solve", str(problem), "-o", str(tmp_path)), None, "that is a folder"),
        (("solve", "-"), " ", "standard input is empty"), (("check", str(result), str(problem)), None, "swap them"),
    ]:
        code, out, err = cli(*args, stdin=stdin)
        assert code == 2 and words in out and err == "", out
    code, out, _ = cli("solve", "-", stdin='{"kind": "schedule", "start": "09:00", "tasks": [{"id": "a", "minutes": 0.5}]}')
    assert code == 2 and "got float 0.5" in out


def test_the_skill_and_the_guide_only_name_real_commands():
    skill = (ROOT / "skills/feasibly/SKILL.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`feasibly ([a-z]+)", skill))
    assert named and all(cli(c, "--help")[0] == 0 for c in named)
