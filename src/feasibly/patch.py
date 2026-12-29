"""The small part of JSON Patch (RFC 6902) that suggested fixes use: add, remove, replace."""

from __future__ import annotations

import copy
import re
from typing import Any


class PatchError(ValueError):
    """The patch is malformed or does not fit the document."""


_NUMBER = re.compile(r"0|[1-9][0-9]{0,8}")


def _index(key: str, size: int, path: str) -> int:
    if not _NUMBER.fullmatch(key) or int(key) >= size:
        raise PatchError(f"no entry {key!r} in the list at {path}")
    return int(key)


def _walk(doc: Any, path: str):
    if not isinstance(path, str) or not path.startswith("/"):
        raise PatchError(f"{path!r} is not a path; paths start with /")
    parts = [p.replace("~1", "/").replace("~0", "~") for p in path.split("/")[1:]]
    for p in parts[:-1]:
        if isinstance(doc, list):
            doc = doc[_index(p, len(doc), path)]
        elif isinstance(doc, dict) and p in doc:
            doc = doc[p]
        else:
            raise PatchError(f"nothing at {path}")
    if not isinstance(doc, (dict, list)):
        raise PatchError(f"nothing at {path}")
    return doc, parts[-1]


def apply_patch(doc: Any, ops: list[dict]) -> Any:
    """Return a patched copy. The input is left alone. Raises PatchError when the patch does not fit."""
    doc = copy.deepcopy(doc)
    if not isinstance(ops, list):
        raise PatchError("a patch is a list of operations")
    for op in ops:
        do = op.get("op") if isinstance(op, dict) else None
        if do not in ("add", "remove", "replace"):
            raise PatchError(f"unsupported operation {do!r}; use add, remove or replace")
        if do != "remove" and "value" not in op:
            raise PatchError(f"{do} needs a value")
        parent, key = _walk(doc, op.get("path"))
        value = copy.deepcopy(op.get("value"))
        if isinstance(parent, list):
            if do == "add":
                parent.insert(len(parent) if key == "-" else _index(key, len(parent) + 1, op["path"]), value)
            elif do == "remove":
                parent.pop(_index(key, len(parent), op["path"]))
            else:
                parent[_index(key, len(parent), op["path"])] = value
        else:
            if do != "add" and key not in parent:
                raise PatchError(f"nothing to {do} at {op['path']}")
            if do == "remove":
                del parent[key]
            else:
                parent[key] = value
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
        return (op["op"] == "remove", head, -int(tail) if _NUMBER.fullmatch(tail) else 0)

    seen, out = set(), []
    for op in sorted(ops, key=key):
        sig = (op["op"], op["path"])
        if sig not in seen:
            seen.add(sig)
            out.append(op)
    return out
