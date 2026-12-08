# Threadline: implementation plan (draft v1)

> Companion to `architecture-v3.md`. It covers the tech stack, the repository layout, and how the code is structured so that v3's integrity rules hold by construction. Status: draft, nothing built yet. Revised on November 28, 2026 after review; "What changed after review" lists the changes. Claude Code's hook behaviour and the state of this machine were checked the same day against Claude Code 2.1.332.

## The plan in brief

- **The tentative stack holds.** Python with uv, FastAPI, SQLite, Pydantic contracts, Claude through the Anthropic SDK, React with shadcn/ui, and Braintrust all stay. Part 1 lists the changes, which are refinements.
- **One process, one writer.** A single daemon owns the log. Every state change is one step: append the event, fold it into a candidate state, run the deciders it wakes, append their decisions, commit, and only then replace the state in memory.
- **Four guarantees hold the event system together.** A step lands whole or not at all, in the log and in memory. One real-world occurrence is one event, however often it's observed. Work the log has asked for survives a restart. A result is applied only to the revision it read.
- **A pure core.** Contracts, projections, analyzers and deciders can't reach the clock, the network, the database or the LLM, and the build fails if they try. That keeps "LLMs perceive, rules decide" and "replay never calls an LLM" true as the code grows.
- **The packages are v3's layers**, under the same names, so the architecture document doubles as a map of the code.
- **Slice 1 is judged by one interaction:** dictate, edit, submit, see the graph, correct it, accept it. Its acceptance test is in Part 5.
- **Claude Code can do what v3 asks of it.** Its hooks can add text to a prompt, block a prompt, and refresh a status line on a timer. Orca already uses those hooks and owns the status line in all three of your Claude config folders, so Threadline installs alongside it.
- **The baseline is safe, and the stop rule comes first.** A verified snapshot of your transcripts sits outside Claude Code's cleanup. v3 requires stop or rebuild criteria before the first measured day, and they head the list under "Before slice 1".

## What changed after review

| Review point | Change |
| --- | --- |
| Slice 1 could be finished without the submitted attention graph | `intake.submitted` replaces `intake.phrase`. Slice 1 gains a simple graph, a minimal `evidence` projection and reconciler, and your acceptance test |
| The reactor assigned state inside the transaction, so a failed append left memory ahead of the log | Deciders read a candidate state, and memory is replaced only after commit. State is immutable all the way down. A failure-injection test compares the running daemon with a fresh replay |
| Nothing said what happens when an event arrives twice, late, or after a restart | A source identity per event type, analysis requests logged with their trigger, revision checks before a result is applied, and three arrival classes |
| "Log order is causal order" was wrong | `seq` is the order the daemon recorded events. Source time and `caused_by` carry the rest, and historical events wake no decider |
| The stop or rebuild criteria were missing from "Before slice 1" | They are the first decision there, built on results A to D from the Q&A. No day counts as measured until they're registered |
| The baseline was described as "how you switch" | It's labelled as what transcripts show: your next prompt went to a different thread |
| The retention decision came before preserving what exists | A snapshot was taken and verified first |

## Part 1: Stack

### What stays and what changes

| Area | Choice | Change from the tentative stack | Why |
| --- | --- | --- | --- |
| Language and tooling | Python 3.14 with uv, one package (`threadline`, src layout). Ruff, Pyright, pytest with Hypothesis, import-linter | Adds the enforcement tools | One language for the daemon, the analyzers and the evals. 3.14 is what's installed, and its standard library has UUIDv7 and zstd, so event IDs and content compression need no dependency |
| Daemon | One asyncio process kept alive by launchd. FastAPI on uvicorn, as two small apps in that process: a Unix socket for hooks and the CLI, loopback TCP for the browser | v3 said "localhost or a Unix socket". Use both, for different clients | The socket has no port and no browser exposure, and file permissions are its access control. The browser needs TCP, and any web page can send requests to localhost, so that side checks Host and Origin and requires a token |
| Event log and content store | SQLite in WAL mode. SQLAlchemy Core and Alembic for the log's own tables, behind `EventStore` and `ContentStore` interfaces | Core, not the ORM. Projections are not SQL tables | An append-only table of JSON payloads gains nothing from an ORM. Database triggers reject UPDATE and DELETE, so SQLite itself enforces append-only |
| Projections | In-memory state built by pure reducers from frozen Pydantic models, tuples, frozensets and a read-only map type. Snapshots only if startup gets slow | New. v3 doesn't say | They're rebuildable by definition, so they need no migrations. `frozen=True` alone doesn't stop a dict inside a field from being changed, hence the container rule. Python 3.15's built-in `frozendict`, which Pydantic already validates, can replace the map type after an upgrade |
| Contracts | Pydantic v2 models, discriminated on event type. JSON Schema and OpenAPI are exported, committed, and turned into TypeScript by `openapi-typescript` | Adds the committed schema and a compatibility test | A contract change shows up in the diff, and "contracts stay stable" becomes a test that fails |
| Hooks | Command hooks that run a shim importing only the standard library. It sends to the socket, saves to disk on failure, and always exits 0. `Stop` and `SessionStart` run with `async: true`. Only `UserPromptSubmit` waits for a reply, under a hard deadline | More specific | A bare Python start measured 13 ms here. The shim imports nothing else, to stay there |
| Status line | The daemon writes a small status file per session on every tick. The status command prints it, treats a file older than two minutes as stale, and passes its input on to Orca's existing command | New | Orca already owns `statusLine`. And a dead daemon must never leave "on track" on the screen |
| LLM | Anthropic Python SDK, `messages.parse` with one Pydantic output model per analyzer. Config maps model roles to model IDs. Start with `claude-opus-5-5` for every role and set effort per analyzer. Batches API for delayed grading | Adds roles, effort and batch | Current models take no temperature parameter, so an output can't be reproduced by calling again. Stored outputs are the only route to faithful replay, which v3 already requires |
| Prompts and questions | Versioned files inside the package, plus a lock file of content hashes | Adds the lock | CI fails if a file that has been used changes without a new version or ID. "Changing a question's wording creates a new question" becomes a mechanical check |
| UI | Vite, React and TypeScript, built to static files the daemon serves. Tailwind and shadcn/ui, TanStack Query, server-sent events for live updates. The slice 1 graph is plain SVG; React Flow arrives in slice 2 | Adds Vite. No Next.js | A local single-user app has no use for server rendering |
| CLI | Typer and Rich | New | Slice 0's surfaces are all command-line: `tail`, `replay`, `import`, `doctor` |
| Evals | Braintrust `Eval` with `no_send_logs=True` on raw local data. Only curated, redacted datasets are uploaded. Counterfactual replays write to separate SQLite files | Adds the local mode | Keeps v3's decision 12 (local-first) while using one eval harness |

