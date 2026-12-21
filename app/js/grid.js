// One batch: thumbnails with filters. The large view (viewer.js) opens on top of it.
import { api, allStyles } from './api.js';
import { store, item, styleName, kindOf, FILTERS, visible, onChange, changed } from './store.js';
import { toggleMark, ignoreWithUndo, removeImage, removeIgnored, markButtons, setPublished } from './marks.js';
import { openViewer, closeViewer, viewerHref } from './viewer.js';
import { job, enqueueRun, KIND, startAgain, runNowButton } from './job.js';
import { api as call } from './api.js';
import { openStyleEdit } from './styleedit.js';
import { COST, modelName, modelTag, tryModel, tryPicker, MODELS } from './cost.js';
import { h, thumbUrl, batchHref, batchTitle, shortDate, plural, ratingForKey, markBadge, isTyping, showError, toast, zipUrl } from './ui.js';
import { editableTitle } from './titles.js';

let view;

export async function renderBatch(el, batch, show, open) {
  view = el;
  show = FILTERS[show] ? show : 'all';
  const fresh = store.data?.batch !== batch || !view.querySelector('.grid-page');
  if (fresh) {
    store.justRated = new Set();
    view.replaceChildren(h('p', { 'aria-busy': 'true' }, 'Loading the batch…'));
    try {
      [store.data, store.styles] = await Promise.all([api('batch/' + encodeURIComponent(batch)), allStyles()]);
    } catch (err) {
      view.replaceChildren(h('p', {}, 'Could not open this batch. ', h('a', { href: '#/' }, 'Back to batches')));
      return showError(err);
    }
  }
  if (fresh || show !== store.show) {
    store.show = show;
    draw();
  }
  if (open) openViewer(open);
  else closeViewer();
}

// Read the batch again (after saving, or when new images arrive) and keep the focus where it was.
export async function reloadBatch() {
  if (!store.data) return;
  store.data = await api('batch/' + encodeURIComponent(store.data.batch));
  if (view?.querySelector('.grid-page')) draw();
}

// ------------------------------------------------------------------ drawing

