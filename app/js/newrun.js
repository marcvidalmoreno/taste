// New run: make images with my styles from the page instead of from chat.
//   #/new                     a batch: one or more styles, N images each, fresh subjects
//   #/new?style=a,b           start with exactly these styles picked (from a style's page or a batch)
//   One image and Palette only were removed (21 Dec 2026): a batch of one style covers them.
//   Experimental (23 Nov 2026): a batch switch for bolder subjects, new palettes and a wildcard on all but the first image
// The form survives leaving the page (sessionStorage), so a look at another batch never loses a half-made run.
// Nothing spends until "Start": the preview prints the exact prompts for free.
//   Simpler (1 Jan 2027, Marc): what is rarely changed (subjects, options, model) is a closed row that says its value, as in
//   Remix; "This run" says how many, how long and whether a limit is near; Start is always inside the window.
import { api, styles, refreshStyles } from './api.js';
import { allowance, limitsBlock, minutesText, modelPicker, runMinutes, MODELS, model, models, isLocalOnly, preselect, resetPreselect, routeBlocker } from './cost.js';
import { job, enqueueRun, onJob } from './job.js';
import { h, plural, toast, showError } from './ui.js';
import { matchesStyle, sortControl, sortStyles, styleChip } from './stylepicker.js';

const KEY = 'taste-newrun';
const RATIOS = { mixed: 'Mixed', wide: 'Wide', teams: 'Teams', portrait: 'Portrait', square: 'Square' };
const RATIO_HINT = {
  mixed: 'Wide, portrait, square, wide in turn: one batch shows how the style holds up in each shape.',
  wide: '16:9, desktop backgrounds.',
  teams: 'Behind you on a call: calm in the middle, detail at the sides. 1920 × 1080.', portrait: '4:5, LinkedIn posts and phones.', square: '1:1, LinkedIn posts.',
};
const fresh = () => ({ styles: [], n: 4, ratio: 'mixed', wildcards: true, experimental: false, useKept: true, subjects: {}, hints: {}, name: '' });

let kept = {};   // style -> how many examples it has
let state, all, view, alw = null, filter = '', writing = {}, unsub = null;

export async function renderNewRun(el, query) {
  view = el;
  view.replaceChildren(h('p', { 'aria-busy': 'true' }, 'Loading the styles…'));
  all = await styles();
  try { state = { ...fresh(), ...JSON.parse(sessionStorage.getItem(KEY) || '{}') }; } catch { state = fresh(); }
  delete state.mode; delete state.one;   // left in a form saved before One image was removed
  // Coming from a style ("New run" on its page, a batch, a new style): start with exactly those styles, in view.
  // A key the cached list doesn't know yet means the list is stale: read it again once.
  let pre = (query.get('style') || '').split(',').filter(Boolean);
  if (pre.some((k) => !all[k])) all = await refreshStyles();
  pre = pre.filter((k) => all[k]);
  // The saved form can name a style that was since renamed or deleted: drop it, or the form can't draw (25 Nov 2026).
  const before = state.styles.length;
  state.styles = state.styles.filter((k) => all[k]);
  if (state.styles.length !== before) save();
  if (pre.length) {
    filter = '';
    state.styles = pre;
    save();
  }
  other = false;
  open = openStyle = '';
  document.title = 'New run · taste';
  resetPreselect();
  kept = await api('kept').then((d) => d.counts).catch(() => ({}));
  draw();
  allowance().then((a) => { alw = a; }).catch((e) => { alw = { error: e.message }; }).finally(() => { drawForm(); drawSummary(); });   // a style's default model is known now
  unsub?.();
  unsub = onJob(() => { if (!view.isConnected || !view.querySelector('.newrun')) { unsub?.(); unsub = null; return; } drawStart(); });
}

const save = () => sessionStorage.setItem(KEY, JSON.stringify(state));
const total = () => state.styles.length * state.n;   // per model
const many = () => models().length;   // several models (26 Nov 2026): the same run once per model, each its own batch
const lines = (s) => (state.subjects[s] || '').split('\n').map((x) => x.trim()).filter(Boolean);

// ---------------------------------------------------------------- layout

let form, summary, startBtn, nowBtn, previewBtn;