### Checked on this machine

| Finding | Consequence |
| --- | --- |
| There are three Claude config folders, not two: `~/.claude` and two Orca profiles. Each has its own `settings.json`. In the Orca profiles, `projects/`, `plugins/` and `hooks/` are links to `~/.claude` | The installer finds and patches all three, and `threadline doctor` checks all three. One transcript import covers every profile |
| Orca registers hooks on 16 events and owns the single `statusLine` setting in every profile. It appears to have rewritten two of the settings files today at 21:35, the same minute as its hook scripts, and another tool's hook entry survived | Add hook entries, never replace. Wrap Orca's status command. The daemon re-checks its own entries at startup and warns in the day view if they're gone |
| `cleanupPeriodDays` is unset everywhere, so Claude Code deletes transcripts after 30 days. 84 session transcripts remain. By file date one is from September and the rest from November, but their contents reach back to September 24: importing them yields 431 distinct prompts on 20 workdays | What survives is less than two months of history. A snapshot of the whole folder was taken and verified on November 28, so nothing more is lost while you decide on retention. Because the profiles share one `projects/` folder, the setting has to go into all three files to protect future transcripts |
| Hook payloads carry `prompt_id` (Claude Code 2.1.196 and later). Transcript entries carry `promptId`, `forkedFrom`, `cwd` and `gitBranch`. In recent transcripts, 18 of 205 prompt IDs appear under more than one session ID, and about one prompt in six has more than one stop | A prompt has one identity that the live hook and the importer can both compute, and it isn't scoped to a session, because a fork copies its parent's prompts. A turn end needs the stop's position as well. Thread identity is derived the same way from live events and from history. Spike 5 confirms the two IDs are equal |
| `UserPromptSubmit` can add context for the agent, or block the prompt and show you a reason together with the prompt's text. `Stop` carries the agent's final message. `async: true` runs a command hook without blocking | Growth mode, friction and capture all work through documented fields. Turn ends don't need transcript parsing |
| `statusLine` accepts `refreshInterval` | The status line stays current in a session that's idle, which is when you'd glance at it |
| A newer hook, `MessageDisplay`, can replace assistant text on screen as it streams. It changes the display only, never the transcript | This is the "stronger mechanism" v3 says growth mode would need if agents don't hold back. Keep it in reserve. It runs for every batch of lines in every session, so it's viable only without a process start per batch, which means the HTTP hook type |
| Codex keeps session files under `~/.codex/sessions/` going back to August (56 files), and Orca already has a Codex hook installed here | The slice 2 adapter has history to import. Check then whether a Codex hook can replace watching files |

## Part 2: How the code is shaped

### Seven rules

1. **One writer, one loop.** Every state change enters one inbox. The reactor takes one event at a time and, without awaiting anything, appends it, folds it into a candidate state, runs the deciders it wakes and appends their decisions, all inside one SQLite transaction. The state in memory is replaced only after that transaction commits. A failed step therefore changes neither the log nor memory, there are no locks, and a crash leaves a whole step or none of it.
2. **Reducers apply, deciders judge.** A reducer does only what an event says. Anything with a threshold, a ranking or a choice is a decider, and its result is logged as a decision that reducers then apply. If the 50% growth rule lived in a reducer, changing it to 40% would make old logs rebuild into a different past. With the decision in the log, an old day replays exactly under any later code.
3. **Interpretations never touch authoritative state.** Intent, the work model, the day plan and the active block fold only facts and decisions. Interpretations fold into a separate `evidence` projection, which deciders read. This is the structural fix for v2, where the classifier wrote to the graph directly.
4. **The runtime stamps provenance.** Analyzers return a typed output and deciders return typed payloads. Neither builds an event. The analyzer runner adds the model, prompt version, input IDs, hashes, tokens and latency. The decider runtime adds the policy version, settings hash and inputs. A component can't forget provenance it never writes.
5. **The core is pure, and state is immutable all the way down.** `contracts`, `domain`, `projections`, `analyzers` and `deciders` may not import the clock, `random`, the network, SQLite, the Anthropic SDK or FastAPI. "Now" is the time the latest event was recorded, read from the log. Random draws, such as the comparison day and sampled questions, use a seed derived from logged data. State holds tuples, frozensets and a read-only map, never lists or dicts, because a candidate state shares structure with the committed one. import-linter and Ruff enforce the imports in CI, and a test helper walks the whole state after every fold and fails on any mutable container.
6. **What didn't happen is an event too.** A fast check that times out, an analyzer call that fails or is refused, a hook reply that missed its deadline, a decider that raised: each is logged as a fact. A failing decider doesn't undo the step, so capture never waits on a rule, and the status line reports the failure instead of claiming "on track". Replay can then explain why a prompt went through untouched, and growth-mode compliance isn't measured on prompts the instruction never reached.
7. **Surfaces render and collect.** The UI, the status line and the hook replies render read models and decisions, and your inputs go back through the `user` adapter as facts. No surface computes a verdict. The intake prototype works out capacity and the ladder in JavaScript. The real UI must not, or what you see stops being what the log says.

### Packages follow v3's layers

