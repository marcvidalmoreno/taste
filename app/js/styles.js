// Styles: every style on one page, with an on / off switch, its runs and how well it does (👍 rate).
//   #/styles            the list
//   #/styles/<style>    the same page with that style's history open under its row (one at a time, linkable)
// Off = the style file moves to taste/styles/archived/ (scripts/app.py set_archived): New run, Suggestions and the
// style guesses stop offering it; its images stay in the Gallery. Switching acts at once and says Undo.
// "New style from images…" opens the same dialog as on the Taste page (newstyle.js; 24 Nov 2026).
import { api, refreshStyles } from './api.js';
import { h, batchHref, shortDate, plural, toast, showError } from './ui.js';
import { galleryHref } from './gallery.js';
import { openNewStyle } from './newstyle.js';
import { FIELDS, diffValue, undoEdit } from './styleedit.js';
import { openFork } from './forkstyle.js';

let filter = '';
let reads = 0;             // the newest read of the list wins: an older one that lands late is dropped
const moving = new Map();  // style -> on, for switches on their way: a read that lands meanwhile must not draw them back
const enc = encodeURIComponent;
const MIN_N = 5;   // under this many rated images the 👍 rate is a hint, not a result: shown greyed

const pct = (r) => `${Math.round(r * 100)} %`;