function draw() {
  form = h('div', { class: 'newrun-form' });
  summary = h('aside', { class: 'newrun-summary', 'aria-label': 'This run' });
  view.replaceChildren(h('div', { class: 'newrun' },
    h('header', { class: 'grid-head' }, h('h1', {}, 'New run')),
    h('div', { class: 'newrun-cols' }, form, summary)));
  drawForm();
  drawSummary();
  view.querySelector('.newrun').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !startBtn.disabled) { e.preventDefault(); start(); }
  });
}

function drawForm(focusSel) {
  const from = document.activeElement;
  const keep = focusSel || selectorOf(from);
  // A new field starts with its cursor before the text, so the next letter would land in front: "ink" became "kni".
  const cursor = !focusSel && keep && from.selectionStart != null ? [from.selectionStart, from.selectionEnd] : null;
  form.replaceChildren(...batchForm().filter(Boolean));   // no stray "null" when a part is hidden
  const to = keep && form.querySelector(keep);
  to?.focus();
  if (to && cursor) to.setSelectionRange(...cursor);
}

// Redraws replace the nodes: remember which control had the focus by a stable selector.
function selectorOf(el) {
  if (!el || !form?.contains(el)) return null;
  if (el.dataset.focus) return `[data-focus="${CSS.escape(el.dataset.focus)}"]`;
  return null;
}

// ---------------------------------------------------------------- closed rows (Remix's pattern)

let open = '';        // the open row: one at a time
let openStyle = '';   // the style open inside Subjects, when several are picked

// A row's name and its value now. An open row leaves its value out: the panel under it says the same.
function fold(key, name, value, on, toggle, panel) {
  return h('div', { class: 'rx-fold' },
    h('button', { type: 'button', class: 'rx-fold-head', 'aria-expanded': String(on), 'aria-controls': on ? `nr-p-${key}` : null, 'data-focus': `row-${key}`,
      onClick: () => { toggle(); drawForm(`[data-focus="row-${key}"]`); if (!on) typeIn(key); form.querySelector(`#nr-p-${CSS.escape(key)}`)?.parentElement.scrollIntoView({ block: 'nearest' }); } },
    h('span', { class: 'rx-fold-name' }, name), h('span', { class: 'rx-fold-value', 'data-value': key }, on ? '' : value), h('span', { class: 'rx-fold-mark', 'aria-hidden': 'true' })),
    on && h('div', { class: 'rx-fold-body', id: `nr-p-${key}` }, panel()));
}
// A row that holds one subjects field opens ready to type, as Words does in Remix.
function typeIn(key) {
  const field = form.querySelector(`#nr-p-${CSS.escape(key)} > .subject-card textarea`);
  field?.focus();
  field?.setSelectionRange(field.value.length, field.value.length);
}
const row = (key, name, value, panel) => fold(key, name, value(), open === key, () => { open = open === key ? '' : key; }, panel);

const writer = () => (isLocalOnly() ? 'The local model' : 'Codex');
function subjectsValue() {
  if (!state.styles.length) return 'Pick a style first';
  const mine = state.styles.reduce((sum, k) => sum + Math.min(state.n, lines(k).length), 0), left = total() - mine;
  const hint = state.styles.some((k) => state.hints[k]?.trim() && lines(k).length < state.n) ? ', with your direction' : '';
  return !mine ? `${writer()} writes them${hint}` : !left ? `All ${mine} written` : `${mine} written, ${writer()} adds ${left}${hint}`;
}
const wildOn = () => state.n > 1 && (state.experimental || state.wildcards);
const withKept = () => state.styles.some((k) => kept[k]);
const optionsValue = () => [wildOn() ? 'Wildcard' : 'No wildcard', withKept() && (state.useKept ? 'your examples go along' : 'without your examples'), state.name.trim() && `“${state.name.trim()}”`].filter(Boolean).join(', ');
const modelValue = () => models().map((m) => MODELS[m].badge).join(', ');

// The values follow what is typed without redrawing the form, so the cursor stays put.
function updateValues() {
  for (const [key, value] of [['subjects', subjectsValue], ['options', optionsValue], ['model', modelValue]]) {
    const el = form?.querySelector(`[data-value="${key}"]`);
    if (el) el.textContent = open === key ? '' : value();
  }
}

function subjectsPanel() {
  if (!state.styles.length) return h('p', { class: 'muted small' }, 'Pick a style first.');
  if (state.styles.length === 1) return subjectCard(state.styles[0]);
  return h('div', { class: 'nr-styles' }, state.styles.map((k) => fold(`style-${k}`, all[k].name, countText(k), openStyle === k,
    () => { openStyle = openStyle === k ? '' : k; }, () => subjectCard(k))));
}