| v3 layer | Package | Contents |
| --- | --- | --- |
| Shared | `contracts` | The event envelope, payload models, source identities and read models. Pydantic only |
| Shared | `domain` | Value types and arithmetic: time windows, estimate ranges, block kinds, ladder rungs, thread identity, the immutable containers |
| 2 · Adapters | `adapters`, `hookshim` | One adapter per source: Claude Code, Codex, the workspace, you. The shim is the part that runs inside a hook |
| 3 · Log and content store | `log` | Store interfaces, the SQLite implementation, an in-memory one for tests, the spool reader |
| 4 · Projections | `projections` | Pure reducers, and selectors such as the queue |
| 5 · Analyzers | `analyzers`, `llm` | Analyzer definitions, which are pure. The runner, client, prompt loader, excerpts and redaction, which do the I/O |
| 6 · Deciders | `deciders` | Forecaster, block planner, gate, prompt-time policy, and the smaller rule sets below |
| Wiring | `runtime` | The reactor, the trigger registry, async jobs, startup recovery, the clock source |
| 7 · Surfaces | `surfaces` | Hook API, UI API, hook-reply rendering, status files, push |
| 8 · Replay, metrics, evals | `replay`, `metrics`, top-level `evals/` | Rebuild, verify and counterfactual replay. Logged signals. Braintrust evals |

An arrow means "imports". Every package also imports `contracts`.

```mermaid
flowchart TB
    subgraph EDGE["Edges - all I/O lives here"]
        AD["adapters"]
        SF["surfaces"]
        RP["replay and metrics"]
        LOG["log"]
        LLM["llm"]
    end
    RT["runtime - the reactor"]
    subgraph CORE["Pure core - no clock, network, database or LLM"]
        DEC["deciders"]
        AN["analyzers"]
        PRJ["projections"]
        DOM["domain"]
        CON["contracts"]
    end
    SHIM["hookshim - standard library only"]
    AD --> RT
    SF --> RT
    RP --> RT
    RT --> LOG
    RT --> LLM
    RT --> DEC
    LLM --> AN
    DEC --> PRJ
    AN --> PRJ
    PRJ --> DOM
    DOM --> CON
    SHIM -. "Unix socket, no imports" .-> SF
```

Two import contracts matter most. `deciders` can never import `llm` or `analyzers`, and `surfaces` can never import the store's write API. The first is "rules decide". The second is "your inputs go back through adapters".

### Deciders v3 implies but doesn't name

v3 names four deciders. Its rules need six more small ones, because each holds a judgment that has to be logged.

| Decider | Rule it holds | Why it's a decider |
| --- | --- | --- |
| `reconciler` | Turns evidence into proposed changes. It applies a change, or holds it as a proposal when it touches an objective's scope or criteria or grows it past 50%. It never applies a result that read an older revision, and never overwrites a field you set | This is where "objectives are yours" is enforced. v3 states the rule but assigns it to no component. A minimal version is needed in slice 1, to build the proposed graph |
| `analysis_requests` | Which analyses run, logged as `analysis.requested` | The request has to be in the log to survive a restart, and "which turns are worth analysing" is a cost policy |
| `block_clock` | Soft timers, natural breakpoints, the grace window, "checkpoint due" | It depends on the clock, so it has to read time from the log |
| `reflection_scheduler` | Which questions are asked when, including the sampled in-the-moment ones | Sampling has to be reproducible |
| `day_condition` | Draws the weekly day without Threadline, once the stop criteria are registered | A random assignment that isn't logged with its seed can't be audited |
| `carryover` | Carries commitments forward, and renews or archives everything else | The "archive after a few sessions" threshold is a policy |

On a day without Threadline, the intervention deciders (planner, gate, prompt-time policy) return nothing. Capture, the daily reflection and the explain-back keep running.

### The reactor

```python
def step(self, event: Fact | Interpretation) -> list[Stored]:
    state, out = self.state, []                       # candidate; self.state is untouched until commit
    with self.store.transaction() as tx:              # commits on exit, rolls back on any exception
        pending = deque([event])
        while pending:
            stored, is_new = tx.append(pending.popleft())   # a known source identity returns the existing row
            if not is_new:
                continue                              # a duplicate adds nothing to state or metrics
            state = fold(state, stored)               # pure; returns a new state
            out.append(stored)
            for decider in self.registry.deciders_for(stored):     # none for historical events
                pending.extend(self.run(decider, state, stored))   # stamped decisions, or one decider.failed fact
    self.state = state                                # reached only if the commit succeeded
    self.after_commit(out)                            # start requested analyses, publish, rewrite status files
    return out
```

- **A failed append rolls back the log and discards the candidate.** The daemon carries on from the state it had. The hook API answers with an error, and the shim saves the event to its spool for a later attempt.
- **Prompt time.** The hook API calls `step()` with the prompt fact and renders the `prompt_policy` decision in the result as the hook's reply. A retried hook finds its event already logged and gets the reply that was already decided. Nothing on that path waits for an LLM until slice 4's fast check, which runs under a deadline and logs a timeout as a fact.
- **Analyses are requested inside the step and started after it.** The request is a decision in the same transaction as its trigger. `after_commit` starts it, and so does startup, for every request that has no result. Results come back through the same inbox as interpretations.
- **Readers never block the writer.** API handlers read the current state object, and because it's immutable they always see a whole step. Replay and metrics open their own read-only connections.

### What the log guarantees

| Guarantee | Mechanism | Test |
| --- | --- | --- |
| **A step lands whole or not at all, in the log and in memory** | A candidate state, swapped in after commit. Immutable containers, so a reducer can't alter the committed state through a shared dict | Fail the third append of a cascade, keep the daemon running, and assert that its state equals a fresh replay of the log |
| **One occurrence is one event,** however often it's observed | Every event carries a source identity that is unique in the log. Appending a known identity returns the existing event and adds nothing | Feed one recorded session through the live hook path and the importer, in both orders. The log holds one event per prompt, and metrics count each once |
| **Work the log asked for survives a restart** | `analysis.requested` is appended with its trigger. Pending work is every request without a result, held in `evidence`, and startup resumes it. The raw LLM output is stored under the request's hash before the result is appended, so a crash between the two doesn't pay for the call twice | Kill the daemon between commit and `after_commit`. After restart the analysis runs once |
| **A result is applied only to the revision it read** | Anything editable carries a revision. A request records the revisions it read, and its result inherits them. The result is always kept as evidence. The reconciler applies it only while those revisions are current, and logs `result.set_aside` otherwise | Correct an objective while its analysis is running. The old result is in the log as evidence, and your wording stands |

