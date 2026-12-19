// Usage log for UX research (15 Dec 2026). Records how the app is used so Claude can study it later ("UX review of
// my usage"): which pages, what is clicked and how (mouse or keyboard), keys, popups opened and how they end, messages
// and errors shown, and how long requests take. Listens once at the document level, so every page and dialog, current
// and future, is covered without code of its own. Typed text is never kept: only its length (search boxes keep the
// query, it says what was looked for). Sent in small batches to POST /api/ux -> generated/ux/events-<yyyy-mm>.jsonl,
// on this laptop only. A lost batch is dropped quietly: the log must never get in the way.

const SID = Math.random().toString(36).slice(2, 10);   // one id per tab, to tell sessions apart
const queue = [];
const T0 = performance.now();
let view = { page: '', at: T0 };

const clip = (s, n = 80) => String(s ?? '').replace(/\s+/g, ' ').trim().slice(0, n);
const pageOf = (hash = location.hash) => (hash.slice(1).split('?')[0].split('/').filter(Boolean)[0] || 'batches');

// Where a thing happened: the open popup's name, else the page.
function where(el) {
  const dlg = el?.closest?.('dialog');
  return dlg ? `dialog:${dialogName(dlg)}` : view.page;
}

function dialogName(dlg) {
  const cls = [...dlg.classList].filter((c) => !['open', 'modal'].includes(c)).pop();   // the last class is the specific one ('variations note-dialog')
  const head = dlg.querySelector('h1, h2, h3, header strong, hgroup > *');
  return clip(dlg.id || cls || head?.textContent || 'popup', 40);
}

function label(el) {
  if (!el) return '';
  return clip(el.getAttribute('aria-label') || el.dataset.ux || el.textContent || el.title || el.value
    || el.getAttribute('href') || el.name || el.id || el.tagName.toLowerCase(), 60);
}

export function ux(ev, data = {}) {
  queue.push({ t: new Date().toISOString(), sid: SID, ev, page: view.page, ...data });
  if (queue.length >= 25) flush();
}

export function flush() {
  if (!queue.length) return;
  const events = queue.splice(0);
  fetch('/api/ux', { method: 'POST', keepalive: true,
    headers: { 'Content-Type': 'application/json', 'X-Taste-App': '1' }, body: JSON.stringify({ events }) })
    .catch(() => {});
}
setInterval(flush, 5000);
addEventListener('pagehide', flush);
document.addEventListener('visibilitychange', () => {
  ux(document.hidden ? 'hidden' : 'visible', { ms_on_page: Math.round(performance.now() - view.at) });
  if (document.hidden) flush();
});

// --------------------------------------------------------------- session and pages

view.page = pageOf();
ux('session', { w: innerWidth, h: innerHeight, dpr: devicePixelRatio, hash: location.hash });

function onView() {
  const now = performance.now();
  const from = view.page;
  const dwell = Math.round(now - view.at);
  view = { page: pageOf(), at: now };
  ux('view', { hash: clip(location.hash, 200), from, ms_on_prev: dwell });
}
addEventListener('hashchange', onView);

// --------------------------------------------------------------- clicks
// A click on something that acts (button, link, tab, checkbox…) is logged with its label and whether the keyboard
// fired it. A click on nothing clickable is a "dead click" (a sign something looked clickable and wasn't); three on
// the same spot within a second is a "rage click" (a sign of a slow or broken response).

// [data-ux]: a block whose click acts though it isn't a control, e.g. the large view's picture (zoom to real pixels);
// without it those clicks read as dead (19 Dec 2026: 37 "dead" clicks on the picture were zooms).
const ACTS = 'button, a[href], [role=button], [role=tab], [role=menuitem], summary, label, input, select, textarea, [onclick], [tabindex]:not([tabindex="-1"]), [data-ux]';
let rage = { el: null, n: 0, at: 0 };

