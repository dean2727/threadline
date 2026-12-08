"""Your inputs from the UI and CLI, as facts.

An action is ``{"action_id", "type", ...fields}``. The action ID, made by the
client before the first send, is the source identity, so retries and double
presses append nothing. Intake submissions use the submission ID instead,
which the client creates when the draft starts, so a re-send after a refresh
is recognised too.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from threadline.config import VERSION, RuntimeSettings
from threadline.contracts.envelope import Channel, Event, Payload, Source
from threadline.contracts.facts import user as u
from threadline.contracts.identity import derived_id
from threadline.domain.time import workday

ACTIONS: dict[str, type[Payload]] = {
    cls.TYPE: cls
    for cls in (
        u.IntakeStarted,
        u.WindowsSet,
        u.IntakeSubmitted,
        u.LinkRejected,
        u.CandidateKindChanged,
        u.CandidateEdited,
        u.CandidateRemoved,
        u.GroupingSet,
        u.ContextSet,
        u.PlanningRequested,
        u.RelationRejected,
        u.RelationAdded,
        u.SuggestionAccepted,
        u.SuggestionDismissed,
        u.CarryoverDecided,
        u.ProtectionChosen,
        u.PlanAccepted,
        u.BlockStarted,
        u.CheckpointOpened,
        u.CheckpointCompleted,
        u.ModeToggled,
        u.CaptureAdded,
        u.ObjectiveCompleted,
        u.ObjectiveAbandoned,
        u.ReflectionAnswered,
        u.ReflectionSkipped,
        u.EveningStarted,
        u.DayClosed,
        u.CriteriaRegistered,
        u.ChangeAccepted,
        u.ChangeDismissed,
        u.WorkSettled,
        u.QueueCleared,
        u.ReplanAccepted,
        u.ReplanDismissed,
        u.ReplanReverted,
        u.CommitmentConfirmed,
        u.CommitmentDismissed,
        u.GateAcknowledged,
        u.OpportunityRated,
        u.JudgmentRated,
        u.ProfileAccepted,
        u.ProfileDismissed,
    )
}


class BadAction(ValueError):
    pass


def to_event(
    action: dict[str, Any], settings: RuntimeSettings, *, via: str = "ui", now: datetime | None = None
) -> Event:
    action = dict(action)
    action_id = str(action.pop("action_id", "") or "")
    type_ = str(action.pop("type", ""))
    cls = ACTIONS.get(type_)
    if cls is None or not action_id:
        raise BadAction(f"unknown action {type_!r}" if cls is None else "action_id is required")
    now = now or datetime.now(UTC)
    today: date = workday(now, settings.tz, settings.day_boundary_hour)
    if "workday" in cls.model_fields and "workday" not in action:
        action["workday"] = today
    try:
        payload = cls.model_validate(action)
    except Exception as exc:
        raise BadAction(str(exc)) from exc
    identity = action_id
    if isinstance(payload, u.IntakeSubmitted):
        identity = payload.submission_id
    elif isinstance(payload, u.PlanAccepted):
        identity = payload.plan_id
    return Event.of(
        payload,
        id=derived_id("user", type_, identity),
        source_key=f"user:{type_}:{identity}",
        occurred_at=now,
        day=today,
        source=Source(component=f"user.{via}", version=VERSION, channel=Channel.LIVE),
        thread_id=getattr(payload, "thread_id", None),
    )