**Source identity by event type.** An identity has to be computable from every source that can observe the event. A fresh ID per observation only protects against retries of that one observation.

| Event | Observed by | Source identity |
| --- | --- | --- |
| `agent.prompt_submitted` | Live hook, transcript importer | Claude Code's `prompt_id`, without the session |
| `agent.turn_ended` | Live hook, transcript importer | `prompt_id` plus the stop's position within that prompt |
| `agent.session_started` | Live hook only | The shim's ID for the observation, which covers retries from the spool |
| `intake.submitted` | UI | A `submission_id` the UI creates when the draft starts |
| Every other input of yours | UI, CLI | An action ID the client creates before the first send |
| `clock.tick` | Clock source | The minute |
| Interpretations | Analyzer runner | The `analysis.requested` decision it answers |
| Decisions | Reactor | Decider, trigger event, and position in that decider's output |

Two cases need care in the importer. If the live path missed a stop during an outage, positions from the hook and from the transcript can disagree, so the importer aligns the stops within a prompt by time before it assigns positions. And a transcript old enough to lack `promptId` falls back to the entry's own ID, or the original's ID for a forked copy.

### Order and time

Three fields answer three different questions, and none stands in for another.

| Field | Question it answers | Used for |
| --- | --- | --- |
| `seq` | In what order did the daemon learn things? | Folding state. Every decision was made knowing exactly the events before it |
| `occurred_at` | When did it happen at the source? | Metrics and history. The baseline is ordered by this |
| `caused_by` | What is this known to depend on? | Provenance, and answering "why did my plan change?" |

A spooled Monday event can be recorded on Tuesday, so each fact gets an arrival class when it's appended.

| Arrival | Example | Folds into | Wakes deciders | Requests analyses |
| --- | --- | --- | --- | --- |
| Live | A hook event recorded within seconds | Everything | Yes | Yes |
| Late, same workday | The spool draining after a restart | Everything. Present-tense state takes it only if it's newer by source time than what's held for that thread | Those that reason about the present, such as the forecaster and reconciler. Never the ones that act in the moment: the prompt-time policy, friction and breakpoint detection | Yes |
| Historical | A transcript import, or a spool from an earlier day | History only: the session timeline that metrics read | None | None. Evals and counterfactual replays run them on request |

"Now" is the recorded time of the latest event, so a late event can't move the clock backwards. The test: importing any past day appends no decision and leaves today's plan, queue, forecast and active block as they were.

### Contracts

```python
class Envelope(BaseModel, frozen=True):
    id: UUID                       # uuid7: this observation
    source_key: str                # identity of what was observed; unique in the log
    seq: int | None = None         # assigned by the log: the order the daemon recorded events
    type: str                      # "agent.prompt_submitted"; selects the payload model
    v: int                         # payload schema version
    occurred_at: datetime          # at the source
    recorded_at: datetime | None = None    # at append; "now" for every rule
    arrival: Arrival | None = None         # live, late or historical; set at append
    day: date                      # your local workday at occurred_at
    source: Source                 # which adapter, analyzer or decider, and its version
    thread_id: str | None = None
    session_id: str | None = None
    caused_by: tuple[UUID, ...] = ()

class Fact(Envelope):            kind: Literal["fact"] = "fact"
class Interpretation(Envelope):  kind: Literal["interpretation"] = "interpretation"; llm: LLMProvenance
class Decision(Envelope):        kind: Literal["decision"] = "decision"; policy: PolicyRef

class Decider(Protocol):
    name: str
    version: str                   # the policy version stamped on every decision
    triggers: frozenset[str]       # event types that wake it
    def decide(self, state: State, trigger: Stored, settings: BaseModel) -> Sequence[DecisionPayload]: ...

class Analyzer(Protocol[In, Out]):
    name: str
    prompt: PromptRef              # id and version of a file under prompts/
    output: type[Out]              # the structured-output model
    def wants(self, state: State, trigger: Stored) -> In | None: ...
    def render(self, inp: In, template: str, content: ContentReader) -> LLMRequest: ...
```

`LLMProvenance` holds the analyzer, prompt ID, version and hash, the model requested and the model that answered, parameters, request hash, raw-output hash, the revisions it read, tokens and latency. `PolicyRef` holds the decider, its version and the hash of the settings it ran with.

- **Type strings are `noun.past_tense` and never change meaning.** A payload that has to change gets a new `v` and an upcaster in `contracts/registry.py`.
- **The content store keeps source text, not only LLM requests.** Each prompt and each final agent message is stored by hash when it arrives. Faithful replay needs only the stored outputs, but a counterfactual replay with a new prompt may want a different excerpt than the old prompt used, and by then the transcript may be gone.

Event types for slices 0 and 1, with later ones for orientation:

| Kind | Types | Written by |
| --- | --- | --- |
| Fact | `agent.session_started`, `agent.prompt_submitted`, `agent.turn_ended`, `agent.session_ended` | Claude Code adapter, from live hooks and from the importer |
| Fact | `workspace.observed` | Workspace adapter |
| Fact | `clock.tick` | Clock source, once a minute while a day is open |
| Fact | `intake.started`, `intake.windows_set`, `intake.submitted`, `commitment.captured`, `capture.added` | You, at intake and through quick capture |
| Fact | `link.rejected`, `candidate.kind_changed`, `suggestion.accepted`, `suggestion.dismissed`, `carryover.decided`, `protection.chosen`, `plan.accepted` | You, on the graph before and at acceptance |
| Fact | `objective.created`, `objective.edited`, `objective.completed`, `objective.abandoned`, `proposal.accepted`, `proposal.rejected`, `mode.toggled`, `reveal.requested`, `switch.confirmed`, `checkpoint.completed` | You, during the day |
| Fact | `reflection.answered`, `reflection.skipped` | You. An explain-back is a reflection answer |
| Fact | `analysis.failed`, `decider.failed`, `hook.deadline_missed`, `daemon.started`, `settings.changed`, `criteria.registered` | The runtime and the CLI |
| Interpretation | `intent.parsed`, `plan.drafted`, `exercise.generated`, `explain_back.graded` | Slice 1 analyzers |
| Interpretation | `work.changes_detected`, `demand.assessed`, `context.summarized`, `opportunity.assessed`, `prompt.checked`, `question_quality.judged` | Slices 2 to 5 |
| Decision | `analysis.requested`, `result.set_aside`, `graph.proposed`, `forecast.computed`, `plan.proposed`, `block.proposed`, `block.inferred`, `checkpoint.due`, `prompt_policy.evaluated`, `reflection.selected`, `carryover.applied`, `day.condition_assigned` | Slice 1 deciders |
| Decision | `work.change_applied`, `objective_change.proposed`, `concession.applied`, `gate.evaluated`, `profile_update.proposed` | Slices 2 to 5 |

