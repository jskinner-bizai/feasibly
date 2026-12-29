"""The command line, the MCP server and the HTML view, used the way a caller would."""

import json
import re
import subprocess
import sys

import pytest

from feasibly import KINDS, solve
from feasibly.view import page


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
