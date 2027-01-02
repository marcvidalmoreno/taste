// Batches view: every folder in generated/codex/, newest first, grouped by day, with what is left to rate.
// On top, "Now and next": the run being made and the queue, so a run started anywhere is never out of sight.
import { api } from './api.js';
import { remixPictureButton } from './remix.js';
import { job, onJob, KIND, nowAndNext, keepFocus, resumeAll } from './job.js';
import { COST, imageNote, MODELS, setModel, tryModel, tryPicker, isLocalOnly } from './cost.js';
import { h, thumbUrl, batchHref, blockedHref, batchTitle, shortDate, plural, showError, toast } from './ui.js';
import { editableTitle } from './titles.js';

// Filters live for the session: coming back from a batch finds the list as it was left.
const KINDS = { all: 'All', batch: 'Batches', derived: 'Variations & remixes', single: 'Single' };
const ui = JSON.parse(sessionStorage.getItem('taste-batches') || '{"kind":"all","q":"","todo":false}');
const saveUi = () => sessionStorage.setItem('taste-batches', JSON.stringify(ui));
const kindGroup = (k) => (['variations', 'remix', 'adjust'].includes(k) ? 'derived' : k === 'single' ? 'single' : 'batch');

let batches = [], view, listEl, nowEl, stoppedEl, blockedEl, unsub;

export async function renderBatches(el) {
  view = el;
  document.title = 'Batches · taste';
  view.replaceChildren(h('p', { 'aria-busy': 'true' }, 'Loading batches…'));
  try {
    ({ batches } = await api('batches'));
  } catch (err) {
    // What happened, that nothing is lost, and a way on (F-010, 31 Dec 2026); in the page, so no toast as well
    view.replaceChildren(
      h('header', { class: 'grid-head' }, h('hgroup', {}, h('h1', {}, 'Batches'), h('p', {}, 'The list could not be loaded'))),
      h('section', { class: 'empty', role: 'alert' },
        h('p', {}, err.status === 0 ? err.message : 'The app could not read your batches just now.'),
        h('p', { class: 'muted' }, 'Your images and ratings are safe on this laptop: only the list is missing.'),
        h('button', { type: 'button', class: 'load-again', onClick: () => renderBatches(view).then(() => (view.querySelector('.load-again') || view).focus()) }, 'Try again')));
    return;
  }
  nowEl = h('section', { class: 'now-next', 'aria-label': 'Now and next', 'aria-live': 'polite' });
  stoppedEl = h('div');
  blockedEl = h('div');
  listEl = h('div');
  const left = batches.reduce((n, b) => n + b.to_rate, 0);
  view.replaceChildren(
    h('header', { class: 'grid-head' },
      h('hgroup', {}, h('h1', {}, 'Batches'), h('p', {}, left ? `${plural(left, 'image')} to rate` : 'Everything is rated'))),
    nowEl,
    stoppedEl,
    blockedEl,
    batches.length ? toolbar() : '',
    listEl);
  drawNow(job);
  drawList();
  drawStopped();
  drawBlocked();
  unsub?.();
  let lastMade = job.made?.length, lastBusy = busyKey(job);
  unsub = onJob((j) => {
    if (!nowEl.isConnected) { unsub(); unsub = null; return; }
    drawNow(j);
    // A run started or ended, or the queue changed: what still waits to be resumed may have changed too.
    if (busyKey(j) !== lastBusy) { lastBusy = busyKey(j); drawStopped(); drawBlocked(); }
    // A new image or a new batch folder: read the list again so its row and counts are current.
    if (j.made?.length !== lastMade) { lastMade = j.made?.length; api('batches').then((d) => { batches = d.batches; drawList(); }).catch(() => {}); }
  });
}

// ---------------------------------------------------------------- now and next

// One queue manager (20 Dec 2026): the state, the big Pause / Resume / Run button, and one row per run, the run
// going on top with a green mark. A run that ended in the last 30 minutes stays on top as "just finished".
function drawNow(j) {
  const recent = !j.running && j.finished && Date.now() / 1000 - j.finished < 30 * 60;
  if (!j.running && !j.queue?.length && !recent) { nowEl.hidden = true; return; }
  nowEl.hidden = false;
  keepFocus(nowEl, () => nowEl.replaceChildren(...nowAndNext(j, { recent }).filter(Boolean)));
}

// ---------------------------------------------------------------- runs the usage limit cut short
// When Codex hits its usage limit mid-queue, every run after it stops with nothing or half made. Once the
// limit resets, one calm line and one button queue them all again (23 Nov 2026). Images blocked by the
// filter are not counted: they would only fail again.

const busyKey = (j) => `${j.running ? j.batch : ''}|${(j.queue || []).map((q) => q.id).join(',')}`;

