# Threadline: high-level architecture (draft v3)

> 📌 Companion to the foundational thesis (README). Deliberately high level, not a feature inventory. Status: draft, nothing built yet. v3 incorporates seven objections to v2 and the design Q&A of November 28, 2026. The full decision record is in `v3-decision-ledger.md` and the reflection questions are in `reflection-instrument-v1.md`.

## Part 1: Decisions from the v3 review

### What we decided, and why

| Area | Decision | Why |
| --- | --- | --- |
| What development means | Become someone who asks the right question at the right time. That needs domain knowledge plus transferable faculties, and the faculties are exercised inside real work, not in drills. | Success is how independently you think later, not how much learning content you see. Research on transfer finds that general thinking skills trained in isolation transfer poorly. |
| Learning and work | Look for overlap first. Learning is a property of how work is done. There are three forms. Integrated: you reason while the agent supplies evidence and challenges you. Concurrent: you learn during agent windows, in the same context. Dedicated: you study topics you chose. | Treating learning as a block of time that competes with work falls short of the thesis. |
| Growth mode | Growth mode is a selective default for meaningful opportunities. The agent holds back its conclusion until you've reasoned. You can always reveal it or switch modes. | Generating your own answer first is where ownership and learning happen. Being selective keeps the default meaningful. |
| Commitments | A deadline someone else depends on is a constraint with a safety margin, not a priority weight. These are rare, and you enter them through a quick capture input. | Your willingness to trade productivity for growth stops at other people's deadlines. Inside that constraint, overlap still applies. |
| When the day doesn't fit | Overlap first, then the concession ladder: defer nonurgent intentions → efficient mode for lower-value integrated learning → defer dedicated learning → efficient mode for higher-value integrated learning, only to protect a commitment → renegotiate. A commitment's margin is never spent silently, and Threadline never proposes overtime. | It encodes your priorities, and the margin rule keeps the cost of your growth off other people. |
| Unit of attention | Work blocks within a day. The queue and the forecast change continuously and silently, the active block stays stable, and reconciliation happens at checkpoints. | Task-level allocation that changes continuously is either a stream of interruptions or a screen you keep checking. |
| Authority | Threadline analyzes, forecasts and recommends with broad autonomy. You decide where your attention goes and how you take part. Objectives are always yours. You are accountable to your objectives, not to the plan. | The plan is only a means. Your authority over your attention is what the thesis calls deliberate attention. |
| Self-interruption | Friction, never enforcement. Reassurance states the cost of waiting, never claims more than the forecast supports, and fades as trust builds. | You check other threads because unattended work feels unproductive. Evidence can answer that feeling; enforcement would only suppress it. |
| Integrity | Everything goes through the log as facts, interpretations or decisions, with provenance. Replaying faithfully never calls an LLM. | v2 contradicted its own claim that the log is the source of truth. |
| Measurement | Reflection runs at three cadences. Comparison measures run on every workday, including days without Threadline, and tuning measures run only on Threadline days. Predict-then-test replaces self-rated understanding, and reasons for switching are asked at the moment you switch. | People rate their own learning too high right after the work, and reasons given later are reconstructed. Without comparison days, nothing can show that Threadline works. |
| Build | Build the whole loop with crude mechanisms first, capture automatically from day one, start pull-only, and keep decisions deterministic from day one. | You experience the product early, and the contracts stay stable as components get smarter. |

### Remaining hypotheses

None of these is established. Each one maps to a measurement in Part 2.

1. A credible forecast of whether the day still fits reduces self-interruption, because silence becomes trustworthy.
2. Reassurance that shows the cost of waiting reduces the urge to check, and fading it doesn't bring the urge back.
3. Reasoning before the agent's conclusion improves delayed explain-back and question quality compared with efficient mode.
4. Once calibrated against your overrides, LLMs can estimate cognitive demand and developmental value well enough to be selective.
5. Affinity estimated from artifacts predicts switching cost well enough to group work into blocks.
6. Blocks reconciled at checkpoints beat unstructured work for focus, enjoyment and confidence, tested against days without Threadline.
7. Agents follow growth-mode instructions, holding back their conclusions, reliably enough to matter.
8. Reflections feel meaningful rather than administrative, so the skip rate stays low.
9. Intellectual growth raises sustainable productivity over months (thesis §9).
10. From what you say at intake, an LLM can tell which of the day's intentions share an intellectual context well enough that you rarely correct it, and working them in one block costs less context loading than working them apart. (Added 2026-12-01.)
11. An LLM that reads the code an intention is about sizes it better than you do from memory: its minutes land closer to what the block actually took, and the work it names that you didn't say turns out to be real. (Added 2026-12-08.)