## Part 3: Repository layout

```
threadline/
├── README.md                      thesis (exists)
├── docs/                          architecture, ledger, instrument, this plan; stop-criteria-v1.md to come
├── prototypes/                    throwaway wireframes (exists)
├── pyproject.toml                 package, dependencies, Ruff, Pyright, pytest, import contracts
├── uv.lock
├── Makefile                       dev, test, lint, gen (schema to TypeScript)
├── alembic.ini
├── migrations/                    Alembic revisions for the log and content tables only
├── schema/                        exported JSON Schema and openapi.json, committed
├── src/threadline/
│   ├── config.py                  paths, model roles, policy settings
│   ├── contracts/                 the shared event shape
│   │   ├── envelope.py            Fact, Interpretation, Decision, IDs, provenance blocks
│   │   ├── identity.py            the source identity for each event type
│   │   ├── facts/                 agent.py, workspace.py, user.py, reflection.py, system.py
│   │   ├── interpretations.py     one output model per analyzer
│   │   ├── decisions.py           one payload model per decider
│   │   ├── registry.py            type string to model, schema versions, upcasters
│   │   └── views.py               read models the API serves; the UI's types come from these
│   ├── domain/                    pure value types and arithmetic
│   │   ├── immutable.py           the read-only map, and the check that finds mutable containers
│   │   ├── time.py                windows, minute ranges, local workday
│   │   ├── estimates.py           ranges, buffer, growth premium
│   │   ├── blocks.py              block kinds, time boxes, grace windows
│   │   ├── ladder.py              rungs and concession types
│   │   └── threads.py             thread identity: repo, worktree, branch
│   ├── log/                       layer 3
│   │   ├── store.py               EventStore and ContentStore interfaces
│   │   ├── sqlite.py              the only module that touches SQLite
│   │   ├── memory.py              in-memory store for tests and replays
│   │   ├── tables.py              SQLAlchemy Core table definitions
│   │   └── spool.py               drains events the shim saved while the daemon was down
│   ├── projections/               layer 4: pure reducers and selectors
│   │   ├── state.py               State, holding every projection, and fold()
│   │   ├── threads.py             sessions, threads, agent status, natural breakpoints
│   │   ├── intake.py              submissions, candidates, your corrections, proposal revisions
│   │   ├── intent.py              objectives, commitments, windows, preferences; your events only
│   │   ├── work_model.py          the attention graph
│   │   ├── queue.py               select_queue(state): a view, never stored
│   │   ├── day_plan.py            accepted and tentative blocks, concessions, carryover
│   │   ├── active_block.py        the block in progress and its confirmed switches
│   │   ├── engagement.py          mode per thread, growth-mode state, time boxes
│   │   ├── evidence.py            interpretations by the revision they read; requests without a result
│   │   ├── learning_profile.py    growth areas and pending profile proposals
│   │   └── reflection.py          questions due, predictions awaiting explain-back, day condition
│   ├── analyzers/                 layer 5: LLMs perceive
│   │   ├── base.py                Analyzer protocol
│   │   ├── intent_parser.py   plan_proposer.py   change_detector.py   demand.py   opportunity.py
│   │   ├── context_summary.py   exercise.py   reflection_grader.py   question_quality.py
│   │   └── fast_check.py          the prompt-time check (slice 4)
│   ├── llm/                       everything that talks to Claude (the SDK, or Claude Code signed in as you)
│   │   ├── runner.py              render, call, stamp provenance; Interpretation or failure fact
│   │   ├── client.py              Anthropic SDK: parse, batches, refusals, retries; routes to Claude Code without a key
│   │   ├── claude_code.py         one isolated headless `claude -p` turn; read-only tools for a request that reads code
│   │   ├── projects.py            the folders a planning run may read
│   │   ├── prompts.py             loads versioned prompt files and checks the lock
│   │   ├── excerpts.py            deterministic excerpt builders
│   │   ├── redact.py              secret scrubbing before any send or upload
│   │   └── cache.py               request hash to stored output, for restarts and replays
│   ├── prompts/                   versioned files and prompts.lock
│   │   ├── analyzers/<name>/v1.md
│   │   └── session/               text injected into agent sessions: growth_mode, friction, timebox
│   ├── questions/                 the reflection bank, one YAML file per cadence, and questions.lock
│   ├── deciders/                  layer 6: rules decide
│   │   ├── base.py                Decider protocol and typed settings
│   │   ├── forecaster.py
│   │   ├── block_planner.py   overlap.py   ladder.py
│   │   ├── contexts.py            one block per intellectual context; shared by the forecaster and planner
│   │   ├── gate.py
│   │   ├── prompt_policy.py
│   │   ├── reconciler.py          evidence to proposals; revision checks; guards objectives
│   │   ├── analysis_requests.py   which analyses run; logs each request
│   │   ├── block_clock.py         soft timers, breakpoints, checkpoint due
│   │   ├── reflection_scheduler.py
│   │   ├── carryover.py
│   │   └── day_condition.py       the comparison-day draw
│   ├── runtime/                   the single writer
│   │   ├── reactor.py             append, fold, decide, append, commit, then swap state
│   │   ├── registry.py            which deciders each event type wakes, by arrival class
│   │   ├── recovery.py            startup: rebuild, drain the spool, resume requested analyses
│   │   ├── jobs.py                async analyzer jobs, deadlines, batch polling
│   │   ├── clock.py               emits clock.tick facts
│   │   └── app.py                 wires store, state, adapters and surfaces
│   ├── adapters/                  layer 2: sources to facts
│   │   ├── claude_code/           normalize.py, transcripts.py, importer.py, install.py
│   │   ├── codex/                 sessions.py (slice 2)
│   │   ├── workspace.py           worktree, branch, files touched
│   │   └── user.py                UI and CLI inputs to facts
│   ├── surfaces/                  layer 7
│   │   ├── hook_api.py            Unix socket: ingest and the prompt-time reply
│   │   ├── ui_api/                loopback TCP: views.py, inputs.py, stream.py, security.py
│   │   ├── session.py             renders hook replies from decisions
│   │   ├── statusline.py          writes the per-session status files
│   │   └── push.py                macOS notification; accepts only a gate decision
│   ├── replay/                    rebuild.py, verify.py, counterfactual.py, diff.py
│   ├── metrics/                   logged signals as pure functions over events; criteria.py
│   ├── cli/                       Typer app
│   └── hookshim/                  standard library only; never imports threadline.*
│       ├── hook.py                reads stdin, sends, spools on failure, always exits 0
│       └── statusline.py
├── evals/                         Braintrust evals, dataset curation, labelling
│   ├── demand/   opportunity/   change_detector/   grader/   question_quality/   growth_compliance/
│   └── datasets/                  curated and redacted; raw exports are gitignored
├── ui/                            Vite, React, TypeScript
│   └── src/
│       ├── api/                   schema.gen.ts, client.ts, queries.ts, inputs.ts, live.ts
│       ├── features/              intake, graph, day, dispatch, queue, checkpoint, reflection,
│       │                          capture, review, log
│       ├── components/ui/         shadcn
│       └── lib/
└── tests/
    ├── unit/                      reducers, deciders, domain
    ├── properties/                invariants, with Hypothesis
    ├── replay/                    scenario logs: fits, overloaded, offday
    ├── recovery/                  failed appends, restarts, duplicates, late and stale arrivals
    ├── contracts/                 schema compatibility, upcasters, lock files
    ├── integration/               daemon, socket and shim end to end
    └── shim/                      latency budget, fail-open
```

