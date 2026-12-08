# Threadline v3: decision ledger (Q&A complete, v3 written 2026-11-28)

## Resolved by Claude in the first evaluation (the user may overturn any of these at the summary)
- R1 Three layers: work model (represents work), allocation (recommended order for the session plus a forecast), transition policy (moment to moment).
- R2 Deterministic allocator. The user is the one sequential resource; agent completions are release times; dependencies set precedence; switching costs are setup times. Idle agents cost nothing. Rolling horizon: commit to now and next, forecast the rest as ranges.
- R3 Development representation: development objectives, growth and efficient modes, a protected budget. Amended by Q1: development is judged by outcome (explain-back) and credited across all three forms. Budget protection is superseded by the ladder (E5).
- R4 Affinity estimated from artifacts. Switching cost in minutes = re-entry + residue. Only observable stopping points count; no signal means deep work; one-tap calibration.
- R5 Events are facts, interpretations (with provenance) or decisions (with policy version). Faithful replay vs eval replay. LLM inputs stored by content hash.
- R6 Objectives belong to the user. Agents may change work; changes to an objective's scope, criteria, or growth past +50% are proposals.
- R7 Measurement tiers: observed, self-report, performance (explain-back), model output. n=1 with alternating days; self-report capped at 30 s. Amended by A8.
- R8 Capacity = clock time minus a buffer. No fatigue reservoir. Forecasts are ranges, announced only when a status flips.
- R9 Carryover: commitments carry forward automatically; everything else is renewed or archived. Plus A4.
- R10 Build: walking skeleton; thin hook capture in slice 1; backfill a baseline from existing transcripts; pin transcript retention; pull-only first; deterministic decision-maker from day one.

## Established by the user
- E1 Overlap first: look for integrated and concurrent learning before treating development as competing with work.
- E2 Learning is a property of how work is done, not only a block of time.
- E3 Genuine commitments (a deadline another person depends on) take priority. They are rare and captured through a low-friction input, because Threadline cannot see Teams and similar channels.
- E4 Prioritizing a commitment bounds feasibility, not the share of attention; overlap continues inside a commitment.
- E5 Concession ladder (tentative): intentions → low-value integrated → dedicated → high-value integrated (only to protect a commitment) → renegotiate. A commitment's margin is never silently spent on learning.
- E6 Development = domain knowledge underlying the work + transferable faculties. Success = asking the right question at the right time, not the volume of content.
- E7 The analyzer looks for development opportunities beyond stated areas. Discovering an opportunity is not imposing it.
- E8 Developmental value informs allocation and is an unvalidated inference.

## Claude's amendments from Q1 (the user may reject any at the summary)
- From Q1 part 1: every piece of human work has two estimates (efficient and growth); agent windows are part of the plan; growth mode is injected into agent sessions, so Threadline is no longer observe-only; swapping a dedicated topic for a work-driven one is a proposal.
- A1 Concessions apply only to the binding constraint (critical path vs total capacity).
- A2 An early heads-up is separate from renegotiation; renegotiating scope is added to rung 5.
- A3 Growth mode on a commitment's critical path is time-boxed so it fits inside the slack. When the box expires, Claude's conclusion is revealed and the user compares it with their own reasoning.
- A4 Dedicated learning ages with each deferral; after about 3, intake asks whether to protect it, reshape it or let it go.
- A5 Growth mode is never proposed for routine work (a value floor).
- A6 Threadline never proposes overtime.
- A7 Split the analyzer into demand and opportunity functions; the allocator decides fit; detection happens at prompt time and at turn end; the analyzer reads the user's prompts; gaps are raised as questions, never diagnoses.
- A8 Question quality (from recorded prompts) is the primary observed outcome measure. It is LLM-judged and calibrated with hand-labeled examples.
- A9 Faculties are exercised inside real work; dedicated learning is mainly for domain knowledge.
- A10 Kairos boundary: Threadline finds, schedules and orchestrates opportunities; feedback on reasoning quality comes from the agent in-session and from Kairos.
- Value is ranked relatively within a session (low/medium/high, few highs); the user's overrides are logged as eval labels.

## Established by the user in the Q2a reframing
- E9 Work blocks are the unit of attention allocation. After intake, Threadline proposes a sequence of coherent blocks: deep, batch, development, transitions.
- E10 The attention queue evolves continuously and independently of the active block. Demands accumulate without interrupting.
- E11 Planning is dynamic while engagement within a block stays stable. The queue is reconciled at transitions; only genuine urgency interrupts a block.
- E12 Timers are intentional checkpoints. Checkpoints cover accomplishment, focus, out-of-block engagement, learning, open items, and whether to continue or switch. They must be intellectually meaningful.
- E13 Authority differs by domain: broad autonomy over the queue and work model, and the continuity of the active block is protected.

