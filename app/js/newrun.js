// New run: make images with my styles from the page instead of from chat.
//   #/new                     a batch: one or more styles, N images each, fresh subjects
//   #/new?style=a,b           start with exactly these styles picked (from a style's page or a batch)
//   One image and Palette only were removed (21 Dec 2026): a batch of one style covers them.
//   Experimental (23 Nov 2026): a batch switch for bolder subjects, new palettes and a wildcard on all but the first image
// The form survives leaving the page (sessionStorage), so a look at another batch never loses a half-made run.
// Nothing spends until "Start": the preview prints the exact prompts for free, the cost is always in view.
import { api, styles, refreshStyles } from './api.js';
import { allowance, costBlock, MODELS, model, models, isLocalOnly, resetPreselect, routeBlocker } from './cost.js';
import { job, enqueueRun, onJob } from './job.js';
import { h, plural, toast, showError } from './ui.js';

const KEY = 'taste-newrun';
const RATIOS = { mixed: 'Mixed', wide: 'Wide', portrait: 'Portrait', square: 'Square' };
const RATIO_HINT = {
  mixed: 'Wide, portrait, square, wide in turn: one batch shows how the style holds up in each shape.',
  wide: '16:9, desktop and Teams backgrounds.', portrait: '4:5, LinkedIn posts and phones.', square: '1:1, LinkedIn posts.',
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
  document.title = 'New run · taste';
  resetPreselect();
  kept = await api('kept').then((d) => d.counts).catch(() => ({}));
  draw();
  allowance().then((a) => { alw = a; }).catch((e) => { alw = { error: e.message }; }).finally(drawSummary);
  unsub?.();
  unsub = onJob(() => { if (!view.isConnected || !view.querySelector('.newrun')) { unsub?.(); unsub = null; return; } drawStart(); });
}

const save = () => sessionStorage.setItem(KEY, JSON.stringify(state));
const total = () => state.styles.length * state.n;   // per model
// Several models (26 Nov 2026): the same run once per model, each its own batch.
const many = () => models().length;
const modelsLine = () => (many() > 1 ? ` Made with ${many()} models: ${models().map((m) => MODELS[m].badge).join(', ')}, one batch each (${plural(total() * many(), 'image')} in all).` : '');
const lines = (s) => (state.subjects[s] || '').split('\n').map((x) => x.trim()).filter(Boolean);

// ---------------------------------------------------------------- layout

let form, summary, startBtn, nowBtn, previewBtn;

function draw() {
  form = h('div', { class: 'newrun-form' });
  summary = h('aside', { class: 'newrun-summary', 'aria-label': 'This run' });
  view.replaceChildren(h('div', { class: 'newrun' },
    h('header', { class: 'grid-head' },
      h('hgroup', {}, h('h1', {}, 'New run'),
        h('p', {}, 'Runs wait in a queue and go one at a time. Nothing is spent until you press Start.'))),
    h('div', { class: 'newrun-cols' }, form, summary)));
  drawForm();
  drawSummary();
  view.querySelector('.newrun').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !startBtn.disabled) { e.preventDefault(); start(); }
  });
}

function drawForm(focusSel) {
  const keep = focusSel || selectorOf(document.activeElement);
  form.replaceChildren(...batchForm().filter(Boolean));   // no stray "null" when a part is hidden
  if (keep) form.querySelector(keep)?.focus();
}

// Redraws replace the nodes: remember which control had the focus by a stable selector.
function selectorOf(el) {
  if (!el || !form?.contains(el)) return null;
  if (el.dataset.focus) return `[data-focus="${CSS.escape(el.dataset.focus)}"]`;
  return null;
}

// ---------------------------------------------------------------- examples

// Shown only when one of the styles has examples (the images rated Up).
function keptTick(keys) {
  const withKept = keys.filter((k) => kept[k]);
  if (!withKept.length) return null;
  const list = withKept.map((k) => `${all[k].name} (${kept[k]})`).join(', ');
  return h('label', { class: 'nr-block nr-check kept-tick' },
    h('input', { type: 'checkbox', checked: state.useKept, 'data-focus': 'use-kept', onChange: (e) => { state.useKept = e.target.checked; save(); } }),
    h('span', {}, `Send my examples along as references: ${list}. `,
      h('small', { class: 'muted' }, 'The images you rated Up: up to 2 go with each new one, taking turns. No extra images are spent; the result stays closer to the examples.')));
}

// ---------------------------------------------------------------- batch