function optionsPanel() {
  return [
    h('label', { class: 'nr-check' },
      h('input', { type: 'checkbox', checked: state.experimental || state.wildcards, disabled: state.n < 2 || state.experimental, 'data-focus': 'wild',
        onChange: (e) => { state.wildcards = e.target.checked; save(); } }),
      h('span', {}, 'Wildcard ', h('span', { class: 'muted' }, state.experimental ? '· on for every image after the first (Experimental)'
        : `· the last image of each style pushes one thing to an extreme (${state.ratio === 'teams' ? 'light, mood or palette' : 'light, framing, palette, scale, detail or mood'})`))),
    // Only when one of the styles has examples (the images rated Up).
    withKept() && h('label', { class: 'nr-check kept-tick' },
      h('input', { type: 'checkbox', checked: state.useKept, 'data-focus': 'use-kept', onChange: (e) => { state.useKept = e.target.checked; save(); } }),
      h('span', {}, 'Send my examples along ', h('span', { class: 'muted' }, '· up to 2 images you rated Up go with each new one, so it stays closer to them'))),
    h('label', { class: 'nr-name' }, h('span', { class: 'nr-label' }, 'Batch name (optional)'),
      h('input', { type: 'text', value: state.name, maxlength: 60, placeholder: state.styles.slice(0, 2).join('-') || 'e.g. winter-test',
        'data-focus': 'name', onInput: (e) => { state.name = e.target.value; save(); } })),
  ];
}

// ---------------------------------------------------------------- batch

function batchForm() {
  preselect(runStyle(), true);
  const keys = sortStyles(Object.keys(all), all);
  const shown = keys.filter((k) => matchesStyle(all, k, filter));
  return [
    // Experimental sits first: it changes how the whole batch behaves, so it is seen before picking (not under a long list).
    h('label', { class: 'nr-block nr-check nr-exp' + (state.experimental ? ' on' : '') },
      h('input', { type: 'checkbox', role: 'switch', checked: state.experimental, 'data-focus': 'exp',
        onChange: (e) => { state.experimental = e.target.checked; save(); drawForm(); drawSummary(); } }),
      h('span', {}, h('strong', {}, 'Experimental'), ' · try things the style has not done yet',
        state.experimental && h('small', { class: 'muted' }, 'Codex writes bolder subjects, each image gets a new palette, your ratings do not steer the picks, and every image after the first pushes one thing to an extreme.'))),

    h('fieldset', { class: 'nr-block' },
      h('legend', {}, 'Styles ', h('span', { class: 'muted' }, state.styles.length ? `· ${state.styles.length} picked` : '· pick one or more')),
      h('div', { class: 'nr-row' },
        h('input', { type: 'search', placeholder: 'Filter styles', value: filter, 'aria-label': 'Filter styles', 'data-focus': 'filter',
          onInput: (e) => { filter = e.target.value; drawForm(); } }),
        sortControl(() => drawForm()),
        // Select all picks every style in view: all of them, or only those the filter shows.
        shown.some((k) => !state.styles.includes(k)) && h('button', { class: 'ghost small', 'data-focus': 'all',
          onClick: () => { state.styles = [...new Set([...state.styles, ...shown])]; save(); drawForm('[data-focus="clear"]'); drawSummary(); } },
          filter && shown.length < keys.length ? `Select the ${shown.length} shown` : 'Select all'),
        state.styles.length > 0 && h('button', { class: 'ghost small', 'data-focus': 'clear',
          onClick: () => { state.styles = []; save(); drawForm('[data-focus="all"]'); drawSummary(); } }, 'Clear')),
      h('div', { class: 'style-picker' },
        shown.map((k) => styleChip(all, k, { pressed: state.styles.includes(k), focus: 'chip-' + k, onClick: () => toggleStyle(k) })),
        !shown.length && h('p', { class: 'muted small' }, 'No style matches.'))),

    h('fieldset', { class: 'nr-block' },
      h('legend', {}, 'Images'),
      h('div', { class: 'nr-grid' },
        h('div', {}, h('span', { class: 'nr-label' }, 'Per style'), countSeg()),
        h('div', {}, h('span', { class: 'nr-label' }, 'Shape'), ratioSeg(state.ratio, RATIOS, (v) => { state.ratio = v; }, 'ratio')))),

    h('div', { class: 'nr-block rx-folds' },
      row('subjects', 'Subjects', subjectsValue, subjectsPanel),
      row('options', 'Options', optionsValue, optionsPanel),
      row('model', 'Made with', modelValue, () => modelPicker(() => { drawForm(); drawSummary(); }, runStyle()))),
  ];
}

