from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any, get_args, get_origin, get_type_hints


def _json_type(tp: Any) -> dict[str, Any]:
    origin = get_origin(tp)
    args = get_args(tp)
    if tp in (str,):
        return {"type": "string"}
    if tp in (int,):
        return {"type": "integer"}
    if tp in (float,):
        return {"type": "number"}
    if tp in (bool,):
        return {"type": "boolean"}
    if origin is list:
        item = _json_type(args[0]) if args else {}
        return {"type": "array", "items": item}
    if origin is dict:
        return {"type": "object"}
    if origin is type(None):
        return {"type": "null"}
    # Optional[X] / Union[X, None]
    if origin is not None and str(origin).endswith("Union") or getattr(origin, "__name__", "") == "Union":
        non_none = [a for a in args if a is not type(None)]
        if len(non_none) == 1:
            schema = _json_type(non_none[0])
            # represent optionality by omitting from required at caller; keep base type
            return schema
        return {}
    return {}


def build_parameters_schema(func: Callable[..., Any]) -> dict[str, Any]:
    """Build a simple JSON-schema-like parameters object from function signature."""
    sig = inspect.signature(func)
    try:
        hints = get_type_hints(func)
    except Exception:
        hints = {}
    props: dict[str, Any] = {}
    required: list[str] = []
    for name, param in sig.parameters.items():
        if name in {"self", "ctx", "context"}:
            continue
        hint = hints.get(name, param.annotation)
        schema = _json_type(hint) if hint is not inspect._empty else {}
        if not schema:
            schema = {"type": "string"}
        props[name] = schema
        default = param.default
        if default is inspect._empty:
            required.append(name)
        else:
            props[name]["default"] = default
    out: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        out["required"] = required
    return out