function draw() {
  const d = store.data;
  const focused = document.activeElement?.dataset?.name;
  const list = visible();
  const title = d.title || batchTitle(d.batch);   // titles.json, then run.json's, then the folder name
  document.title = `${title} · taste`;
  view.replaceChildren(h('div', { class: 'grid-page' },
    h('nav', { 'aria-label': 'Breadcrumb', class: 'crumbs' },
      h('ul', {}, h('li', {}, h('a', { href: '#/' }, 'Batches')), h('li', {}, title))),
    h('header', { class: 'grid-head' },
      h('hgroup', {},
        editableTitle('h1', { class: d.title_by ? 'titled' : '' }, d.batch, title,
          { focusable: true, onSaved: (r) => { d.title = r.title || ''; d.title_by = r.by || ''; draw(); } }),
        h('p', {}, [KIND[d.kind]?.label, shortDate(d.date), plural(d.items.length, 'image'), d.seed && d.kind !== 'variations' && 'with a seed']
          .filter(Boolean).join(' · '))),
      filters()),
    batchMeta(d),
    removeAllBar(),
    finishBar(d),
    // A new variations batch has no images yet, only placeholders: still a grid, not "nothing to rate".
    list.length || pendingTiles().length || failedTiles().length
      ? h('ul', { class: 'grid', onKeydown: onGridKey },
          growing() && d.seed && seedTile(d), list.map(tile), pendingTiles(), failedTiles())
      : h('p', { class: 'empty-filter' }, FILTERS[store.show].empty),
    store.show === 'ignored' && list.length > 0 &&
      h('p', { class: 'muted small hint' }, 'To bring one back, open it and choose Restore, or press I on it here. Del removes one to the Recycle Bin.'),
  ));
  if (focused) view.querySelector(`.tile[data-name="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
}

// The numbers count by status, not by what the grid shows: an image rated during this visit stays in the
// "To rate" grid (no tile jumps away) but leaves its count at once, so the number tells what is really left.
function counts() {
  const c = { all: 0, 'to-rate': 0, rated: 0, ignored: 0 };
  for (const im of store.data.items) c[im.status === 'new' ? 'to-rate' : im.status]++;
  c.all = c['to-rate'] + c.rated;
  return c;
}

// The filters that show the whole batch as it grows: the seed, placeholders, "No image" tiles, Finish this batch.
const growing = () => store.show === 'all' || store.show === 'to-rate';

// "Remove all N ignored" (16 Dec 2026): only on the Ignored filter and only when something is ignored. One Undo for the set.
function removeAllBar() {
  const n = counts().ignored;
  if (store.show !== 'ignored' || !n) return '';
  return h('div', { class: 'remove-all' },
    h('button', { type: 'button', class: 'secondary outline', onClick: removeIgnored,
      title: 'Send the ignored images to the Recycle Bin. Ratings stay. Undo works for 60 s.' }, `Remove all ${n} ignored`),
    h('span', { class: 'muted small' }, 'To the Recycle Bin. Undo works for 60 s.'));
}

// Filters as links: each one has an address, so Back returns to the filter you were on.
// Ignored only shows when something is ignored (or you are on it): an empty filter is one more thing to read.
function filters() {
  const c = counts();
  return h('nav', { class: 'filters', 'aria-label': 'Show' },
    Object.entries(FILTERS).filter(([key]) => key !== 'ignored' || c.ignored > 0 || store.show === 'ignored').map(([key, f]) => h('a', {
      href: batchHref(store.data.batch, key), 'aria-current': store.show === key ? 'page' : null,
    }, f.label, ' ', h('span', { class: 'n' }, c[key]))));
}

// Images the running job hasn't made yet: a placeholder each, replaced as they land.
// Names are "1-palette" (variations) or "fern-3" (batch.py): split into number and kind either way.
function splitName(n) {
  let m = n.match(/^(\d+)-(.+)$/);
  if (m) return { num: m[1], kind: m[2] };
  m = n.match(/^(.+)-(\d+)$/);
  return m ? { num: m[2], kind: m[1] } : { num: '', kind: n };
}

function pendingTiles() {
  if (!job.running || job.batch !== store.data.batch || !growing()) return [];
  const have = new Set(store.data.items.map((im) => im.name));
  const failed = new Set(job.failed || []);
  const left = job.expected.filter((n) => !have.has(n) && !failed.has(n));
  const now = job.current?.name || left[0];
  return left.map((n) => {
    const { num, kind } = splitName(n);
    const making = n === now;
    return h('li', { class: 'pending-tile' },
      h('div', { class: 'frame' }, h('span', { 'aria-busy': making ? 'true' : null }, making ? 'Making…' : 'Waiting'),
        making && job.current?.subject ? h('small', { class: 'subject' }, job.current.subject) : null),
      h('div', { class: 'caption' }, h('span', { class: 'num' }, num),
        h('span', { class: 'muted' }, job.dry_run ? 'dry run' : 'about a minute each'),
        h('span', { class: 'kind', title: kind }, kind)));
  });
}

// Where the batch is on disk, where it came from, how it was made and what was made from it.
// Answers "where did my images go?" and "what was this?" without leaving the page.
function batchMeta(d) {
  const p = d.parent;
  const parentHref = p && (p.file.startsWith('seed.') ? batchHref(p.batch)
    : `#/b/${encodeURIComponent(p.batch)}/${encodeURIComponent(p.file.replace(/\.[^.]+$/, ''))}`);
  const styles = [...new Set(d.items.map((im) => im.style).filter((k) => k && !store.styles[k]?.archived))];   // switched-off styles have no runs
  return h('section', { class: 'batch-meta' },
    h('div', { class: 'meta-row' },
      h('span', { class: 'muted small' }, 'Folder'),
      h('code', { class: 'path', title: d.path }, d.rel_path),
      h('button', { class: 'ghost small', onClick: () => navigator.clipboard.writeText(d.path).then(() => toast('Folder path copied', { timeout: 2000 })) }, 'Copy path'),
      h('button', { class: 'ghost small', onClick: () => call('reveal', { method: 'POST', body: { batch: d.batch } }).catch(showError) }, 'Open folder'),
      downloadAll(d),
      h('span', { class: 'spacer' }),
      styles.length === 1 && h('button', { class: 'ghost small', onClick: () => openStyleEdit({ style: styles[0] }) }, 'Change the style…'),
      styles.length > 0 && h('a', { class: 'small', href: '#/new?mode=batch&style=' + styles.map(encodeURIComponent).join(',') },
        styles.length > 1 ? 'New run with these styles' : 'New run with this style')),
    madeWith(d),
    p && h('a', { class: 'made-from', href: parentHref },
      h('img', { src: thumbUrl(p.batch, p.file), alt: '' }),
      h('span', {}, 'Made from ', h('strong', {}, p.file.replace(/\.[^.]+$/, '')), ' in ', batchTitle(p.batch),
        d.run?.change && h('span', { class: 'muted' }, ` · asked: “${d.run.change}”`))),
    styles.length > 0 && styleSources(styles),
    d.run && runDetails(d.run),
    d.children?.length > 0 && h('div', { class: 'children' },
      h('span', { class: 'muted small' }, 'Made from images here'),
      h('ul', { class: 'child-list' }, d.children.map((c) => h('li', {},
        h('a', { href: batchHref(c.batch), title: batchTitle(c.batch) },
          c.preview ? h('img', { src: thumbUrl(c.batch, c.preview), alt: '' }) : h('span', { class: 'no-img' }),
          h('span', { class: 'small' }, `${KIND[c.kind]?.label || c.kind} of ${c.file.replace(/\.[^.]+$/, '')}`, h('br'),
            h('span', { class: 'muted' }, plural(c.images, 'image')))))))));
}

// The batch's styles, each a link to its page on Taste; a style started from your own images shows them,
// small, each opening full size (24 Nov 2026: "where are the images I made this style from?").
function styleSources(keys) {
  return h('div', { class: 'meta-row style-sources' },
    h('span', { class: 'muted small' }, keys.length > 1 ? 'Styles' : 'Style'),
    keys.map((k) => {
      const refs = store.styles[k]?.refs || [];
      return h('span', { class: 'style-source' },
        h('a', { class: 'small', href: '#/taste/' + encodeURIComponent(k), title: 'Open this style on Taste' }, styleName(k)),
        refs.length > 0 && h('span', { class: 'ref-strip small-refs', role: 'list', 'aria-label': `${styleName(k)} started from these images` },
          h('span', { class: 'muted small' }, 'started from'),
          refs.map((f, i) => h('a', { role: 'listitem', href: `/ref/${encodeURIComponent(k)}/${encodeURIComponent(f)}`, target: '_blank', rel: 'noopener',
                                      title: 'Open full size' },
            h('img', { src: `/ref/${encodeURIComponent(k)}/${encodeURIComponent(f)}`, alt: `Starting image ${i + 1}`, loading: 'lazy' })))));
    }));
}

// The images the grid shows, as one zip: the whole batch on "All", only those on another filter.
function downloadAll(d) {
  const list = visible();
  if (!list.length) return null;
  const files = list.length === d.items.length ? null : list.map((im) => im.file);
  return h('a', { class: 'ghost small', href: zipUrl(d.batch, files), download: `${d.batch}.zip`,
                  title: 'Save the full-size images the grid shows, as one zip' },
    files ? `Download these ${list.length}` : 'Download all');
}

// "Made with" (25 Nov 2026): the model or models of this batch's images, by full name.
function madeWith(d) {
  const models = [...new Set(d.items.map((im) => im.model).filter(Boolean))];
  if (!models.length) return null;
  return h('p', { class: 'small made-with' }, h('span', { class: 'muted' }, 'Made with '), models.map((m, i) => [i ? ', ' : '', modelTag(m), ' ', modelName(m)]));
}

function runDetails(r) {
  const rows = [
    ['Started', r.started && `${shortDate(r.started.slice(0, 10))} ${r.started.slice(11)} · from the ${r.by || 'web app'}`],
    ['Made with', modelName(r.model || r.route || 'codex')],
    ['Styles', r.styles?.map(styleName).join(', ')],
    ['Shape', r.ratio],
    ['Wildcard', r.kind === 'batch' ? (r.wildcards ? 'last image of each style' : 'none') : null],
    ['Changes', r.changes?.join(', ')],
    ['Asked for', r.change],
    ['Kept', r.keep?.join(', ')],
    ['Subject', r.subject],
    ['In every image', r.note],
  ].filter(([, v]) => v);
  const subjects = Object.entries(r.subjects || {}).filter(([, list]) => list?.length);
  return h('details', { class: 'run-details' },
    h('summary', { class: 'small' }, 'How it was made'),
    h('dl', {}, rows.map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)])),
    subjects.length > 0 && h('div', { class: 'small' }, subjects.map(([st, list]) => [
      h('p', { class: 'muted' }, `Subjects · ${styleName(st)}` + (r.hints?.[st] ? ` (asked: ${r.hints[st]})` : '')),
      h('ol', {}, list.map((x) => h('li', {}, x)))])));
}

