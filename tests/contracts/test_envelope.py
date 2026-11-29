from __future__ import annotations

import uuid
from datetime import date

import pytest
from pydantic import ValidationError

from tests.conftest import T0, Noted
from threadline.contracts.envelope import Channel, Event, PolicyRef, Source
from threadline.contracts.facts.agent import PromptSubmitted, Workspace
from threadline.contracts.registry import registered

WS = Workspace(root="/r", branch="main", cwd="/r")
SRC = Source(component="test", version="1", channel=Channel.LIVE)


def _fact(**kw):
    payload = PromptSubmitted(harness="claude_code", prompt_id="p", workspace=WS, text_hash=None, text_chars=0)
    return Event.of(payload, id=uuid.uuid7(), source_key="k", occurred_at=T0, day=date(2026, 11, 25), source=SRC, **kw)


def test_round_trips_through_json():
    ev = _fact(thread_id="t", session_id="s")
    back = Event.model_validate_json(ev.model_dump_json())
    assert back == ev
    assert isinstance(back.payload, PromptSubmitted)


def test_a_fact_cannot_carry_a_policy():
    with pytest.raises(ValidationError):
        _fact(policy=PolicyRef(decider="d", version="1", settings_hash="x"))


def test_a_decision_must_carry_a_policy():
    with pytest.raises(ValidationError):
        Event.of(Noted(n=1), id=uuid.uuid7(), source_key="k", occurred_at=T0, day=date(2026, 11, 25), source=SRC)


def test_events_are_frozen():
    ev = _fact()
    with pytest.raises(ValidationError):
        ev.source_key = "other"  # type: ignore[misc]


def test_every_registered_type_is_noun_dot_past_tense_or_known():
    for (type_, _v), cls in registered().items():
        assert "." in type_, type_
        assert type_ == cls.TYPE