function batchForm() {
  const keys = Object.keys(all).sort((a, b) => all[a].name.localeCompare(all[b].name));
  const shown = keys.filter((k) => !filter || all[k].name.toLowerCase().includes(filter.toLowerCase()) || k.includes(filter.toLowerCase()));
  return [
    // Experimental sits first: it changes how the whole batch behaves, so it is seen before picking (not under a long list).
    h('label', { class: 'nr-block nr-check nr-exp' + (state.experimental ? ' on' : '') },
      h('input', { type: 'checkbox', role: 'switch', checked: state.experimental, 'data-focus': 'exp',
        onChange: (e) => { state.experimental = e.target.checked; save(); drawForm(); drawSummary(); } }),
      h('span', {}, h('strong', {}, 'Experimental'), ' · try things the style has not done yet. ',
        h('small', { class: 'muted' }, 'Codex writes bolder subjects, each image gets a new palette, your ratings do not steer the picks, and every image after the first pushes one thing to an extreme.'))),

    h('fieldset', { class: 'nr-block' },
      h('legend', {}, 'Styles ', h('span', { class: 'muted' }, state.styles.length ? `· ${state.styles.length} picked` : '· pick one or more')),
      h('div', { class: 'nr-row' },
        h('input', { type: 'search', placeholder: 'Filter styles', value: filter, 'aria-label': 'Filter styles', 'data-focus': 'filter',
          onInput: (e) => { filter = e.target.value; drawForm(); } }),
        // Select all picks every style in view: all of them, or only those the filter shows.
        shown.some((k) => !state.styles.includes(k)) && h('button', { class: 'ghost small', 'data-focus': 'all',
          onClick: () => { state.styles = [...new Set([...state.styles, ...shown])]; save(); drawForm('[data-focus="clear"]'); drawSummary(); } },
          filter && shown.length < keys.length ? `Select the ${shown.length} shown` : 'Select all'),
        state.styles.length > 0 && h('button', { class: 'ghost small', 'data-focus': 'clear',
          onClick: () => { state.styles = []; save(); drawForm('[data-focus="all"]'); drawSummary(); } }, 'Clear')),
      h('div', { class: 'style-picker' },
        shown.map((k) => h('button', {
          type: 'button', class: 'style-chip', 'aria-pressed': String(state.styles.includes(k)), 'data-focus': 'chip-' + k,
          onClick: () => toggleStyle(k) },
        h('span', { class: 'swatches', 'aria-hidden': 'true' }, (all[k].palette || []).slice(0, 5).map((c) => h('i', { style: { background: c } }))),
        h('span', {}, all[k].name))),
        !shown.length && h('p', { class: 'muted small' }, 'No style matches.'))),

    h('fieldset', { class: 'nr-block' },
      h('legend', {}, 'Images'),
      h('div', { class: 'nr-grid' },
        h('div', {}, h('span', { class: 'nr-label' }, 'Per style'), countSeg()),
        h('div', {}, h('span', { class: 'nr-label' }, 'Shape'), ratioSeg(state.ratio, RATIOS, (v) => { state.ratio = v; }, 'ratio'))),
      h('p', { class: 'muted small' }, RATIO_HINT[state.ratio]),
      h('label', { class: 'nr-check' },
        h('input', { type: 'checkbox', checked: state.experimental || state.wildcards, disabled: state.n < 2 || state.experimental, 'data-focus': 'wild',
          onChange: (e) => { state.wildcards = e.target.checked; save(); } }),
        h('span', {}, state.experimental ? 'Wildcards: on for every image after the first (Experimental)'
          : 'Wildcard: the last image of each style pushes one thing to an extreme (light, framing, palette, scale, detail or mood)'))),

    keptTick(state.styles),
    h('fieldset', { class: 'nr-block' },
      h('legend', {}, 'Subjects'),
      state.styles.length
        ? [h('p', { class: 'muted small' }, 'One subject per line. Lines you leave empty are written by Codex when the run starts (about 15 s per style), avoiding subjects used before.'),
           state.styles.map(subjectCard)]
        : h('p', { class: 'muted small' }, 'Pick a style first.')),

    h('label', { class: 'nr-block nr-name' }, h('span', { class: 'nr-label' }, 'Name (optional)'),
      h('input', { type: 'text', value: state.name, maxlength: 60, placeholder: state.styles.slice(0, 2).join('-') || 'e.g. winter-test',
        'data-focus': 'name', onInput: (e) => { state.name = e.target.value; save(); } }),
      h('small', { class: 'muted' }, 'Becomes the folder name, after the date.')),
  ];
}

function toggleStyle(k) {
  state.styles = state.styles.includes(k) ? state.styles.filter((s) => s !== k) : [...state.styles, k];
  save();
  drawForm();
  drawSummary();
}