### Open decisions

| Decision | Status | Default until you decide |
| --- | --- | --- |
| Primary outcome | Not yet chosen | Growth, measured by delayed explain-back and question quality. Self-interruption and enjoyment are secondary |
| Stop or rebuild criteria at two months | Not yet written | Must be written down before slice 1 runs. The four result scenarios from the Q&A are the template |
| Days without Threadline | Proposed | One random workday a week with no planning, friction or growth mode. Reflections stay on |
| Kairos boundary | Proposed | Threadline finds, schedules and orchestrates development. Feedback on the quality of your reasoning comes from the agent in the session and from Kairos |
| Where this document lives | Pending | Your personal Notion Projects page, once the connector can reach it |

## Part 2: v3 architecture

### The shape in one sentence

Threadline is a local daemon that does four things:

- records everything you and your agents do as events
- turns your intentions into a living model of your work and plans your day as coherent work blocks
- protects the block you're in from everything that can wait
- uses your agents' working time, and the way you engage with them, to make you more capable

### What changed from v2

| | v2 | v3 |
| --- | --- | --- |
| Unit of allocation | Policy decided moment to moment | Work blocks within a day, replanned at checkpoints |
| Learning | A tiebreaker, built last | First-class: overlap first, growth mode, built in the first slice |
| Capacity | Time stated at intake | Continuous forecast, concession ladder, carryover |
| Switching cost | Absent | Affinity between activities, with switching cost measured in minutes |
| Integrity | The classifier wrote to the graph directly, and decisions weren't logged | Facts, interpretations and decisions all logged, and replay needs no LLM calls |
| Objectives | Agents could mark them obsolete | Yours only. Agents can only propose changes |
| Self-interruption | Not addressed | Friction, reassurance, ambient status |
| Measurement | Time between a response and your reply treated as effort | Three tiers, three cadences, predict-then-test, comparison days |
| Role | Observe only | Also writes into agent sessions: growth mode and friction notes |
| Build order | Observe, shadow, gate, develop | Whole loop first, then each part deepened behind stable contracts |

### Everything goes through the log

```mermaid
flowchart LR
    SRC["Sources - agent hooks, workspace, you"] --> AD["Adapters"]
    AD -->|"facts"| LOG[("Event log and content store")]
    LOG --> PRJ["Projections - intent, work model, queue, day plan, learning profile"]
    LOG --> AN["Analyzers - LLMs perceive"]
    PRJ --> AN
    AN -->|"interpretations with provenance"| LOG
    PRJ --> DEC["Deciders - rules decide"]
    DEC -->|"decisions with policy version"| LOG
    PRJ --> SURF["Surfaces - views, checkpoints, agent sessions, gated push"]
    SURF -->|"your inputs"| AD
    LOG -.-> EVAL["Replay, metrics and evals"]
```

| # | Layer | Contents | Writes |
| --- | --- | --- | --- |
| 1 | Sources | Claude Code hooks in both profiles (prompt submitted, turn ended, session start), Codex session files, workspace metadata (worktree, branch, files touched), and you: intentions, captures, accepts and reflections | — |
| 2 | Adapters | One per source. Each turns its input into a single shared event shape, sends without waiting for a reply, fails open, and saves events to disk if the daemon is down | Facts |
| 3 | Event log and content store | An append-only local SQLite database. LLM inputs are stored by content hash, so replay still works after transcripts are deleted | — |
| 4 | Projections | Intent (objectives, commitments, development objectives), work model, attention queue, day plan and active block, learning profile. Each is derived only from the log and can be rebuilt from it | — |
| 5 | Analyzers | Plan proposer, change detector, demand analyzer, opportunity analyzer, context-summary builder, reflection grader | Interpretations |
| 6 | Deciders | Forecaster, block planner, interrupt gate, prompt-time policy. All deterministic | Decisions |
| 7 | Surfaces | Day view and queue, a status line in every agent session, checkpoints and reflections, text injected into agent sessions, gated push notifications | Your inputs, as facts |
| 8 | Replay, metrics and evals | Faithful replay, with no LLM calls. Counterfactual replay, which runs new prompts or policies and writes to a separate store | Separate store |