document.addEventListener('click', (e) => {
  const target = e.target instanceof Element ? e.target : null;
  if (!target) return;
  const el = target.closest(ACTS);
  const now = performance.now();
  const spot = el || target;
  rage = rage.el === spot && now - rage.at < 1000 ? { el: spot, n: rage.n + 1, at: now } : { el: spot, n: 1, at: now };
  if (rage.n === 3) ux('rage', { label: label(spot), where: where(spot) });
  if (!el) {
    if (target instanceof HTMLDialogElement) return ux('backdrop', { where: where(target) });
    if (target === document.body || target.id === 'view' || target.childElementCount > 2) return;   // a click on empty space in a block is not a dead click
    return ux('dead', { tag: target.tagName.toLowerCase(), cls: clip(target.className?.baseVal ?? target.className, 40), label: label(target) });
  }
  if (['INPUT', 'TEXTAREA', 'SELECT', 'LABEL'].includes(el.tagName) && !['submit', 'button'].includes(el.type)) return;   // fields: see 'change'
  ux('click', { label: label(el), tag: el.tagName.toLowerCase(), where: where(el), key: e.detail === 0,
    ...(el.closest('dialog') && { in: dialogName(el.closest('dialog')) }) });
}, true);

// --------------------------------------------------------------- fields
// Choices keep their value; typed text keeps only its length (search boxes keep the query).

document.addEventListener('change', (e) => {
  const el = e.target;
  if (!(el instanceof HTMLElement) || !el.matches('input, select, textarea')) return;
  const name = clip(el.getAttribute('aria-label') || el.name || el.id || el.placeholder || el.closest('label')?.textContent, 60);
  const base = { field: name, where: where(el) };
  if (el.type === 'checkbox' || el.type === 'radio') return ux('choose', { ...base, value: el.type === 'radio' ? clip(el.value, 40) : el.checked });
  if (el.tagName === 'SELECT' || el.type === 'range' || el.type === 'number') return ux('choose', { ...base, value: clip(el.value, 40) });
  if (el.type === 'search' || /find|search/i.test(el.placeholder || '')) return ux('search', { ...base, query: clip(el.value, 80) });
  ux('type', { ...base, len: el.value.length });
}, true);

// --------------------------------------------------------------- keys
// Shortcuts only: keys pressed outside text fields, and Ctrl/Cmd + Enter anywhere. Never what is typed.

const typing = (el) => el instanceof HTMLElement && (el.isContentEditable || el.matches('input:not([type=checkbox]):not([type=radio]), textarea, select'));
document.addEventListener('keydown', (e) => {
  if (e.repeat || ['Shift', 'Control', 'Alt', 'Meta', 'Tab'].includes(e.key)) return;
  const combo = (e.ctrlKey || e.metaKey) && e.key === 'Enter';
  if (typing(e.target) && !combo && e.key !== 'Escape') return;
  if ((e.ctrlKey || e.metaKey || e.altKey) && !combo) return;
  ux('key', { key: combo ? 'Ctrl+Enter' : e.key.length === 1 ? e.key.toUpperCase() : e.key, where: where(document.activeElement) });
}, true);

// --------------------------------------------------------------- popups
// Opened, then closed: how long it stayed open, and how it ended (the last button pressed in it, Esc, or outside).

const opened = new WeakMap();
for (const fn of ['showModal', 'show']) {
  const orig = HTMLDialogElement.prototype[fn];
  HTMLDialogElement.prototype[fn] = function (...args) {
    if (!this.open) {
      opened.set(this, { at: performance.now(), last: '' });
      ux('open', { dialog: dialogName(this) });
    }
    return orig.apply(this, args);
  };
}
document.addEventListener('click', (e) => {
  const btn = e.target instanceof Element && e.target.closest('dialog button, dialog a[href]');
  const s = btn && opened.get(btn.closest('dialog'));
  if (s) s.last = label(btn);
}, true);
document.addEventListener('cancel', (e) => { const s = opened.get(e.target); if (s) s.last = 'Esc'; }, true);
document.addEventListener('close', (e) => {
  const s = e.target instanceof HTMLDialogElement && opened.get(e.target);
  if (!s) return;
  opened.delete(e.target);
  ux('close', { dialog: dialogName(e.target), ms_open: Math.round(performance.now() - s.at), by: s.last || 'outside' });
}, true);

// --------------------------------------------------------------- errors

addEventListener('error', (e) => ux('error', { msg: clip(e.message, 200), src: clip(`${e.filename || ''}:${e.lineno || ''}`, 120) }));
addEventListener('unhandledrejection', (e) => ux('error', { msg: clip(e.reason?.message || e.reason, 200) }));