function toggleStyle(k) {
  state.styles = state.styles.includes(k) ? state.styles.filter((s) => s !== k) : [...state.styles, k];
  save();
  drawForm();
  drawSummary();
}

const countText = (k) => {
  const have = lines(k).length, left = Math.max(0, state.n - have);
  return !have ? `${writer()} writes ${state.n}` : have > state.n ? `${have} written, the first ${state.n} are used`
    : left ? `${have} of ${state.n} written, ${writer()} adds ${left}` : `${state.n} of ${state.n} written`;
};

function subjectCard(k) {
  const s = all[k];
  const left = Math.max(0, state.n - lines(k).length);
  const busy = writing[k];
  return h('section', { class: 'subject-card' },
    h('p', { class: 'muted small' }, 'One subject per line. ', h('span', { class: 'count-note' }, countText(k)), '.'),
    h('textarea', { rows: Math.max(2, Math.min(8, state.n)), 'data-focus': 'subjects-' + k, 'aria-label': `Subjects for ${s.name}`,
      placeholder: (s.subjects || []).slice(0, 2).map((x) => `e.g. ${x}`).join('\n'),
      onInput: (e) => { state.subjects[k] = e.target.value; save(); updateCount(e.target, k); drawSummary(); } },
    state.subjects[k] || ''),
    h('div', { class: 'nr-row' },
      h('input', { type: 'text', class: 'hint', maxlength: 200, value: state.hints[k] || '', 'data-focus': 'hint-' + k,
        placeholder: 'Direction for Codex (optional): e.g. winter, at night', 'aria-label': `Direction for Codex, ${s.name}`,
        onInput: (e) => { state.hints[k] = e.target.value; save(); } }),
      h('button', { class: 'secondary outline small-btn', disabled: !!busy || !left, 'aria-busy': busy ? 'true' : null,
        'data-focus': 'write-' + k, onClick: () => writeSubjects(k),
        title: left ? `Codex writes ${left} now, so you can read and edit them before the run` : 'Every line is written' },
      busy ? `Writing… ${busy}` : left ? `Write ${left} now` : 'All written'),
      h('button', { class: 'ghost small', disabled: !left, 'data-focus': 'examples-' + k, onClick: () => useExamples(k),
        title: "Fill the empty lines with the style's own example subjects" }, 'Use examples')));
}

function updateCount(textarea, k) {
  if (!textarea) return;   // its row is closed
  const left = Math.max(0, state.n - lines(k).length);
  const card = textarea.closest('.subject-card');
  card.querySelector('.count-note').textContent = countText(k);
  const btns = card.querySelectorAll('.nr-row button');
  if (!writing[k]) { btns[0].disabled = !left; btns[0].textContent = left ? `Write ${left} now` : 'All written'; }
  btns[1].disabled = !left;
}

async function writeSubjects(k) {
  const left = Math.max(0, state.n - lines(k).length);
  if (!left) return;
  const t0 = Date.now();
  writing[k] = '0 s';
  drawForm(`[data-focus="write-${k}"]`);
  const tick = setInterval(() => { writing[k] = `${Math.round((Date.now() - t0) / 1000)} s`; const b = form.querySelector(`[data-focus="write-${k}"]`); if (b) b.textContent = `Writing… ${writing[k]}`; }, 1000);
  try {
    const r = await api('text/subjects', { method: 'POST', body: { style: k, n: left, hint: state.hints[k] || '', experimental: state.experimental } });
    state.subjects[k] = [...lines(k), ...r.subjects].join('\n');
    save();
    toast(`${plural(r.subjects.length, 'subject')} for ${all[k].name}${r.dry_run ? ' (dry run stand-ins)' : `, in ${r.seconds} s`}. Edit any line you don't like.`);
  } catch (err) {
    showError(err);
  } finally {
    clearInterval(tick);
    delete writing[k];
    drawForm(`[data-focus="subjects-${k}"]`);
    drawSummary();
  }
}