Integrity rules:
- **There are three kinds of event.**
  - Facts: hook events, your inputs, clock ticks.
  - Interpretations: every LLM output, with the model, prompt version, input event IDs, parameters, raw and parsed output, tokens and latency.
  - Decisions: every forecast, proposal, gate outcome and policy outcome, with the policy version and input event IDs.
- **Projections are derived only from the log.** Any state can be rebuilt and any session replayed.
- **Time is an event.** Rules that depend on the clock read clock ticks from the log, so a replay reproduces them.
- **Objectives belong to you.**
  - Only your own events create, change or abandon an objective.
  - Agents and analyzers can add, split and re-estimate work under an objective.
  - A proposal that waits for you is required for anything that changes an objective's scope or completion criteria, or grows it past a threshold (say, more than 50% over its estimate).
- **Raw answers are facts.** Reflection answers, whether typed or transcribed from voice, are stored as you gave them. Any LLM reading of them is a separate interpretation.
- **Prompts and reflection questions live in versioned files.** Changing a question's wording creates a new question, so trends never break silently.

### Representing the work vs deciding how you engage

```mermaid
flowchart TB
    subgraph REP["Representing the work - continuous and silent"]
        INT["Intent - your objectives and commitments"]
        WM["Work model - the attention graph"]
        AQ["Attention queue - what needs you"]
        FC["Forecaster - does the day still fit"]
    end
    subgraph ENG["Deciding engagement - at boundaries"]
        BP["Block planner - next block and rest of day"]
        AB["Active block - stable"]
        GT{"Interrupt gate"}
        CK["Checkpoint"]
    end
    INT --> WM
    WM --> AQ
    INT --> FC
    AQ --> FC
    AQ --> BP
    FC --> BP
    BP -->|"you accept or edit"| AB
    FC --> GT
    GT -->|"only when waiting loses the fix"| AB
    AB --> CK
    CK --> BP
```

- **Intent** holds what you set:
  - Objectives of three kinds: commitments (with a deadline and a person who depends on them), intentions, and development objectives. Development objectives are judged by outcome.
  - Today's available time windows.
  - Standing preferences.
- **Work model** (the attention graph) holds work items, dependencies, agent tasks and estimates. It changes continuously. The estimates are:
  - two human estimates per item, one for efficient mode and one for growth mode
  - agent durations
  - affinity between items, of two kinds:
    - *intellectual*: the items draw on the same understanding. One informs another (learning it helps you do the other), one depends on another, or they share a subject. For today's intentions this comes from what you said at intake, each relationship carries its reason and any words of yours that support it, and you can reject or add relationships.
    - *artifact*: the items touch the same files, threads and tools. This is estimated as the work happens.
  - developmental value
- **Attention queue** is a view of the work model, not a second store. It lists every unblocked item that needs you, classified by:
  - required faculties
  - effort and duration
  - urgency
  - dependencies
  - affinity
  - developmental value
  - suggested mode

  It fills up silently while you work.
- **Forecaster** rechecks, on every event, whether the day still fits.
  - It compares the human attention the work needs against your remaining available time, minus a buffer because estimates run optimistic.
  - Agent time creates windows and dependencies; it never counts as your capacity.
  - It reports ranges and records each forecast.
  - It never touches the active block, and it surfaces only through the gate or at checkpoints.
- **Block planner** runs at checkpoints.
  - It groups queue items into blocks by affinity and type, then orders the blocks across the rest of the day. Intentions that share an intellectual context become one block, worked in dependency order. A context too long for one block continues in the next one.
  - It looks for overlap between learning and work, and applies the concession ladder against whatever is actually blocking.
  - It proposes one next block, with its reason, plus a tentative plan for the rest of the day.
  - Accepting the block accepts the concessions and modes bundled into it. If you ignore it and work on something else, that becomes the active block.
