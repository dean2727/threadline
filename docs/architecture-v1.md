# Threadline — High-level architecture (draft v1)

> 📌 Companion to the foundational thesis (README in ~/dev/threadline). Very high level and deliberately not a feature inventory. Status: draft, nothing built yet. Superseded by `architecture-v2.md` and then `architecture-v3.md`; kept for history.

## The shape in one sentence

Threadline is a local daemon that listens to your agents, keeps an append-only log of what happened, derives an attention graph from that log, and lets a small deterministic policy decide whether anything deserves to interrupt you.

## Architecture

```mermaid
flowchart TB
    subgraph SRC["1 - Sources"]
        CC["Claude Code hooks and transcripts"]
        CX["Codex and other agent CLIs"]
        WS["Workspace signals - focus, git, idle"]
        ME["You - session intentions"]
    end

    subgraph DAEMON["Threadline daemon - local-first"]
        AD["2 - Adapters - normalize to ThreadEvent"]
        LOG[("3 - Append-only event log")]
        subgraph PRJ["4 - Projections - derived state"]
            SES["Session and intentions"]
            THR["Thread state"]
            HUM["Your focus state"]
            GR["Attention graph"]
        end
        subgraph AN["5 - Analyzers - LLMs perceive"]
            DEM["Cognitive demand classifier"]
            DLT["Graph change detector"]
            CAP["Context capsule builder"]
            ACT["Activity suggester"]
        end
        POL{"6 - Attention policy - rules decide"}
        GATE["7 - Interrupt gate"]
    end

    subgraph SURF["8 - Surfaces"]
        PULL["Pull - CLI and graph view, always available"]
        PUSH["Push - OS notification, gated"]
    end

    EVAL["9 - Metrics and evals - replay the log"]

    CC --> AD
    CX --> AD
    WS --> AD
    ME --> AD
    AD --> LOG
    LOG --> SES
    LOG --> THR
    LOG --> HUM
    THR --> DEM
    THR --> DLT
    DEM --> GR
    DLT --> GR
    SES --> GR
    GR --> POL
    HUM --> POL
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
| 1 | Sources | Claude Code hooks (prompt submitted, turn ended, needs input), transcripts on disk, other agent CLIs, light workspace signals, and the intention you set at session start |
| 2 | Adapters | One per source. Normalize everything into a single ThreadEvent shape so the rest of the system is agent-agnostic |
| 3 | Event log | Append-only, local SQLite. The only source of truth |
| 4 | Projections | Derived, rebuildable state: the session and its goals, each thread's status, your current focus and breakpoints, and the attention graph |
| 5 | Analyzers | LLM calls that turn agent prose into typed features: demand type, estimated minutes, effort, blocking or not, graph changes. They also write context capsules and suggest same-context activities |
| 6 | Attention policy | Deterministic rules: stay, switch at the next breakpoint, or suggest same-context work |
| 7 | Interrupt gate | The single exit for anything that pushes to you |
| 8 | Surfaces | Pull surfaces (CLI, graph view) are always available and never interrupt. Push (OS notification) only goes through the gate |
| 9 | Metrics and evals | Replays the log: switches, response lag, dwell time, classifier accuracy |

## The core loop: how silence works

```mermaid
sequenceDiagram
    participant H as You
    participant A as Agent in thread A
    participant B as Agent in thread B
    participant T as Threadline
    H->>A: Prompt, then keep reasoning in thread A
    B->>T: Turn ended (Stop hook)
    T->>T: Classify - architectural judgment, about 20 min, high effort
    T->>T: Policy - you are mid-reasoning and B blocks nothing, so defer
    Note over H,T: Silence. Nothing outranks your current focus.
    A->>T: Turn ended in your focused thread
    H->>A: Review result and hand off the next step
    T->>H: Breakpoint - B is next, with a context capsule and the reason
```

## Seven decisions, and why

1. **A layer, not a host.** Orca, Conductor, and herdr already host agents. Threadline observes them through hooks and transcripts. Building another multiplexer spends effort on a solved problem and forces you to switch tools.
2. **Record first, intervene later.** The event log is the source of truth and all other state is a projection of it. That gives you an observe-only mode to measure your baseline before any intervention, replayable sessions for evals, and metrics (switches, response lag, dwell time) for free.
3. **LLMs perceive, rules decide.** The LLM turns agent prose into typed features. A deterministic policy makes the call. The thesis depends on trusting that silence means something, and that trust needs a policy you can predict, inspect, and tune. An LLM deciding when to interrupt you is neither predictable nor cheap.
4. **One gate for every push.** Pull surfaces are always available and never interrupt. Push notifications only leave through the gate. This is the architectural form of "the absence of a notification means something."
5. **Thread ≠ session.** A workstream outlives any single agent session, since sessions get resumed, forked, and copied (your kairos re-ask spike already ran into copied sessions). Key threads on worktree and branch by default, which matches how you already work in Orca.
6. **Never slow the agent.** Hooks are fire-and-forget and fail open: post to the daemon, spool to disk if it's down. A tool that adds latency to every agent turn gets uninstalled.
7. **Local-first.** Transcripts contain code and secrets. The daemon and SQLite live on your machine. Only short excerpts go to the LLM, and the provider is configurable.

## Where this architecture is weakest

- **Threadline doesn't own the interrupt sources.** Orca, Claude Code, and macOS still fire their own notifications. Unless those are routed through Threadline or turned off, the gate is decorative. This is the biggest practical risk.
- **Your cognitive state is the least observable input.** Thinking at a whiteboard or reading code produces no events. Lean on cheap explicit signals (the session intention, an optional one-key "deep" toggle) over invasive sensing. No keylogging, no screen capture.
- **The attention graph could become a chore.** If you have to maintain it, it becomes a project-management tool you supervise, which is the exact failure the thesis warns about. It has to be derived automatically, with editing optional.
- **Effort estimates are personal.** The same agent response takes 30 seconds for someone who knows the code and 30 minutes for someone who doesn't. The classifier needs calibrating against your observed dwell time, which the event log provides as free labels.
- **LLM cost and latency add up.** Only classify turn-ends in threads you aren't focused on, use a small model, and debounce.

## Build order follows validation

| Stage | What runs | Question it answers |
| --- | --- | --- |
| 0 · Observe | Adapters, log, metrics. No LLM, no interventions | How often do I self-interrupt, and what does it cost? |
| 1 · Shadow | Analyzers and policy run, but nothing is shown | Do predicted effort and minutes match what I actually do? |
| 2 · Gate | Policy and gate active, A/B against a dumb batching policy | Does the smart policy beat "hold everything until my next breakpoint"? |
| 3 · Develop | Context capsules and activity suggestions | Do suggestions make agent wait time meaningful? |

Each stage maps to a hypothesis in section 9 of the thesis. The dumb baseline in stage 2 matters most: if simple batching captures most of the benefit, the intelligence isn't worth its cost.

## Tentative stack

- Python + uv, asyncio daemon (FastAPI on localhost or a Unix socket)
- SQLite via SQLAlchemy + Alembic, behind a repository interface
- Pydantic models as the contract, with TS types generated from their JSON Schema
- Claude via the Anthropic SDK with structured output. Prompts in versioned files, model names in config
- Graph view: React + shadcn/ui, with a graph-layout library such as React Flow
- Evals in Braintrust, starting from a small set of hand-labeled agent turns

## Deliberately out of scope for v0

- Spawning or orchestrating agents
- Cloud sync, teams, multi-user
- Biometric or screen sensing
- A learned (ML) policy
