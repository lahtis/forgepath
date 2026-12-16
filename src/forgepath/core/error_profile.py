"""Declarative paths and typed field predicates for provider error profiles."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from enum import Enum
from typing import Any


class _Absent(Enum):
    VALUE = "missing"


MISSING = _Absent.VALUE
PathSegment = str | int
FIELD_SOURCES = frozenset({
    "body", "headers", "text", "status", "http_status", "body_code", "provider_code",
    "provider", "model", "request", "exception",
})
_NO_VALUE = frozenset({"exists", "not_exists", "is_null", "is_empty"})
_TEXT = frozenset({"starts_with", "ends_with"})
_NUMERIC = frozenset({"gt", "gte", "lt", "lte"})
_SET = frozenset({"in", "not_in"})
_TYPES = {
    str: "string", int: "number", float: "number", bool: "boolean",
    list: "array", dict: "object", type(None): "null",
}


def valid_path(path: Any, *, allow_root: bool = False) -> bool:
    return isinstance(path, list) and (bool(path) or allow_root) and all(
        (type(segment) is str and bool(segment)) or (type(segment) is int and segment >= 0)
        for segment in path
    )


def read_path(value: Any, path: Sequence[PathSegment]) -> Any:
    for segment in path:
        if isinstance(value, Mapping) and isinstance(segment, str):
            value = value.get(segment, MISSING)
        elif isinstance(value, list):
            if not (
                (type(segment) is int and segment >= 0)
                or (type(segment) is str and segment.isascii() and segment.isdecimal())
            ):
                return MISSING
            try:
                value = value[int(segment)]
            except (IndexError, ValueError):
                return MISSING
        else:
            return MISSING
    return value


def value_state(value: Any) -> str:
    if value is MISSING:
        return "missing"
    if value is None:
        return "null"
    if type(value) in (str, list, dict) and not value:
        return "empty"
    return _TYPES.get(type(value), "unsupported")


def _number(value: Any) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _scalar(value: Any) -> bool:
    return value is None or type(value) in (str, bool) or _number(value)


def validate_field_predicate(predicate: Any) -> None:
    if not isinstance(predicate, dict) or set(predicate) - {"source", "path", "op", "value"}:
        raise ValueError("Expected a field predicate with source, path, op and optional value")
    source = predicate.get("source")
    if not isinstance(source, str) or source not in FIELD_SOURCES:
        raise ValueError("Unsupported field predicate source")
    if not valid_path(predicate.get("path", []), allow_root=True):
        raise ValueError("Expected a field path with non-empty keys or non-negative indices")

    op = predicate.get("op")
    value = predicate.get("value", MISSING)
    if not isinstance(op, str):
        raise ValueError("Expected a field predicate operator")
    if op in _NO_VALUE:
        valid = value is MISSING
    elif op in _TEXT:
        valid = isinstance(value, str)
    elif op in _NUMERIC:
        valid = _number(value)
    elif op in _SET:
        valid = isinstance(value, list) and bool(value) and all(_scalar(item) for item in value)
    elif op in ("eq", "ne", "contains"):
        valid = _scalar(value)
    elif op == "type_is":
        valid = isinstance(value, str) and value in _TYPES.values()
    else:
        raise ValueError(f"Unsupported field predicate operator: {op}")
    if not valid:
        raise ValueError(f"Invalid value for field predicate operator: {op}")


def _equal(left: Any, right: Any) -> bool:
    return (type(left) is type(right) or (_number(left) and _number(right))) and left == right


def matches_field(predicate: dict[str, Any], sources: Mapping[str, Any]) -> bool:
    actual = read_path(sources.get(predicate["source"], MISSING), predicate.get("path", ()))
    op = predicate["op"]
    if op == "exists":
        return actual is not MISSING
    if op == "not_exists":
        return actual is MISSING
    if actual is MISSING:
        return False

    expected = predicate.get("value")
    if op == "is_null":
        return actual is None
    if op == "is_empty":
        return value_state(actual) == "empty"
    if op == "type_is":
        return _TYPES.get(type(actual)) == expected
    if op == "eq":
        return _equal(actual, expected)
    if op == "ne":
        return not _equal(actual, expected)
    if op in _SET:
        contains = any(_equal(actual, item) for item in expected)
        return contains if op == "in" else not contains
    if op == "contains":
        if isinstance(actual, list):
            return any(_equal(item, expected) for item in actual)
        return isinstance(actual, (str, dict)) and isinstance(expected, str) and expected in actual
    if op == "starts_with":
        return isinstance(actual, str) and actual.startswith(expected)
    if op == "ends_with":
        return isinstance(actual, str) and actual.endswith(expected)
    if not (_number(actual) and _number(expected)):
        return False
    if op == "gt":
        return actual > expected
    if op == "gte":
        return actual >= expected
    if op == "lt":
        return actual < expected
    return actual <= expected