- **Active block** is one intellectual context, with its items, modes and time box. It changes only through the gate or through you.
- **Interrupt gate** is the only way into the active block. Its three-step rule is below.
- **Checkpoint** closes a block and feeds the next plan.

### Work blocks

| Block | What happens in it | Notes |
| --- | --- | --- |
| Deep | Sustained reasoning and collaboration with agents in one intellectual context, including concurrent learning while agents work | Opens with a dispatch step: clear the quick decisions that unblock other threads, so their agents keep working while you go deep |
| Batch | Smaller reviews, approvals and decisions across threads | Grouped by affinity, and each item comes with a summary of its context. Consequential items move into deep blocks so batches don't become rubber-stamping |
| Development | Dedicated learning on a topic you chose | Gains priority each time it's deferred. After about three deferrals, intake asks whether to protect it, reshape it or let it go |
| Transition | A real break, plus the checkpoint | Happens at every boundary, plus an end-of-day wrap-up |

- **Timers are soft.** When a block's timer ends, the block closes at your next natural breakpoint, within a grace window. A natural breakpoint is when you hand off a prompt or the agent you're focused on finishes. A hard stop happens only when a commitment needs it.
- **No duration is claimed to be optimal.** The 90-minute cycle is popular advice, not established science, and the evidence on fixed versus self-chosen breaks conflicts. Durations and break styles are configurable and treated as experiments on your own data.
- **The day is the planning horizon.** Intake asks for your available time windows, because Threadline can't see meetings or work done outside agent sessions.

### Learning inside the work

The block planner coordinates the three forms of learning in this order:

1. **Choose a mode for each piece of your work.** Growth mode is proposed for consequential judgments and anything touching a growth area you've named, never for routine work. The growth premium is the extra time growth mode takes compared with efficient mode.
2. **Fill agent windows from the same context** with concurrent learning. Each window is costed by what else it could have been used for.
3. **Place dedicated learning** in those windows when the topic overlaps. Otherwise it gets a contiguous block. "Overlaps" means the learning shares an intellectual context with work: it goes in the block of the work it informs, and takes no time of its own in the forecast.
4. **Check whether everything fits**, and apply the ladder only if it doesn't.

The **opportunity analyzer** reads both sides of each exchange, your prompts and the agent's responses. It identifies:
- technical knowledge that would help you engage with the response
- the faculties the response gives you a chance to exercise
- possible gaps in your understanding, raised as questions, never as diagnoses, and never added to a profile without you seeing them
- whether this is worth reasoning through before you see the agent's conclusion
- what would prepare you to ask a better next question

It isn't limited to the growth areas you named. It never decides fit, because whether an opportunity fits the day is the block planner's call. Developmental value is ranked within the session as low, medium or high, with few highs, and your overrides are logged as labels for evaluating those rankings.

**Growth mode** works inside the agent session itself:

1. Injected instructions tell the agent to lay out evidence and options but hold back its recommendation.
2. You state your position.
3. The agent challenges it, then reveals its own.

You can reveal the agent's answer at any time. On a commitment's critical path, growth mode has a time box that is announced when it starts, so you've agreed in advance to the reveal when it expires.

Opportunities are caught at two points:
- **When you submit a prompt that asks for a decision.** A fast check runs, and if it fails the prompt goes through anyway. A one-key toggle is the reliable path. It has to happen here, because once the agent answers, the response has already streamed to your screen.
- **When a turn ends.** Everything else is caught here.

Development opportunities never interrupt a block. In growth mode the agent holds back its conclusion, so the opportunity waits for you.

**Development objectives are judged by outcome**: can you explain the topic later, without notes? Dedicated, integrated and concurrent learning all count toward them.

**The Kairos boundary is proposed, not settled.** Threadline finds, schedules and orchestrates development. Feedback on the quality of your reasoning comes from the agent in the session, and from Kairos for deliberate practice.

### Protecting the active block

**The interrupt gate** has three steps:
1. **Interrupt now** only if a commitment or a closing window can't wait for your next natural breakpoint. An example of a closing window is a colleague who's only available until 4:00.
2. **Otherwise, suggest wrapping up the block** at your next breakpoint inside it, and give the reason.
3. **Otherwise, wait for the checkpoint.**

Shortening a block is reserved for commitments and closing windows. Nonurgent intentions are deferred through the ladder instead.

