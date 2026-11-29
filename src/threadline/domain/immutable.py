"""Immutable containers for state, and a check that finds mutable ones.

A candidate state shares structure with the committed state, so nothing reachable
from state may be mutable. ``frozen=True`` on a model or dataclass only blocks
attribute assignment; a ``dict`` or ``list`` inside it can still be changed.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from pydantic import BaseModel

MUTABLE_TYPES = (list, dict, set, bytearray)


class FrozenMap[K, V](Mapping[K, V]):
    """A read-only mapping. ``set`` and ``remove`` return a new map.

    Copy-on-write is O(n), which is fine for the sizes state holds (sessions and
    threads). It can be swapped for a persistent map behind the same interface.
    """

    __slots__ = ("_d",)
    _d: dict[K, V]

    def __init__(self, items: Mapping[K, V] | Iterable[tuple[K, V]] = ()) -> None:
        object.__setattr__(self, "_d", dict(items))

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("FrozenMap is immutable")

    def __getitem__(self, key: K) -> V:
        return self._d[key]

    def __iter__(self) -> Iterator[K]:
        return iter(self._d)

    def __len__(self) -> int:
        return len(self._d)

    def __repr__(self) -> str:
        return f"FrozenMap({self._d!r})"

    def __hash__(self) -> int:
        return hash(frozenset(self._d.items()))

    def set(self, key: K, value: V) -> FrozenMap[K, V]:
        d = dict(self._d)
        d[key] = value
        return FrozenMap(d)

    def remove(self, key: K) -> FrozenMap[K, V]:
        if key not in self._d:
            return self
        d = dict(self._d)
        del d[key]
        return FrozenMap(d)


def find_mutable(obj: Any, path: str = "state") -> list[str]:
    """Return the path of every mutable container reachable from ``obj``."""
    found: list[str] = []
    _walk(obj, path, found, set())
    return found


def _walk(obj: Any, path: str, found: list[str], seen: set[int]) -> None:
    if id(obj) in seen or obj is None or isinstance(obj, (str, bytes, int, float, bool)):
        return
    seen.add(id(obj))
    if isinstance(obj, MUTABLE_TYPES):
        found.append(f"{path}: {type(obj).__name__}")
        return
    if isinstance(obj, FrozenMap):
        for k, v in obj.items():
            _walk(v, f"{path}[{k!r}]", found, seen)
    elif isinstance(obj, (tuple, frozenset)):
        for i, v in enumerate(obj):
            _walk(v, f"{path}[{i}]", found, seen)
    elif isinstance(obj, BaseModel):
        for name in type(obj).model_fields:
            _walk(getattr(obj, name), f"{path}.{name}", found, seen)
    elif dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        for f in dataclasses.fields(obj):
            _walk(getattr(obj, f.name), f"{path}.{f.name}", found, seen)
