// Wallpapers (2 Jan 2027): every image of your wallpaper folders in one grid, read live, with the Gallery's thumbs.
// A rating is saved at once to its own file and counts for the closest style, so Overview and Distil see it.
// The folders are only read: nothing here moves, changes or removes an image.
//   #/wallpapers          the grid: new to taste and unrated first, then known and unrated, then rated
//   #/wallpapers/<id>     the same, with the large view open on one image
// The order is set when the page is read and does not change while you rate, so nothing jumps away.
import { api, allStyles } from './api.js';
import { h, plural, RATINGS, RATING_LABELS, ratingForKey, showError, isTyping, toast, fullscreenButton, toggleFullscreen, cornerMark, markBadge, styleLink } from './ui.js';

const thumb = (im) => `/wall/thumb/${im.id}?v=${im.v}`;
const full = (im) => `/wall/img/${im.id}?v=${im.v}`;
const href = (id) => '#/wallpapers' + (id ? '/' + id : '');

let all = [], sources = [], styleMap = {};
let source = '', rating = '';   // the filters, kept while the tab is open
let shown = [], grid, count, progress, dlg, index = 0, stepList = [], fit = true, pushed = false, timer, view, building;

export async function renderWallpapers(el, id) {
  view = el;
  if (!view.querySelector('.wall-page') && !(await load())) return;
  if (id) open(id);
  else if (dlg?.open) dlg.close();
}

async function load() {
  clearTimeout(timer);
  view.replaceChildren(h('p', { 'aria-busy': 'true' }, 'Looking in your wallpaper folders…'));
  document.title = 'Wallpapers · taste';
  let d;
  try {
    [d, styleMap] = await Promise.all([api('wallpapers'), allStyles()]);
  } catch (err) {
    view.replaceChildren(h('p', {}, 'Could not read the wallpaper folders.'));
    showError(err);
    return false;
  }
  ({ images: all, sources, building } = d);
  if (!sources.some((s) => s.name === source)) source = '';
  const lost = sources.filter((s) => !s.found);
  if (!all.length) {
    view.replaceChildren(h('div', { class: 'wall-page empty' }, h('h1', {}, 'No wallpapers yet'),
      h('p', { class: 'muted' }, !d.set_up ? 'No wallpaper folder is set up on this laptop. Ask Claude to add one.'
        : lost.length ? `Can't find ${lost.map((s) => s.name).join(' and ')}. Is Google Drive running?`
        : 'Your wallpaper folders hold no images.')));
    return true;
  }
  grid = h('div', { class: 'jgrid' });
  grid.style.setProperty('--row-h', '180px');   // a little denser than the Gallery: thousands to look through
  count = h('p', {});
  progress = h('p', { class: 'muted small', role: 'status' });
  view.replaceChildren(h('div', { class: 'wall-page' },
    h('hgroup', { class: 'page-head' }, h('h1', {}, 'Wallpapers'), count),
    lost.length > 0 && h('p', { class: 'notice' }, `Can't find ${lost.map((s) => s.name).join(' and ')}. Is Google Drive running?`),
    progress,
    filters(),
    grid));
  draw();
  drawProgress();
  return true;
}

// The first visit makes the small copies, a few minutes: say how far it is, then read the order again (by then each
// picture has been compared with what taste already knows).
function drawProgress() {
  clearTimeout(timer);
  progress.hidden = !building;
  if (!building) return;
  progress.textContent = `Making small copies: ${building.done} of ${building.total}. Pictures you open are made first; the order settles when all are done.`;
  timer = setTimeout(async () => {
    if (!progress.isConnected) return;
    try { ({ building } = await api('wallpaper/progress')); } catch { /* try again */ }
    if (!progress.isConnected) return;
    if (!building && !dlg?.open) {
      const y = window.scrollY;
      if (await load()) window.scrollTo(0, y);
      return;
    }
    drawProgress();
  }, 2000);
}

const matches = (im) => (!source || im.source === source) && (!rating || (rating === 'none' ? !im.rating : im.rating === rating));

function filters() {
  const seg = (label, options, now, set) => h('div', { role: 'group', class: 'rseg', 'aria-label': label },
    options.map(([v, text, n]) => h('button', { type: 'button', class: 'rseg-btn', 'aria-pressed': String(now() === v),
      onClick: (e) => {
        set(v);
        for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget));
        draw();
      } }, text, n != null && h('small', {}, ' ', n))));
  return h('div', { class: 'gallery-filters' },
    seg('Folder', [['', 'All', all.length], ...sources.map((s) => [s.name, s.name, s.count])], () => source, (v) => { source = v; }),
    seg('Rating', [['', 'All'], ['keep', 'Up'], ['no', 'Down'], ['none', 'Not rated']], () => rating, (v) => { rating = v; }));
}

