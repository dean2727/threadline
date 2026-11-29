"""The one event shape everything shares.

An ``Event`` is what a producer creates: an adapter, the analyzer runner or the
decider runtime. A ``Stored`` event is what the log returns: the same event plus
the order the daemon recorded it in, when, and how it arrived. Producers never
set those three fields.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Any, ClassVar, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, SerializeAsAny, model_validator


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Kind(StrEnum):
    FACT = "fact"
    INTERPRETATION = "interpretation"
    DECISION = "decision"


class Channel(StrEnum):
    """How an event reached the daemon. Set by the producer."""

    LIVE = "live"  # a hook, the UI or the CLI, as it happened
    SPOOL = "spool"  # saved by the hook shim while the daemon was down
    IMPORT = "import"  # read from history, such as a transcript
    INTERNAL = "internal"  # produced inside a step: decisions, runtime facts


class Arrival(StrEnum):
    """How the log classified an event when it was appended. See ``classify``."""

    LIVE = "live"
    LATE = "late"
    HISTORICAL = "historical"


class Source(Frozen):
    component: str  # "claude_code.hook", "claude_code.importer", "decider.forecaster"
    version: str
    channel: Channel


class Payload(Frozen):
    """Base for every event payload. Subclasses register a type string."""

    TYPE: ClassVar[str]
    VERSION: ClassVar[int] = 1
    KIND: ClassVar[Kind]


class LLMProvenance(Frozen):
    analyzer: str
    prompt_id: str
    prompt_version: str
    prompt_hash: str
    model_requested: str
    model_used: str
    params: tuple[tuple[str, str], ...] = ()
    request_hash: str
    output_hash: str
    read_revisions: tuple[tuple[str, int], ...] = ()
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int | None = None


class PolicyRef(Frozen):
    decider: str
    version: str
    settings_hash: str


class Event(Frozen):
    id: UUID  # this observation; a retried observation keeps its id
    source_key: str  # identity of what was observed; unique in the log
    kind: Kind
    type: str  # "agent.prompt_submitted"; selects the payload model
    v: int  # payload schema version
    occurred_at: AwareDatetime  # at the source
    day: date  # your local workday at occurred_at
    source: Source
    thread_id: str | None = None
    session_id: str | None = None
    caused_by: tuple[UUID, ...] = ()
    payload: SerializeAsAny[Payload]
    llm: LLMProvenance | None = None
    policy: PolicyRef | None = None

    @model_validator(mode="before")
    @classmethod
    def _resolve_payload(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("payload"), dict):
            from threadline.contracts.registry import resolve_payload

            data = dict(data)
            data["v"], data["payload"] = resolve_payload(data["type"], data.get("v", 1), data["payload"])
        return data

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        p = type(self.payload)
        if p is Payload:
            raise ValueError("payload must be a registered Payload subclass")
        if (self.type, self.v, self.kind) != (p.TYPE, p.VERSION, p.KIND):
            raise ValueError(f"payload {p.__name__} does not match type={self.type} v={self.v} kind={self.kind}")
        if (self.llm is not None) != (self.kind is Kind.INTERPRETATION):
            raise ValueError("interpretations, and only interpretations, carry LLM provenance")
        if (self.policy is not None) != (self.kind is Kind.DECISION):
            raise ValueError("decisions, and only decisions, carry a policy reference")
        return self

    @classmethod
    def of(cls, payload: Payload, **fields: Any) -> Event:
        p = type(payload)
        return cls(kind=p.KIND, type=p.TYPE, v=p.VERSION, payload=payload, **fields)


class Stored(Frozen):
    seq: int  # the order the daemon recorded events; not causal order
    recorded_at: AwareDatetime  # "now" for every rule
    arrival: Arrival
    event: Event

    @property
    def id(self) -> UUID:
        return self.event.id

    @property
    def type(self) -> str:
        return self.event.type

    @property
    def payload(self) -> Payload:
        return self.event.payload

    @property
    def occurred_at(self):
        return self.event.occurred_at