### Data on disk

```
~/.threadline/
├── threadline.db        the event log and the content store
├── config.toml
├── run/daemon.sock      hooks and the CLI reach the daemon here
├── run/status/          one small status file per agent session
├── spool/               events saved while the daemon was down
├── baseline/            transcript snapshots; claude-projects-2026-11-28 exists
├── experiments/         one SQLite file per counterfactual replay
└── backups/             nightly snapshot of threadline.db
```

Policy settings are copied into the content store whenever they change, and each decision records the hash of the settings it used. `replay verify` can therefore load the exact settings a past decision ran with.

## Part 4: The parts that need care

### Agent sessions

| Need | Mechanism | Open point |
| --- | --- | --- |
| Capture a prompt | `UserPromptSubmit`, synchronous. The shim forwards the payload and waits at most 150 ms for a reply, then lets the prompt through. The payload's `prompt_id` is the prompt's source identity | A `timeout` of 2 seconds in settings is the backstop if the shim itself hangs |
| Capture a turn end or a session start | `Stop` and `SessionStart` with `async: true` | `Stop` also lists background tasks, which separates "done" from "waiting on background work" |
| Growth mode | The reply's `additionalContext` carries the instruction from `prompts/session/growth_mode`. Its version goes into the decision, because compliance with that exact text is hypothesis 7 | The toggle: a prompt prefix and a `threadline growth` command both write the same `mode.toggled` fact |
| Friction | The reply blocks the prompt, and `reason` is the reassurance. Sending the prompt again within a short window is the confirm, and a trailing note becomes the resume note | Whether Claude Code puts a blocked prompt back in the input box isn't documented. Spike 1 |
| Reveal | The next prompt's `additionalContext` lifts the hold | Hooks act when you submit. An `asyncRewake` hook can wake an idle session, which might let a time box reveal at expiry. Unverified; check in slice 3 |
| Ambient status | The status file and `refreshInterval` | None |

`threadline hooks install` does four things in each config folder: backs up `settings.json`, adds its hook entries (recognised by command path, so running it twice changes nothing), wraps the existing status command, and sets `cleanupPeriodDays` to the value you choose. `uninstall` reverses all four. `doctor` checks the entries and compares the last hook event per profile with transcript activity, which catches hooks that have silently stopped.

### The LLM layer

- **One path for every call.** The runner takes a logged request, renders it from the versioned prompt, hashes it, calls Claude, stores the raw output, and appends an interpretation or an `analysis.failed` fact. Analyzers never see the client.
- **Models are roles in config.** Start with `claude-opus-5-5` for every role and tune effort per analyzer: low for classification, high for the plan proposer and the grader. Each analyzer can override its model. If the prompt-time fast check can't meet its deadline, a smaller model such as `claude-haiku-5-5` is the alternative, decided on measurements in slice 4.
- **Delayed work goes through the Batches API**, at half price: the explain-back grader, the question-quality judge and counterfactual replays.
- **Blind grading is structural.** The grader's input type has no field for the day's condition, and block-level data is left out.
- **Redaction runs before any send or upload**, and the excerpt builder is versioned with the prompt, because it changes what the model sees.

### The UI

- **Feature folders mirror the screens**, and `api/schema.gen.ts` is generated, never edited.
- **Read models carry provenance.** Every item has an origin (yours or proposed), which draws the prototype's solid and dashed borders, and the IDs of the events behind it. `threadline why <id>` and the log view walk `caused_by` to answer "why did my plan change?".
- **The slice 1 graph is plain SVG in fixed lanes**, the prototype's layout. React Flow replaces it in slice 2, when nodes start arriving from agent sessions.
- **One address.** In development Vite proxies to the daemon. In use the daemon serves the built files at `http://127.0.0.1:<port>`.
- **Voice needs no code.** Answers are text fields, and your dictation tool types into them.