// A batch that stopped early (usage limit, 3 failures in a row, Stop): one calm line and one button that makes
// the rest with the batch's own subjects and picks. Hidden while a run for this batch is running or queued.
// Remixes, variations and single images cut short by Codex's usage limit get the same bar (23 Nov 2026).
// Start again (20 Dec 2026): on a paused batch (its rest waits in a paused queue) and on one that stopped early.
// Never a second run: the server releases a queued rest, or queues only the images never made.
function finishBar(d) {
  if (!growing()) return null;
  const rest = (job.queue || []).find((q) => q.batch === d.batch);
  if (rest && job.hold?.paused && !(job.running && job.batch === d.batch)) {
    const total = rest.total || rest.expected.length, made = total - rest.expected.length;
    return h('section', { class: 'finish-bar' },
      h('p', {}, h('strong', {}, `Paused: ${made} of ${total} made.`), ` The other ${rest.expected.length} wait in the queue.`),
      h('button', { class: 'small-btn', onClick: (e) => again(d, e.currentTarget) }, 'Start again'));
  }
  const resume = d.kind !== 'batch' && d.resume?.length > 0;
  const n = resume ? d.resume.length : d.unmade?.length || 0;
  if (!n) return null;
  const busy = (job.running && job.batch === d.batch) || !!rest;
  if (busy) return null;
  return h('section', { class: 'finish-bar' },
    h('p', {},
      h('strong', {}, resume ? `${plural(n, 'image')} never made.` : `${n} of ${d.planned} images were never made.`),
      ' ', resume ? 'The run stopped early: Codex hit its usage limit.'
        : d.unmade_why ? `The run stopped early: ${d.unmade_why}.` : 'The run stopped before the end.',
      h('br'),
      h('span', { class: 'muted small' }, (resume ? 'Same prompts as the first run' : 'Same subjects and picks as the first run') + ` · about ${n * COST.minutes} min · ≈ `
        + `${(n * COST.fiveLow).toFixed(0)}–${(n * COST.fiveHigh).toFixed(0)} % of the five-hour window`)),
    h('span', { class: 'try-row' },
      runNowButton((e) => again(d, e.currentTarget, { n, now: true }), { cls: 'secondary outline small-btn' }),
      h('button', { class: 'small-btn', onClick: (e) => again(d, e.currentTarget, { n }) }, `Start again (${plural(n, 'image')})`)));
}

