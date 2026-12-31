"""Rosters, routes, schedules and other plans that hold up. Built for agents to call."""

from .engine import check, solve
from .kinds import KINDS
from .patch import apply_patch
from .spec import InputError

__all__ = ["KINDS", "InputError", "apply_patch", "check", "solve"]
__version__ = "0.1.1"