**When you start to switch** to a thread outside the block's context (in deep and development blocks only):
- **Threadline pauses the prompt.** It tells you the workstream is accounted for, when you'll handle it, and what waiting costs. For example: "B needs a 2-minute approval in the next batch; waiting delays nothing you've committed to."
  - It never claims more than the forecast supports.
  - A response it hasn't assessed yet is labeled as unassessed.
- **One step confirms the switch.** You can add an optional one-line note on where to resume the block you're leaving.
- **A confirmed switch is a deliberate change of plan.** Threadline replans around it and adds no further friction for that thread during the block.
- **Reassurance fades as trust builds**, shrinking down to the status line. Success means fewer attempted switches over the weeks, not more redirected ones.

**Ambient status** in every agent session's status line ("B, C, D accounted for · next batch 3:30 · on track") answers the glances that hooks can't detect.

**These never interrupt:** agent completions, routine changes to the work model, and development opportunities.

### Who decides what

| Area | Authority |
| --- | --- |
| Attention queue | Threadline decides and logs |
| Work model | Threadline decides and logs, except for objectives |
| Day forecast | Threadline decides and logs. You see it only through the gate or at checkpoints |
| Next block | Threadline proposes one block with its reason, plus the option to continue the current block. Accepting it accepts the concessions and modes bundled into it |
| Active block | Changes only through the gate, a time box you agreed to in advance, or you |
| Objectives and commitments | Always need your consent, including renegotiation |
| Engagement mode | Efficient by default for routine work. Growth mode is a selective default for meaningful opportunities. You can reveal or switch at any time |
| Switching threads mid-block | Friction with a deliberate confirm, never enforcement |
| Learning profile | Threadline proposes updates and you confirm them |

### When the day doesn't fit

- **Commitments are constraints.** The forecaster protects each commitment's on-time completion with a margin. Everything else is planned inside that constraint, including overlap.
- **Overlap comes first.** Integrated and concurrent learning are tried before anything is treated as a trade-off.
- **Then the ladder, in order:**
  1. Defer or shrink nonurgent intentions.
  2. Use efficient mode for lower-value integrated learning.
  3. Defer dedicated learning.
  4. Use efficient mode for higher-value integrated learning, only to protect a commitment.
  5. Renegotiate the commitment's deadline or scope.
- **Only concessions that relieve the actual bottleneck count.** If a commitment is late because its chain of human and agent steps is too long, freeing time elsewhere fixes nothing, so those rungs are skipped.
- **Warn early, renegotiate last.** The first sign of risk to a commitment prompts a suggested heads-up to the other person, alongside the protective rungs.
- **Threadline never silently spends a commitment's margin on learning, and never proposes overtime.** You can choose either; Threadline won't choose for you.
- **Carryover.** Unfinished work keeps its resume note and context summary. Commitments carry forward automatically. Everything else is renewed at intake, or archived after a few sessions. Nothing is deleted.
- **Agents can't redefine your objectives.** Work they discover is added under your objectives, and any change to an objective is a proposal.

### Checkpoints and measurement

**Reflection runs at three cadences** (block, daily, weekly), with extra in-the-moment, next-morning and monthly touchpoints. Questions are drawn from a question bank, not a fixed questionnaire (see `reflection-instrument-v1.md`):

| Cadence | Contents | Time |
| --- | --- | --- |
| Block checkpoint | Continuity and energy taps, a prediction of how well you'll explain the work in three days, one exercise generated from the work, and a resume note if the work is unfinished | 1–2 min |
| In the moment | Sampled one-tap reasons when you confirm a switch, reveal before reasoning, or reject a recommendation | Seconds |
| Daily | Enjoyment, fatigue, meaning, confidence in directing attention, ownership, and "what could you explain tomorrow?" | 2–3 min |
| Next morning, at intake | Explain yesterday's learning without notes | 1–2 min |
| Weekly | Delayed recall, "what would you ask now that you wouldn't have known to ask?", sustainability, work and growth, trust, supervision burden, two open questions, and next week's growth focus | About 10 min |
| Monthly | What you'd miss, self-assessed growth compared against the measured trends, and a capability you used to struggle with | 5 min more |

