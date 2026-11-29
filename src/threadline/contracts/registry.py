"""Type string to payload model, schema versions, and upcasters.

A type string never changes meaning. A payload that has to change gets a new
version, and an upcaster turns the old shape into the new one, so old logs
still load.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from threadline.contracts.envelope import Kind, Payload

_PAYLOADS: dict[tuple[str, int], type[Payload]] = {}
_LATEST: dict[str, int] = {}
_UPCASTERS: dict[tuple[str, int], Callable[[dict[str, Any]], dict[str, Any]]] = {}


def event_type[P: type[Payload]](type_: str, kind: Kind, version: int = 1) -> Callable[[P], P]:
    def register(cls: P) -> P:
        key = (type_, version)
        if key in _PAYLOADS and _PAYLOADS[key] is not cls:
            raise ValueError(f"event type {type_} v{version} is already registered")
        cls.TYPE, cls.VERSION, cls.KIND = type_, version, kind
        _PAYLOADS[key] = cls
        _LATEST[type_] = max(_LATEST.get(type_, 0), version)
        return cls

    return register


def upcaster(type_: str, from_version: int) -> Callable[[Callable[[dict[str, Any]], dict[str, Any]]], Any]:
    def register(fn: Callable[[dict[str, Any]], dict[str, Any]]) -> Callable[[dict[str, Any]], dict[str, Any]]:
        _UPCASTERS[(type_, from_version)] = fn
        return fn

    return register


def resolve_payload(type_: str, version: int, data: dict[str, Any]) -> tuple[int, Payload]:
    _ensure_loaded()
    while (type_, version) not in _PAYLOADS or version < _LATEST.get(type_, version):
        up = _UPCASTERS.get((type_, version))
        if up is None:
            break
        data, version = up(data), version + 1
    cls = _PAYLOADS.get((type_, version))
    if cls is None:
        raise ValueError(f"unknown event type {type_} v{version}")
    return version, cls.model_validate(data)


def registered() -> dict[tuple[str, int], type[Payload]]:
    _ensure_loaded()
    return dict(_PAYLOADS)


def _ensure_loaded() -> None:
    # Importing the modules registers their payloads.
    from threadline.contracts import decisions, interpretations  # noqa: F401
    from threadline.contracts.facts import agent, system, user  # noqa: F401