function draw() {
  shown = all.filter(matches);
  count.textContent = shown.length === all.length ? plural(all.length, 'image') : `${shown.length} of ${plural(all.length, 'image')}`;
  grid.replaceChildren(shown.length
    ? h('div', { class: 'justified' }, shown.map(tile), h('span', { class: 'filler', 'aria-hidden': 'true' }))
    : h('p', { class: 'empty muted' }, 'No image matches these filters.'));
}

const label = (im) => `${im.known ? 'In taste' : 'New to taste'}, ${im.rating ? RATING_LABELS[im.rating].label : 'Not rated'}`;

function tile(im) {
  const r = im.w && im.h ? Math.min(3, Math.max(0.4, im.w / im.h)) : 1.6;   // not measured yet: a landscape guess
  const img = h('img', { src: thumb(im), alt: '', loading: 'lazy', decoding: 'async' });
  const b = h('button', {
    class: 'jtile', dataset: { id: im.id }, style: { flex: `${r} 1 calc(${r.toFixed(4)} * var(--row-h, 220px))`, aspectRatio: String(r) },
    'aria-label': `${im.source}, ${label(im)}`,
    onClick: () => { pushed = true; location.hash = href(im.id); },
  }, img, im.rating && h('span', { class: `mark ${im.rating} saved`, 'aria-hidden': 'true' }, RATING_LABELS[im.rating].glyph));
  img.addEventListener('error', () => { img.remove(); b.classList.add('no-picture'); b.append(h('span', {}, "Can't show this file")); });
  return b;
}

// ------------------------------------------------------------- the large view

function ensureDialog() {
  if (dlg) return;
  dlg = h('dialog', { class: 'viewer glarge wall-large', 'aria-label': 'Large view', tabindex: '-1' });
  window.addEventListener('keydown', (e) => { if (dlg.open) onKey(e); });
  dlg.addEventListener('close', () => {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    saveWhy();
    if (/^#\/wallpapers\/./.test(location.hash)) {   // closed here (Esc, the button): the address goes back to the grid
      if (pushed) history.back();
      else history.replaceState(null, '', href());
    }
    pushed = false;
    const last = stepList[index];
    if (last) grid?.querySelector(`[data-id="${last.id}"]`)?.focus();
  });
  dlg.addEventListener('click', (e) => { if (!e.ctrlKey && !e.metaKey && !e.shiftKey && e.target.closest('.panel a[href^="#/"]')) dlg.close(); });
  document.body.append(dlg);
}

export function closeWallpaperLarge() {
  if (dlg?.open) dlg.close();
}

function open(id) {
  let list = shown, i = shown.findIndex((im) => im.id === id);
  if (i < 0) { list = all; i = all.findIndex((im) => im.id === id); }   // hidden by the filters: step through every image
  if (i < 0) { history.replaceState(null, '', href()); return toast('That image is no longer in the folder.', { timeout: 3000 }); }
  stepList = list;
  index = i;
  ensureDialog();
  drawLarge();
  if (!dlg.open) dlg.showModal();
  dlg.focus();
}

function step(d) {
  const n = Math.max(0, Math.min(stepList.length - 1, index + d));
  if (n === index) return;
  saveWhy();
  index = n;
  history.replaceState(history.state, '', href(stepList[n].id));
  drawLarge();
}

let canvas, fitBtn, markBox, styleLine, mark, whyField, whyFor;

function toggleFit() {
  fit = !fit;
  canvas.className = `canvas ${fit ? 'fit' : 'actual'}`;
  fitBtn.setAttribute('aria-pressed', String(!fit));
}