async function again(d, btn, { n = 0, now = false } = {}) {
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  try {
    const res = await startAgain(d.batch, { now });
    toast(res.released ? 'Going on with this batch'
      : now ? `The last ${plural(n, 'image')} run next. The run going finishes the image it is on, then goes on after it.`
      : res.position <= 1 ? `Making the last ${plural(n, 'image')}` : `Start again queued, number ${res.position}`);
    draw();
  } catch (err) {
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    showError(err);
  }
}

// Images that were tried and gave nothing: say exactly why (read from Codex's log, 23 Nov 2026), offer one retry.
function failReason(r = {}, route = 'codex') {
  if (route === 'cloudflare') {   // tried with FLUX (23 Nov 2026)
    if (r.code === 'limit') return ["FLUX's free images ran out", 'Not about the image. The app checks every hour; New run shows when FLUX is back, then retry.'];
    if (r.code === 'filter') return ["Blocked by FLUX's filter too", "Cloudflare's rules refused it as well. Change the prompt (Remix) or keep it for the local route."];
    return ['FLUX gave no image', 'A retry usually works.'];
  }
  if (r.code === 'limit') return ['Codex hit its usage limit', 'Not about the image: retry after the limit resets, or Resume all on Batches.'];
  if (r.code === 'filter') return [
    'Blocked by the safety filter' + (r.about ? ` (${r.about})` : ''),
    r.stage === 'input' ? 'It refused the prompt itself: a retry gives the same answer; change the prompt (Remix).'
      : r.stage === 'output' ? 'It refused the finished image: a retry sometimes passes.' : 'A retry sometimes passes.'];
  if (r.code === 'timeout') return ['Codex timed out', 'It ran over 15 minutes and was stopped. A retry usually works.'];
  return ['No image', 'Codex gave no reason.'];
}

