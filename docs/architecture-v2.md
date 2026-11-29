# Threadline — High-level architecture (draft v2)

> 📌 Companion to the foundational thesis (README in ~/dev/threadline). Very high level and deliberately not a feature inventory. Status: draft, nothing built yet. v2 expands the attention graph into a planning layer: how intentions become a plan, how unforeseen work enters it, and how your learning needs shape it. Superseded by `architecture-v3.md`; kept for history.

## The shape in one sentence

Threadline is a local daemon that listens to your agents, keeps an append-only log of what happened, turns your session intention into a proposed attention graph, keeps that graph current as agents and you discover new work, and lets a small deterministic policy decide whether anything deserves to interrupt you.

## Architecture

```mermaid
flowchart TB
    subgraph SRC["1 - Sources"]
        CC["Claude Code hooks and transcripts"]
        CX["Codex and other agent CLIs"]
        WS["Workspace signals - focus, git, idle"]
        ME["You - intention, captures, plan accepts and edits"]
    end

    subgraph DAEMON["Threadline daemon - local-first"]
        AD["2 - Adapters - normalize to ThreadEvent"]
        LOG[("3 - Append-only event log")]
        subgraph PRJ["4 - Projections - derived state"]
            THR["Thread state"]
            HUM["Your focus state"]
            LRN["Learning profile - stated and observed"]
        end
        subgraph PLN["5 - Planning layer"]
            PRO["Plan proposer - intention to graph"]
            GR["Attention graph - the living plan"]
            DLT["Graph change detector"]
            REC["Delta reconciler"]
        end
        subgraph AN["6 - Analyzers - LLMs perceive"]
            DEM["Cognitive demand classifier"]
            CAP["Context capsule builder"]
            ACT["Activity suggester"]
        end
        POL{"7 - Attention policy - rules decide"}
        GATE["8 - Interrupt gate"]
    end

    subgraph SURF["9 - Surfaces"]
        PULL["Pull - CLI and graph view, always available"]
        PUSH["Push - OS notification, gated"]
    end

    EVAL["10 - Metrics and evals - replay the log"]

    CC --> AD
    CX --> AD
    WS --> AD
    ME --> AD
    AD --> LOG
    LOG --> THR
    LOG --> HUM
    LOG --> LRN
    LOG --> PRO
    LRN --> PRO
    PRO -->|"proposed plan"| PULL
    LOG -->|"accepted plan and deltas"| GR
    THR --> DEM
    THR --> DLT
    DEM --> GR
    DLT --> REC
    GR --> REC
    REC -->|"PlanDelta events"| LOG
    REC -->|"plan-changing deltas"| POL
    GR --> POL
    HUM --> POL
    LRN --> POL
    LRN --> ACT
    POL --> CAP
    POL --> ACT
    POL --> GATE
    CAP --> PULL
    ACT --> PULL
    GR -.-> PULL
    GATE --> PUSH
    LOG -.-> EVAL
```

| # | Layer | Job |
| --- | --- | --- |
| 1 | Sources | Claude Code hooks (prompt submitted, turn ended, needs input), transcripts on disk, other agent CLIs, light workspace signals, and you: the session intention, quick captures, and plan accepts or edits |
| 2 | Adapters | One per source. Normalize everything into a single ThreadEvent shape so the rest of the system is agent-agnostic |
| 3 | Event log | Append-only, local SQLite. The only source of truth, including every plan proposal, accept, and change |
| 4 | Projections | Derived, rebuildable state: each thread's status, your current focus and breakpoints, and your learning profile |
| 5 | Planning layer | Turns the intention into a proposed graph, folds accepted plans and deltas into the living attention graph, and reconciles what agents discover against it |
| 6 | Analyzers | LLM calls that turn agent prose into typed features: demand type, estimated minutes, effort, blocking or not. They also write context capsules and suggest same-context activities |
| 7 | Attention policy | Deterministic rules: stay, switch at the next breakpoint, or suggest same-context work. Reads the plan, your focus, and your stated development priority |
| 8 | Interrupt gate | The single exit for anything that pushes to you |
| 9 | Surfaces | Pull surfaces (CLI, graph view) are always available and never interrupt. Push (OS notification) only goes through the gate |
| 10 | Metrics and evals | Replays the log: switches, response lag, dwell time, classifier accuracy, plan accuracy |

## The planning layer

The attention graph is the plan. Two rules keep it from becoming a chore: it is **proposed, not authored** (you accept or tweak once, then editing is optional), and it is **a projection of events** (every change has a recorded cause, so you can always see why the plan changed and every session can be replayed).