function drawLarge() {
  const im = stepList[index];
  const pic = h('img', { src: full(im), alt: label(im) });
  canvas = h('div', { class: `canvas ${fit ? 'fit' : 'actual'}`, onClick: toggleFit, 'data-ux': 'Zoom picture', title: 'Click: real pixels, click again to fit (key 1)' }, pic);
  mark?.stop();
  mark = cornerMark(pic, canvas);
  whyFor = im;
  whyField = h('textarea', { rows: 2, maxlength: 300, 'aria-label': 'Why', placeholder: 'A few words why (optional)' });
  whyField.value = im.why || '';
  whyField.addEventListener('change', saveWhy);
  whyField.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' && !e.shiftKey) || e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); dlg.focus(); }
  });
  styleLine = h('p', { class: 'small muted wall-style' });
  dlg.replaceChildren(
    h('div', { class: 'stage' },
      h('div', { class: 'stage-bar' },
        h('button', { class: 'ghost', onClick: () => dlg.close() }, '← Wallpapers'),
        h('span', { class: 'muted' }, `${index + 1} of ${stepList.length}`),
        h('span', { class: 'spacer' }),
        fitBtn = h('button', { class: 'ghost zoom-btn', onClick: toggleFit, 'aria-pressed': String(!fit),
                               title: '1: real pixels (scroll to look around); press again to fit' }, '1 : 1'),
        fullscreenButton()),
      canvas,
      mark.el,
      h('button', { class: 'nav prev', 'aria-label': 'Previous image', onClick: () => step(-1), disabled: index === 0 }, '‹'),
      h('button', { class: 'nav next', 'aria-label': 'Next image', onClick: () => step(1), disabled: index === stepList.length - 1 }, '›')),
    h('aside', { class: 'panel', 'aria-label': 'Details and rating' },
      h('header', { class: 'panel-head' }, h('h2', {}, im.source), h('span', { class: 'kind' }, im.known ? 'In taste' : 'New to taste')),
      markBox = h('section', { class: 'mark-box' }),
      h('section', {}, whyField),
      styleLine,
      h('p', { class: 'small muted wall-file' }, im.name, im.w ? ` · ${im.w} × ${im.h}` : ''),
      h('footer', { class: 'keys muted small' },
        h('kbd', {}, '←'), h('kbd', {}, '→'), ' move  ', h('kbd', {}, 'U'), h('kbd', {}, 'D'), ' up / down  ',
        h('kbd', {}, 'Enter'), ' why  ', h('kbd', {}, '1'), ' real pixels  ', h('kbd', {}, 'F'), ' full screen  ', h('kbd', {}, 'Esc'), ' close')));
  drawMarks(im);
  drawStyle(im);
  for (const n of [stepList[index - 1], stepList[index + 1]]) if (n) new Image().src = full(n);
}

function drawMarks(im) {
  const had = markBox.contains(document.activeElement) && document.activeElement.dataset.rating;
  markBox.replaceChildren(h('div', { role: 'group', class: 'marks', 'aria-label': 'Mark' },
    Object.entries(RATINGS).map(([key, m]) => h('button', { type: 'button', class: `mark-btn ${key}`, dataset: { rating: key },
      'aria-pressed': String(im.rating === key), onClick: () => toggle(im, key) },
    h('span', { 'aria-hidden': 'true' }, m.glyph), ' ', m.label, ' ', h('kbd', {}, m.key.toUpperCase())))));
  if (had) markBox.querySelector(`[data-rating="${had}"]`)?.focus();
  mark.set(markBadge({ draft: im }));
}

// Which style a rating counts for: a guess by colour and layout, said as one.
function drawStyle(im) {
  const line = styleLine;
  const say = (key) => line.replaceChildren(...(key ? ['A rating counts for ', styleLink(key, styleMap), ', the closest style by colour and layout.']
    : ['No style is close enough to count a rating for yet.']));
  if (im.style) return say(im.style);
  api(`wallpaper/style/${im.id}`).then(({ style }) => { im.style = style; if (line === styleLine) say(style); }).catch(() => {});
}

function redrawTile(im) {
  const old = grid?.querySelector(`[data-id="${im.id}"]`);
  if (old) old.replaceWith(tile(im));
}

// Optimistic, as in the Gallery: the screen changes at once, and goes back with a message if the save fails.
const queues = new Map();   // one save at a time per image, in order
function send(im) {
  const body = { id: im.id, rating: im.rating, why: im.why || '' };
  const next = (queues.get(im.id) || Promise.resolve()).then(() => api('wallpaper/mark', { method: 'PUT', body }));
  queues.set(im.id, next.catch(() => {}));
  return next.then((res) => { im.style = res.style; });
}

function shows(im) {
  redrawTile(im);
  if (dlg?.open && stepList[index] === im) { drawMarks(im); drawStyle(im); }
}

// The same thumb again takes it back.
function toggle(im, key) {
  const before = { rating: im.rating, why: im.why };
  if (whyFor === im) im.why = whyField.value.trim();
  im.rating = im.rating === key ? null : key;
  shows(im);
  send(im).then(() => shows(im)).catch((err) => { Object.assign(im, before); shows(im); showError(err); });
}

// The why is saved when you leave its field or the image; without a thumb it waits on the page.
function saveWhy() {
  const im = whyFor;
  if (!im || !whyField) return;
  const why = whyField.value.trim();
  if (why === (im.why || '')) return;
  im.why = why;
  if (im.rating) send(im).catch(showError);
}

function onKey(e) {
  if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e)) return;
  const im = stepList[index];
  const r = ratingForKey(e.key);
  if (r) { e.preventDefault(); toggle(im, r); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
  else if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
  else if (e.key === 'Enter' && (e.target === dlg || e.target === document.body)) { e.preventDefault(); whyField.focus(); }
  else if (e.key === '1') toggleFit();
  else if (e.key.toLowerCase() === 'f') toggleFullscreen();
}
