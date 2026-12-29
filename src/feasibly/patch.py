"""The small part of JSON Patch (RFC 6902) that suggested fixes use: add, remove, replace."""

from __future__ import annotations

import copy
from typing import Any


def _walk(doc: Any, path: str):
    parts = [p.replace("~1", "/").replace("~0", "~") for p in path.split("/")[1:]]
    for p in parts[:-1]:
        doc = doc[int(p)] if isinstance(doc, list) else doc[p]
    return doc, parts[-1]


def apply_patch(doc: Any, ops: list[dict]) -> Any:
    """Return a patched copy. The input is left alone."""
    doc = copy.deepcopy(doc)
    for op in ops:
        parent, key = _walk(doc, op["path"])
        if isinstance(parent, list):
            if op["op"] == "add":
                parent.append(op["value"]) if key == "-" else parent.insert(int(key), op["value"])
            elif op["op"] == "remove":
                parent.pop(int(key))
            else:
                parent[int(key)] = op["value"]
        elif op["op"] == "remove":
            del parent[key]
        else:
            if op["op"] == "replace" and key not in parent:
                raise KeyError(f"nothing to replace at {op['path']}")
            parent[key] = copy.deepcopy(op["value"])
    return doc


def put(raw: Any, path: str, value: Any) -> dict:
    """A replace when the field exists in the caller's JSON, an add when it was defaulted."""
    parent, key = _walk(raw, path)
    exists = key in parent if isinstance(parent, dict) else True
    return {"op": "replace" if exists else "add", "path": path, "value": value}


def drop(path: str) -> dict:
    return {"op": "remove", "path": path}


def order(ops: list[dict]) -> list[dict]:
    """Put list removals last, highest index first, so earlier removals do not shift later ones."""

    def key(op):
        head, _, tail = op["path"].rpartition("/")
        return (op["op"] == "remove", head, -int(tail) if tail.isdigit() else 0)

    seen, out = set(), []
    for op in sorted(ops, key=key):
        sig = (op["op"], op["path"])
        if sig not in seen:
            seen.add(sig)
            out.append(op)
    return out
