// Styles: every style on one page, with an on / off switch, its runs and how well it does (👍 rate).
//   #/styles            the list
//   #/styles/<style>    one style's own page (stylepage.js, 31 Dec 2026); Back returns to the same spot in the list
// Off = the style file moves to taste/styles/archived/ (scripts/app.py set_archived): New run, Suggestions and the
// style guesses stop offering it; its images stay in the Gallery. Switching acts at once and says Undo.
// "New style from images…" opens the dialog of newstyle.js (24 Nov 2026).
import { api, refreshStyles } from './api.js';
import { h, shortDate, plural, thumbUrl, toast, showError } from './ui.js';
import { openNewStyle } from './newstyle.js';
import { renderStyle } from './stylepage.js';

let filter = '';
let lastRows = null;       // the list as last read: Back from a style draws it at once, then reads it again
let listY = 0;             // where the list was scrolled when a style was opened
let archivedOpen = false;
let reads = 0;             // the newest read of the list wins: an older one that lands late is dropped
const moving = new Map();  // style -> on, for switches on their way: a read that lands meanwhile must not draw them back
const enc = encodeURIComponent;
export const MIN_N = 5;   // under this many rated images the 👍 rate is a hint, not a result: shown greyed

export const pct = (r) => `${Math.round(r * 100)} %`;

// "73 % of 11": the rate always comes with n, greyed when n is small
export function rateText(d) {
  if (!d || !d.n) return h('span', { class: 'muted' }, '–');
  return h('span', { class: d.n < MIN_N ? 'rate faint' : 'rate', title: `${d.up} 👍 · ${d.down} 👎${d.n < MIN_N ? ` (under ${MIN_N} rated: only a hint)` : ''}` },
    `👍 ${pct(d.rate)}`, ' ', h('small', { class: 'muted' }, `n ${d.n}`));
}

