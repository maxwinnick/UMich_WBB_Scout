"""Tool registry shared by the MCP server and the in-app AI Assistant.

Each workstream registers plain functions in its own module, app/tools/<area>.py:

    from app.tools import tool

    @tool(read_only=True)
    def get_team(team_id: str, season_year: int | None = None) -> str:
        '''Team breakdown: style, roster, needs, incoming.

        Args:
            team_id: Synergy team id (from list_teams / search).
            season_year: Spring year of the season, e.g. 2026 for 2025-26. Defaults to latest.
        '''
        ...

Rules:
- Return a string (markdown) or a JSON-serializable dict/list. Keep outputs compact (top-N, rounded).
- The first docstring line is the tool description; `Args:` lines describe parameters.
- Mark anything that writes (labels, ingests) with read_only=False.

`load_all()` imports every module in this package so registration happens.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import re
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Tool:
    name: str
    description: str
    fn: Callable[..., Any]
    read_only: bool = True
    input_schema: dict = field(default_factory=dict)

    def call(self, **kwargs: Any) -> Any:
        return self.fn(**kwargs)


REGISTRY: dict[str, Tool] = {}

_PY_TO_JSON = {str: "string", int: "integer", float: "number", bool: "boolean", dict: "object", list: "array"}


def _json_type(tp: Any) -> dict:
    origin = typing.get_origin(tp)
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(tp) if a is not type(None)]
        return _json_type(args[0]) if len(args) == 1 else {"anyOf": [_json_type(a) for a in args]}
    if origin is typing.Literal:
        return {"type": "string", "enum": list(typing.get_args(tp))}
    if origin in (list, list):
        (item,) = typing.get_args(tp) or (str,)
        return {"type": "array", "items": _json_type(item)}
    return {"type": _PY_TO_JSON.get(tp, "string")}


def _parse_doc(doc: str) -> tuple[str, dict[str, str]]:
    doc = inspect.cleandoc(doc or "")
    parts = re.split(r"\n\s*Args:\s*\n", doc, maxsplit=1)
    summary = parts[0].strip()
    params: dict[str, str] = {}
    if len(parts) > 1:
        for m in re.finditer(r"^\s*(\w+)\s*(?:\([^)]*\))?:\s*(.+?)(?=^\s*\w+\s*(?:\([^)]*\))?:|\Z)", parts[1], re.MULTILINE | re.DOTALL):
            params[m.group(1)] = " ".join(m.group(2).split())
    return summary, params


def _schema(fn: Callable) -> dict:
    sig = inspect.signature(fn)
    hints = typing.get_type_hints(fn)
    _, pdocs = _parse_doc(fn.__doc__ or "")
    props, required = {}, []
    for name, p in sig.parameters.items():
        prop = _json_type(hints.get(name, str))
        if name in pdocs:
            prop["description"] = pdocs[name]
        if p.default is not inspect.Parameter.empty and p.default is not None:
            prop["default"] = p.default
        if p.default is inspect.Parameter.empty:
            required.append(name)
        props[name] = prop
    return {"type": "object", "properties": props, "required": required}


def tool(name: str | None = None, read_only: bool = True) -> Callable:
    """Register a function as a tool (see module docstring)."""
    def deco(fn: Callable) -> Callable:
        summary, _ = _parse_doc(fn.__doc__ or "")
        t = Tool(name=name or fn.__name__, description=summary or fn.__name__, fn=fn, read_only=read_only,
                 input_schema=_schema(fn))
        if t.name in REGISTRY and REGISTRY[t.name].fn is not fn:
            raise ValueError(f"duplicate tool name: {t.name}")
        REGISTRY[t.name] = t
        return fn
    return deco


def load_all() -> dict[str, Tool]:
    """Import every app/tools/<area>.py so their @tool decorators run."""
    pkg = importlib.import_module(__name__)
    for m in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda m: m.name):
        importlib.import_module(f"{__name__}.{m.name}")
    return REGISTRY


def call(name: str, arguments: dict | None = None) -> Any:
    if name not in REGISTRY:
        load_all()
    return REGISTRY[name].call(**(arguments or {}))