Principles:
- **Comparison measures vs tuning measures.** The daily set and the next-morning explain-back run on every workday, including days without Threadline. Block checkpoints exist only on Threadline days and are used for tuning.
- **Predict, then test.** Your prediction at the end of a block is compared with the delayed explain-back. The explain-back is graded by an LLM that doesn't know which days were Threadline days, calibrated against a few of your own grades.
- **Question quality is the main observed measure of your stated goal.** It's judged from the prompts you already write and calibrated against hand-labeled examples.
- **Logged signals replace questions.** These include switches and attempted switches, time to the first switch, positions you stated before seeing the agent's, reveal rate, repeated questions, objectives completed versus intended, carryover, time spent in Threadline, skip rate, and estimate error.
- **Skips are allowed and logged.** A rising skip rate is the signal to cut questions.
- **Trends are shown weekly, never live**, so you aren't scoring yourself during the day.

### A block, end to end

```mermaid
sequenceDiagram
    participant H as You
    participant T as Threadline
    participant A as Agent in thread A
    participant B as Agent in thread B
    H->>T: Intake - ship the eval pipeline, understand overfitting guards
    T->>H: Explain yesterday's learning, then the proposed blocks
    H->>T: Accept with one edit
    T->>H: Dispatch step - one quick decision unblocks B
    H->>B: Approve the migration plan
    H->>A: Ask for the eval design, growth mode on
    A->>H: Evidence and options, recommendation held back
    B->>T: Turn ended
    T->>T: Classify, queue for the next batch, forecast still on track
    Note over H,T: Silence. The status line shows B accounted for.
    H->>T: Starts a prompt in thread B
    T->>H: B is in the next batch and nothing is at risk. Confirm to switch.
    H->>A: Writes own design and reasoning instead
    A->>H: Challenges it, then reveals its recommendation
    T->>H: Timer ends at the next breakpoint - checkpoint
    H->>T: Two taps, a prediction, one exercise, a resume note
    T->>H: Next block - batch for B, C and D
```

### Decisions, and why

1. **A layer, not a host, but no longer observe-only.** Orca and similar tools host the agents. Threadline observes them through hooks and transcripts. It writes back only through hooks: growth-mode instructions, friction notes and the status line.
2. **Everything goes through the log.** Facts, interpretations and decisions carry provenance, so every state can be rebuilt and every session replayed without an LLM call.
3. **LLMs perceive, rules decide.** The forecaster, block planner, gate and prompt-time policy are deterministic, so silence is predictable and can be inspected.
4. **Objectives are yours.** Agents add work. They never redefine what you set out to do.
5. **Blocks, not tasks.** Planning changes constantly. Engagement inside a block doesn't.
6. **Commitments are constraints, not priorities.** They limit what's feasible, not how much of your attention they get.
7. **Overlap first.** Learning is a property of how work is done. Trade-offs come only after overlap has been tried.
8. **Friction, never enforcement.** You're accountable to your objectives, not to the plan, and you keep final authority over your attention.
9. **Silence must be true.** Reassurance never claims more than the forecast supports, and status is visible where you already are.
10. **One gate for every interruption.** Nothing else can break the active block.
11. **Never slow the agent.** Hooks send without waiting and fail open. Checks at prompt time are time-boxed.
12. **Local-first.** Transcripts contain code and secrets. Only short excerpts go to the LLM, and eval datasets are curated and redacted before upload.
13. **Measure against days without Threadline.** Without them, the data can tune Threadline but never show that it works.

### Where v3 is weakest

- **Other interrupt sources still fire.** Orca's alerts, Teams and email keep going, and Threadline can't own them. If Orca allows it, muting its per-agent alerts during blocks is a setup step.
- **Glances are invisible.** Hooks see prompts, not tab switches. The status line is the only defense.
- **Growth-mode compliance is soft.** Agents may state their conclusions anyway. This can be measured from transcripts, and if compliance is poor, growth mode needs a stronger mechanism.
- **Selectivity rests on unvalidated estimates.** Demand, value and affinity are all inferences. If they're wrong, growth mode either nags or never appears.
- **Detection at prompt time competes with "never slow the agent."** The fast check has to stay fast. The one-key toggle is the reliable path.
- **The checkpoint could become a ritual.** Watch the skip rate and the answers that name "Threadline itself" as overhead.
- **Reassurance could become the new checking loop.** Fading is designed in. Whether it works is hypothesis 2.
- **The only user is the person who built it.** Novelty and expectation will bend the self-reports. Days without Threadline and blind grading are the safeguards.
- **There are many parts.** The build order keeps each part simple until the one before it works.
- **Capture is only as complete as you make it.** Commitments made outside agent sessions exist only if you capture them, so "on track" means everything Threadline knows about.