function useExamples(k) {
  const have = lines(k);
  const pool = (all[k].subjects || []).filter((x) => !have.includes(x));
  state.subjects[k] = [...have, ...pool.slice(0, Math.max(0, state.n - have.length))].join('\n');
  save();
  drawForm(`[data-focus="subjects-${k}"]`);
  drawSummary();
}

// ---------------------------------------------------------------- small controls

// Images per style (22 Dec 2026): one press for the usual numbers, as in Remix; Other takes any number up to 24.
const PER_STYLE = [3, 4, 6, 8, 10, 12];
const MOST = 24;   // the server's limit
let other = false;   // Other was pressed: its field shows even while the number is one of the buttons

function countSeg() {
  const typed = other || !PER_STYLE.includes(state.n);
  const set = (n, focus) => { state.n = n; save(); drawForm(focus); drawSummary(); };
  return h('div', { class: 'count-seg' },
    h('div', { class: 'rseg', role: 'group', 'aria-label': 'Images per style' },
      PER_STYLE.map((n) => h('button', { type: 'button', class: 'rseg-btn', 'aria-pressed': String(!typed && state.n === n), 'data-focus': `n-${n}`,
        onClick: () => { other = false; set(n, `[data-focus="n-${n}"]`); } }, n)),
      h('button', { type: 'button', class: 'rseg-btn', 'aria-pressed': String(typed), 'data-focus': 'n-other',
        onClick: () => { other = true; drawForm('[data-focus="n-typed"]'); view.querySelector('[data-focus="n-typed"]')?.select(); } }, 'Other')),
    typed && h('input', { type: 'number', min: 1, max: MOST, value: state.n, 'aria-label': `Another number, 1 to ${MOST}`, title: `1 to ${MOST}`, 'data-focus': 'n-typed',
      // The form is not redrawn while typing or on leaving the field, so the cursor and the next click stay put.
      onInput: (e) => { const n = Math.round(+e.target.value); if (n >= 1 && n <= MOST) follow(n); },
      onChange: (e) => { const n = Math.max(1, Math.min(MOST, Math.round(+e.target.value) || state.n)); e.target.value = n; follow(n); } }));
}

// The typed number, passed on to the parts of the form that count with it.
function follow(n) {
  state.n = n;
  save();
  for (const k of state.styles) {
    updateCount(form.querySelector(`[data-focus="${CSS.escape('subjects-' + k)}"]`), k);
    const closed = openStyle !== k && form.querySelector(`[data-value="${CSS.escape('style-' + k)}"]`);
    if (closed) closed.textContent = countText(k);
  }
  const wild = form.querySelector('[data-focus="wild"]');
  if (wild) wild.disabled = n < 2 || state.experimental;
  drawSummary();
}

function ratioSeg(value, options, set, id) {
  return h('div', { class: 'rseg', role: 'group', 'aria-label': 'Shape' },
    Object.entries(options).map(([k, label]) => h('button', {
      type: 'button', class: 'rseg-btn', 'aria-pressed': String(value === k), 'data-focus': `${id}-${k}`, title: RATIO_HINT[k],
      onClick: () => { set(k); save(); drawForm(`[data-focus="${id}-${k}"]`); drawSummary(); } }, label)));
}

// ---------------------------------------------------------------- summary, preview, start

function drawSummary() {
  if (!summary) return;
  preselect(runStyle(), true);
  updateValues();
  const n = total(), k = state.styles.length;
  const toWrite = state.styles.filter((s) => lines(s).length < state.n).length;   // Codex writes these first: about 15 s each
  previewBtn = h('button', { class: 'ghost small', onClick: preview, disabled: !k,
    title: 'The exact prompts, printed without running Codex' }, 'Preview the prompts (free)');
  startBtn = h('button', { class: 'start', 'aria-keyshortcuts': 'Control+Enter', onClick: () => start() });
  // Run now (20 Dec 2026): only while something runs or waits; it goes first, the run going steps aside after its image.
  nowBtn = h('button', { class: 'secondary outline run-now', onClick: () => start(true), hidden: true,
    title: 'First in the queue: the run going finishes the image it is on, waits, and goes on by itself after this one' }, 'Run now');
  summary.replaceChildren(
    h('div', { class: 'nr-sum' },
      h('h2', {}, k ? plural(n * many(), 'image') : 'No style picked yet',
        k > 0 && h('span', { class: 'nr-time' }, ` · about ${minutesText(runMinutes(alw, n, models(), toWrite * (isLocalOnly() ? 20 : 15)))}`)),
      k > 0 && h('p', { class: 'muted small nr-math' }, `${plural(k, 'style')} × ${state.n}${many() > 1 ? ` × ${many()} models` : ''}`),
      limitsBlock(alw, n, () => { drawForm(); drawSummary(); })),
    h('div', { class: 'nr-actions' }, startBtn, nowBtn, previewBtn));
  drawStart();
}