function failedTiles() {
  if (!growing()) return [];
  const waiting = new Set(job.running && job.batch === store.data.batch ? job.expected : []);
  const queued = new Set((job.queue || []).filter((q) => q.batch === store.data.batch).flatMap((q) => q.expected));
  return (store.data.failed || []).filter((f) => !waiting.has(f.name)).map((f) => { const [what, why] = failReason(f.reason, f.route); return h('li', { class: 'failed-tile' },
    h('div', { class: 'frame' },
      h('strong', {}, what),
      h('small', {}, why, ' Log: ', h('code', {}, `${f.name}.codex.log`)),
      h('div', { class: 'failed-actions' },
        queued.has(f.name) ? h('span', { class: 'small' }, 'Retry queued')
          : h('button', { class: 'secondary outline small-btn', onClick: (e) => retry(f, e.currentTarget) }, 'Retry once'),
        !queued.has(f.name) && runNowButton((e) => retry(f, e.currentTarget, true), { cls: 'secondary outline small-btn' }),
        !queued.has(f.name) && f.reason?.code === 'filter' && f.route === 'codex'
          && h('span', { class: 'try-row' }, h('button', { class: 'secondary outline small-btn', title: 'The same prompt made with another model: free, its own rules',
            onClick: (e) => tryFlux(f, e.currentTarget) }, 'Try with'), tryPicker()),
        f.prompt && h('button', { class: 'ghost small', onClick: () => navigator.clipboard.writeText(f.prompt).then(() => toast('Prompt copied', { timeout: 2000 })) }, 'Copy prompt'))),
    h('div', { class: 'caption' }, h('span', { class: 'num' }, '–'), h('span', { class: 'style' }, styleName(f.style)),
      h('span', { class: 'kind' }, f.name))); });
}

async function tryFlux(f, btn) {
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  try {
    const m = tryModel();
    await call('blocked/flux', { method: 'POST', body: { batch: store.data.batch, name: f.name, model: m } });
    toast(`Trying ${f.name} with ${MODELS[m].badge}`);
  } catch (err) {
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    showError(err);
  }
}

async function retry(f, btn, now = false) {
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  try {
    const res = await enqueueRun({ kind: 'retry', batch: store.data.batch, name: f.name }, { now });
    toast(now ? `Retry of ${f.name} runs next. The run going finishes the image it is on, then goes on after it.` : res.position <= 1 ? `Trying ${f.name} again` : `Retry of ${f.name} queued, number ${res.position}`);
  } catch (err) {
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    showError(err);
  }
}

function seedTile(d) {
  return h('li', { class: 'seed-tile' },
    h('div', { class: 'frame' }, h('img', { src: thumbUrl(d.batch, d.seed), alt: 'Seed image of this batch', loading: 'lazy' })),
    h('div', { class: 'caption' }, h('span', { class: 'num' }, 'S'), h('span', {}, 'Seed'),
      h('span', { class: 'muted' }, 'hold S in the large view to compare')));
}


function tile(im) {
  const why = im.saved?.why || im.draft?.why;
  const label = `${im.number}. ${styleName(im.style)}, ${kindOf(im)}` +
    (im.draft?.rating ? `, marked ${im.draft.rating === 'keep' ? 'up' : 'down'}` : '');
  return h('li', {},
    h('a', { href: viewerHref(im.name), class: 'tile', dataset: { name: im.name }, 'aria-label': label,
             onClick: (e) => { e.preventDefault(); openViewer(im.name, { push: true }); } },
      h('div', { class: 'frame' },
        h('img', { src: thumbUrl(store.data.batch, im.file, im.mtime), alt: '', loading: 'lazy' }),
        markBadge(im)),
      h('div', { class: 'caption' },
        h('span', { class: 'num' }, im.number),
        h('span', { class: 'style' }, styleName(im.style)),
        modelTag(im.model),
        h('span', { class: 'kind', title: kindOf(im) }, kindOf(im))),
      why && h('div', { class: 'why' }, why)),
    // Mark without opening the image. Saved ratings are read-only, ignored images can't be marked.
    // Publish (23 Nov 2026) sits in the free third column, also for rated images.
    im.status !== 'ignored' && h('div', { class: 'tile-actions' },
      !im.saved && markButtons(im, { inGrid: true }),
      h('button', { type: 'button', class: 'mark-btn tile-publish', 'aria-pressed': String(!!im.published), tabindex: '-1',
        title: 'Show this image on the public gallery site: only the image, its style name, date and subject, never the style text',
        onClick: () => togglePublish(im) },
      h('span', { 'aria-hidden': 'true' }, im.published ? '◉' : '○'), im.published ? ' Published ' : ' Publish ', h('kbd', {}, 'P'))));
}