function subjectCard(k) {
  const s = all[k];
  const have = lines(k).length;
  const left = Math.max(0, state.n - have);
  const busy = writing[k];
  return h('section', { class: 'subject-card' },
    h('header', {},
      h('strong', {}, s.name),
      h('span', { class: 'swatches', 'aria-hidden': 'true' }, (s.palette || []).slice(0, 5).map((c) => h('i', { style: { background: c } }))),
      h('span', { class: 'muted small count-note' },
        have > state.n ? `${have} written, the first ${state.n} are used`
          : left ? `${have} of ${state.n} written · ${left} by Codex at start` : `${state.n} of ${state.n} written`),
      h('button', { class: 'ghost small', 'aria-label': `Remove ${s.name}`, onClick: () => toggleStyle(k) }, 'Remove')),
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
  const have = lines(k).length, left = Math.max(0, state.n - have);
  const note = textarea.closest('.subject-card').querySelector('.count-note');
  note.textContent = have > state.n ? `${have} written, the first ${state.n} are used`
    : left ? `${have} of ${state.n} written · ${left} by Codex at start` : `${state.n} of ${state.n} written`;
  const btns = textarea.closest('.subject-card').querySelectorAll('.nr-row button');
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
  for (const k of state.styles) updateCount(form.querySelector(`[data-focus="${CSS.escape('subjects-' + k)}"]`), k);
  form.querySelector('[data-focus="wild"]').disabled = n < 2 || state.experimental;
  drawSummary();
}

function ratioSeg(value, options, set, id) {
  return h('div', { class: 'rseg', role: 'group', 'aria-label': 'Shape' },
    Object.entries(options).map(([k, label]) => h('button', {
      type: 'button', class: 'rseg-btn', 'aria-pressed': String(value === k), 'data-focus': `${id}-${k}`,
      onClick: () => { set(k); save(); drawForm(`[data-focus="${id}-${k}"]`); } }, label)));
}

// ---------------------------------------------------------------- summary, preview, start

function drawSummary() {
  if (!summary) return;
  const n = total();
  const codexStyles = state.styles.filter((k) => lines(k).length < state.n).length;
  previewBtn = h('button', { class: 'secondary outline', onClick: preview, disabled: !state.styles.length,
    title: 'The exact prompts, printed without running Codex' }, 'Preview the prompts (free)');
  startBtn = h('button', { class: 'start', onClick: () => start() });
  // Run now (20 Dec 2026): only while something runs or waits; it goes first, the run going steps aside after its image.
  nowBtn = h('button', { class: 'secondary outline run-now', onClick: () => start(true), hidden: true,
    title: 'First in the queue: the run going finishes the image it is on, waits, and goes on by itself after this one' }, 'Run now');
  summary.replaceChildren(
    h('h2', {}, 'This run'),
    h('p', { class: 'small' }, state.styles.length
      ? `${state.experimental ? 'Experimental: ' : ''}${plural(state.styles.length, 'style')} × ${state.n} = ${plural(n, 'image')}, ${RATIOS[state.ratio].toLowerCase()} shapes${state.experimental ? ', new palettes, bolder subjects' : state.wildcards && state.n > 1 ? ', one wildcard each' : ''}.`
      : 'Pick at least one style.', state.styles.length ? modelsLine() : ''),
    costBlock(alw, n, { onRoute: drawSummary, style: runStyle(), multi: true,
      extra: codexStyles ? (isLocalOnly() ? `The local model writes the missing subjects first: about 20 s for each of ${plural(codexStyles, 'style')}, no tokens.`
        : `Codex writes the missing subjects first: about 15 s for each of ${plural(codexStyles, 'style')}.`) : '' }),
    h('p', { class: 'muted small' }, `Images land in ${many() > 1 ? 'one folder per model, ' : ''}generated/codex/<date>-<name>${many() > 1 ? '-<model>' : FOLDER_END[model()] || ''}/ (kept off GitHub). You get a message here, and on your desktop if you allow it, when they are ready.`),
    h('div', { class: 'nr-actions' }, startBtn, nowBtn, previewBtn),
    h('p', { class: 'muted small keys' }, h('kbd', {}, 'Ctrl'), ' + ', h('kbd', {}, 'Enter'), ' starts'));
  drawStart();
}

// Folder endings per model (scripts/app.py model_end), so a batch's model shows in Explorer too.
const FOLDER_END = { cloudflare: '-flux', klein: '-flux-local', zimage: '-zimage', playground: '-playground',
  dreamshaper: '-dreamshaper', juggernaut: '-juggernaut', zavychroma: '-zavychroma', animagine: '-animagine', dev: '-dev' };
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
  startBtn.title = why;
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
