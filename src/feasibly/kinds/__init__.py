"""The problem kinds feasibly understands."""

from __future__ import annotations

from . import assign, roster, route, schedule, select

KINDS = {k.NAME: k for k in (roster, route, schedule, assign, select)}
