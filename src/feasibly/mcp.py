"""The same three verbs over MCP. Kept small so it costs little context."""

from __future__ import annotations

import os
import re
import sys
import threading
from typing import Annotated, Any, Literal

from . import __version__, engine
from .guide import guide, kinds_text
from .kinds import KINDS
from .spec import InputError

INTRO = """Finds plans that satisfy every rule: staff rosters, delivery routes, task schedules, \
seating and team assignments, budget picks. It takes seconds and checks every rule, so prefer it to working such plans out by hand. \
Call planning_guide for a kind first; it lists the fields. If a plan is impossible, solve_plan says \
which rules collide and offers fixes that were tested and work."""


#: Each solve uses several threads, so a busy server lines requests up instead of running them all at once.
_turns = threading.BoundedSemaphore(2)


def _safe(fn, *args, **kw) -> dict:
    try:
        with _turns:
            return fn(*args, **kw)
    except InputError as e:
        return {"status": "bad_input", "errors": e.errors, "help": "call planning_guide(kind) for every field"}


def build():
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError as e:
        raise SystemExit("feasibly mcp needs the MCP SDK, version 2 or later: pip install 'mcp>=2'") from e
    from mcp.types import ToolAnnotations

    app = MCPServer("feasibly", instructions=INTRO, version=__version__, log_level="WARNING")
    pure = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

    @app.tool(annotations=pure)
    def planning_guide(kind: Literal["roster", "route", "schedule", "assign", "select"] | None = None) -> str:
        """Fields and a worked example for one kind of plan. Leave kind out to see what each is for."""
        return guide(kind) if kind else kinds_text().replace("feasibly guide <kind>", "planning_guide(kind)")

    @app.tool(annotations=pure)
    def solve_plan(
        problem: Annotated[dict[str, Any], "the problem, as planning_guide describes it"],
        keep: Annotated[dict[str, Any] | None, "an earlier plan or result; the new plan changes as little as possible"] = None,
        time_limit: Annotated[float, "seconds to search, at most 60"] = 10,
    ) -> dict[str, Any]:
        """Find the best plan that satisfies every rule, or say which rules collide and which tested fixes work.

        The answer is in `plan`. Each entry in `fixes` has a `patch` (JSON Patch, RFC 6902): apply it to the problem exactly
        as you sent it, then call solve_plan again. Fixes change someone's rules, so ask before applying one."""
        return _safe(engine.solve, problem, keep=keep, time_limit=max(0.5, min(time_limit, 60)))

    @app.tool(annotations=pure)
    def check_plan(problem: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
        """Test any plan, yours or a person's, against every rule. Lists each violation in plain words."""
        return _safe(engine.check, problem, plan)

    return app


def guard(names: list[str]):
    """Only answer requests addressed to localhost or a listed name, so a web page cannot reach the server through a browser."""
    from mcp.server.transport_security import TransportSecuritySettings

    names = ["localhost", "127.0.0.1", "[::1]", *names]
    return TransportSecuritySettings(
        allowed_hosts=[h for n in names for h in ((n,) if re.search(r":\d+$", n) else (n, f"{n}:*"))],
        allowed_origins=[f"{way}://{h}" for n in names for way in ("http", "https")
                         for h in ((n,) if re.search(r":\d+$", n) else (n, f"{n}:*"))])


def serve(http: str | None = None, allow: list[str] | None = None) -> None:
    """stdio by default; `http` as HOST:PORT serves Streamable HTTP at /mcp, keeping no state between calls."""
    if http is None:
        build().run("stdio")
        return
    host, _, port = http.rpartition(":")
    if host.strip("[]") not in ("", "localhost", "127.0.0.1", "::1"):
        print(f"feasibly: {host} can be reached from other machines and there is no login. Put a proxy with one in front.", file=sys.stderr)
    extra = [h.strip() for h in os.environ.get("FEASIBLY_ALLOW_HOSTS", "").split(",") if h.strip()]
    build().run("streamable-http", host=host.strip("[]") or "127.0.0.1", port=int(port), stateless_http=True, json_response=True,
                max_request_body_size=1_000_000, transport_security=guard((allow or []) + extra))


assert set(KINDS) == {"roster", "route", "schedule", "assign", "select"}