### Build order: breadth before depth

Each slice is the whole loop at higher fidelity. Throughout, event contracts stay stable, each component can be tested on its own through replay, and every event is visible in a command-line tail.

| Slice | What runs | You experience |
| --- | --- | --- |
| 0 · Contracts and capture | Event schemas, the log and content store, Claude Code hooks in both profiles, an importer for your existing transcripts (your baseline), a replay command, and transcript retention pinned so old transcripts aren't deleted | Nothing yet, apart from a baseline of how you switch today |
| 1 · Whole loop, crude | Intake with explain-back. A plan proposer whose plan you accept or edit. A trivial deterministic block planner (priority and dependency order, fixed block lengths). A day view and status line. Growth mode on a one-key toggle. Basic friction. Checkpoints, daily reflection and next-morning explain-back. Carryover | The product end to end with simple mechanisms, including development from day one |
| 2 · Automatic understanding | The change detector and demand analyzer, logged as interpretations. Your authority over objectives enforced. Queue classification. Context summaries. A Codex adapter | The queue fills itself |
| 3 · Capacity and replanning | A forecaster that reports ranges. The ladder, applied only to what's actually blocking. Commitment capture. Time-boxed growth mode. Carryover that raises priority on repeat deferral. Blocks grouped by artifact affinity, with switching costs | Plans that adapt when new work appears |
| 4 · Selectivity and the gate | The opportunity analyzer and detection at prompt time. The three-step gate with gated push. Reassurance that states the cost of waiting, and fades | Growth mode and interruptions only when they're worth it |
| 5 · Personalization | Learning-profile updates (you confirm them). Value rankings calibrated from your overrides. A question-quality judge calibrated with your labels. Weekly and monthly reviews | Threadline tuned to you |

**Amended 2026-12-01.** Grouping by intellectual context moved from slice 3 to slice 1. The first real mornings showed that related intentions planned as separate blocks defeat the point of a block, and the information needed is already in what you say at intake. Slice 1 now proposes relationships between the day's intentions, lets you correct them, and plans one block per shared context. Slice 3 keeps the part that needs observation: affinity estimated from artifacts, and switching cost in minutes.

**Amended 2026-12-08.** The day's blocks are now formed by an LLM that reads your code first, instead of by rules over what you said. After each intake a day planner reads the repositories the intentions are about (read-only, limited to your project folders) and proposes, per intention, the work it involves that you didn't mention, what done means and the minutes of your attention; and for the day, what informs what and which blocks to work in what order. All of it is a proposal you can correct, shown as a tree: today, its blocks, their intentions. Without an API key it runs through Claude Code signed in as you. Forecast ranges, the ladder and observed switching cost stay in slice 3.

Measurement starts in slice 1. The comparison measures run from the first day, and the stop or rebuild criteria are written down before that day.

### Tentative stack

- Python with uv, running an asyncio daemon (FastAPI on localhost or a Unix socket)
- SQLite through SQLAlchemy and Alembic, behind repository interfaces, plus a local content store for LLM inputs
- Pydantic event contracts, with TypeScript types generated from their JSON Schema
- Claude Code hooks (prompt submitted, turn ended, session start) and a status line command, installed in both profiles. Codex is read through its session files
- Claude through the Anthropic SDK with structured output. Prompts and reflection questions live in versioned files, and model names live in config
- Day view and checkpoints in React with shadcn/ui. A graph view with a layout library such as React Flow. Voice answers through your existing dictation tool
- Evals in Braintrust, starting from small hand-labeled sets, redacted before upload

### Deliberately out of scope for v0

- Spawning or orchestrating agents
- Cloud sync, teams, multi-user
- Biometric or screen sensing, keylogging
- A learned (ML) policy
- Teaching content (that's Kairos)
- Calendar, Teams or email integrations (manual capture instead)
- Hard enforcement (blocking a switch with no override)
