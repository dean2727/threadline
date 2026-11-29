// Shared helpers for Threadline wireframe prototypes. No dependencies.
window.Proto = (() => {
  const params = () => Object.fromEntries(new URLSearchParams(location.search));

  const esc = (s) =>
    String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

  // Chrome refuses history changes on file:// URLs, so URL sync is best-effort.
  const setParam = (k, v) => {
    try {
      const u = new URL(location.href);
      u.searchParams.set(k, v);
      history.replaceState(null, '', u);
    } catch (_) {
      /* file:// origin */
    }
  };

  let toastTimer;
  const toast = (msg) => {
    let el = document.getElementById('proto-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'proto-toast';
      el.className = 'toast';
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
  };

  // Mock event log: shows what the real system would record as facts, interpretations and decisions.
  const events = [];
  const log = (kind, text) => {
    const t = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    events.unshift({ t, kind, text });
  };

  return { params, esc, setParam, toast, log, events };
})();