const togglePublish = (im) => setPublished(im, store.data.batch, !im.published).then(() => changed(im.name, 'publish')).catch(() => {});

// Redraw one tile (or remove it if it no longer fits the filter) instead of the whole grid:
// no image reloads, no lost scroll, focus stays put.
onChange((name, kind) => {
  if (kind === 'saved' || kind === 'reload') return reloadBatch().catch(showError);
  if (kind === 'job') {   // progress: only the placeholders change
    if (!view?.querySelector('.grid-page')) return;
    const ul = view.querySelector('.grid');
    const here = job.running && store.data?.batch === job.batch;
    // The run for this batch ended while another one took over the header: read the batch once more,
    // so the placeholders give way to the images (or to a "No image" tile).
    if (!here && ul?.querySelector('.pending-tile')) return reloadBatch().catch(showError);
    if (store.data?.batch !== job.batch) return;
    if (!ul) return draw();
    const bar = finishBar(store.data), oldBar = view.querySelector('.finish-bar');
    if (!bar) oldBar?.remove();   // a run for this batch started
    else if (oldBar && oldBar.textContent !== bar.textContent && !oldBar.contains(document.activeElement)) oldBar.replaceWith(bar);
    ul.querySelectorAll('.pending-tile').forEach((li) => li.remove());
    ul.querySelector('.failed-tile') ? ul.querySelector('.failed-tile').before(...pendingTiles()) : ul.append(...pendingTiles());
    return;
  }
  if (!view?.querySelector('.grid-page') || !name) return;
  const im = item(name);
  const old = view.querySelector(`.tile[data-name="${CSS.escape(name)}"]`)?.closest('li');
  const fits = im && FILTERS[store.show].test(im);
  if (old && fits) {
    const hadFocus = old.contains(document.activeElement);
    const fresh = tile(im);
    old.replaceWith(fresh);
    if (hadFocus) fresh.querySelector('.tile').focus({ preventScroll: true });
  } else if (old && !fits) {
    const next = old.nextElementSibling || old.previousElementSibling;
    const hadFocus = old.contains(document.activeElement);
    old.remove();
    if (hadFocus) next?.querySelector('.tile')?.focus({ preventScroll: true });
    if (!view.querySelector('.grid .tile')) return draw();
  } else if (!old && fits) {
    return draw();
  }
  view.querySelector('.filters')?.replaceWith(filters());
  const bar = view.querySelector('.remove-all');
  if (bar) { const next = removeAllBar(); next ? bar.replaceWith(next) : bar.remove(); }
});

// ------------------------------------------------------------------ keyboard in the grid

function onGridKey(e) {
  if (isTyping(e) || e.ctrlKey || e.metaKey || e.altKey) return;
  const el = e.target.closest('.tile');
  if (!el) return;
  const tiles = [...view.querySelectorAll('.grid .tile')];
  const i = tiles.indexOf(el);
  const cols = tiles.filter((t) => t.offsetTop === tiles[0].offsetTop).length || 1;
  const move = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: cols, ArrowUp: -cols }[e.key];
  if (move) {
    e.preventDefault();
    tiles[Math.max(0, Math.min(tiles.length - 1, i + move))].focus();
    return;
  }
  const key = e.key.toLowerCase();
  const name = el.dataset.name;
  const rating = ratingForKey(key);
  if (rating) {
    e.preventDefault();
    toggleMark(name, rating);
  } else if (key === 'i') {
    e.preventDefault();
    ignoreWithUndo(name);
  } else if (key === 'delete') {
    e.preventDefault();
    removeImage(name);
  } else if (key === 'p' && item(name) && item(name).status !== 'ignored') {
    e.preventDefault();
    togglePublish(item(name));
  }
}