## Claude's amendments from the Q2a reframing (the user may reject any at the summary)
- A11 Pipeline: work model → attention queue (a view, not a second store) → forecaster (continuous, silent, never touches the active block) → block planner (runs at checkpoints, applies the ladder) → active block → interrupt gate → checkpoint.
- A12 Gate urgency rule: interrupt only if the fix for an at-risk commitment has to start before the block ends, or the user marked a capture urgent.
- A13 The next-block proposal bundles its concessions (rungs 1–4) and its mode choices; accepting the block means consenting to them. One recommendation plus "continue the current block", with the full queue on the pull surface. Resolves the old Q3. If the user ignores the proposal, whatever they actually work on becomes the active block.
- A14 Soft timers: when the timer ends, the block closes at the next natural breakpoint within a grace window. A hard stop happens only when a commitment needs it.
- A15 Every block opens with a dispatch step that clears quick decisions blocking other threads.
- A16 Batch blocks are grouped by affinity, and each item carries a context capsule. Consequential items are pulled out into deep blocks to guard against rubber-stamping.
- A17 Checkpoint = ready-to-resume note + 1–2 sentence reflection (substantive blocks only) + observed facts (informational, never scored) + next-block proposal, about 2 minutes. Fuller explain-back moves to the next intake, where it also restores context.
- A18 No block duration or break style is claimed as optimal; both are n=1 experiments.
- A19 The planning horizon is the day. Intake asks for available time windows.
- A3 refined: the growth-mode time box is announced when it starts, so revealing at expiry is agreed in advance.

## Established by the user in Q2b (adaptive accountability)
- E14 Threadline protects the integrity and continuity of thinking, not a schedule. It holds the user accountable to objectives, not to the plan; the plan is a means to an end.
- E15 Self-interruption gets friction, not enforcement: Threadline confirms the workstream is accounted for, says when it will be handled, and lets the user proceed if they deliberately choose to.
- E16 Growth mode is a selective default for meaningful opportunities, weighing value, knowledge gaps, current context and remaining time. Revealing the answer or switching mode is always possible.
- E17 Threadline proactively recommends shortening the current block when emerging work requires it, and explains why. Otherwise it protects the block.
- E18 The user's own diagnosis: they check other sessions because unattended workstreams feel unproductive. That feeling often doesn't match reality, and acting on it reduces their enjoyment.
- E19 Threadline analyzes, forecasts and recommends with considerable autonomy. Final authority over attention and intellectual participation stays with the user.

## Claude's amendments from Q2b (the user may reject any at the summary)
- A20 Reassurance shows the cost of waiting, not just the fact of waiting. It never claims more than the forecast supports, and a response that hasn't been assessed yet is labeled as such.
- A21 Confirming a switch counts as a deliberate plan change. Threadline replans around it and adds no further friction for that thread during the block. The confirmation step doubles as an optional one-line ready-to-resume note for the block being left.
- A22 Friction applies only in deep and development blocks, and only to threads outside the block's context. There is none in batch blocks or between blocks.
- A23 Graded gate, replacing A12: (a) interrupt now only if a commitment or a closing window can't wait for the next natural breakpoint; (b) otherwise suggest shortening the block at the next breakpoint inside it; (c) otherwise wait for the checkpoint. Shortening is reserved for commitments and closing windows; nonurgent intentions are deferred through the ladder instead.
- A24 Development opportunities never interrupt a block: in growth mode the agent holds back its conclusion, so the opportunity waits for the user. This refines the Q1 perishability point.
- A25 Ambient status in the focused session's status line, aimed at glance-checking, which hooks can't detect.
- A26 Reassurance fades as trust builds. Success means fewer attempted switches over weeks, not more redirected ones.
- A27 Growth-mode selectivity starts conservative, with a daily cap. The rate of revealing before reasoning is the calibration signal and a value label.
- A28 If attention diverges from objectives, the checkpoint asks one question: has the objective changed, or did the day get away?
- A29 The user's diagnosis is testable: sample a one-tap reason when a switch is confirmed.

## Established by the user in Q5 (measurement)
- E20 Reflection runs at three cadences (work block, daily, weekly). Each combines fixed questions, tracked over time, with dynamic questions that exercise intellectual faculties.
- E21 The questions form a bank, not a mandatory questionnaire. They fall into four categories: measurement, diagnostic, developmental and preference.
- E22 Original open-ended answers are kept alongside any LLM interpretation of them.

## Claude's amendments from Q5 (the user may reject any at the summary)
- A30 Two kinds of measure. Comparison measures (the daily set plus the next-morning explain-back) run on every workday, including off days. Tuning measures (block checkpoints) run only on Threadline days.
- A31 Predict, then test. At block end the user predicts how well they will understand the work; a delayed explain-back, graded blind to condition, checks that prediction. This replaces self-rated understanding and self-rated growth.
- A32 Reasons for switching are asked at the moment of the switch (sampled, one tap), not at block end.
- A33 Self-assessed growth and "what would you miss" move to a monthly add-on and are compared against the measured trends.
- A34 Fixed items are versioned like prompts. Skips are allowed and logged, and the skip rate is the burden signal. Trends are shown weekly, not live.
- A35 Signals inferred from logs replace the faculty checklists, the alignment question, the agent-window question and the satisfaction-with-output question.