```mermaid
flowchart LR
    subgraph IN["How work enters the plan"]
        I1["Session intention - goals, priorities, time, growth focus"]
        I2["Agent discovers work - new decision, dependency, question"]
        I3["You capture a thought - check X later"]
    end
    LP["Learning profile"]
    PRO["Plan proposer"]
    DET["Graph change detector"]
    REC{"Delta reconciler"}
    GR["Attention graph"]
    SIL["Apply silently - visible on pull"]
    BRK["Queue for next breakpoint"]
    POL["Attention policy and gate"]

    I1 --> PRO
    LP --> PRO
    PRO -->|"you accept or tweak"| GR
    I2 --> DET
    DET --> REC
    I3 -->|"parked node, no interruption"| GR
    REC --> SIL
    REC --> BRK
    REC -->|"plan-changing"| POL
    SIL --> GR
    BRK --> GR
    POL --> GR
```

### 1. From intention to plan

At session start you state, in a sentence or two, what you want to accomplish, what matters most, how much time you have, and optionally what you want to understand better. The plan proposer reads that together with open threads (from thread state) and your learning profile, and proposes a graph:

| Node kind | What it represents | Example |
| --- | --- | --- |
| Agent execution | Work an agent is doing or will do | Implement evaluation pipeline |
| Human reasoning | Thinking only you should do | Reason through the evaluation methodology |
| Decision | A choice that gates downstream work | Decide SDK trade-offs |
| Learning | Understanding you want to build, tied to current work | Understand how the eval set guards against overfitting |
| External | Waiting on someone or something outside | Colleague confirms API contract |

Edges are kept to two kinds: **depends on** (B can't start until A is done) and **informs** (A makes B better but doesn't block it). Every node carries its provenance (intention, agent-discovered, or your capture), a demand estimate, and an optional growth tag.

The proposal appears on a pull surface. One accept writes it to the log as the session's plan. Skipping intake is allowed: the graph then falls back to being derived from open threads alone, which is the v1 behaviour.

### 2. Incorporating unforeseen work

Agents will surface work nobody planned. The graph change detector turns an agent turn into a typed **PlanDelta** (add node, add dependency, split node, mark obsolete), and the reconciler sorts each delta by its effect on the plan, not by how urgent the agent sounds:

| Delta | Example | Handling |
| --- | --- | --- |
| Internal to an agent's own work | Agent splits its task into three steps | Applied silently, visible on pull |
| New human work, nothing blocked yet | Agent raises a follow-up question | Added to the plan, surfaces at your next breakpoint |
| New decision on a path you need soon | Agent finds an architectural constraint before implementation can proceed | Plan-changing: eligible for the gate |
| Undermines your current focus | The premise of the thread you're reasoning about turns out wrong | Plan-changing, highest priority |
| Your own capture | Mid-reasoning: "check the retry logic later" | Parked node, never interrupts |

This is the thesis's "notifications correspond to meaningful changes in the attention graph" made concrete: only the plan-changing rows can ever reach the gate. Your own captures matter as much as agent deltas, because offloading an open loop into the plan is what lets you stop holding it in your head.

### 3. How learning needs shape the plan

The learning profile is durable across sessions and has two inputs:

- **Stated:** growth areas you name at intake or keep in a standing list.
- **Observed:** signals from the log, such as knowledge-development demands that take far longer than estimated in a particular area. Observations only *propose* updates to the profile, and you confirm them.

It influences the plan in three places:

1. **Proposal.** Nodes that overlap a growth area get a growth tag, and the proposer may add a learning node during an agent's execution window when it relates to the work underway.
2. **Policy.** You set a development priority for the session. When a growth-tagged node competes with a faster path, the policy breaks the tie in favour of development to the degree you stated. This is the thesis rule "favor personal development, according to the user's stated priorities," kept as a number you set, not something inferred.
3. **Suggestions.** The activity suggester draws from growth areas that intersect your current context, which is what makes the suggested activity in thesis §5 personal rather than generic.

Threadline decides *where and when* learning fits. It does not teach. Explaining, drilling, and developing reasoning belong to Kairos.

## The core loop: how silence works

```mermaid
sequenceDiagram
    participant H as You
    participant A as Agent in thread A
    participant B as Agent in thread B
    participant T as Threadline
    H->>T: Intention - ship eval pipeline, understand overfitting guards
    T->>H: Proposed plan, accepted in one step
    H->>A: Prompt, then keep reasoning in thread A
    B->>T: Turn ended (Stop hook)
    T->>T: Classify - architectural judgment, about 20 min, high effort
    T->>T: Reconcile - new decision, but nothing you need soon depends on it
    Note over H,T: Silence. The delta is queued for your next breakpoint.
    A->>T: Turn ended in your focused thread
    H->>A: Review result and hand off the next step
    T->>H: Breakpoint - B is next, with a context capsule and the reason
```

## Ten decisions, and why

