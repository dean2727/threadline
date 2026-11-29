// Morning intake prototype: screens, mock state and simulated behaviour. No dependencies.
(() => {
  const M = window.MOCK;
  const { esc, log, toast } = Proto;
  const P = Proto.params();
  const EMBED = P.embed === '1';
  document.body.classList.toggle('embed', EMBED);

  const SCREENS = [
    ['arrival', 'Arrival'],
    ['feedback', 'Feedback'],
    ['intake', 'Intentions'],
    ['day', 'Day'],
    ['dispatch', 'Dispatch'],
    ['started', 'Started'],
  ];
  const KIND_CYCLE = ['intention', 'commitment', 'optional', 'development'];
  const FRESH_MS = 700;

  const S = {
    screen: P.screen || 'arrival',
    layout: P.layout || 'lanes',
    scenario: P.scenario || 'fits',
    notes: P.notes === '1',
    logOpen: false,
    toolsOpen: P.notes === '1',
  };

  const SpeechInput = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
  let I;
  const timers = [];
  const later = (ms, f) => timers.push(setTimeout(f, ms));
  const now = () => Date.now();
  const isFresh = (t) => !!t && now() - t < FRESH_MS;

  function reset() {
    releaseMic();
    timers.splice(0).forEach(clearTimeout);
    I = {
      explain: '', explainMode: 'type', speaking: false,
      phase: 'capture', visibleIntentions: 0, revealedAt: 0, transcript: [], draft: '',
      interim: '', micMessage: '', submitOnEnd: false, playing: false, scriptIdx: 0,
      objectives: [], meeting: null, sg: {}, carry: {}, dedicated: null, choice: null,
      nextId: 1, dispatch: {},
    };
  }
  reset();

  // ---------- dictation simulation ----------
  const script = () => M.scripts[S.scenario] || M.scripts.fits;

  function appendDraft(text) {
    I.draft += (I.draft.trim() ? '\n' : '') + text.trim();
  }

  function play() {
    if (I.playing || recognition || I.phase !== 'capture') return;
    I.playing = true;
    I.micMessage = '';
    function step() {
      const phrase = script()[I.scriptIdx++];
      appendDraft(phrase.text);
      I.playing = I.scriptIdx < script().length;
      render();
      if (I.playing) later(1000, step);
    }
    if (I.scriptIdx < script().length) step();
  }

  function pause() {
    I.playing = false;
    timers.splice(0).forEach(clearTimeout);
  }

  function releaseMic() {
    if (!recognition) return;
    const mic = recognition;
    recognition = null;
    mic.onresult = mic.onerror = mic.onend = null;
    mic.abort();
    I.interim = '';
    I.submitOnEnd = false;
  }

  function dictate() {
    if (!SpeechInput || recognition || I.playing || I.phase !== 'capture') return;
    const mic = new SpeechInput();
    recognition = mic;
    mic.continuous = true;
    mic.interimResults = true;
    mic.lang = document.documentElement.lang || 'en';
    I.micMessage = '';
    mic.onresult = event => {
      I.interim = '';
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        if (result.isFinal) appendDraft(result[0].transcript);
        else I.interim += result[0].transcript + ' ';
      }
      render();
    };
    mic.onerror = () => {
      I.submitOnEnd = false;
      I.micMessage = 'Dictation stopped. You can edit the transcript or use keyboard dictation.';
      if (I.interim.trim()) appendDraft(I.interim);
      I.interim = '';
      render();
    };
    mic.onend = () => {
      recognition = null;
      if (I.interim.trim()) appendDraft(I.interim);
      I.interim = '';
      if (I.submitOnEnd) submitIntentions();
      I.submitOnEnd = false;
      render();
    };
    try {
      mic.start();
    } catch {
      recognition = null;
      I.micMessage = 'Microphone unavailable. Type here or use keyboard dictation.';
    }
  }

  function submitIntentions() {
    if (I.phase !== 'capture') return;
    if (recognition) {
      I.submitOnEnd = true;
      recognition.stop();
      return;
    }
    const text = I.draft.trim();
    if (!text) return;
    pause();
    I.transcript.push(text);
    I.draft = '';
    I.micMessage = '';
    log('fact', `intake.submitted "${text}"`);
    const phrases = text.split(/\n+|(?<=[.!?])\s+/).filter(phrase => phrase.trim());
    for (const phrase of phrases) {
      const sample = script().find(entry => entry.text === phrase.trim());
      const effects = sample ? sample.effects : parse(phrase.trim());
      effects.forEach(apply);
      log('interpretation', `intent_parse v0 → ${effects.map(describe).join(', ')}`);
    }
    I.phase = 'intentions';
    I.visibleIntentions = 1;
    const finish = () => {
      I.phase = 'review';
      I.revealedAt = now();
      logDecision();
      render();
    };
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) finish();
    else {
      const count = I.objectives.length;
      const interval = Math.min(300, 1000 / Math.max(1, count));
      for (let i = 2; i <= count; i++) {
        later((i - 1) * interval, () => { I.visibleIntentions = i; render(); });
      }
      const linksAt = Math.max(500, count * interval);
      later(linksAt, () => { I.phase = 'links'; render(); });
      later(linksAt + 750, finish);
    }
    window.scrollTo(0, 0);
  }


  const active = () => I.objectives.filter((o) => !o.leaving);
  const find = (id) => active().find((o) => o.id === id);
  const linked = (yid) => active().some((o) => o.link === yid);
  const unmentioned = () => M.yesterday.unfinished.filter((y) => !linked(y.id));

  function apply(fx) {
    if (fx.type === 'add') {
      const o = { kind: 'intention', link: null, est: null, ...fx.obj, bornAt: now() };
      if (!o.id || I.objectives.some((x) => x.id === o.id)) o.id = `t${I.nextId++}`;
      if (o.link && linked(o.link)) o.link = null;
      I.objectives.push(o);
    } else if (fx.type === 'remove') {
      const o = find(fx.target);
      if (!o) return;
      o.leaving = now();
      setTimeout(() => {
        I.objectives = I.objectives.filter((x) => x !== o);
        render();
      }, 450);
    } else if (fx.type === 'commit') {
      const o = find(fx.target) || active()[0];
      if (!o) return;
      Object.assign(o, { kind: 'commitment', who: fx.who, by: fx.by, changedAt: now() });
    } else if (fx.type === 'meeting') {
      I.meeting = { minutes: fx.minutes, label: fx.label, bornAt: now() };
    }
  }
  function describe(fx) {
    if (fx.type === 'add') return `+objective "${fx.obj.title}" (${fx.obj.kind || 'intention'})`;
    if (fx.type === 'remove') return `−objective ${fx.target}`;
    if (fx.type === 'commit') return `commitment on ${fx.target || 'first objective'} (${fx.who}, by ${fx.by})`;
    return `meeting −${fx.minutes} min`;
  }

  // Naive stand-in for the LLM intent parser, used only for typed phrases.
  const WORDS = (s) => s.toLowerCase().match(/[a-z]+/g) || [];
  function match(text) {
    const w = new Set(WORDS(text).filter((x) => x.length > 2));
    let best = null;
    let score = 0;
    active().forEach((o) => {
      const s = WORDS(o.title).filter((x) => w.has(x)).length;
      if (s > score) [best, score] = [o, s];
    });
    return best;
  }
  function parse(text) {
    const t = text.toLowerCase();
    if (/\b(no|not|isn'?t|scratch|drop|skip)\b/.test(t)) {
      const o = match(text);
      if (o) return [{ type: 'remove', target: o.id }];
    }
    const by = t.match(/\bby\s+(\d{1,2}(:\d\d)?\s*(am|pm)?|noon|end of day|one|two|three|four|five)/);
    if (/\bneeds?\b/.test(t) && by) {
      const who = (text.match(/([A-Z][a-z]+)\s+needs?/) || [])[1] || 'Someone';
      const o = match(text);
      return [{ type: 'commit', target: o ? o.id : null, who, by: by[1] }];
    }
    if (/\bmeetings?\b/.test(t)) return [{ type: 'meeting', minutes: 60, label: text.replace(/[.,!]+$/, '') }];
    let title = text
      .replace(/^(and|also|oh|ok|so|then)[, ]+/i, '')
      .replace(/^(i want to|i'd like to|i need to|i should|i'll|really)\s+/i, '')
      .replace(/\b(today|if there'?s time|maybe|ideally)\b/gi, '')
      .replace(/[.,!]+$/, '')
      .replace(/\s+/g, ' ')
      .trim();
    title = title.charAt(0).toUpperCase() + title.slice(1);
    const kind = /understand|learn|study|figure out how|get better at/.test(t)
      ? 'development'
      : /if there'?s time|maybe|ideally|if i can/.test(t) ? 'optional' : 'intention';
    const y = kind === 'development' ? null : M.yesterday.unfinished.find((x) => !linked(x.id) && x.keywords.some((k) => t.includes(k)));
    return [{ type: 'add', obj: { title, kind, link: y ? y.id : null, est: kind === 'development' ? 30 : 45 } }];
  }

  // ---------- Threadline's additions ----------
  const primaryDeep = () => active().find((o) => o.kind !== 'development' && (o.link === 'y-eval' || /split|eval/i.test(o.title)));
  function suggestionsFor(o) {
    const t = o.title.toLowerCase();
    const out = [];
    if (o.link === 'y-eval' || /split|eval/.test(t)) {
      out.push({ id: `growth-${o.id}`, kind: 'growth', min: 20, text: 'Growth mode: the leakage-guard decision', why: 'consequential, and it touches your growth focus' });
    }
    const pd = primaryDeep();
    if (o.kind === 'development' && pd) {
      out.push({ id: `conc-${o.id}`, kind: 'concurrent', min: 0, text: `Concurrent: while the agent works on "${pd.title}"`, why: 'same context, so nearly free' });
    }
    if (o.link === 'y-sdk' || /sdk/.test(t)) {
      out.push({ id: `dep-${o.id}`, kind: 'dep', min: 0, text: 'Needs: the auth-model decision', why: 'still open since yesterday (thread C)' });
    }
    return out;
  }

  // ---------- capacity and the concession ladder ----------
  const est = (o) => o.est ?? (o.kind === 'development' ? 30 : 45);
  const grp = (i) => (i.type === 'obj' ? (i.o.kind === 'optional' ? 0 : 2) : 1);

  function plan() {
    if (I.choice && !find(I.choice)) I.choice = null;
    const available = M.day.availableMin - (I.meeting ? I.meeting.minutes : 0);
    const usable = Math.round(available * (1 - M.day.buffer));
    const objs = active();
    const items = [
      { key: 'dispatch', min: 5, type: 'fixed' },
      { key: 'batch', min: M.day.batchMin, type: 'fixed' },
    ];
    objs.forEach((o, idx) => {
      items.push({ key: o.id, min: est(o), type: 'obj', o, idx });
      suggestionsFor(o).forEach((s) => {
        if (s.min && I.sg[s.id] !== 'dismissed') items.push({ key: s.id, min: s.min, type: 'growth', o, s });
      });
    });
    unmentioned().forEach((y) => {
      if (I.carry[y.id] === 'carry') items.push({ key: `carry-${y.id}`, min: y.est, type: 'carry', y });
    });
    const d = M.dedicated;
    const dmin = I.dedicated === 'letgo' ? 0 : I.dedicated === 'reshape' ? d.reshapeMin : d.min;
    if (dmin) items.push({ key: 'dedicated', min: dmin, type: 'dedicated' });

    const need = () => items.filter((i) => !i.deferred).reduce((a, i) => a + i.min, 0);
    const concessions = [];
    const commit = objs.find((o) => o.kind === 'commitment');
    const candidates = objs.filter((o) => o.kind !== 'commitment');
    let needsChoice = false;
    const defer = (i, rung, text) => {
      i.deferred = true;
      concessions.push({ rung, text });
      if (i.type === 'obj') items.filter((g) => g.type === 'growth' && g.o === i.o).forEach((g) => (g.deferred = true));
    };

    if (need() > usable) {
      if (!I.choice && candidates.length > 1) needsChoice = true;
      else {
        // Rung 1: nonurgent intentions and carryover, optional first, most recently said first.
        const r1 = items
          .filter((i) => (i.type === 'obj' && ['intention', 'optional'].includes(i.o.kind) && i.key !== I.choice) || i.type === 'carry')
          .sort((a, b) => grp(a) - grp(b) || (b.idx ?? 0) - (a.idx ?? 0));
        for (const i of r1) {
          if (need() <= usable) break;
          defer(i, 1, `${i.type === 'carry' ? i.y.title + ' (carried)' : i.o.title} → tomorrow`);
        }
        // Rung 2 (lower-value integrated learning → efficient) has no candidates in this mock.
        const r3 = items.filter(
          (i) => (i.type === 'dedicated' && I.dedicated !== 'protect') || (i.type === 'obj' && i.o.kind === 'development' && i.key !== I.choice),
        );
        for (const i of r3) {
          if (need() <= usable) break;
          defer(i, 3, i.type === 'dedicated' ? `${d.title} → deferred (${d.deferrals + 1}th time)` : `${i.o.title} → tomorrow`);
        }
        if (commit) {
          for (const i of items.filter((g) => g.type === 'growth' && g.o === commit && !g.deferred)) {
            if (need() <= usable) break;
            defer(i, 4, `${i.s.text.replace('Growth mode: ', '')} → efficient mode, to protect ${commit.who}'s ${commit.by}`);
          }
        }
      }
    }
    const total = need();
    return { available, usable, need: total, over: total - usable, needsChoice, candidates, concessions, items, commit };
  }
  const itemDeferred = (p, key) => p.items.some((i) => i.key === key && i.deferred);
  const fmt = (m) => (m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m` : `${m}m`);
  function verdict(p) {
    if (!active().length) return 'nothing yet';
    if (p.needsChoice) return `over by ${p.over} min`;
    if (p.over > 0) return `still over by ${p.over} min`;
    return p.over === 0 ? 'fits your available time' : `fits with about ${-p.over} min to spare`;
  }

  const rankObj = (o) => (o.kind === 'commitment' ? 0 : o.id === I.choice ? 1 : 2) * 1000 + I.objectives.indexOf(o);
  function blocks(p) {
    const live = p.items.filter((i) => !i.deferred);
    const objs = live.filter((i) => i.type === 'obj').map((i) => i.o).sort((a, b) => rankObj(a) - rankObj(b));
    const first = objs.find((o) => o.kind !== 'development') || objs[0];
    const out = { now: { title: 'Dispatch', min: 5, lines: ['2 quick decisions that unblock B'] }, next: null, later: [], conc: null };
    if (first) {
      const g = live.find((i) => i.type === 'growth' && i.o === first);
      const lines = [];
      if (first.kind === 'commitment') lines.push(`commitment: ${first.who}, by ${first.by}`);
      if (g) lines.push(g.s.text.replace('Growth mode: ', 'growth mode: '));
      const conc =
        first.kind !== 'development' &&
        objs.find((o) => o.kind === 'development' && suggestionsFor(o).some((s) => s.kind === 'concurrent' && I.sg[s.id] !== 'dismissed'));
      if (conc) lines.push(`while the agent works: ${conc.title.toLowerCase()}`);
      out.next = { title: `Deep · ${first.title}`, min: est(first) + (g ? g.min : 0), lines };
      out.conc = conc || null;
    }
    out.later.push({ title: 'Batch · B, C, D', lines: live.filter((i) => i.type === 'carry').map((i) => `+ ${i.y.title} (carried)`) });
    if (I.meeting) out.later.push({ title: I.meeting.label, lines: ['you said this'] });
    objs
      .filter((o) => o !== first && o !== out.conc)
      .forEach((o) => out.later.push({ title: `${o.kind === 'development' ? 'Development' : 'Deep'} · ${o.title}`, lines: ['tentative'] }));
    if (live.some((i) => i.key === 'dedicated')) {
      out.later.push({ title: `Development · ${M.dedicated.title}`, lines: [I.dedicated === 'reshape' ? 'reshaped to 15 min' : 'tentative'] });
    }
    return out;
  }

  function logDecision() {
    const p = plan();
    log('decision', `forecaster v0 → ${verdict(p)}`);
    if (!p.needsChoice) {
      const b = blocks(p);
      log('decision', `block_planner v0 → NEXT ${b.next ? b.next.title : '—'}${p.concessions.length ? `, ${p.concessions.length} concession(s)` : ''}`);
    }
  }

  // Jumping straight to a later screen replays the script instantly so the state is plausible.
  function ensureSeeded() {
    if (I.objectives.length) return;
    script().forEach((ph) => {
      I.transcript.push(ph.text);
      ph.effects.forEach(apply);
    });
    I.scriptIdx = script().length;
    I.objectives.forEach((o) => { o.bornAt = 0; o.changedAt = 0; });
    if (I.meeting) I.meeting.bornAt = 0;
    I.phase = 'review';
    if (S.scenario === 'overloaded') I.choice = 'o2';
  }
  function goTo(screen) {
    releaseMic();
    if (I.phase === 'intentions' || I.phase === 'links') {
      I.phase = 'review';
      logDecision();
    }
    if (['day', 'dispatch', 'started'].includes(screen)) ensureSeeded();
    pause();
    I.speaking = false;
    S.screen = screen;
    Proto.setParam('screen', screen);
    window.scrollTo(0, 0);
  }

  // ---------- rendering ----------
  const app = document.getElementById('app');

  function render() {
    const focused = document.activeElement;
    const selection = typeof focused?.selectionStart === 'number'
      ? [focused.selectionStart, focused.selectionEnd] : null;
    const oldScreen = app.querySelector('main')?.dataset.screen;
    const focusKey = focused?.dataset;
    app.innerHTML = (EMBED ? '' : chrome()) +
      `<div class="stage"><main class="device" data-screen="${esc(S.screen)}" tabindex="-1">${screen()}</main>${S.notes && !EMBED ? notesPanel() : ''}</div>` +
      (S.logOpen ? logPanel() : '');
    let target;
    if (oldScreen && oldScreen !== S.screen) target = app.querySelector('main');
    else if (focused?.id) target = document.getElementById(focused.id);
    else if (focusKey?.act) {
      target = [...app.querySelectorAll('[data-act]')].find(el =>
        ['act', 'k', 'v', 'id'].every(key => el.dataset[key] === focusKey[key]));
    }
    if (target) {
      target.focus({ preventScroll: true });
      if (selection && target.setSelectionRange) target.setSelectionRange(...selection);
    }
  }

  function seg(name, key, opts, cur) {
    return `<span class="seg"><span class="seg-label">${name}</span>${opts
      .map(([v, l]) => `<button class="${v === cur ? 'on' : ''}" data-act="set" data-k="${key}" data-v="${v}">${l}</button>`)
      .join('')}</span>`;
  }
  function chrome() {
    return `<header class="mast"><div class="mast-inner">
      <span class="brand"><i class="thread-mark" aria-hidden="true"></i>Threadline</span>
      <span class="edition">${esc(M.day.name)} <i>/</i> Morning</span>
      <button class="tool-switch quiet" data-act="tools" aria-expanded="${S.toolsOpen}">Prototype tools <span aria-hidden="true">${S.toolsOpen ? '−' : '+'}</span></button>
    </div></header>${S.toolsOpen ? `<div class="chrome lab">
      <nav>${SCREENS.map(([k, l]) => `<button class="${k === S.screen ? 'on' : ''}" data-act="go" data-v="${k}">${l}</button>`).join('')}</nav>
      ${seg('Layout', 'layout', [['lanes', 'Lanes'], ['outline', 'Outline']], S.layout)}
      ${seg('Scenario', 'scenario', [['fits', 'Fits'], ['overloaded', 'Overloaded'], ['offday', 'Off day']], S.scenario)}
      <span class="spacer"></span>
      <button data-act="toggle-notes" class="${S.notes ? 'on' : ''}">Notes</button>
      <button data-act="toggle-log" class="${S.logOpen ? 'on' : ''}">Event log (${Proto.events.length})</button>
      <button data-act="restart">Reset</button>
    </div>` : ''}`;
  }
  function notesPanel() {
    const n = M.notes[S.screen] || [];
    return `<aside class="notes"><div class="label">Design notes · ${S.screen}</div><ul>${n.map((x) => `<li>${esc(x)}</li>`).join('')}</ul></aside>`;
  }
  function logPanel() {
    return `<div class="logpanel"><div class="row"><b>Event log (mock)</b><span class="muted">what the real system would record</span><span class="spacer"></span><button class="tiny" data-act="toggle-log">close</button></div>
      ${Proto.events.map((e) => `<div class="ev"><span class="muted">${e.t}</span> <span class="k k-${e.kind}">${e.kind}</span> ${esc(e.text)}</div>`).join('') || '<div class="muted">Nothing yet.</div>'}</div>`;
  }

  function screen() {
    return ({ arrival, feedback, intake, day, dispatch, started, offday }[S.screen] || arrival)();
  }

  function arrival() {
    const answer = I.explainMode === 'speak'
      ? `<div class="spoken">${esc(I.explain)}${I.speaking ? '<span class="caret"></span>' : ''}</div>`
      : `<textarea id="explain" aria-label="Your explanation from memory" rows="3" placeholder="In your own words…">${esc(I.explain)}</textarea>`;
    return `<section class="sheet">
      <div class="label">Yesterday’s question</div>
      <h1>${esc(M.yesterday.explainQuestion)}</h1>
      <p class="lead">Try explaining it from memory.</p>
      <div class="writing">${answer}</div>
      <div class="actions"><button class="primary" data-act="done-explain" ${I.explain.trim() && !I.speaking ? '' : 'disabled'}>Compare with yesterday <span aria-hidden="true">→</span></button>
        ${I.explainMode === 'speak'
          ? `<button class="quiet" data-act="type-explain" ${I.speaking ? 'disabled' : ''}>Edit response</button>`
          : `<button class="quiet" data-act="speak" ${I.explain.trim() ? 'disabled' : ''}>Simulate voice</button>`}
        <button class="quiet" data-act="skip-explain">Skip recall</button></div>
      <footer class="footnote"><span class="dot off"></span>${M.overnight.finished} overnight results queued for your first batch${M.overnight.urgent ? ` · ${M.overnight.urgent} urgent` : ''}</footer>
    </section>`;
  }

  function feedback() {
    return `<section class="sheet"><div class="label">Recall · ${esc(M.yesterday.concludedWhere)}</div>
      <h1>Yesterday’s conclusion</h1>
      <blockquote>${esc(M.yesterday.concluded)}</blockquote>
      ${I.explain.trim() ? `<div class="own-answer"><div class="label">Your explanation today</div><p>${esc(I.explain)}</p></div>` : ''}
      <div class="actions"><button class="primary" data-act="go" data-v="${S.scenario === 'offday' ? 'offday' : 'intake'}">Continue <span aria-hidden="true">→</span></button></div>
    </section>`;
  }

  function offday() {
    return `<section>
      <div class="label">Comparison day</div>
      <h2>Today runs without Threadline planning.</h2>
      <p>No block plan, friction or growth mode today. The end-of-day reflection and tomorrow's explain-back stay on, so the days can be compared.</p>
      <p class="small muted">Chosen at random, about one workday a week.</p>
      <div class="row"><span class="spacer"></span><button data-act="restart">Restart prototype</button></div>
    </section>`;
  }

  function intake() {
    if (I.phase === 'capture') return capture();
    const ready = I.phase === 'review';
    const p = plan();
    const graph = S.layout === 'lanes' ? lanes(p, ready) : outline(p, ready);
    const status = I.phase === 'intentions' ? 'Adding your intentions…'
      : I.phase === 'links' ? 'Connecting yesterday’s work…' : '';
    return `<section class="sheet intake">
      <div class="label">Morning intentions</div><h1>Your attention graph</h1>
      ${status ? `<p role="status">${status}</p>` : ''}
      ${graph}
      ${I.meeting ? `<p class="small">${esc(I.meeting.label)}</p>` : ''}
      ${ready ? `<button class="quiet" data-act="add-more">Add or correct an intention</button>
        ${active().length ? tray(p) + capacity(p) + planReview(p) : '<p>Add an intention to plan your day.</p>'}` : ''}
    </section>`;
  }

  function capture() {
    const ended = I.scriptIdx >= script().length;
    const sampleLabel = I.playing ? 'Pause example' : I.scriptIdx ? 'Resume example' : 'Try an example';
    const status = I.micMessage || (I.submitOnEnd ? 'Finishing dictation…' : recognition ? 'Listening…' : '');
    return `<section class="sheet intake"><div class="label">Morning intentions</div>
      <h1>${I.transcript.length ? 'What would you change?' : 'What would make today a good day?'}</h1>
      <p class="lead small-lead">${esc(M.day.windows)}</p>
      ${I.transcript.length ? `<details><summary>Previously submitted</summary><p class="transcript">${esc(I.transcript.join(' '))}</p></details>` : ''}
      <div class="capture writing">
        <textarea id="intentions" rows="4" aria-label="Your intentions" placeholder="Dictate or type your intentions…" ${recognition ? 'readonly' : ''}>${esc(I.draft)}</textarea>
        ${I.interim ? `<p class="transcript muted">${esc(I.interim)}</p>` : ''}
        <div class="actions">
          ${SpeechInput ? `<button data-act="${recognition ? 'stop-mic' : 'dictate'}" ${I.playing || I.submitOnEnd ? 'disabled' : ''}>${recognition ? 'Stop dictation' : 'Speak'}</button>` : ''}
          <button class="primary" data-act="submit-intentions" ${I.submitOnEnd || !(I.draft.trim() || I.interim.trim()) ? 'disabled' : ''}>Submit intentions →</button>
          ${ended || recognition ? '' : `<button class="quiet" data-act="${I.playing ? 'pause' : 'play'}">${sampleLabel}</button>`}
          ${I.transcript.length ? '<button class="quiet" data-act="back-to-graph">Back to graph</button>' : ''}
        </div><p class="small muted" role="status">${esc(status)}</p>
      </div></section>`;
  }


  function objNode(o, deferred) {
    return `<div class="node ${isFresh(o.bornAt) ? 'fresh' : ''} ${isFresh(o.changedAt) ? 'changed' : ''} ${deferred ? 'deferred' : ''}">
      <b>${esc(o.title)}</b>
      <div class="meta">
        <button class="tag" data-act="kind" data-v="${o.id}" ${I.phase === 'review' ? '' : 'disabled'} title="Change the kind of this intention">${o.kind}</button>
        ${o.kind === 'commitment' ? `<span class="small">${esc(o.who)} · by ${esc(o.by)}</span>` : ''}
        ${deferred ? '<span class="small">→ tomorrow</span>' : ''}
      </div>
    </div>`;
  }
  function sgNode(o, s, p) {
    const st = I.sg[s.id];
    const deferred = itemDeferred(p, s.id);
    const born = I.revealedAt;
    return `<div class="node sg ${st === 'accepted' ? 'accepted' : ''} ${deferred ? 'deferred' : ''} ${isFresh(born) ? 'fresh late' : ''}">
      <b>${esc(s.text)}</b>
      <small>${esc(s.why)}${s.min ? ` · +${s.min} min` : ''}${deferred ? ' · downgraded' : ''}${st === 'accepted' ? ' · accepted' : ''}</small>
      ${st === 'accepted' ? '' : `<div class="acts"><button class="tiny" data-act="sg-accept" data-v="${s.id}" title="Accept" aria-label="Accept suggestion">✓</button><button class="tiny" data-act="sg-dismiss" data-v="${s.id}" title="Dismiss" aria-label="Dismiss suggestion">✕</button></div>`}
    </div>`;
  }
  const visibleSgs = (o, showAdds) => (showAdds ? suggestionsFor(o).filter((s) => I.sg[s.id] !== 'dismissed') : []);
  const yOf = (o) => o.link && M.yesterday.unfinished.find((x) => x.id === o.link);
  const visibleObjectives = () => I.phase === 'intentions'
    ? I.objectives.slice(0, I.visibleIntentions) : I.objectives;

  function lanes(p, showAdds) {
    if (!I.objectives.length) return '';
    const lane = (o) => {
      const y = I.phase !== 'intentions' && yOf(o);
      const sgs = visibleSgs(o, showAdds);
      return `<div class="lane ${o.leaving ? 'leaving' : ''}">
        <div>${y ? `<div class="node y ${isFresh(o.bornAt) ? 'lit' : ''}"><b>${y.thread} · ${esc(y.title)}</b><small>${esc(y.state)}</small></div>` : ''}</div>
        <div class="conn ${y ? 'solid' : ''}">${y ? `<span>continues</span>${I.phase === 'review' ? `<button class="tiny" data-act="unlink" data-v="${o.id}">not the same</button>` : ''}` : ''}</div>
        <div>${objNode(o, showAdds && itemDeferred(p, o.id))}</div>
        <div class="conn ${sgs.length ? 'dashed' : ''}"></div>
        <div>${sgs.map((s) => sgNode(o, s, p)).join('')}</div>
      </div>`;
    };
    return `<div class="graph">
      <div class="lane head"><div>Yesterday</div><div></div><div>Today · your words</div><div></div><div>${showAdds ? 'Threadline adds' : ''}</div></div>
      ${visibleObjectives().map(lane).join('')}
    </div>`;
  }

  function outline(p, showAdds) {
    if (!I.objectives.length) return '';
    const item = (o) => {
      const y = I.phase !== 'intentions' && yOf(o);
      const sgs = visibleSgs(o, showAdds);
      return `<li class="${o.leaving ? 'leaving' : ''}">
        ${objNode(o, showAdds && itemDeferred(p, o.id))}
        ${y ? `<div class="sub y ${isFresh(o.bornAt) ? 'lit' : ''}">↳ continues yesterday: ${y.thread} · ${esc(y.title)} (${esc(y.state)}) ${I.phase === 'review' ? `<button class="tiny" data-act="unlink" data-v="${o.id}">not the same</button>` : ''}</div>` : ''}
        ${sgs.map((s) => `<div class="sub">${sgNode(o, s, p)}</div>`).join('')}
      </li>`;
    };
    return `<ul class="graph outline">${visibleObjectives().map(item).join('')}</ul>`;
  }

  function choiceSeg(act, id, opts, cur) {
    return `<span class="seg">${opts
      .map(([v, l]) => `<button class="${v === cur ? 'on' : ''}" data-act="${act}" data-id="${id}" data-v="${v}">${l}</button>`)
      .join('')}</span>`;
  }
  function tray(p) {
    const d = M.dedicated;
    return `<div class="tray ${isFresh(I.revealedAt) ? 'fresh late' : ''}">
      <div class="label">Other work to consider</div>
      ${unmentioned()
        .map(
          (y) => `<div class="node sg ${I.carry[y.id] ? 'accepted' : ''} ${itemDeferred(p, `carry-${y.id}`) ? 'deferred' : ''}">
            <b>${y.thread} · ${esc(y.title)}</b><small>${esc(y.state)} · ${y.est} min</small><span class="spacer"></span>
            ${choiceSeg('carry', y.id, [['carry', 'Carry'], ['drop', 'Drop']], I.carry[y.id])}</div>`,
        )
        .join('')}
      <div class="node sg ${I.dedicated ? 'accepted' : ''} ${itemDeferred(p, 'dedicated') ? 'deferred' : ''}">
        <b>${esc(d.title)}</b><small>dedicated learning · deferred ${d.deferrals} times</small><span class="spacer"></span>
        ${choiceSeg('dedicated', 'x', [['protect', 'Protect'], ['reshape', `Reshape (${d.reshapeMin} min)`], ['letgo', 'Let go']], I.dedicated)}
      </div>
    </div>`;
  }

  function capacity(p) {
    const pct = (x) => Math.min(100, Math.round((x / p.available) * 100));
    return `<div class="capacity">
      <div class="row"><b>Your time</b><span class="muted small">${fmt(p.need)} needed of ${fmt(p.available)} available · ${verdict(p)}</span></div>
      <div class="bar"><div class="fill ${p.over > 0 ? 'over' : ''}" style="width:${pct(p.need)}%"></div><div class="buffer" style="left:${pct(p.usable)}%"></div></div>
      <div class="small muted">The marker reserves 10% of your available time.</div>
    </div>`;
  }

  function blocksHtml(b) {
    const blk = (tag, x, showMin) =>
      x
        ? `<div class="block"><span class="when">${tag}</span><div><b>${esc(x.title)}</b>${showMin && x.min ? ` <span class="muted">· about ${x.min} min</span>` : ''}${x.lines
            .map((l) => `<div class="small">${esc(l)}</div>`)
            .join('')}</div></div>`
        : '';
    return `<div class="blocks">${blk('NOW', b.now, true)}${blk('NEXT', b.next, true)}${b.later.map((x, i) => blk(i ? '' : 'LATER', x, false)).join('')}</div>`;
  }
  function concessionsHtml(p) {
    const list = p.concessions.length
      ? p.concessions.map((c) => `<div class="small">${esc(c.text)}</div>`).join('')
      : '';
    const still =
      p.over > 0
        ? `<div class="small warn">Still over by ${p.over} min. ${
            p.commit
              ? `Consider an early heads-up to ${esc(p.commit.who)}, or renegotiating scope. <button class="tiny" data-act="headsup">Draft heads-up</button>`
              : "Something has to give. Threadline won't propose overtime."
          }</div>`
        : '';
    return list || still ? `<div class="concessions"><div class="label">Deferred or changed</div>${list}${still}</div>` : '';
  }

  function planReview(p) {
    if (p.needsChoice) {
      return `<div class="decision">
        <p class="decision-title">You’re ${p.over} minutes over. Which intention would you keep?</p>
        ${p.commit ? `<p class="small muted">${esc(p.commit.title)} stays in the plan for ${esc(p.commit.who)} by ${esc(p.commit.by)}.</p>` : ''}
        <div class="actions">${p.candidates.map(o => `<button data-act="choose" data-v="${o.id}">${esc(o.title)}</button>`).join('')}</div>
      </div>`;
    }
    return `<div class="planprev">
      <p class="fit">${verdict(p)}.</p>
      ${blocksHtml(blocks(p))}
      ${concessionsHtml(p)}
      <div class="actions"><button class="primary" data-act="looks-right">Accept plan <span aria-hidden="true">→</span></button>
        ${I.choice ? '<button class="quiet" data-act="rechoose">Change priority</button>' : ''}</div>
    </div>`;
  }

  function day() {
    const p = plan();
    return `<section class="sheet"><div class="label">Morning plan</div><h1>Your day</h1>
      <p class="fit">${verdict(p)}.</p>${blocksHtml(blocks(p))}${concessionsHtml(p)}
      <div class="actions"><button class="primary" data-act="go" data-v="dispatch">Start dispatch →</button>
        <button class="quiet" data-act="go" data-v="intake">Edit intentions</button></div></section>`;
  }

  function dispatch() {
    const all = M.dispatch.every((d) => I.dispatch[d.id]);
    return `<section>
      <div class="label">Dispatch · about 5 min</div><h1>Unblock the other threads.</h1>

      ${M.dispatch
        .map(
          (d) => `<div class="dispatch-row"><div class="row"><div><b>${esc(d.text)}</b><div class="small muted">${esc(d.why)}</div></div><span class="spacer"></span>
          ${I.dispatch[d.id] ? `<span class="small">✓ ${esc(I.dispatch[d.id])}</span>` : d.options.map((o) => `<button data-act="pick" data-id="${d.id}" data-v="${esc(o)}">${esc(o)}</button>`).join('')}
          </div></div>`,
        )
        .join('')}
      <div class="row"><span class="spacer"></span><button class="primary" data-act="go" data-v="started" ${all ? '' : 'disabled'}>Start deep block</button></div>
    </section>`;
  }

  function started() {
    const n = blocks(plan()).next;
    return `<section>
      <div class="label">Deep block started</div>
      <h1>${esc(n ? n.title.replace(/^Deep · /, '') : 'Deep block')}</h1>
      ${n ? n.lines.map((l) => `<div>${esc(l)}</div>`).join('') : ''}
      <div class="statusline">threadline · B, C, D accounted for · next batch ~11:30 · on track</div>

      <div class="row"><span class="spacer"></span><button data-act="restart">Restart prototype</button></div>
    </section>`;
  }

  // ---------- interactions ----------
  const H = {
    go: (v) => goTo(v),
    tools: () => (S.toolsOpen = !S.toolsOpen),
    dictate,
    'stop-mic': () => recognition?.stop(),
    'submit-intentions': submitIntentions,
    'back-to-graph': () => {
      releaseMic();
      pause();
      I.phase = 'review';
    },
    set: (v, el) => {
      const k = el.dataset.k;
      S[k] = v;
      Proto.setParam(k, v);
      if (k === 'scenario') {
        reset();
        if (S.screen === 'offday') goTo('arrival');
        else if (!['arrival', 'feedback', 'intake'].includes(S.screen)) goTo(S.screen);
      }
    },
    'toggle-notes': () => (S.notes = !S.notes),
    'toggle-log': () => (S.logOpen = !S.logOpen),
    restart: () => {
      reset();
      Proto.events.length = 0;
      goTo('arrival');
    },
    speak: () => {
      I.explainMode = 'speak';
      I.explain = '';
      I.speaking = true;
      const words = M.yesterday.spokenAnswer.split(' ');
      let i = 0;
      const tick = () => {
        if (i >= words.length) {
          I.speaking = false;
          render();
          return;
        }
        I.explain += (i ? ' ' : '') + words[i++];
        render();
        later(55, tick);
      };
      later(250, tick);
    },
    'type-explain': () => {
      I.explainMode = 'type';
      setTimeout(() => document.getElementById('explain')?.focus(), 0);
    },
    'skip-explain': () => {
      I.explain = '';
      log('fact', 'explain_back.skipped');
      goTo('feedback');
    },
    'done-explain': () => {
      log('fact', `explain_back.answer (${I.explain.trim().split(/\s+/).length} words)`);
      log('interpretation', 'explain_back_grade v0 → queued; graded later, blind to condition');
      goTo('feedback');
    },
    play: () => play(),
    pause: () => pause(),
    'add-more': () => {
      I.phase = 'capture';
      window.scrollTo(0, 0);
    },
    kind: (v) => {
      const o = find(v);
      if (!o) return;
      o.kind = KIND_CYCLE[(KIND_CYCLE.indexOf(o.kind) + 1) % KIND_CYCLE.length];
      if (o.kind === 'commitment' && !o.who) Object.assign(o, { who: 'Someone', by: '5:00 pm' });
      o.changedAt = now();
      log('fact', `objective.kind ${o.id} → ${o.kind} (your correction)`);
      if (I.phase === 'review') logDecision();
    },
    unlink: (v) => {
      const o = find(v);
      if (!o) return;
      log('fact', `link.rejected ${o.id} ↛ ${o.link} (not the same work)`);
      o.link = null;
      if (I.phase === 'review') logDecision();
    },
    'sg-accept': (v) => {
      I.sg[v] = 'accepted';
      log('fact', `suggestion.accepted ${v}`);
    },
    'sg-dismiss': (v) => {
      I.sg[v] = 'dismissed';
      log('fact', `suggestion.dismissed ${v}`);
      if (I.phase === 'review') logDecision();
    },
    carry: (v, el) => {
      I.carry[el.dataset.id] = v;
      log('fact', `carryover.${v} ${el.dataset.id}`);
      if (I.phase === 'review') logDecision();
    },
    dedicated: (v) => {
      I.dedicated = v;
      log('fact', `dedicated.${v} "${M.dedicated.title}"`);
      if (I.phase === 'review') logDecision();
    },
    choose: (v) => {
      I.choice = v;
      log('fact', `only_one.chosen ${v}`);
      logDecision();
    },
    rechoose: () => {
      I.choice = null;
    },
    'looks-right': () => {
      log('fact', `objectives.committed (${active().map((o) => o.id).join(', ')})`);
      log('decision', 'block_planner v0 → day plan accepted, with its concessions');
      goTo('day');
    },
    headsup: () => toast(`Heads-up drafted (prototype only): "Running tight on the split fix. You'll have it by 3, or I'll tell you by 1."`),
    pick: (v, el) => {
      I.dispatch[el.dataset.id] = v;
      log('fact', `dispatch.decided ${el.dataset.id} → ${v}`);
    },
  };

  app.addEventListener('click', (e) => {
    const el = e.target.closest('[data-act]');
    if (!el || el.disabled) return;
    const fn = H[el.dataset.act];
    if (!fn) return;
    fn(el.dataset.v, el);
    render();
  });
  app.addEventListener('input', (e) => {
    if (e.target.id === 'intentions') {
      I.draft = e.target.value;
      const submit = app.querySelector('[data-act="submit-intentions"]');
      if (submit) submit.disabled = !I.draft.trim();
    }
    if (e.target.id === 'explain') {
      I.explain = e.target.value;
      const b = app.querySelector('[data-act="done-explain"]');
      if (b) b.disabled = !I.explain.trim();
      const speak = app.querySelector('[data-act="speak"]');
      if (speak) speak.disabled = !!I.explain.trim();
    }
  });

  if (['day', 'dispatch', 'started'].includes(S.screen)) ensureSeeded();
  render();
})();