// Small trend of the 👍 rate over the last batches that were rated (decoration: the number beside it says it)
function spark(values) {
  const v = values.filter((x) => x != null);
  if (v.length < 2) return h('span', { class: 'muted small' }, v.length ? '1 batch' : '');
  const W = 64, H = 18, step = W / (v.length - 1);
  const pts = v.map((x, i) => `${(i * step).toFixed(1)},${(H - 2 - x * (H - 4)).toFixed(1)}`).join(' ');
  return h('span', { class: 'spark', role: 'img', 'aria-label': `👍 rate over the last ${plural(v.length, 'rated batch', 'rated batches')}: ${v.map(pct).join(', ')}` },
    svg('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, 'aria-hidden': 'true' },
      svg('polyline', { points: pts, fill: 'none', stroke: 'var(--keep)', 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' })));
}

function svg(tag, attrs = {}, ...kids) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  el.append(...kids.flat().filter(Boolean));
  return el;
}

// The style whose page is open, from the address, or ''
export const styleOnScreen = () => (document.body.dataset.page === 'styles' && decodeURIComponent(location.hash.split('?')[0].split('/')[2] || '')) || '';
// After a change: draw what is on screen again, the list or a style's page, in place.
export function redraw(more = {}) {
  if (document.body.dataset.page !== 'styles') return;
  const view = document.getElementById('view'), key = styleOnScreen();
  if (key) renderStyle(view, key, { quiet: true, ...more });
  else renderStyles(view);
}

export async function renderStyles(view, focus) {
  if (focus) return renderStyle(view, focus);
  if (!view.querySelector('.styles-page')) {   // coming from another page
    if (lastRows) drawList(view, lastRows);
    else view.replaceChildren(h('p', { 'aria-busy': 'true' }, 'Loading the styles…'));
    window.scrollTo(0, listY);
    listY = 0;
  }
  const mine = ++reads;
  const stale = () => mine !== reads || document.body.dataset.page !== 'styles' || styleOnScreen();
  let rows;
  try {
    ({ styles: rows } = await api('styles/overview'));
  } catch (err) {
    if (stale()) return;
    view.replaceChildren(h('p', {}, 'Could not load the styles.'));
    return showError(err);
  }
  if (stale()) return;
  lastRows = rows;
  drawList(view, rows);
}

function drawList(view, rows) {
  rows = rows.map((r) => (moving.has(r.key) ? { ...r, on: moving.get(r.key) } : r));
  document.title = 'Styles · taste';
  const on = rows.filter((r) => r.on).sort((a, b) => (b.last || '').localeCompare(a.last || '') || a.name.localeCompare(b.name));
  const off = rows.filter((r) => !r.on).sort((a, b) => a.name.localeCompare(b.name));
  const list = h('div', { class: 'style-list' });
  const archived = h('details', { class: 'archived-box', open: archivedOpen });
  archived.addEventListener('toggle', () => { archivedOpen = archived.open; });
  const draw = () => {
    const q = filter.trim().toLowerCase();
    const keep = (r) => !q || r.name.toLowerCase().includes(q) || r.key.includes(q);
    const a = on.filter(keep), b = off.filter(keep);
    list.replaceChildren(...(a.length ? [columnHeads(), ...a.map(rowFor)] : [h('p', { class: 'muted' }, q ? 'No style matches.' : 'No style is on.')]));
    archived.hidden = !off.length;
    archived.open = archived.open || (q && b.length > 0);
    archived.replaceChildren(h('summary', {}, `Archived (${off.length})`),
      h('p', { class: 'muted small' }, 'Switched off: not offered in New run, suggestions or guesses. Their images stay in the Gallery.'),
      ...b.map(rowFor));
  };

  view.replaceChildren(h('div', { class: 'styles-page' },
    h('div', { class: 'page-head' },
      h('hgroup', {}, h('h1', {}, 'Styles'),
        h('p', {}, `${on.length} on${off.length ? ` · ${off.length} archived` : ''}. Switch a style off to stop using it; its history stays here.`)),
      h('div', { class: 'head-actions' },
        h('input', { type: 'search', class: 'find', placeholder: 'Find a style', value: filter, 'aria-label': 'Find a style',
          onInput: (e) => { filter = e.target.value; draw(); } }),
        h('button', { class: 'new-style-btn', onClick: () => openNewStyle({
          onCreated: (key) => { const to = key ? '#/styles/' + enc(key) : '#/styles'; if (location.hash === to) redraw(); else location.hash = to; } }) }, 'New style from images…'))),
    list, archived));
  draw();
}

// What each column of numbers is (31 Dec 2026): a star and a bare count said nothing on their own
function columnHeads() {
  return h('div', { class: 'style-line style-heads' }, h('span'), h('span'), h('span'), h('span'),
    h('span', { class: 'cell c-images' }, 'Images'), h('span', { class: 'cell c-rate' }, '👍 rate'),
    h('span', { class: 'cell c-kept', title: 'Images rated Up: up to 2 go along with each new image' }, '★ Examples'),
    h('span', { class: 'cell c-last' }, 'Last run'), h('span', { class: 'cell c-trend', title: 'The 👍 rate over the last rated batches' }, 'Trend'));
}

function rowFor(r) {
  const open = { href: '#/styles/' + enc(r.key), onClick: () => { listY = window.scrollY; } };
  return h('section', { class: `style-row${r.on ? '' : ' is-off'}`, id: 'row-' + r.key },
    h('div', { class: 'style-line' },
      h('span', { class: 'mini-swatch', 'aria-hidden': 'true' }, r.palette.slice(0, 4).map((c) => h('i', { style: { background: c } }))),
      h('a', { class: 'style-name', ...open }, r.name),
      // the newest images, to know the style at a glance; the name beside them is the link a keyboard reaches
      h('a', { class: 'style-thumbs', tabindex: '-1', 'aria-hidden': 'true', ...open },
        (r.thumbs || []).map((t) => h('img', { src: thumbUrl(t.batch, t.file, t.mtime), alt: '', loading: 'lazy', decoding: 'async' }))),
      switchFor(r, redraw),
      h('span', { class: 'cell c-images', title: `${plural(r.batches, 'batch', 'batches')}` }, r.images),
      h('span', { class: 'cell c-rate' }, rateText(r)),
      h('span', { class: 'cell c-kept', title: 'Examples' }, r.kept ? `★ ${r.kept}` : h('span', { class: 'muted' }, '☆ 0')),
      h('span', { class: 'cell c-last muted small' }, r.last ? shortDate(r.last.slice(0, 10)) : 'never run'),
      h('span', { class: 'cell c-trend' }, spark(r.spark))));
}

// The On / Off switch of a row, and of a style's page. whyId: the page says why it is locked in words, so the switch
// stays reachable by keyboard and points at them.
export function switchFor(r, redo, { whyId } = {}) {
  const blocked = !!(r.on && r.busy);
  const label = r.on ? 'On' : 'Off';
  return h('button', { type: 'button', role: 'switch', class: 'switch', 'aria-checked': String(r.on),
    'aria-label': `${r.name}: ${label}${blocked ? ', locked while in use' : ''}`, disabled: blocked && !whyId, 'aria-disabled': blocked && whyId ? 'true' : null, 'aria-describedby': blocked && whyId,
    title: blocked ? `On. Locked while in use: ${r.busy}` : r.on ? 'Switch off (archive)' : 'Switch back on',
    onClick: (e) => { if (!blocked) flip(r, e.currentTarget, redo); } },
  h('i', { 'aria-hidden': 'true' }), h('span', { class: 'switch-word' }, label), blocked && lock());
}

const lock = () => svg('svg', { viewBox: '0 0 16 16', width: 13, height: 13, class: 'lock', 'aria-hidden': 'true', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6 },
  svg('rect', { x: 3, y: 7, width: 10, height: 7, rx: 1.5 }), svg('path', { d: 'M5 7V5a3 3 0 0 1 6 0v2' }));

export async function flip(r, btn, redo) {
  if (moving.has(r.key)) return;
  const to = !r.on;
  moving.set(r.key, to);
  // Moves at the click (24 Dec 2026): reading the list again takes about a second, and until then it looked dead
  const word = to ? 'On' : 'Off';
  btn.setAttribute('aria-checked', String(to));
  btn.setAttribute('aria-label', `${r.name}: ${word}`);
  btn.querySelector('.switch-word').textContent = word;
  btn.closest('.style-row')?.classList.toggle('is-off', !to);
  const known = (on) => { const row = lastRows?.find((x) => x.key === r.key); if (row) row.on = on; };
  try {
    await api('styles/switch', { method: 'POST', body: { style: r.key, on: to } });
    r.on = to;   // a second click before the list is read again switches it back
    known(to);
    await refreshStyles();
    toast(!to ? `${r.name} is off: New run, suggestions and guesses no longer offer it.` : `${r.name} is back on.`, {
      action: 'Undo', timeout: 8000,
      onAction: async () => {
        try { await api('styles/switch', { method: 'POST', body: { style: r.key, on: !to } }); known(!to); await refreshStyles(); } catch (err) { showError(err); }
        redo();
      } });
  } catch (err) { showError(err); }
  moving.delete(r.key);
  redo();
}