async function drawStopped() {
  let d;
  try { d = await api('stopped'); } catch { return; }
  if (!stoppedEl?.isConnected) return;
  if (!d.images) { stoppedEl.replaceChildren(); return; }
  const n = d.images;
  // Auto-resume (19 Dec 2026): the server queues them again a little after the time Codex gave; say when.
  const at = d.auto_at && new Date(d.auto_at * 1000);
  const [they, them] = d.runs.length === 1 ? ['It starts', 'itself'] : ['They start', 'themselves'];
  const auto = !at ? '' : at <= Date.now() ? ` ${they} again in a moment.`
    : ` ${they} again by ${them} at ${at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
      + `${at.toDateString() === new Date().toDateString() ? '' : ` on ${at.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' })}`}, after Codex's limit resets.`;
  stoppedEl.replaceChildren(h('section', { class: 'finish-bar' },
    h('p', {},
      h('strong', {}, `${plural(d.runs.length, 'run')} stopped when ${d.runs.every((r) => r.daily) ? "Codex's daily image limit ran out" : 'Codex hit its usage limit'}.`),
      ` ${plural(n, 'image')} never made.${auto}`, h('br'),
      h('span', { class: 'muted small' }, `Same prompts and folders as before · about ${n * COST.minutes} min · ≈ `
        + `${(n * COST.fiveLow).toFixed(0)}–${(n * COST.fiveHigh).toFixed(0)} % of the five-hour window`),
      imageNote(d.runs.reduce((s, r) => s + ((r.route || 'codex') === 'codex' ? r.names.length : 0), 0))),
    h('button', { class: 'small-btn', onClick: (e) => resume(e.currentTarget) }, `Resume all (${plural(n, 'image')})`)));
}

async function resume(btn) {
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  try {
    const res = await resumeAll();
    toast(`${plural(res.runs, 'run')} queued again, ${plural(res.images, 'image')}`);
    drawStopped();
  } catch (err) {
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    showError(err);
  }
}

// Images ChatGPT's safety filter blocked that no other model has tried yet (23 Nov 2026): where they are (each batch
// links to its blocked tile), a retry with ChatGPT, and the same prompts with another model (22 Dec 2026).
const LINKS = 3;   // more batches than this wait behind "and N more"
let allLinks = false;

function blockedLinks(runs) {
  const shown = allLinks ? runs : runs.slice(0, LINKS);
  const rest = runs.length - shown.length;
  return h('span', { class: 'blocked-in' }, ' In ',
    shown.map((r, i) => [i > 0 && ', ',
      h('a', { href: blockedHref(r.batch, r.names[0]), title: 'Open the batch at the blocked image' }, batchTitle(r.batch)),
      r.names.length > 1 && ` (${r.names.length})`]),
    rest > 0 && [' ', h('button', { type: 'button', class: 'ghost small', onClick: () => { allLinks = true; drawBlocked(); } }, `and ${rest} more`)],
    '.');
}

// What a retry with ChatGPT is worth, from the stage its filter refused at.
function retryHint(n, atPrompt) {
  if (atPrompt >= n) return `ChatGPT refused the ${n === 1 ? 'prompt' : 'prompts'}, so a retry will probably be refused again.`;
  if (atPrompt) return `A retry with ChatGPT sometimes passes, but it refused ${atPrompt} at the prompt: probably not those.`;
  return `ChatGPT refused the finished ${n === 1 ? 'image' : 'images'}: a retry sometimes passes.`;
}

async function drawBlocked() {
  let d;
  try { d = await api('blocked'); } catch { return; }
  if (!blockedEl?.isConnected) return;
  if (!d.images) { blockedEl.replaceChildren(); return; }
  const n = d.images;
  blockedEl.replaceChildren(h('section', { class: 'finish-bar' },
    h('p', {},
      h('strong', {}, `${plural(n, 'image')} blocked by ChatGPT's safety filter.`), blockedLinks(d.runs), h('br'),
      h('span', { class: 'muted small' }, retryHint(n, d.runs.reduce((s, r) => s + (r.at_prompt || 0), 0)),
        ' Other models are free and have their own rules.')),
    h('span', { class: 'try-row' },
      !isLocalOnly() && h('button', { class: 'secondary outline small-btn', title: `Same prompts, same batch · ≈ ${(n * COST.fiveLow).toFixed(0)}–${(n * COST.fiveHigh).toFixed(0)} % of the five-hour window per try · what is blocked again is tried again by itself, then made on this laptop`,
        onClick: (e) => queueBlocked(e.currentTarget, 'codex') }, `Retry with ChatGPT (${plural(n, 'image')})`),
      tryPicker(() => drawBlocked()),
      d.connected || MODELS[tryModel()].local
        ? h('button', { class: 'small-btn', onClick: (e) => queueBlocked(e.currentTarget, tryModel()) }, `Try with ${MODELS[tryModel()].badge} (${plural(n, 'image')})`)
        : h('a', { href: '#/new', role: 'button', class: 'secondary outline small-btn',
          onClick: () => setModel('cloudflare') }, 'Connect Cloudflare first'))));
}

