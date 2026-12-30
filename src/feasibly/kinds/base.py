from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..spec import F, Problems, unknown


@dataclass
class Built:
    """What a kind hands back after writing its constraints."""

    vars: Any
    #: goal name -> (expression, "max" or "min")
    goals: dict = field(default_factory=dict)
    #: previous plan -> [(what the caller sees it called, expression to minimise)], most important first
    distance: Callable[[Any], list] | None = None
    #: given some seconds, add hints for a good starting plan (optional)
    seed: Callable[[float], None] | None = None
    #: goals whose numbers had to be rounded, so the best plan cannot be proven to the last digit
    rough: frozenset = frozenset()


def top(fields: dict[str, F], kind: str, goals: tuple, default_goal: list, bend: tuple, never: tuple) -> F:
    head = {
        "kind": F("str", f'always "{kind}"', req=True, enum=(kind,)),
        "name": F("str", "a label for people; not used by the solver"),
    }
    tail = {
        "goal": F("list", "what to optimise, most important first", of=F("str", enum=goals),
                  default=lambda: list(default_goal)),
        "may_bend": F("list", "rules that suggested fixes may touch. Default: " + ", ".join(bend),
                      of=F("str", enum=bend + never), default=lambda: list(bend)),
    }
    return F("obj", fields={**head, **fields, **tail})


def ids(items: list[dict], path: str, errs: Problems) -> dict[str, int]:
    """Map id -> index, reporting duplicates."""
    seen: dict[str, int] = {}
    for i, it in enumerate(items):
        k = it.get("id")
        if not isinstance(k, str):
            continue
        if not k.strip():
            errs.add(f"{path}/{i}/id", "is empty")
        if k in seen:
            errs.add(f"{path}/{i}/id", f"duplicate id {k!r} (also at {path}/{seen[k]})")
        else:
            seen[k] = i
    return seen


def small_enough(n: int, most: int, path: str, what: str, errs: Problems) -> None:
    """Refuse what would take minutes just to write down, instead of appearing to hang."""
    if n > most:
        errs.add(path, f"{what} is too big to solve in one go", "split it into smaller problems")


def known(name: Any, options, path: str, what: str, errs: Problems) -> bool:
    if name in options:
        return True
    errs.add(path, f"no {what} called {name!r}", unknown(name, options))
    return False


def join(names) -> str:
    names = [str(n) for n in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else "nobody"


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else many or word + 's'}"


def unlimited(holders, dims) -> list[str]:
    """A capacity that only some vehicles or groups give is easy to forget, so say it out loud."""
    return [f"{h.id} has no limit for {d}, so any amount fits" for h in holders for d in sorted(dims) if d not in h.cap][:5]
