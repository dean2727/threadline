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
    timing: P.timing || 'twobeat',
    scenario: P.scenario || 'fits',
    notes: P.notes === '1',
    logOpen: false,
  };

  let I;
  const timers = [];
  const later = (ms, f) => timers.push(setTimeout(f, ms));
  const now = () => Date.now();
  const isFresh = (t) => !!t && now() - t < FRESH_MS;

  function reset() {
    timers.splice(0).forEach(clearTimeout);
    I = {
      explain: '', explainMode: null, speaking: false,
      beat: 1, beat2At: 0, transcript: [], draft: '',
      listening: false, reading: 0, playing: false, scriptIdx: 0,
      objectives: [], meeting: null, sg: {}, carry: {}, dedicated: null, choice: null,
      nextId: 1, dispatch: {},
    };
  }
  reset();

  // ---------- dictation simulation ----------
  const script = () => M.scripts[S.scenario] || M.scripts.fits;

  function play() {
    if (I.playing || I.beat !== 1) return;
    if (I.scriptIdx >= script().length) {
      toast("Script finished. Type a phrase, or press \"I'm done\".");
      return;
    }
    I.playing = true;
    step();
  }
  function step() {
    if (!I.playing) return;
    if (I.scriptIdx >= script().length) {
      I.playing = false;
      render();
      return;
    }
    I.listening = true;
    render();
    later(1000, () => {
      I.listening = false;
      const ph = script()[I.scriptIdx++];
      hear(ph.text, ph.effects);
      later(1500, step);
    });
  }
  function pause() {
    I.playing = false;
    I.listening = false;
    timers.splice(0).forEach(clearTimeout);
  }

  // A phrase arrives whole, as a dictation tool inserts it, then the parser reads it.
  function hear(text, effects) {
    I.transcript.push({ text, at: now() });
    I.reading++;
    log('fact', `intake.phrase "${text}"`);
    render();
    setTimeout(() => {
      I.reading--;
      const fx = effects || parse(text);
      fx.forEach(apply);
      log('interpretation', `intent_parse v0 → ${fx.map(describe).join(', ') || 'no change'}`);
      if (I.beat === 2) logDecision();
      render();
    }, 650);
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
    if (p.needsChoice) return `over by ${p.over} min · one question`;
    if (p.over > 0) return `still over by ${p.over} min`;
    return `fits with about ${-p.over} min to spare`;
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
      I.transcript.push({ text: ph.text, at: 0 });
      ph.effects.forEach(apply);
    });
    I.scriptIdx = script().length;
    I.objectives.forEach((o) => { o.bornAt = 0; o.changedAt = 0; });
    if (I.meeting) I.meeting.bornAt = 0;
    I.beat = 2;
    if (S.scenario === 'overloaded') I.choice = 'o2';
  }
  function goTo(screen) {
    if (['day', 'dispatch', 'started'].includes(screen)) ensureSeeded();
    S.screen = screen;
    Proto.setParam('screen', screen);
    window.scrollTo(0, 0);
  }

  // ---------- rendering ----------
  const app = document.getElementById('app');

  function render() {
    const focusId = document.activeElement && document.activeElement.id;
    app.innerHTML =
      (EMBED ? '' : chrome()) +
      `<div class="stage"><main class="device">${screen()}</main>${S.notes && !EMBED ? notesPanel() : ''}</div>` +
      (S.logOpen ? logPanel() : '');
    if (focusId) {
      const el = document.getElementById(focusId);
      if (el) {
        el.focus();
        if (el.setSelectionRange) el.setSelectionRange(el.value.length, el.value.length);
      }
    }
  }

  function seg(name, key, opts, cur) {
    return `<span class="seg"><span class="seg-label">${name}</span>${opts
      .map(([v, l]) => `<button class="${v === cur ? 'on' : ''}" data-act="set" data-k="${key}" data-v="${v}">${l}</button>`)
      .join('')}</span>`;
  }
  function chrome() {
    return `<header class="chrome">
      <strong>Threadline · morning intake</strong>
      <nav>${SCREENS.map(([k, l]) => `<button class="${k === S.screen ? 'on' : ''}" data-act="go" data-v="${k}">${l}</button>`).join('')}</nav>
      ${seg('Layout', 'layout', [['lanes', 'Lanes'], ['outline', 'Outline']], S.layout)}
      ${seg('Timing', 'timing', [['twobeat', 'Two-beat'], ['live', 'Live']], S.timing)}
      ${seg('Scenario', 'scenario', [['fits', 'Fits'], ['overloaded', 'Overloaded'], ['offday', 'Off day']], S.scenario)}
      <span class="spacer"></span>
      <button data-act="toggle-notes" class="${S.notes ? 'on' : ''}">Notes</button>
      <button data-act="toggle-log" class="${S.logOpen ? 'on' : ''}">Event log (${Proto.events.length})</button>
      <button data-act="restart">Reset</button>
      <a class="btn" href="compare.html">Compare ↗</a>
    </header>`;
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
    const y = M.yesterday;
    const answer =
      I.explainMode === 'type'
        ? `<textarea id="explain" rows="5" placeholder="Explain it in your own words…">${esc(I.explain)}</textarea>`
        : I.explainMode === 'speak'
          ? `<div class="spoken">${esc(I.explain)}${I.speaking ? '<span class="caret"></span>' : ''}</div>`
          : '';
    return `<section>
      <div class="dayhead">${esc(M.day.name)}</div>
      <div class="overnight">Overnight: ${M.overnight.finished} agents finished · ${M.overnight.urgent ? `${M.overnight.urgent} urgent` : 'nothing urgent'} · all queued for your first batch</div>
      <div class="card retrieval">
        <div class="muted">Yesterday you said you could explain:</div>
        <div class="prompt">“${esc(y.explainPrompt)}”</div>
        <div>Explain it now, without notes.</div>
        ${answer}
        <div class="row" style="margin-top:10px">
          <button data-act="speak" ${I.speaking ? 'disabled' : ''}>● Speak</button>
          <button data-act="type-explain" ${I.speaking ? 'disabled' : ''}>Type</button>
          <span class="spacer"></span>
          <button class="quiet" data-act="skip-explain">Skip</button>
          <button class="primary" data-act="done-explain" ${I.explain.trim() && !I.speaking ? '' : 'disabled'}>Done</button>
        </div>
      </div>
    </section>`;
  }

  function feedback() {
    const mine = I.explain.trim() ? esc(I.explain) : '<span class="muted">Skipped. That\'s fine, and it\'s logged.</span>';
    return `<section>
      <h2>What you concluded yesterday</h2>
      <div class="compare2">
        <div class="card"><div class="label">You just said</div><p>${mine}</p></div>
        <div class="card"><div class="label">Yesterday · ${esc(M.yesterday.concludedWhere)}</div><p>${esc(M.yesterday.concluded)}</p></div>
      </div>
      <p class="small muted">Nothing is scored now. It's graded later against the session record, without knowing which days were Threadline days.</p>
      <div class="row"><span class="spacer"></span><button class="primary" data-act="go" data-v="${S.scenario === 'offday' ? 'offday' : 'intake'}">Continue</button></div>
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
    const showAdds = S.timing === 'live' || I.beat === 2;
    const p = plan();
    return `<section>
      <div class="intake-head">
        <h2>What would make today a good day?</h2>
        <span class="muted small">${esc(M.day.windows)}${I.meeting ? ` · <span class="${isFresh(I.meeting.bornAt) ? 'fresh' : ''}">${esc(I.meeting.label)}</span>` : ''}</span>
      </div>
      ${micPanel()}
      ${S.layout === 'lanes' ? lanes(p, showAdds) : outline(p, showAdds)}
      ${showAdds && active().length ? tray(p) : ''}
      ${showAdds && active().length ? capacity(p) : ''}
      ${I.beat === 2 ? beat2(p) : ''}
    </section>`;
  }

  function chips() {
    const out = [];
    const sdk = active().find((o) => /sdk/i.test(o.title));
    if (sdk) out.push({ id: 'no-sdk', text: "No, the SDK sketch isn't today", effects: [{ type: 'remove', target: sdk.id }] });
    const ev = active().find((o) => o.link === 'y-eval' && o.kind !== 'commitment');
    if (ev) out.push({ id: 'commit', text: 'Sam needs the split fix reviewed by 3', effects: [{ type: 'commit', target: ev.id, who: 'Sam', by: '3:00 pm' }] });
    return out;
  }
  function inputRow(placeholder) {
    return `<div class="row">
      <input id="phrase" placeholder="${placeholder}" value="${esc(I.draft)}">
      ${chips().map((c) => `<button class="chip" data-act="chip" data-v="${c.id}">Say: “${esc(c.text)}”</button>`).join('')}
    </div>`;
  }
  function micPanel() {
    if (I.beat === 2) {
      return `<div class="mic">
        <div class="said"><span class="muted">You said:</span> ${I.transcript.map((t) => esc(t.text)).join(' ')}
          <button class="quiet tiny" data-act="add-more">+ keep speaking</button></div>
        ${inputRow('Correct or add something, then Enter')}
      </div>`;
    }
    const status = I.listening
      ? '<span class="dot live"></span> listening…'
      : I.reading
        ? '<span class="dot"></span> reading…'
        : '<span class="dot off"></span> idle';
    const transcript = I.transcript.length
      ? I.transcript
          .map((t, i) => `<span class="${i === I.transcript.length - 1 ? 'last' : ''} ${isFresh(t.at) ? 'fresh' : ''}">${esc(t.text)}</span>`)
          .join(' ')
      : '<span class="muted">Speak, or type below. Only what you say will appear.</span>';
    return `<div class="mic">
      <div class="row">
        ${I.playing ? '<button data-act="pause">❚❚ Pause</button>' : `<button data-act="play">● ${I.scriptIdx ? 'Keep speaking' : 'Simulate speaking'}</button>`}
        <span class="small">${status}</span>
        <span class="spacer"></span>
        <button class="primary" data-act="done-speaking" ${active().length && !I.reading ? '' : 'disabled'}>I'm done</button>
      </div>
      <div class="transcript">${transcript}</div>
      ${inputRow('…or type a phrase and press Enter')}
    </div>`;
  }

  function objNode(o, deferred) {
    return `<div class="node ${isFresh(o.bornAt) ? 'fresh' : ''} ${isFresh(o.changedAt) ? 'changed' : ''} ${deferred ? 'deferred' : ''}">
      <b>${esc(o.title)}</b>
      <div class="meta">
        <button class="tag" data-act="kind" data-v="${o.id}" title="Click to change the kind">${o.kind}</button>
        ${o.kind === 'commitment' ? `<span class="small">${esc(o.who)} · by ${esc(o.by)}</span>` : ''}
        ${deferred ? '<span class="small">→ tomorrow</span>' : ''}
      </div>
    </div>`;
  }
  function sgNode(o, s, p) {
    const st = I.sg[s.id];
    const deferred = itemDeferred(p, s.id);
    const born = Math.max(o.bornAt || 0, I.beat2At || 0);
    return `<div class="node sg ${st === 'accepted' ? 'accepted' : ''} ${deferred ? 'deferred' : ''} ${isFresh(born) ? 'fresh late' : ''}">
      <b>${esc(s.text)}</b>
      <small>${esc(s.why)}${s.min ? ` · +${s.min} min` : ''}${deferred ? ' · downgraded' : ''}${st === 'accepted' ? ' · accepted' : ''}</small>
      ${st === 'accepted' ? '' : `<div class="acts"><button class="tiny" data-act="sg-accept" data-v="${s.id}" title="Accept">✓</button><button class="tiny" data-act="sg-dismiss" data-v="${s.id}" title="Dismiss">✕</button></div>`}
    </div>`;
  }
  const visibleSgs = (o, showAdds) => (showAdds ? suggestionsFor(o).filter((s) => I.sg[s.id] !== 'dismissed') : []);
  const yOf = (o) => o.link && M.yesterday.unfinished.find((x) => x.id === o.link);
  const empty = '<div class="graph empty">Your day will take shape here as you speak.</div>';

  function lanes(p, showAdds) {
    if (!I.objectives.length) return empty;
    const lane = (o) => {
      const y = yOf(o);
      const sgs = visibleSgs(o, showAdds);
      return `<div class="lane ${o.leaving ? 'leaving' : ''}">
        <div>${y ? `<div class="node y ${isFresh(o.bornAt) ? 'lit' : ''}"><b>${y.thread} · ${esc(y.title)}</b><small>${esc(y.state)}</small></div>` : ''}</div>
        <div class="conn ${y ? 'solid' : ''}">${y ? `<span>continues</span>${I.beat === 2 ? `<button class="tiny" data-act="unlink" data-v="${o.id}">not the same</button>` : ''}` : ''}</div>
        <div>${objNode(o, itemDeferred(p, o.id))}</div>
        <div class="conn ${sgs.length ? 'dashed' : ''}"></div>
        <div>${sgs.map((s) => sgNode(o, s, p)).join('')}</div>
      </div>`;
    };
    return `<div class="graph">
      <div class="lane head"><div>Yesterday</div><div></div><div>Today · your words</div><div></div><div>${showAdds ? 'Threadline adds' : ''}</div></div>
      ${I.objectives.map(lane).join('')}
    </div>`;
  }

  function outline(p, showAdds) {
    if (!I.objectives.length) return empty;
    const item = (o) => {
      const y = yOf(o);
      const sgs = visibleSgs(o, showAdds);
      return `<li class="${o.leaving ? 'leaving' : ''}">
        ${objNode(o, itemDeferred(p, o.id))}
        ${y ? `<div class="sub y ${isFresh(o.bornAt) ? 'lit' : ''}">↳ continues yesterday: ${y.thread} · ${esc(y.title)} (${esc(y.state)}) ${I.beat === 2 ? `<button class="tiny" data-act="unlink" data-v="${o.id}">not the same</button>` : ''}</div>` : ''}
        ${sgs.map((s) => `<div class="sub">${sgNode(o, s, p)}</div>`).join('')}
      </li>`;
    };
    return `<ul class="graph outline">${I.objectives.map(item).join('')}</ul>`;
  }

  function choiceSeg(act, id, opts, cur) {
    return `<span class="seg">${opts
      .map(([v, l]) => `<button class="${v === cur ? 'on' : ''}" data-act="${act}" data-id="${id}" data-v="${v}">${l}</button>`)
      .join('')}</span>`;
  }
  function tray(p) {
    const d = M.dedicated;
    return `<div class="tray ${isFresh(I.beat2At) ? 'fresh late' : ''}">
      <div class="label">You didn't mention · Threadline's suggestions</div>
      ${unmentioned()
        .map(
          (y) => `<div class="node sg ${itemDeferred(p, `carry-${y.id}`) ? 'deferred' : ''}">
            <b>${y.thread} · ${esc(y.title)}</b><small>${esc(y.state)} · ${y.est} min</small><span class="spacer"></span>
            ${choiceSeg('carry', y.id, [['carry', 'Carry'], ['drop', 'Drop']], I.carry[y.id])}</div>`,
        )
        .join('')}
      <div class="node sg ${itemDeferred(p, 'dedicated') ? 'deferred' : ''}">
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
      <div class="small muted">Only your attention counts here. Agent time just creates windows. The dashed marker holds back a 10% buffer, because estimates run optimistic.</div>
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
      ? p.concessions.map((c) => `<div class="small">${esc(c.text)} <span class="muted">(rung ${c.rung})</span></div>`).join('')
      : '<div class="small muted">Nothing</div>';
    const still =
      p.over > 0
        ? `<div class="small warn">Still over by ${p.over} min. ${
            p.commit
              ? `Consider an early heads-up to ${esc(p.commit.who)}, or renegotiating scope. <button class="tiny" data-act="headsup">Draft heads-up</button>`
              : "Something has to give. Threadline won't propose overtime."
          }</div>`
        : '';
    return `<div class="concessions"><div class="label">Deferred or changed</div>${list}${still}</div>`;
  }

  function beat2(p) {
    if (p.needsChoice) {
      return `<div class="card question ${isFresh(I.beat2At) ? 'fresh late' : ''}">
        <b>Today doesn't fit. If only one of these happens, which?</b>
        ${p.commit ? `<div class="small muted">"${esc(p.commit.title)}" is a commitment (${esc(p.commit.who)}, by ${esc(p.commit.by)}), so it's protected either way.</div>` : ''}
        <div class="row">${p.candidates.map((o) => `<button data-act="choose" data-v="${o.id}">${esc(o.title)}</button>`).join('')}</div>
        <div class="small muted">The concession ladder handles the rest, and shows every change.</div>
      </div>`;
    }
    return `<div class="planprev">
      <div class="row"><b>Your day</b><span class="muted">· ${verdict(p)}</span><span class="spacer"></span>
        ${I.choice ? `<button class="quiet tiny" data-act="rechoose">Change "only one" (${esc(find(I.choice).title)})</button>` : ''}</div>
      ${blocksHtml(blocks(p))}
      ${concessionsHtml(p)}
      <div class="row"><span class="spacer"></span><button class="primary" data-act="looks-right">Looks right</button></div>
    </div>`;
  }

  function day() {
    const p = plan();
    return `<section>
      <h2>Your day <span class="muted">· ${verdict(p)}</span></h2>
      ${blocksHtml(blocks(p))}
      ${concessionsHtml(p)}
      <p class="small muted">Only the next block has a duration. Everything later is tentative and gets replanned at each checkpoint.</p>
      <div class="row"><button data-act="go" data-v="intake">Edit</button><span class="spacer"></span><button class="primary" data-act="go" data-v="dispatch">Start dispatch</button></div>
    </section>`;
  }

  function dispatch() {
    const all = M.dispatch.every((d) => I.dispatch[d.id]);
    return `<section>
      <h2>Dispatch <span class="muted">· about 5 min</span></h2>
      <p class="muted">Only decisions that unblock other agents. Everything else waits for the batch block.</p>
      ${M.dispatch
        .map(
          (d) => `<div class="card"><div class="row"><div><b>${esc(d.text)}</b><div class="small muted">${esc(d.why)}</div></div><span class="spacer"></span>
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
      <h2>${esc(n ? n.title : 'Deep block')}</h2>
      ${n ? n.lines.map((l) => `<div>${esc(l)}</div>`).join('') : ''}
      <div class="statusline">threadline · B, C, D accounted for · next batch ~11:30 · on track</div>
      <p class="small muted">This status line sits in every agent session, so a glance answers "is anything slipping?" without opening another thread.</p>
      <div class="row"><span class="spacer"></span><button data-act="restart">Restart prototype</button></div>
    </section>`;
  }

  // ---------- interactions ----------
  const H = {
    go: (v) => goTo(v),
    set: (v, el) => {
      const k = el.dataset.k;
      S[k] = v;
      Proto.setParam(k, v);
      if (k === 'scenario') {
        reset();
        if (!['arrival', 'feedback', 'intake'].includes(S.screen)) goTo(S.screen);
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
      toast('Skipped. That counts as data, not failure.');
      goTo('feedback');
    },
    'done-explain': () => {
      log('fact', `explain_back.answer (${I.explain.trim().split(/\s+/).length} words)`);
      log('interpretation', 'explain_back_grade v0 → queued; graded later, blind to condition');
      goTo('feedback');
    },
    play: () => play(),
    pause: () => pause(),
    'done-speaking': () => {
      pause();
      I.beat = 2;
      I.beat2At = now();
      logDecision();
    },
    'add-more': () => {
      I.beat = 1;
    },
    chip: (v) => {
      const c = chips().find((x) => x.id === v);
      if (c) hear(c.text, c.effects);
    },
    kind: (v) => {
      const o = find(v);
      if (!o) return;
      o.kind = KIND_CYCLE[(KIND_CYCLE.indexOf(o.kind) + 1) % KIND_CYCLE.length];
      if (o.kind === 'commitment' && !o.who) Object.assign(o, { who: 'Someone', by: '5:00 pm' });
      o.changedAt = now();
      log('fact', `objective.kind ${o.id} → ${o.kind} (your correction)`);
      if (I.beat === 2) logDecision();
    },
    unlink: (v) => {
      const o = find(v);
      if (!o) return;
      log('fact', `link.rejected ${o.id} ↛ ${o.link} (not the same work)`);
      o.link = null;
      if (I.beat === 2) logDecision();
    },
    'sg-accept': (v) => {
      I.sg[v] = 'accepted';
      log('fact', `suggestion.accepted ${v}`);
    },
    'sg-dismiss': (v) => {
      I.sg[v] = 'dismissed';
      log('fact', `suggestion.dismissed ${v}`);
      if (I.beat === 2) logDecision();
    },
    carry: (v, el) => {
      I.carry[el.dataset.id] = v;
      log('fact', `carryover.${v} ${el.dataset.id}`);
      if (I.beat === 2) logDecision();
    },
    dedicated: (v) => {
      I.dedicated = v;
      log('fact', `dedicated.${v} "${M.dedicated.title}"`);
      if (I.beat === 2) logDecision();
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
    if (e.target.id === 'phrase') I.draft = e.target.value;
    if (e.target.id === 'explain') {
      I.explain = e.target.value;
      const b = app.querySelector('[data-act="done-explain"]');
      if (b) b.disabled = !I.explain.trim();
    }
  });
  app.addEventListener('keydown', (e) => {
    if (e.target.id === 'phrase' && e.key === 'Enter' && e.target.value.trim()) {
      const v = e.target.value.trim();
      I.draft = '';
      hear(v, null);
    }
  });

  // compare.html drives both panes with these messages.
  window.addEventListener('message', (e) => {
    const type = e.data && e.data.type;
    if (type === 'play') {
      if (S.screen !== 'intake') goTo('intake');
      play();
    } else if (type === 'done' && S.screen === 'intake' && active().length) {
      H['done-speaking']();
    }
    render();
  });

  if (['day', 'dispatch', 'started'].includes(S.screen)) ensureSeeded();
  render();
})();