async function queueBlocked(btn, m) {
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  try {
    const res = await api('blocked/flux', { method: 'POST', body: { model: m } });
    toast(`${plural(res.images, 'image')} queued for ${m === 'codex' ? 'ChatGPT' : MODELS[m].badge}, in ${plural(res.runs, 'run')}`);
    drawBlocked();
  } catch (err) {
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    showError(err);
  }
}

// ---------------------------------------------------------------- list

function toolbar() {
  const counts = { all: batches.length, batch: 0, derived: 0, single: 0 };
  for (const b of batches) counts[kindGroup(b.kind)]++;
  return h('div', { class: 'gallery-filters batch-tools' },
    h('input', { type: 'search', placeholder: 'Find a batch, style or subject', value: ui.q, 'aria-label': 'Find a batch',
      onInput: (e) => { ui.q = e.target.value; saveUi(); drawList(); } }),
    h('div', { class: 'rseg', role: 'group', 'aria-label': 'Kind' },
      Object.entries(KINDS).filter(([k]) => k === 'all' || counts[k]).map(([k, label]) => h('button', {
        class: 'rseg-btn', 'aria-pressed': String(ui.kind === k),
        onClick: (e) => { ui.kind = k; saveUi(); e.currentTarget.parentNode.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b === e.currentTarget))); drawList(); } },
      label, ' ', h('small', {}, counts[k])))),
    h('label', { class: 'nr-check' }, h('input', { type: 'checkbox', checked: ui.todo, onChange: (e) => { ui.todo = e.target.checked; saveUi(); drawList(); } }),
      h('span', {}, 'Only with images to rate')),
    remixPictureButton());
}

function drawList() {
  if (!batches.length) {
    listEl.replaceChildren(h('section', { class: 'empty' },
      h('h2', {}, 'No batches yet'),
      h('p', {}, 'Start one with New run. Its images show up here.')));
    return;
  }
  const q = ui.q.trim().toLowerCase();
  const shown = batches.filter((b) => (ui.kind === 'all' || kindGroup(b.kind) === ui.kind) && (!ui.todo || b.to_rate > 0)
    && (!q || [b.batch, b.title, ...(b.styles || [])].join(' ').toLowerCase().replace(/-/g, ' ').includes(q.replace(/-/g, ' '))));
  if (!shown.length) {
    listEl.replaceChildren(h('p', { class: 'empty-filter' }, 'No batch matches. ',
      h('button', { class: 'ghost', onClick: () => { ui.q = ''; ui.kind = 'all'; ui.todo = false; saveUi(); renderBatches(view); } }, 'Show all')));
    return;
  }
  const days = new Map();
  for (const b of shown) {
    const d = dayOf(b);
    if (!days.has(d)) days.set(d, []);
    days.get(d).push(b);
  }
  listEl.replaceChildren(...[...days].map(([d, list]) => h('section', { class: 'day' },
    h('h2', { class: 'day-head' }, dayLabel(d), ' ', h('small', { class: 'muted' }, plural(list.length, 'batch', 'batches'))),
    h('ul', { class: 'batch-list' }, list.map(batchRow)))));
}

const iso = (t) => { const d = new Date(t * 1000); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const dayOf = (b) => iso(b.newest);
function dayLabel(d) {
  const today = iso(Date.now() / 1000), yesterday = iso(Date.now() / 1000 - 86400);
  if (d === today) return 'Today';
  if (d === yesterday) return 'Yesterday';
  return new Date(d + 'T12:00').toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'short' });
}

function batchRow(b) {
  const done = b.to_rate === 0;
  const making = job.running && job.batch === b.batch;
  // One link per row: the whole row is the target (Fitts), and Tab stops once per batch.
  return h('li', {},
    h('a', { href: batchHref(b.batch), 'data-batch': b.batch, class: 'batch-row' + (done && !making ? ' is-done' : '') },
      h('div', { class: 'strip', 'aria-hidden': 'true' },
        b.preview.map((f) => h('img', { src: thumbUrl(b.batch, f, b.newest), alt: '', loading: 'lazy' }))),
      h('div', { class: 'batch-text' },
        editableTitle('strong', { class: b.title_by ? 'titled' : '' }, b.batch, b.title || batchTitle(b.batch),
          { onSaved: (r) => { b.title = r.title || ''; b.title_by = r.by || ''; } }),
        h('small', {}, [KIND[b.kind]?.label || b.kind, shortDate(b.date), plural(b.images, 'image'),
          b.styles?.length > 2 ? plural(b.styles.length, 'style') : b.styles?.join(', ')].filter(Boolean).join(' · '))),
      h('div', { class: 'batch-counts' },
        making ? h('span', { class: 'count todo' }, 'making now')
          : done ? h('span', { class: 'count muted' }, b.images ? 'rated' : 'empty')
          : h('span', { class: 'count todo' }, `${b.to_rate} to rate`),
        b.drafts > 0 && h('span', { class: 'count draft' }, `${b.drafts} not saved`))));
}