// The style whose default model "Made with" picks: the one style of this run (none for several).
function runStyle() {
  return state.styles.length === 1 ? state.styles[0] : '';
}

function blocker() {
  if (routeBlocker(alw, true)) return routeBlocker(alw, true);
  return !state.styles.length ? 'Pick at least one style.' : '';
}

function drawStart() {
  if (!startBtn) return;
  const why = blocker();
  const n = total() * many();
  const busy = job.running || job.queue?.length;
  startBtn.disabled = !!why || startBtn.getAttribute('aria-busy') === 'true';
  nowBtn.hidden = !busy || !!why;
  nowBtn.disabled = startBtn.disabled;
  startBtn.title = why || 'Ctrl + Enter';
  startBtn.textContent = why ? why
    : alw?.dry_run ? `Dry run: ${plural(n, 'image')}, nothing spent`
    : busy ? `Add to queue · ${plural(n, 'image')}` : `Start${state.experimental ? ' experimental' : ''} · make ${plural(n, 'image')}`;
}

function body() {
  return { kind: 'batch', model: model(), models: models(), styles: state.styles, n: state.n, ratio: state.ratio, wildcards: state.wildcards, experimental: state.experimental, name: state.name, use_kept: state.useKept,
    subjects: Object.fromEntries(state.styles.map((k) => [k, lines(k)])), hints: state.hints };
}

async function start(now = false) {
  if (blocker()) return;
  startBtn.setAttribute('aria-busy', 'true');
  startBtn.disabled = true;
  try {
    const res = await enqueueRun(body(), { go: '#/', now });
    const title = res.queue?.find((q) => q.id === res.queued_id)?.title || res.title || 'the run';
    toast(now ? `Runs next: ${title}. The run going finishes the image it is on, then goes on after it.` : res.runs > 1 ? `Queued ${res.runs} batches, one per model: ${title.replace(/ · .*$/, '')}`
      : res.position <= 1 ? `Started: ${title}` : `Queued, number ${res.position} in line: ${title}`);
    // The subjects and name were for this run: clear them, keep the styles and settings for the next one.
    state.subjects = {}; state.name = '';
    save();
  } catch (err) {
    startBtn.removeAttribute('aria-busy');
    drawStart();
    showError(err);
  }
}

async function preview() {
  const list = h('div', { class: 'preview-list', 'aria-busy': 'true' }, 'Printing the prompts (a few seconds)…');
  const dlg = h('dialog', { class: 'review preview-dialog' }, h('article', {},
    h('header', {}, h('hgroup', {}, h('h3', {}, 'The prompts this run would use'),
      h('p', { class: 'muted small' }, 'Printed by batch.py without running Codex: nothing spent.'))),
    list));
  dlg.addEventListener('close', () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
  try {
    const { prompts } = await api('preview', { method: 'POST', body: body() });
    list.removeAttribute('aria-busy');
    list.replaceChildren(h('div', {},
      prompts.some((p) => p.placeholder) && h('p', { class: 'notice' }, 'Rows marked "example subject" use one of the style\'s examples as a stand-in: Codex writes a fresh subject there when the run starts.'),
      h('ul', { class: 'plain' }, prompts.map((p) => h('li', { class: 'preview-item' },
        h('div', { class: 'preview-meta' }, h('strong', {}, p.name), h('code', {}, p.change || ''),
          p.placeholder && h('span', { class: 'count' }, 'example subject'),
          p.refs?.length > 0 && h('span', { class: 'count' }, `★ with ${plural(p.refs.length, 'example')}`)),
        h('p', { class: 'prompt' }, p.prompt))))));
  } catch (err) {
    list.removeAttribute('aria-busy');
    list.replaceChildren(h('p', {}, `Could not print the prompts: ${err.message}`));
  }
}