## Established by the user after slice 1 (2026-12-01)
- E23 Intentions named on the same morning can belong to one intellectual context, and should be orchestrated together. The example: reviewing a classifier's architecture, improving its evaluation pipeline, and learning how to measure classification accuracy are one block (review, then the pipeline, with the accuracy study in the agent windows), not three.

## Claude's amendments from E23 (the user may reject any)
- A36 Affinity has two sources (amends R4). Intellectual affinity comes from what the user says at intake: "informs", "depends on" and "same context", each with a reason and any supporting words of theirs. Artifact affinity is still estimated from files and threads, and still belongs to slice 3.
- A37 Relationships between intentions are interpretations. They are proposed, never applied silently to objectives, and the user's corrections are authoritative: a pair the user calls unrelated is never proposed again that day, and a context the user sets is never overridden.
- A38 Without Claude, intentions are grouped only on clear overlap (a shared project name, or a distinctive shared term), and no "informs" or "depends on" relationship is claimed.
- A39 The block planner makes one block per shared context, in dependency order. Learning that shares a context with work goes in the agent windows of the work it informs and takes no time of its own in the forecast. A context longer than the maximum block length continues in the next block.
- A40 A block that holds several intentions is checked in per intention: the user says which are finished, and the rest carry forward.
- A41 Build order: grouping by intellectual context moves from slice 3 to slice 1. Hypothesis 10 is added to architecture v3.

## Established by the user after the first real days (2026-12-08)
- E24 What the user says in the morning is shorter than the work. They leave out details and often don't realise how much an intention involves. So after intake an LLM forms the day's blocks, not rules: it first reads the relevant code on the user's Mac, then says what each intention involves, what done means, how many minutes of the user's attention it takes, and what informs what.
- E25 The proposed day is shown as a tree (today, its blocks, their intentions), not as a list.

## Claude's amendments from E24 and E25 (the user may reject any)
- A42 A day planner runs after every parse of an intake. It is an analyzer like the others (logged request, versioned prompt, provenance, stale results set aside), with one difference: it may read code, through read-only tools limited to the folders of the user's projects. Secret files are never read, and nothing it reads is stored; only its conclusions are.
- A43 Without an API key, analyses run through Claude Code signed in as the user, on their subscription. This also ends basic mode for the intent parser on a machine where Claude Code is signed in. Threadline's own runs load no user settings, so they fire no hooks and are never recorded as the user's work.
- A44 Everything the planner returns is a proposal (extends A37). The user's estimate, checks, context, relations and rejected pairs take precedence, and a title the user wrote is never proposed over. Once the user accepts a plan, the planner can add what it found but can no longer change the plan.
- A45 An estimate sized from reading the code counts as a basis for a firm forecast, like one the user stated or set (amends the slice 1 rule that only those two count). When the user's own number is much smaller than what the code suggests, the difference is shown and the user's number stands.
- A46 The planner's blocks replace relationship-driven grouping for that day (amends A39): its blocks are the contexts and their order. A relation the user adds still merges two contexts. The block planner still decides time: what is timed, what fills agent windows, and that no block exceeds the maximum.
- A47 An intention longer than one block is scheduled for one block that day, and the forecast counts that block, not the whole estimate. The rest carries over.
- A48 Hypothesis 11 is added to architecture v3.

## Authority map (draft)
- Queue: decide and log.
- Work model: decide and log, objectives excluded.
- Day forecast: decide and log; surfaced only through the gate or at checkpoints.
- Next block: propose; acceptance covers the bundled concessions.
- Relationships between intentions: propose; the user's rejections and additions are authoritative (A37).
- Active block: changed only through the gate or a pre-agreed time box.
- Objectives: always needs the user's consent (includes rung 5).
- Mode downgrades: default for routine work, or bundled into a proposal, or at a time box.
- Mode upgrades: growth mode is a selective default, with reveal always available (E16, A27).
- Self-interruption: friction with a deliberate confirm, never enforcement (E15, A21, A22).

## Agenda
- Q1: resolved (E3–E5 plus A1–A6)
- Q2a: resolved by the reframing (E9–E13, A11–A19)
- Q2b: resolved (E14–E19, A20–A29)
- Pause to consolidate (done)
- Q4: dropped, resolved by E6
- Q5: instrument resolved (E20–E22, A30–A35). The user moved on to v3 without deciding the primary outcome, the stop or rebuild criteria, or off days. Defaults are recorded under "Open decisions" in architecture-v3.md.
