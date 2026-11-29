// Mock data for the morning intake prototype. Edit freely; nothing else depends on it.
window.MOCK = {
  day: {
    name: 'Thursday',
    windows: 'Working 9:15–12:30, 1:30–5:30',
    availableMin: 345,
    buffer: 0.1, // estimates run optimistic, so 10% is held back
    batchMin: 35,
  },
  overnight: { finished: 3, urgent: 0 },

  yesterday: {
    explainQuestion: 'Why does the eval set need a time-based split?',
    spokenAnswer:
      "Because if you split randomly, rows from the future end up in training, so the model gets graded on things it has effectively already seen. A time-based split keeps everything in the eval set after the training cutoff. I think there was also something about duplicates across users, but I don't remember the details.",
    concluded:
      'Random splits let future rows leak into training, so eval scores overstate real performance. Split on event time, and dedupe near-identical rows across the boundary, because the same user session can appear on both sides.',
    concludedWhere: 'thread A, 4:40 pm',
    unfinished: [
      { id: 'y-eval', thread: 'A', title: 'Eval pipeline', state: 'resume at the leakage check', est: 45, keywords: ['split', 'eval', 'pipeline'] },
      { id: 'y-sdk', thread: 'C', title: 'SDK sketch', state: 'still unclear: the auth model', est: 60, keywords: ['sdk', 'auth'] },
      { id: 'y-doc', thread: 'D', title: 'Docs cleanup', state: 'two sections left', est: 30, keywords: ['doc', 'docs', 'readme'] },
    ],
  },

  dedicated: { title: 'Read: calibrating LLM judges', deferrals: 3, min: 30, reshapeMin: 15 },

  // Scripted dictation. One entry per phrase, as a dictation tool would insert it.
  scripts: {
    fits: [
      { text: 'Ship the split fix today,', effects: [{ type: 'add', obj: { id: 'o1', title: 'Ship the eval split fix', kind: 'intention', link: 'y-eval', est: 110 } }] },
      { text: 'and really understand how leakage sneaks into evals.', effects: [{ type: 'add', obj: { id: 'o2', title: 'Understand leakage paths', kind: 'development', est: 15 } }] },
      { text: "SDK sketch if there's time.", effects: [{ type: 'add', obj: { id: 'o3', title: 'SDK sketch', kind: 'optional', link: 'y-sdk', est: 75 } }] },
    ],
  },

  dispatch: [
    { id: 'd1', text: 'B · Approve the migration plan', why: "B's agent is waiting on this", options: ['Approve', 'Open thread'] },
    { id: 'd2', text: 'B · Retry policy for the loader', why: 'two reasonable options, low stakes', options: ['Exponential', 'Fixed'] },
  ],

  notes: {
    arrival: [
      "Retrieval comes first. Seeing yesterday's work or the plan before this would give away the answer.",
      'Overnight results appear as counts, never contents, so triage never starts.',
      'Skip is allowed and logged. The skip rate is the burden signal.',
    ],
    feedback: [
      'Feedback right after retrieval improves retention, and the same record restores context.',
      "Nothing is scored here. Grading happens later, without knowing which days were Threadline days.",
      "'Where you left off' is deliberately absent. It would anchor the intentions you're about to state.",
    ],
    intake: [
      "Beat 1 mirrors only what you say. Yesterday's work appears only when you mention it.",
      'Updates arrive per phrase, in fixed lanes. Nothing already on screen moves.',
      "Solid = your words. Dashed = Threadline's proposals until you accept them. Click a kind tag to change it.",
      'Beat 2 adds unmentioned carryover, dependencies, growth-mode suggestions and the capacity check.',
      "If the day doesn't fit: one question, then the concession ladder, with each change shown.",
      'Compare the Live timing variant to feel how early suggestions shape what you say.',
    ],
    day: [
      'NOW / NEXT / LATER, not a timetable. Durations are shown for dispatch and the next deep block.',
      'Accepting the plan accepts the concessions listed with it.',
      'A brief dispatch clears decisions that unblock agents before the deep block.',
    ],
    dispatch: ['Dispatch is short and only holds what unblocks other threads.', 'Everything else waits for the batch block.'],
    started: ["The status line answers the glance that hooks can't detect."],
    offday: ['Comparison day: same reflections, no planning, friction or growth mode.'],
  },
};

// The overloaded day adds a commitment and meetings to the same dictation.
window.MOCK.scripts.overloaded = [
  ...window.MOCK.scripts.fits,
  { text: 'Oh, and Sam needs the split fix reviewed by three.', effects: [{ type: 'commit', target: 'o1', who: 'Sam', by: '3:00 pm' }] },
  { text: "I've got meetings from one-thirty to three.", effects: [{ type: 'meeting', minutes: 90, label: 'Meetings 1:30–3:00' }] },
];
window.MOCK.scripts.offday = window.MOCK.scripts.fits;