### Replay, metrics and evals

| Mode | What runs | LLM calls | Writes to |
| --- | --- | --- | --- |
| Rebuild | Reducers only | None | Memory |
| Verify | Reducers, plus each decider re-run at its trigger and compared with the logged decision | None | A report of differences |
| Counterfactual | New policy or prompt versions | Only for requests with no stored output | A separate SQLite file under `experiments/` |

`verify` is the test that deciders are deterministic, and the safety net for refactoring them: a pure refactor produces zero differences on your real log. Metrics are pure functions over an event stream, so the same code runs on the live log, the imported baseline and an experiment file.

**What the baseline can show.** Imported transcripts show that your next prompt went to a different thread. They can't show that you glanced at another session, read its response, or lost your train of thought. The metric is therefore named `prompt_thread_changes`, and it is the only switching measure that exists in all three conditions: before Threadline, days without it, and days with it. Attempted and redirected switches exist only where friction runs, so they can tune Threadline but can't show that it works.

### Tests

| What | How |
| --- | --- |
| Reducers and deciders | Table tests, plus Hypothesis properties for the authority rules: no objective changes without one of your events among its causes; the active block changes only through the gate, an agreed time box, or you; the forecaster never counts agent time as capacity; the planner never schedules outside your windows; the ladder never skips a rung or spends a commitment's margin; a day without Threadline logs no intervention decision |
| The log's guarantees | The four tests in "What the log guarantees", plus the import test in "Order and time" |
| Whole days | Scenario logs replayed and compared with snapshots: fits, overloaded and off day, the prototype's three |
| Contracts | A frozen schema per event type and version, and the lock files for prompts and questions |
| Architecture | The import contracts, and the walk for mutable containers |
| Shim | A latency budget, exit 0 with the daemon down, and a spool that drains in order |
| Analyzers | Recorded responses from the content store, with no live calls in CI. Live quality is measured in Braintrust |

## Part 5: Build order, mapped to code

### The slice 1 acceptance test

> I dictate my intentions and edit the transcript. When I press **Submit**, Threadline records one submission and opens the graph. I see my intentions appear, their connections to yesterday's work, and Threadline's suggested additions. I can correct a mistaken connection before accepting the plan. Refreshing halfway through brings me back to the same submission without creating duplicate objectives.

| Clause | What makes it true |
| --- | --- |
| "records one submission" | The UI creates a `submission_id` when the draft starts. `intake.submitted` carries it as its source identity together with the final transcript, so a double press, a retry or a re-send after a refresh appends nothing new |
| "opens the graph", "my intentions appear, their connections, suggested additions" | The same step logs `analysis.requested`. `intent.parsed` and `plan.drafted` land in `evidence`, and the reconciler turns them into `graph.proposed`. The graph view is that proposal: your intentions solid, links and suggestions dashed. The staggered reveal is presentation only |
| "correct a mistaken connection before accepting" | `link.rejected` and the other corrections are your facts. The reconciler reapplies them to every later proposal, and a parse that read an older revision is kept as evidence but not applied |
| "brings me back to the same submission" | The intake view is a projection, so the browser holds nothing that matters. A draft that hasn't been sent is kept in the browser under its `submission_id` |
| "without creating duplicate objectives" | Objectives are created only by `plan.accepted`, which names the proposal it accepts. Their IDs are derived from the candidates' IDs, so accepting twice creates nothing new |

"Add or correct an intention" is a second submission in the same intake. Its parse returns changes to the existing candidates, which keep their IDs.

### Changed after slice 1 (2026-12-01)

Grouping by intellectual context moved from slice 3 into slice 1 (ledger E23, A36 to A41).

| Part | Change |
| --- | --- |
| Intent parser (prompt v3) | Also names a context for intentions that share one, and proposes `informs` and `depends_on` relationships with a reason and any supporting words. Basic mode names a context only on clear overlap and proposes no relationships |
| Facts | `context.set`, `relation.rejected` and `relation.added` are your corrections. `checkpoint.completed` can say which intentions in the block are finished |
| Reconciler | Checks every proposed relationship: both ends exist, the pair wasn't rejected, no dependency cycle, and evidence counts as stated only if the words are in what you said |
| `deciders/contexts.py` | Turns the day's intentions into blocks: one per shared context, in dependency order, learning in the agent windows of the work it informs. The forecaster and the block planner both use it, so the capacity check and the plan describe the same day |
| UI | The graph draws a shared context as one group, shows each relationship with its reason and a "not related" control, and lets you set a context or add a relationship. A block with several intentions is checked in per intention |

### Changed after the first real days (2026-12-08)

The day's blocks are formed by an LLM that reads your code (ledger E24, E25, A42 to A48).

| Part | Change |
| --- | --- |
| `llm/claude_code.py` | A second backend: one headless `claude -p` turn, signed in as you, with a JSON Schema for the answer. No user settings, no MCP servers, no session history, a spending cap. A request that reads code gets Read, Grep and Glob, limited to the folders it names; secret files are denied. `llm/client.py` uses it when there is no API key, and always for a request that reads code |
| `llm/projects.py` | Finds the folders a planning run may read: the roots of the threads Threadline has seen, plus the names and aliases in Kairos's project registry when it exists |
| Day planner (prompt v1) | A fifth analyzer, requested after every parse, when you add an intention while grouping, and when you ask. Output per intention: a clean title if the current one is garbled, the project, what it involves that you didn't say, what done means, minutes and why, the files it opened, and whether it read code or guessed. Output for the day: relations, blocks in order, one note. Without Claude it returns nothing and the proposal from your words stands |
| Reconciler | Makes the planner's output safe to adopt: unknown intentions dropped, minutes bounded, every live intention in exactly one block, distinct block titles, relations checked as before. After you accept a plan only the research is applied |
| Day projection | A candidate carries its research. Effective checks are yours, else what you said plus what the code adds. Effective estimate: yours, then stated, then researched, then a default. The planner's blocks become the contexts and the order |
| Forecaster, `deciders/contexts.py` | A researched estimate is a basis for a firm forecast. An intention longer than one block counts one block. The planner's order stands, including learning placed first |
| Facts | `planning.requested`: you asked for the code to be read (again) |
| UI | The proposed day and the accepted day are drawn as a tree: today, blocks, intentions, with what done means on each leaf, what it involves one tap away, and arcs for what informs what. A status line says when your code is being read |