1. **A layer, not a host.** Orca, Conductor, and herdr already host agents. Threadline observes them through hooks and transcripts. Building another multiplexer spends effort on a solved problem and forces you to switch tools.
2. **Record first, intervene later.** The event log is the source of truth and all other state is a projection of it. That gives you an observe-only mode to measure your baseline before any intervention, replayable sessions for evals, and metrics (switches, response lag, dwell time) for free.
3. **LLMs perceive, rules decide.** The LLM turns agent prose into typed features. A deterministic policy makes the call. The thesis depends on trusting that silence means something, and that trust needs a policy you can predict, inspect, and tune. An LLM deciding when to interrupt you is neither predictable nor cheap.
4. **One gate for every push.** Pull surfaces are always available and never interrupt. Push notifications only leave through the gate. This is the architectural form of "the absence of a notification means something."
5. **Thread ≠ session.** A workstream outlives any single agent session, since sessions get resumed, forked, and copied (your kairos re-ask spike already ran into copied sessions). Key threads on worktree and branch by default, which matches how you already work in Orca.
6. **Never slow the agent.** Hooks are fire-and-forget and fail open: post to the daemon, spool to disk if it's down. A tool that adds latency to every agent turn gets uninstalled.
7. **Local-first.** Transcripts contain code and secrets. The daemon and SQLite live on your machine. Only short excerpts go to the LLM, and the provider is configurable.
8. **The plan is proposed, not authored.** You state an intention, Threadline drafts the graph, you accept it. Maintaining the plan by hand would turn Threadline into a project-management tool you supervise.
9. **Every plan change is an event with provenance.** Deltas go through the log like everything else, so "why did my plan change?" always has an answer, and plan accuracy can be evaluated by replay.
10. **Learning priority is stated, never inferred.** Observed signals can suggest a change to your learning profile, but only you confirm it, and only your stated priority weights the policy. That keeps intellectual ownership with you.

## Where this architecture is weakest

- **Threadline doesn't own the interrupt sources.** Orca, Claude Code, and macOS still fire their own notifications. Unless those are routed through Threadline or turned off, the gate is decorative. This is still the biggest practical risk.
- **Your cognitive state is the least observable input.** Thinking at a whiteboard or reading code produces no events. Lean on cheap explicit signals (the session intention, an optional one-key "deep" toggle) over invasive sensing. No keylogging, no screen capture.
- **Intake friction.** If stating an intention takes more than a minute, you'll skip it, and the planning layer degrades to the thread-derived graph. Intake has to be one or two sentences, with the proposal doing the rest.
- **Plan rot.** Real sessions drift from any plan. The reconciler must quietly mark nodes stale or obsolete rather than nag you about divergence. A plan that demands upkeep fails the thesis.
- **Effort estimates are personal.** The same agent response takes 30 seconds for someone who knows the code and 30 minutes for someone who doesn't. The classifier needs calibrating against your observed dwell time, which the event log provides as free labels.
- **Learning value is the most speculative input.** Whether a growth-tagged detour actually builds understanding is the least validated claim here. It belongs late in the build order, and it is the easiest piece to cut.
- **LLM cost and latency add up.** Only classify turn-ends in threads you aren't focused on, use a small model, and debounce. The proposer runs once per session, so it can afford a larger model.

## Build order follows validation

| Stage | What runs | Question it answers |
| --- | --- | --- |
| 0 · Observe | Adapters, log, metrics. Intentions recorded as plain text. No LLM, no interventions | How often do I self-interrupt, and what does it cost? |
| 1 · Shadow | Analyzers, plan proposer, reconciler, and policy run, but nothing is shown | Do predicted effort and minutes match what I actually do? Does the proposed plan resemble the session that actually happened? |
| 2 · Gate | Policy and gate active, with plan-changing deltas as the only push trigger, A/B against a dumb batching policy | Does the smart policy beat "hold everything until my next breakpoint"? |
| 3 · Develop | Learning profile, growth tags, context capsules, and activity suggestions | Do learning-shaped plans and suggestions make agent wait time meaningful? |

Each stage maps to a hypothesis in section 9 of the thesis. The dumb baseline in stage 2 matters most: if simple batching captures most of the benefit, the intelligence isn't worth its cost.

## Tentative stack

- Python + uv, asyncio daemon (FastAPI on localhost or a Unix socket)
- SQLite via SQLAlchemy + Alembic, behind a repository interface
- Pydantic models as the contract (ThreadEvent, PlanDelta, graph nodes), with TS types generated from their JSON Schema
- Claude via the Anthropic SDK with structured output. Prompts in versioned files, model names in config
- Graph view: React + shadcn/ui, with a graph-layout library such as React Flow
- Evals in Braintrust, starting from a small set of hand-labeled agent turns and a few hand-written session plans

## Deliberately out of scope for v0

- Spawning or orchestrating agents
- Cloud sync, teams, multi-user
- Biometric or screen sensing
- A learned (ML) policy
- Teaching or tutoring content (that's Kairos)
- Calendar scheduling beyond the current session
