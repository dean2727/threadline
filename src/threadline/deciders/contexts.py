"""How today's intentions become blocks: one block per intellectual context.

A block is "one intellectual context, with its items, modes and time box"
(architecture v3). Intentions that share a context are worked in one block, in
dependency order. Learning that shares a context with work is not given time of
its own: it fills the windows while agents work on that context. A context too
long for one block continues in the next block, back to back.

Which intentions share a context comes from ``selectors.contexts``: once the
day planner has read your code and proposed blocks, those are the contexts and
their order, with your own corrections on top. This module turns contexts into
time: what is timed, what fills agent windows, what has to split.

The forecaster and the block planner both use this, so the capacity check and
the proposed plan always describe the same day.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from threadline.contracts.decisions import BlockKind
from threadline.deciders.rules import DayRules
from threadline.projections.day import Candidate, Day
from threadline.projections.selectors import contexts, effective_relations, growth_minutes, live_candidates


@dataclass(frozen=True)
class Group:
    """One block's worth of a context."""

    key: str  # the first work item's ID: stable identity for the block
    name: str | None  # the context's name, when it is shared
    kind: BlockKind  # deep, or development when it is all learning
    work: tuple[Candidate, ...]  # in order; these are timed
    concurrent: tuple[Candidate, ...]  # learning for the agent windows; not timed
    minutes: int
    context_index: int
    part: int
    parts: int = 1


def _ordered(items: list[Candidate], depends: set[tuple[str, str]]) -> list[Candidate]:
    """Stable order in which nothing comes before what it depends on."""
    left, out, placed = list(items), [], set()
    inside = {c.candidate_id for c in items}
    while left:
        ready = next(
            (c for c in left if all(t in placed for s, t in depends if s == c.candidate_id and t in inside)),
            left[0],  # a cycle can't be honoured; keep the given order
        )
        left.remove(ready)
        out.append(ready)
        placed.add(ready.candidate_id)
    return out


def layout(d: Day, deferred: Collection[str], rules: DayRules, efficient: Collection[str] = ()) -> list[Group]:
    live = {c.candidate_id: c for c in live_candidates(d) if c.candidate_id not in deferred}
    index = {cid: i for i, cid in enumerate(d.order)}
    relations = effective_relations(d)
    depends = {(r.source_id, r.target_id) for r in relations if r.kind == "depends_on"}
    informs = {(r.source_id, r.target_id) for r in relations if r.kind == "informs"}

    def cost(c: Candidate) -> int:
        premium = 0 if c.candidate_id in efficient else growth_minutes(d, c.candidate_id)
        return min(rules.max_block_min, c.eff_est + premium)

    groups: list[Group] = []
    for n, (name, ids) in enumerate(contexts(d)):
        members = [live[i] for i in ids if i in live]
        if not members:
            continue
        work = [c for c in members if c.eff_kind != "development"]
        learning = [c for c in members if c.eff_kind == "development"]
        kind: BlockKind = "deep" if work else "development"
        if not work:
            work, learning = learning, []
        work = _ordered(work, depends)
        # Pack the work into blocks no longer than the maximum.
        chunks: list[list[Candidate]] = [[]]
        for c in work:
            if chunks[-1] and sum(cost(x) for x in chunks[-1]) + cost(c) > rules.max_block_min:
                chunks.append([])
            chunks[-1].append(c)
        # Learning goes with the work it informs, else with the context's first block.
        placed: list[list[Candidate]] = [[] for _ in chunks]
        for c in learning:
            at = next(
                (k for k, ch in enumerate(chunks) if any((c.candidate_id, w.candidate_id) in informs for w in ch)), 0
            )
            placed[at].append(c)
        for k, ch in enumerate(chunks):
            groups.append(
                Group(
                    key=ch[0].candidate_id,
                    name=name if len(members) > 1 else None,
                    kind=kind,
                    work=tuple(ch),
                    concurrent=tuple(placed[k]),
                    minutes=sum(cost(c) for c in ch),
                    context_index=n,
                    part=k,
                    parts=len(chunks),
                )
            )

    # Learning you chose to do "while agents work" without a shared context
    # joins the first deep block, as before.
    accepted = {g.candidate_id for g in d.suggestions.values() if g.status == "accepted" and g.kind == "concurrent"}
    first_deep = next((g for g in groups if g.kind == "deep"), None)
    if first_deep is not None:
        loose = [g for g in groups if g.kind == "development" and len(g.work) == 1 and g.key in accepted]
        if loose:
            groups = [g for g in groups if g not in loose]
            at = groups.index(first_deep)
            groups[at] = Group(
                **{**first_deep.__dict__, "concurrent": (*first_deep.concurrent, *(g.work[0] for g in loose))}
            )

    def rank(g: Group) -> int:
        if any(c.eff_kind == "commitment" for c in g.work):
            return 0
        if any(c.candidate_id == d.protection for c in (*g.work, *g.concurrent)):
            return 1
        # Dedicated learning goes last, unless the planner placed it: then its order stands.
        return 3 if g.kind == "development" and not d.planned else 2

    # Parts of one context stay back to back: sort by the context, then the part.
    ctx_rank: dict[int, int] = {}
    ctx_first: dict[int, int] = {}
    for g in groups:
        first = min(index.get(c.candidate_id, 0) for c in (*g.work, *g.concurrent))
        ctx_rank[g.context_index] = min(ctx_rank.get(g.context_index, 9), rank(g))
        ctx_first[g.context_index] = min(ctx_first.get(g.context_index, first), first)
    groups.sort(key=lambda g: (ctx_rank[g.context_index], ctx_first[g.context_index], g.part))

    # A block never comes before one it depends on, or before an earlier part of its own context.
    home = {c.candidate_id: i for i, g in enumerate(groups) for c in (*g.work, *g.concurrent)}
    needs: dict[int, set[int]] = {i: set() for i in range(len(groups))}
    for s, t in depends:
        if s in home and t in home and home[s] != home[t]:
            needs[home[s]].add(home[t])
    for i, g in enumerate(groups):
        for j, h in enumerate(groups):
            if g.context_index == h.context_index and h.part < g.part:
                needs[i].add(j)
    # Keep the priority order, pulling forward only what an earlier block waits on.
    order: list[int] = []

    def place(i: int, path: frozenset[int] = frozenset()) -> None:
        if i in order or i in path:  # placed already, or a cycle that can't be honoured
            return
        for j in sorted(needs[i]):
            place(j, path | {i})
        order.append(i)

    for i in range(len(groups)):
        place(i)
    return [groups[i] for i in order]