// "73 % of 11": the rate always comes with n, greyed when n is small
function rateText(d) {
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

export async function renderStyles(view, focus) {
  if (!view.querySelector('.styles-page')) view.replaceChildren(h('p', { 'aria-busy': 'true' }, 'Loading the styles…'));
  const mine = ++reads;
  const stale = () => mine !== reads || document.body.dataset.page !== 'styles';
  let rows;
  try {
    ({ styles: rows } = await api('styles/overview'));
  } catch (err) {
    if (stale()) return;
    view.replaceChildren(h('p', {}, 'Could not load the styles.'));
    return showError(err);
  }
  if (stale()) return;
  rows = rows.map((r) => (moving.has(r.key) ? { ...r, on: moving.get(r.key) } : r));
  document.title = 'Styles · taste';
  const on = rows.filter((r) => r.on).sort((a, b) => (b.last || '').localeCompare(a.last || '') || a.name.localeCompare(b.name));
  const off = rows.filter((r) => !r.on).sort((a, b) => a.name.localeCompare(b.name));
  const list = h('div', { class: 'style-list' });
  const archived = h('details', { class: 'archived-box' });
  const draw = () => {
    const q = filter.trim().toLowerCase();
    const keep = (r) => !q || r.name.toLowerCase().includes(q) || r.key.includes(q);
    const a = on.filter(keep), b = off.filter(keep);
    list.replaceChildren(...(a.length ? a.map((r) => rowFor(r, focus, redo)) : [h('p', { class: 'muted' }, q ? 'No style matches.' : 'No style is on.')]));
    archived.hidden = !off.length;
    archived.open = archived.open || (q && b.length > 0) || off.some((r) => r.key === focus);
    archived.replaceChildren(h('summary', {}, `Archived (${off.length})`),
      h('p', { class: 'muted small' }, 'Switched off: not offered in New run, suggestions or guesses. Their images stay in the Gallery.'),
      ...b.map((r) => rowFor(r, focus, redo)));
  };
  const redo = () => renderStyles(document.getElementById('view'), parseFocus());

  view.replaceChildren(h('div', { class: 'styles-page' },
    h('div', { class: 'page-head' },
      h('hgroup', {}, h('h1', {}, 'Styles'),
        h('p', {}, `${on.length} on${off.length ? ` · ${off.length} archived` : ''}. Switch a style off to stop using it; its history stays here.`)),
      h('div', { class: 'head-actions' },
        h('input', { type: 'search', class: 'find', placeholder: 'Find a style', value: filter, 'aria-label': 'Find a style',
          onInput: (e) => { filter = e.target.value; draw(); } }),
        h('button', { class: 'secondary outline small-btn', onClick: () => openNewStyle({
          onCreated: (key) => { if (key) location.hash = '#/styles/' + enc(key); else redo(); } }) }, 'New style from images…'))),
    list, archived));
  draw();
  const open = view.querySelector('.style-row.is-open');
  if (open) open.scrollIntoView({ block: 'nearest' });
}

const parseFocus = () => decodeURIComponent((location.hash.split('?')[0].split('/')[2]) || '') || undefined;

function rowFor(r, focus, redo) {
  const open = focus === r.key;
  const panel = h('div', { class: 'history', 'aria-live': 'polite' });
  const row = h('section', { class: `style-row${open ? ' is-open' : ''}${r.on ? '' : ' is-off'}`, id: 'row-' + r.key },
    h('div', { class: 'style-line' },
      h('span', { class: 'mini-swatch', 'aria-hidden': 'true' }, r.palette.slice(0, 4).map((c) => h('i', { style: { background: c } }))),
      h('a', { class: 'style-name', href: open ? '#/styles' : '#/styles/' + enc(r.key), 'aria-expanded': String(open),
               title: open ? 'Close its history' : 'Open its history' }, r.name),
      switchFor(r, redo),
      h('span', { class: 'cell', title: `${plural(r.batches, 'batch', 'batches')}` }, plural(r.images, 'image')),
      h('span', { class: 'cell' }, rateText(r)),
      h('span', { class: 'cell', title: 'Examples' }, r.kept ? `★ ${r.kept}` : h('span', { class: 'muted' }, '☆ 0')),
      h('span', { class: 'cell muted small' }, r.last ? `last run ${shortDate(r.last.slice(0, 10))}` : 'never run'),
      h('span', { class: 'cell' }, spark(r.spark))),
    open && panel);
  if (open) loadHistory(r.key, panel);
  return row;
}

function switchFor(r, redo) {
  const blocked = r.on && r.busy;
  const label = r.on ? 'On' : 'Off';
  return h('button', { type: 'button', role: 'switch', class: 'switch', 'aria-checked': String(r.on),
    'aria-label': `${r.name}: ${label}${blocked ? ', locked while in use' : ''}`, disabled: blocked ? true : null,
    title: blocked ? `On. Locked while in use: ${r.busy}` : r.on ? 'Switch off (archive)' : 'Switch back on',
    onClick: async (e) => {
      if (moving.has(r.key)) return;
      const to = !r.on;
      moving.set(r.key, to);
      // Moves at the click (24 Dec 2026): reading the list again takes about a second, and until then it looked dead
      const btn = e.currentTarget, word = to ? 'On' : 'Off';
      btn.setAttribute('aria-checked', String(to));
      btn.setAttribute('aria-label', `${r.name}: ${word}`);
      btn.querySelector('.switch-word').textContent = word;
      btn.closest('.style-row')?.classList.toggle('is-off', !to);
      try {
        await api('styles/switch', { method: 'POST', body: { style: r.key, on: to } });
        r.on = to;   // a second click before the list is read again switches it back
        await refreshStyles();
        toast(!to ? `${r.name} is off: New run, suggestions and guesses no longer offer it.` : `${r.name} is back on.`, {
          action: 'Undo', timeout: 8000,
          onAction: async () => {
            try { await api('styles/switch', { method: 'POST', body: { style: r.key, on: !to } }); await refreshStyles(); } catch (err) { showError(err); }
            redo();
          } });
      } catch (err) { showError(err); }
      moving.delete(r.key);
      redo();
    } }, h('i', { 'aria-hidden': 'true' }), h('span', { class: 'switch-word' }, label), blocked && h('span', { class: 'lock', 'aria-hidden': 'true' }, '🔒'));
}

// ---- history panel

const KIND = { created: 'Created', fork: 'Forked from', 'fork-out': 'Forked into', merge: 'Made from', 'merge-out': 'Merged into', commit: 'Committed', edit: 'Edited in the app', distil: 'Distil applied', restore: 'Restored', pictures: 'Fed pictures', off: 'Switched off', on: 'Switched on' };
const ofText = (e) => (e.of ? ` ${e.of}${e.of_version ? ', ' + shortDate(e.of_version.slice(0, 10)) : ''}` : '');
const when = (at) => `${shortDate(at.slice(0, 10))} ${at.slice(11)}`;

// "Style page A" (18 Dec 2026): the style reads like a document with a version history. On top the recipe (as it is
// now, or as it was in the version being looked at), the palette and the reference images; under it the Evolution
// rows, each with View · Restore · Fork from here. Looking at a version changes nothing. Restore is a new logged step
// with Undo; Fork from here opens the Fork dialog filled with that version's words.
async function loadHistory(key, box, viewing = null) {
  if (!box.querySelector('.style-doc')) box.replaceChildren(h('p', { 'aria-busy': 'true', class: 'small' }, 'Reading its history…'));
  let d;
  try { d = await api('styles/history/' + enc(key)); } catch (err) { box.replaceChildren(h('p', {}, 'Could not read the history.')); return showError(err); }
  const t = d.total;
  const reload = (id = null) => loadHistory(key, box, id);
  const seen = d.events.find((e) => e.id === viewing && e.version);
  const doc = h('div', { class: 'style-doc' });
  const drawDoc = (ev) => doc.replaceChildren(...docBlock(d, ev, act).filter(Boolean));
  const act = {
    view: (e) => { drawDoc(e); doc.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); box.querySelectorAll('[data-view]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.view === e.id))); },
    back: () => { drawDoc(null); box.querySelectorAll('[data-view]').forEach((b) => b.setAttribute('aria-pressed', 'false')); },
    restore: async (e) => {
      try {
        const rec = await api('style/restore', { method: 'POST', body: { style: key, id: e.id } });
        await refreshStyles();
        toast(`${d.name} is back to the ${when(e.at)} version: the next images use it.`, { action: 'Undo', timeout: 12000, onAction: () => undoEdit(rec, () => reload()) });
        reload();
      } catch (err) { showError(err); }
    },
    fork: (e) => openFork({ style: key, version: { at: e.at, label: when(e.at), recipe: recipeOf(d, e.version.recipe) } }),
  };
  box.replaceChildren(
    h('p', { class: 'small history-top' }, h('span', {}, `${plural(t.images, 'image')} · `), rateText(t), h('span', {}, t.kept ? ` · ★ ${plural(t.kept, 'example')}` : ''), ' · ',
      h('a', { href: '#/taste/' + enc(key) }, 'Its card in Taste'), ' · ', h('a', { href: galleryHref({ style: key }) }, 'Its images in the Gallery')),
    doc,
    h('div', { class: 'history-cols' },
      h('div', {}, h('h3', {}, 'Evolution'), timeline(d, act), versionsNote(d)),
      h('div', {}, h('h3', {}, '👍 rate per batch'), chart(d), runsList(d))));
  drawDoc(seen || null);
}

// The recipe a Fork needs: every editable field, null when the version did not have it (the fork drops it too)
const recipeOf = (d, recipe) => Object.fromEntries(Object.keys(FIELDS).filter((k) => k in recipe || k in d.recipe).map((k) => [k, k in recipe ? recipe[k] : null]));
const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

function docBlock(d, ev, act) {
  const v = ev && ev.version;
  const recipe = v ? v.recipe : d.recipe;
  const facts = Object.entries(FIELDS).filter(([k]) => k in recipe || (v && k in d.recipe)).map(([k, label]) => {
    const val = recipe[k];
    const changed = v && v.changed.includes(k);
    const differs = v && !same(val, d.recipe[k]);
    const body = val == null || (Array.isArray(val) && !val.length) ? h('span', { class: 'muted' }, 'not in this version')
      : changed ? diffValue(v.prev[k], val)
      : Array.isArray(val) ? h('ul', { class: 'plain' }, val.map((x) => h('li', {}, x))) : h('span', {}, val);
    return [h('dt', {}, label, changed && h('span', { class: 'tag' }, 'changed here'), !changed && differs && h('span', { class: 'tag quiet' }, 'not as now')), h('dd', {}, body)];
  });
  const refs = d.refs || [];
  return [
    ev && h('div', { class: 'viewing', role: 'status' },
      h('strong', {}, `Looking at ${when(ev.at)} – nothing changed yet`),
      h('span', { class: 'muted small' }, v.current ? 'This is the current recipe.' : ' Words marked "changed here" are what that step changed.'),
      h('span', { class: 'spacer' }),
      !v.current && d.on && h('button', { type: 'button', class: 'small-btn', onClick: () => act.restore(ev) }, 'Restore this version'),
      h('button', { type: 'button', class: 'secondary outline small-btn', onClick: () => act.back() }, 'Back to now')),
    h('div', { class: 'doc-top' },
      h('div', { class: 'doc-palette' }, h('h3', {}, 'Palette'),
        ((v && v.recipe.palette) || d.palette || []).length ? h('div', { class: 'swatches ns-palette', role: 'list' }, ((v && v.recipe.palette) || d.palette).map((c) => h('span', { role: 'listitem', title: c }, h('i', { style: { background: c } }), h('code', {}, c))))
          : h('p', { class: 'muted small' }, 'No palette on record.')),
      refs.length > 0 && h('div', { class: 'doc-refs' }, h('h3', {}, `Made from ${plural(refs.length, 'reference image')}`),
        h('div', { class: 'ref-strip' }, refs.map((u, i) => h('a', { href: u, target: '_blank', rel: 'noopener', title: `Reference image ${i + 1}` },
          h('img', { src: u, alt: `Reference image ${i + 1}` })))))),
    h('h3', {}, ev ? 'Recipe at that version' : 'Recipe now'),
    facts.length ? h('dl', { class: 'facts-mini doc-recipe' }, facts) : h('p', { class: 'muted small' }, 'No recipe fields on record.'),
  ];
}

function versionsNote(d) {
  const any = d.events.some((e) => e.version);
  return h('p', { class: 'muted small versions-note' }, any ? '' : 'No recorded versions. ',
    'Versions are the changes made in the app (since 23 Nov 2026). Edits made by hand are not versions.');
}

function timeline(d, act) {
  if (!d.events.length) return h('p', { class: 'muted small' }, 'No recorded changes.');
  const seg = (s) => (s && s.images ? [rateText(s), h('small', { class: 'muted' }, ` · ${plural(s.images, 'image')}`)] : h('span', { class: 'muted' }, 'no images'));
  const locked = d.on ? '' : 'Switch the style on in the list first';
  return h('ol', { class: 'timeline' }, d.events.map((e, i) => h('li', { class: e.undone ? 'is-undone' : '' },
    h('span', { class: 'ev-num', title: 'Marked on the chart with this number' }, i + 1),
    h('div', {}, h('div', {}, h('strong', {}, e.kind === 'pictures' ? `Fed ${plural(e.fed_n || 0, 'picture')}` : KIND[e.kind] || e.kind, ofText(e)), ' ', h('span', { class: 'muted small' }, `${when(e.at)}${e.undone ? ' · undone' : ''}${e.version && e.version.current ? ' · current' : ''}`)),
      e.title && h('div', { class: 'small' }, e.title),
      e.fed?.length > 0 && h('div', { class: 'ref-strip fed-strip', 'aria-label': 'The pictures it was fed' }, e.fed.map((u, i) => h('a', { href: u, target: '_blank', rel: 'noopener', title: `Picture ${i + 1}` }, h('img', { src: u, alt: `Fed picture ${i + 1}`, loading: 'lazy' })))),
      e.detail && h('div', { class: 'small muted' }, e.detail),
      e.before && h('div', { class: 'small ba' }, h('span', { class: 'muted' }, 'Before '), seg(e.before), h('span', { class: 'muted' }, '  →  After '), seg(e.after)),
      e.version && h('div', { class: 'ver-actions' },
        h('button', { type: 'button', class: 'ghost small', 'data-view': e.id, 'aria-pressed': 'false', title: 'Read the recipe as it was: nothing changes',
          onClick: () => act.view(e) }, 'View'),
        !e.version.current && h('button', { type: 'button', class: 'ghost small', disabled: d.on ? null : true, title: locked || 'Make this the current recipe, as a new step you can undo',
          onClick: () => act.restore(e) }, 'Restore'),
        h('button', { type: 'button', class: 'ghost small', disabled: d.on ? null : true, title: locked || 'A new style that starts from this version',
          onClick: () => act.fork(e) }, 'Fork from here'))))));
}

// One series, one hue: the 👍 rate of each batch (rated images only). Events are dashed vertical lines with their
// number from the Evolution list. Hover or focus a dot for the counts; the runs list below holds the same numbers.
function chart(d) {
  const bs = d.batches;
  if (!bs.some((b) => b.n)) return h('p', { class: 'muted small' }, 'No rated images yet: the chart needs 👍 and 👎.');
  const W = 560, H = 170, L = 34, R = 10, T = 20, B = 22, N = bs.length;
  const x = (pos) => L + ((pos + 0.5) / N) * (W - L - R);
  const y = (v) => T + (1 - v) * (H - T - B);
  const g = [0, 0.5, 1].map((v) => svg('g', {},
    svg('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: 'var(--line)', 'stroke-width': 1 }),
    svg('text', { x: L - 6, y: y(v) + 4, 'text-anchor': 'end', fill: 'var(--pico-muted-color)', 'font-size': 10 }, `${v * 100}%`)));
  const seen = bs.map((b, i) => (b.n ? [x(i), y(b.rate)] : null));
  const path = seen.filter(Boolean).map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('');
  const evs = d.events.map((e, i) => {
    if (e.undone) return null;
    const ex = x(e.index - 0.5);
    return svg('g', {}, svg('title', {}, `${i + 1}. ${KIND[e.kind] || e.kind}${ofText(e)}, ${when(e.at)}`),
      svg('line', { x1: ex, x2: ex, y1: 15, y2: H - B, stroke: 'var(--pico-muted-color)', 'stroke-width': 1, 'stroke-dasharray': '3 3' }),
      svg('text', { x: ex, y: 11, 'text-anchor': 'middle', fill: 'var(--text)', 'font-size': 10, 'font-weight': 600 }, String(i + 1)));
  });
  const dots = bs.map((b, i) => b.n && svg('circle', { cx: x(i), cy: y(b.rate), r: 4.5, fill: 'var(--keep)', stroke: 'var(--surface)', 'stroke-width': 2,
    opacity: b.n < MIN_N ? 0.55 : 1, tabindex: 0,
    'aria-label': `${shortDate(b.date)}: ${b.up} 👍 of ${b.n} rated, ${pct(b.rate)}` },
    svg('title', {}, `${shortDate(b.date)} · ${b.batch}: ${b.up} 👍 of ${b.n} rated (${pct(b.rate)}), ${plural(b.images, 'image')}`)));
  return h('figure', { class: 'hist-chart' },
    svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `👍 rate per batch for ${d.name}, with the numbered events. The runs below hold the same numbers.` },
      g, evs, svg('path', { d: path, fill: 'none', stroke: 'var(--keep)', 'stroke-width': 2, 'stroke-linejoin': 'round' }), dots,
      svg('text', { x: L, y: H - 8, fill: 'var(--pico-muted-color)', 'font-size': 10 }, shortDate(bs[0].date)),
      ),
    h('figcaption', { class: 'muted small' }, 'Fainter dots: under 5 rated images. Dashed lines: the numbered events.'));
}

function runsList(d) {
  if (!d.batches.length) return h('p', { class: 'muted small' }, 'No runs yet.');
  const rows = [...d.batches].reverse();
  return h('details', { class: 'runs-list', open: rows.length <= 12 ? true : null },
    h('summary', {}, `Runs (${rows.length})`),
    h('table', {}, h('thead', {}, h('tr', {}, ['Batch', 'Date', 'Images', '👍', '👎', '★'].map((t) => h('th', {}, t)))),
      h('tbody', {}, rows.map((b) => h('tr', {},
        h('td', {}, h('a', { href: batchHref(b.batch) }, b.batch.replace(/^\d{4}-\d\d-\d\d-/, '').replace(/-/g, ' '))),
        h('td', {}, shortDate(b.date)), h('td', {}, b.images), h('td', {}, b.up), h('td', {}, b.down), h('td', {}, b.kept || ''))))));
}