### Slices

| Slice | Code that appears | Done when |
| --- | --- | --- |
| 0 · Contracts and capture | `contracts` (envelope, source identities; agent, workspace and clock facts), `log`, `hookshim`, `adapters/claude_code`, `surfaces/hook_api`, the reactor with no deciders, `runtime/recovery`, `projections/threads`, `replay/rebuild`, `metrics` for prompt-level thread changes. CLI: `daemon`, `hooks`, `doctor`, `tail`, `import`, `replay` | A day of real work replays to the same state. The failed-append, duplicate and import tests pass. `threadline metrics` reports prompt-level thread changes from the snapshot |
| 1 · Whole loop, crude | Your facts, including `intake.submitted` and the graph corrections. Every projection, including `intake` and a minimal `evidence`. `llm` and four analyzers: intent parser, plan proposer, exercise, grader. Crude deciders: analysis requests, a minimal reconciler (evidence plus your corrections to a proposed graph), forecaster (sum against capacity), block planner (one block per intellectual context, in priority and dependency order), prompt-time policy (toggle and basic friction), block clock, reflection scheduler, carryover, day condition. `surfaces/ui_api`, `session`, `statusline`. UI: intake, the graph, day, dispatch, checkpoint, reflection. The question bank | The acceptance test above passes, and so do the restart and stale-result tests. You can run a whole Threadline day, and a whole day without it |
| 2 · Automatic understanding | Analyzers: change detector, demand, context summary. The reconciler extended to work that agents discover and to the 50% rule. `adapters/codex`. UI: the queue, and the graph on React Flow with nodes discovered across agent sessions | The queue fills without you, and no log contains an objective change without your event behind it |
| 3 · Capacity and replanning | Forecaster ranges and the bottleneck test. `deciders/ladder` and `overlap`. Artifact affinity and switching cost in `domain`. Commitment capture. Time-boxed growth mode | Replaying the overloaded scenario produces the right rungs in the right order |
| 4 · Selectivity and the gate | Analyzers: opportunity, fast check. `deciders/gate`. `surfaces/push`. Reassurance text that fades | Every push traces to a gate decision, and the prompt path still meets its latency budget |
| 5 · Personalization | Profile proposals, calibration from your overrides, the question-quality judge, weekly and monthly review in the UI, `evals/` | Rankings and judges are scored against your labels |

## Before slice 1

### Done: the transcript snapshot

On November 28 the whole of `~/.claude/projects` was copied to `~/.threadline/baseline/claude-projects-2026-11-28/`: 826 files, 524 MB. Every file was compared with its source by SHA-256. 825 were identical, and the last belonged to a session that was still running, where the copy is an exact prefix of the source. All 105,538 lines in its 340 transcript files parse as JSON. `MANIFEST.sha256` beside the copy lists every hash. The slice 0 importer reads 431 distinct prompts from it, on 20 workdays between September 24 and November 28. 741 prompt entries collapse to 431 because 86 prompts appear in more than one file, which is the deduplication rule doing its job. Codex's session files aren't being deleted, so they stay where they are.

### Spikes

Each takes under an hour and settles a mechanism, not the architecture.

1. **What a blocked prompt looks like.** Block a prompt from a test hook. Does the text come back to the input box, and how does the reason read? This decides whether "send again" works as the one-step confirm.
2. **Whether Orca keeps Threadline's entries.** Add a hook entry and a wrapped status line to one profile, restart Orca, and look again.
3. **The shim's round trip.** The budget is 50 ms at the 95th percentile, from prompt submitted to reply printed. A bare Python start is 13 ms here.
4. **Growth-mode compliance.** Twenty decision prompts by hand with the hold-back instruction injected. This is hypothesis 7, and it's cheap to test before anything is built on it.
5. **Prompt identity.** Capture one hook payload and find the same prompt in the transcript. Confirm that `prompt_id` equals `promptId`, and note what a forked session copies. The dedupe rule rests on this.

### Decisions for you

1. **The stop or rebuild criteria.** v3 requires them before the first measured day. The Q&A's four results are the template:

   | Result | Prompt-level thread changes | Growth: delayed explain-back, question quality | Enjoyment and meaning | Objectives completed, fatigue |
   | --- | --- | --- | --- | --- |
   | A | Down 40% | Unchanged | Unchanged | Unchanged |
   | B | Unchanged | Unchanged | Much better | Unchanged |
   | C | Down | Clearly better | Better | 25% fewer objectives, more fatigue |
   | D | Slightly better on everything, with nothing distinguishable from noise | | | |

   The first column was "self-initiated switches" in the Q&A. It's renamed to the one switching measure the logs can compare across conditions. Add the result raised in review, E: thread changes fall, next-morning understanding stays flat, and intake regularly feels like a burden. For each result, write "stop", "rebuild" with the mechanism, or "continue" in `docs/stop-criteria-v1.md`. Three things make the file binding:
   - **Each criterion names a logged measure**, the comparison (Threadline days against days without) and the result that triggers it. `metrics/criteria.py` evaluates them, so the two-month report states which result you're in.
   - **Registration starts the experiment.** `threadline criteria register` logs the file's hash as a fact. Days before that fact are development days and never enter the comparison.
   - **Decide what D means in advance.** At one day without Threadline a week, two months gives about eight comparison days.
2. **Retention for future transcripts.** What exists is preserved, so this is no longer urgent. Choose a `cleanupPeriodDays` value and it goes into all three `settings.json` files.
3. **Models.** The default above is one model with effort tuned per analyzer. The alternative is a smaller model for the high-volume analyzers from the start, which is cheaper and faster but adds a second thing to evaluate.
4. **The growth-mode key.** A prompt prefix is the only toggle that lives where you're typing. A command bound to a global hotkey is the alternative. Both can exist, since both write the same fact. Which is primary changes the slice 1 copy.
