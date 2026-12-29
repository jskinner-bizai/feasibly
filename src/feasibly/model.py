"""A thin layer over CP-SAT where every limit the caller wrote is a named rule.

In a normal solve a rule is just a hard constraint. In a relaxed solve each rule gets a slack
variable, so the same model can answer "which rules collide?" and "what is the smallest change
that makes this work?".
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ortools.sat.python import cp_model


@dataclass
class Rule:
    kind: str
    text: str
    #: Cost of bending this rule at all, and per unit bent. Lower is suggested first.
    base: int = 10
    unit: int = 0
    #: amount bent -> (plain sentence, JSON Patch ops)
    fix: Callable[[int], tuple[str, list[dict]]] | None = None
    #: Slack is only meaningful in steps of this size.
    step: int = 1
    #: The solver only learns that this has to bend, not how far, so try this many sizes.
    tries: int = 1


class Model:
    def __init__(self, relax: bool = False):
        self.m = cp_model.CpModel()
        self.relax = relax
        self.rules: list[Rule] = []
        self.slacks: list = []
        self.tight: list = []
        self._n = 0

    def flag(self, name: str = "b"):
        self._n += 1
        return self.m.new_bool_var(f"{name}{self._n}")

    def num(self, lo: int, hi: int, name: str = "n"):
        self._n += 1
        return self.m.new_int_var(lo, hi, f"{name}{self._n}")

    def give(self, rule: Rule, most: int):
        """How far `rule` may bend: 0 in a normal solve, a variable in a relaxed one."""
        if not self.relax:
            return 0
        most = max(1, int(most))
        if rule.step > 1:
            k = self.num(0, -(-most // rule.step), "k")
            s = self.num(0, rule.step * -(-most // rule.step), "s")
            self.m.add(s == rule.step * k)
        else:
            s = self.num(0, most, "s")
        t = self.flag("tight")
        self.m.add(s == 0).only_enforce_if(t)
        self.m.add(s >= 1).only_enforce_if(~t)
        self.rules.append(rule)
        self.slacks.append(s)
        self.tight.append(t)
        return s


STATUS = {cp_model.OPTIMAL: "optimal", cp_model.FEASIBLE: "feasible",
          cp_model.INFEASIBLE: "infeasible", cp_model.UNKNOWN: "unknown",
          cp_model.MODEL_INVALID: "invalid_model"}


def run(model: cp_model.CpModel, seconds: float, workers: int = 8, just_hint: bool = False
        ) -> tuple[str, cp_model.CpSolver]:
    s = cp_model.CpSolver()
    p = s.parameters
    # Only evaluate the hinted plan: quick, and enough to have something to fall back on.
    p.fix_variables_to_their_hinted_value = just_hint
    p.max_time_in_seconds = max(0.05, seconds)
    p.num_workers = workers
    p.random_seed = 7
    # Same input, same answer (as long as the clock does not cut the search short).
    p.interleave_search = workers > 1
    status = STATUS[s.solve(model)]
    if status == "invalid_model":
        raise RuntimeError("internal error: invalid model: " + model.validate())
    return status, s
