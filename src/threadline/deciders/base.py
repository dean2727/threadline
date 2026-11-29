"""The Decider protocol. Deciders are deterministic: state and trigger in,
decision payloads out. The runtime stamps provenance; a decider never builds
an event."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from threadline.contracts.envelope import Payload, Stored
from threadline.projections.state import State


class Decider(Protocol):
    name: str
    version: str  # the policy version stamped on every decision
    triggers: frozenset[str]  # event types that wake it
    reacts_to_late: bool  # False for rules that act in the moment: prompt policy, friction, breakpoints

    def settings(self) -> Any: ...

    def decide(self, state: State, trigger: Stored, settings: Any) -> Sequence[Payload]: ...
