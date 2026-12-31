// Large view: one image at full size, its details, and the marks. A modal <dialog>, so focus stays
// inside it, the page behind is inert, and Esc closes it.
import { store, item, styleName, kindOf, onChange, changed, visible } from './store.js';
import { toggleMark, setWhy, flushWhy, removeImage, markButtons, setPublished, publishButton } from './marks.js';
import { moreMenu } from './menu.js';
import { openRemix } from './remix.js';
import { openNote, noteBox } from './notes.js';
import { openFixBody } from './fixbody.js';
import { openStyleEdit } from './styleedit.js';
import { openSetStyle, setStyleButton, onStyled } from './setstyle.js';
import { similarRow } from './similar.js';
import { historySection } from './history.js';
import { modelName, modelTag, modelBadge } from './cost.js';
import { enqueueRun, runNowButton, KIND } from './job.js';
import { openAdjust, stopAdjust, adjusting, takeResume } from './adjust.js';
import { h, imgUrl, thumbUrl, batchHref, batchTitle, shortDate, RATING_LABELS, ratingForKey, markBadge, isTyping, toast, showError, downloadLink, fullscreenButton, toggleFullscreen, cornerBadge, cornerMark, styleLink, batchLink } from './ui.js';

// What each variation type keeps and changes (scripts/variations.py).
const CHANGES = {
  palette: 'Palette and light pulled to the style; subject and framing kept.',
  subject: 'New subject; palette, light and framing kept.',
  composition: 'New framing; palette and subject kept.',
  mood: 'Other time of day; subject and framing kept.',
};

let dlg, img, seedTag, bar, panel, prevBtn, nextBtn, canvas, badge, mark;
let order = [];        // names to step through: the grid's list when the view opened
let index = 0;
let fit = true;        // fit to the window, or 1:1 pixels
let skipCancel = false;

export const viewerHref = (name) =>
  `#/b/${encodeURIComponent(store.data.batch)}/${encodeURIComponent(name)}?show=${store.show}`;
const current = () => item(order[index]);
const badgesOf = (im) => ({ model: im.model && modelBadge(im.model), style: im.style && styleName(im.style), published: im.published });

function build() {
  canvas = h('div', { class: 'canvas fit', onClick: toggleFit, 'data-ux': 'Zoom picture', title: 'Click: real pixels, click again to fit (key 1)' },
    img = h('img', { alt: '' }),
    seedTag = h('span', { class: 'seed-tag', hidden: true }, 'Seed'));
  badge = cornerBadge(img, canvas);
  mark = cornerMark(img, canvas);
  dlg = h('dialog', { class: 'viewer', 'aria-label': 'Large view', tabindex: '-1' },
    h('div', { class: 'stage' },
      bar = h('div', { class: 'stage-bar' }),
      canvas,
      mark.el,
      prevBtn = h('button', { class: 'nav prev', 'aria-label': 'Previous image', onClick: () => go(-1) }, '‹'),
      nextBtn = h('button', { class: 'nav next', 'aria-label': 'Next image', onClick: () => go(1) }, '›')),
    panel = h('aside', { class: 'panel', 'aria-label': 'Details and rating' }));
  dlg.addEventListener('cancel', (e) => {   // Esc
    e.preventDefault();
    if (adjusting()) return;   // Adjust has its own Esc
    if (skipCancel) { skipCancel = false; return; }
    requestClose();
  });
  // Keys are heard on the whole window while the view is open, so they work wherever the focus is.
  window.addEventListener('keydown', (e) => { if (dlg.open) onKey(e); });
  window.addEventListener('keyup', (e) => { if (dlg.open && e.key.toLowerCase() === 's') showSeed(false); });
  window.addEventListener('blur', () => showSeed(false));
  document.body.append(dlg);
}

// push: true when opened from the grid, so the browser's Back button closes the view.
export function openViewer(name, { push = false } = {}) {
  if (!item(name)) return;
  if (!dlg) build();
  if (push) history.pushState({ viewer: true }, '', viewerHref(name));
  const again = dlg.open && adjusting() && order[index] === name;   // the batch was read again under an open Adjust
  if (!dlg.open || !order.includes(name)) {
    const names = visible().map((im) => im.name);
    order = names.includes(name) ? names : store.data.items.map((im) => im.name);   // not in this filter: step through the whole batch
  }
  index = order.indexOf(name);
  if (again) return drawPanel(current());
  const opening = !dlg.open;
  if (opening) dlg.showModal();
  draw();
  if (opening) dlg.focus();   // the dialog itself, not a button that the next draw may replace
  const back = takeResume(store.data.batch, current()?.file);   // Undo after Adjust was left
  if (back) adjustOf(current(), back);
}

// refocus: false when leaving for another page, so the grid behind does not scroll to the tile.
// Returns true when the view was open.
export function closeViewer({ refocus = true } = {}) {
  if (!dlg?.open) return false;
  stopAdjust();
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  const name = order[index];
  flushWhy();
  showSeed(false);
  dlg.close();
  if (refocus) document.querySelector(`.tile[data-name="${CSS.escape(name)}"]`)?.focus({ preventScroll: false });
  return true;
}

function requestClose() {
  if (history.state?.viewer) history.back();   // the router then calls closeViewer()
  else {
    history.replaceState(null, '', batchHref(store.data.batch, store.show));
    closeViewer();
  }
}

function go(step) {
  const next = Math.max(0, Math.min(order.length - 1, index + step));
  if (next === index) return;
  flushWhy();
  index = next;
  history.replaceState(history.state, '', viewerHref(order[index]));
  draw();
}

// ------------------------------------------------------------------ drawing

function draw() {
  stopAdjust();
  const im = current();
  if (!im) return requestClose();
  const d = store.data;
  img.src = imgUrl(d.batch, im.file, im.mtime);
  img.alt = `${im.number}. ${styleName(im.style)}, ${kindOf(im)}`;
  canvas.className = `canvas ${fit ? 'fit' : 'actual'}`;
  badge.set(badgesOf(im));
  mark.set(markBadge(im));
  prevBtn.disabled = index === 0;
  nextBtn.disabled = index === order.length - 1;
  bar.replaceChildren(...[   // replaceChildren would print "null": drop the empty parts first
    h('a', { class: 'home', href: '#/' }, 'Batches'),   // the header is hidden behind the view: the way home
    h('span', { class: 'muted', 'aria-hidden': 'true' }, '›'),
    h('button', { class: 'ghost batch-name', onClick: requestClose, title: 'Back to the batch (Esc)' }, batchTitle(d.batch)),
    h('span', { class: 'muted' }, `${index + 1} of ${order.length}`),
    h('span', { class: 'spacer' }),
    d.seed && h('span', { class: 'muted small seed-hint' }, 'Hold ', h('kbd', {}, 'S'), ' to see the seed'),
    downloadLink(d.batch, im.file),
    // One steady label with a pressed state: "Fit" named the state, so it read like an action that did nothing.
    h('button', { class: 'ghost zoom-btn', onClick: toggleFit, 'aria-pressed': String(!fit),
                  title: '1: real pixels (scroll to look around); press again to fit' }, '1 : 1'),
    fullscreenButton()].filter(Boolean));
  drawPanel(im);
  // Load the neighbours now, so the next arrow press shows the image at once.
  for (const j of [index - 1, index + 1]) {
    const n = item(order[j]);
    if (n) new Image().src = imgUrl(d.batch, n.file, n.mtime);
  }
}

function drawPanel(im) {
  panel.replaceChildren(
    h('header', { class: 'panel-head' },
      h('span', { class: 'num' }, im.number), h('h2', {}, im.style ? styleLink(im.style, store.styles) : setStyleButton(() => setStyleOf(im))),
      h('span', { class: 'kind', title: kindOf(im) }, kindOf(im))),
    markSection(im),
    actions(im),
    noteBox(store.data.batch, im.name),
    historySection(im, store.data.batch),
    similarRow(im, store.data.batch, !!im.style),
    details(im),
    h('footer', { class: 'keys muted small' },
      h('kbd', {}, '←'), h('kbd', {}, '→'), ' move  ', h('kbd', {}, 'U'), h('kbd', {}, 'D'),
      ' up / down  ', h('kbd', {}, 'Enter'), ' why  ', h('kbd', {}, 'Del'), ' remove  ', h('kbd', {}, 'R'), ' or ', h('kbd', {}, 'V'), ' remix  ',
      h('kbd', {}, 'P'), ' publish  ', h('kbd', {}, 'E'), ' change style  ', h('kbd', {}, 'C'), ' note  ', h('kbd', {}, '1'), ' real pixels  ',
      h('kbd', {}, 'F'), ' full screen  ', h('kbd', {}, 'Esc'), ' close'));
}

function markSection(im) {
  if (im.saved) {
    return h('section', { class: 'mark-box' },
      h('p', { class: 'saved-note' }, markBadge(im), ' ',
        h('strong', {}, RATING_LABELS[im.saved.rating].label), im.saved.why && ` – ${im.saved.why}`),
      h('p', { class: 'muted small' }, `Saved on ${shortDate(im.saved.date)}. Saved ratings are read-only.`));
  }
  const r = im.draft?.rating;
  const st = () => styleLink(im.style, store.styles);   // a new link each time: one node can stand in one place only
  const parts = { light: 'light', composition: 'framing', mood: 'mood', palette: 'palette', detail: 'detail' };
  const moved = (im.moves || []).map((k) => parts[k] || k);
  const list = moved.length > 1 ? `${moved.slice(0, -1).join(', ')} and ${moved.at(-1)}` : moved[0];
  const status = !r ? 'Not marked yet. A mark counts at once and steers the next runs of this style.'
    : [r === 'keep' && im.kept ? ['Saved, and now an example of ', st(), '. '] : 'Saved. ', list
      ? ['New ', st(), ` runs lean ${r === 'keep' ? 'toward' : 'away from'} this image's ${list}, and its subject.`]
      : [r === 'keep' && im.kept ? '' : ['Counts for ', st(), '. '], 'Press the same thumb again to take it back.']];
  return h('section', { class: 'mark-box' },
    markButtons(im),
    h('input', {
      type: 'text', class: 'why', value: im.draft?.why || '', maxlength: 300, 'aria-label': 'Why',
      placeholder: 'Why? a few words (optional)',
      onInput: (e) => setWhy(im.name, e.target.value),
      onKeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); e.target.blur(); go(1); } },
    }),
    h('p', { class: 'muted small status' }, status));
}

function actions(im) {
  return h('section', { class: 'actions' },
    publishButton(im, () => publishOf(im)),
    h('button', { class: 'secondary outline', onClick: () => remixOf(im), title: 'More images from this one, in its style: pick what changes, how close, how many' }, 'Remix… ', h('kbd', {}, 'R')),
    h('button', { class: 'secondary outline adjust-btn', onClick: () => adjustOf(im), title: 'Light, colour, palette, crop and finish, without AI. Saves a new image; this one stays as it is.' }, 'Adjust…'),
    moreMenu(
      h('button', { type: 'button', onClick: () => fixOf(im), title: 'Say what is wrong with an arm, hand, leg or foot: that part is repaired in a new image, the rest stays' }, 'Fix the body…'),
      im.style && h('button', { type: 'button', onClick: () => styleOf(im), title: 'Say what should change in this style; it applies to the next images' }, 'Change the style… ', h('kbd', {}, 'E')),
      h('button', { type: 'button', onClick: () => noteOn(im), title: 'Feedback for Claude: on this image or its style' }, 'Note for Claude… ', h('kbd', {}, 'C')),
      h('button', { type: 'button', onClick: () => removeImage(im.name), title: 'Send this image to the Recycle Bin. A rating you gave stays. The message offers Undo.' }, 'Remove ', h('kbd', {}, 'Del'))),
    // After More, so nothing moves when Down brings it up.
    isDown(im) && h('button', { class: 'secondary outline', onClick: (e) => redoOf(im, e.currentTarget),
      title: 'Make this image again with the same prompt and a new random start, plus a line asking for a natural body; your why says what to fix' }, 'Redo, fix the body'),
    isDown(im) && runNowButton((e) => redoOf(im, e.currentTarget, true)));
}

// changed() redraws this panel and the grid tile underneath.
const publishOf = (im) => setPublished(im, store.data.batch, !im.published).then(() => changed(im.name, 'publish')).catch(() => {});
const remixOf = (im) => openRemix({ batch: store.data.batch, file: im.file, label: `#${im.number}`, style: im.style, prompt: im.prompt });
// Adjust (31 Dec 2026): sliders in place of this panel. here / again / address: how its Undo finds the way back.
function adjustOf(im, state) {
  const batch = store.data.batch;
  if (!fit) toggleFit();
  openAdjust({ dlg, panel, canvas, img, im, batch, address: viewerHref(im.name),
    here: () => dlg.open && store.data.batch === batch && current()?.file === im.file, again: (s) => adjustOf(current(), s),
    onSaved: (res) => {   // "Made from this" and the batch page name the new image at once
      if (store.data.batch !== batch) return;
      (store.data.children ||= []).push({ batch: res.batch, file: im.file, kind: 'adjust', images: 1, preview: res.file });
      changed(im.name, 'adjust');
    } }, state);
}
// Redo, fix the body (27 Nov 2026): only on a turned-down image, where a broken body is the usual reason.
const isDown = (im) => ['no', 'almost'].includes(im.saved?.rating || im.draft?.rating);
async function redoOf(im, btn, now = false) {
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  try {
    await flushWhy();
    const res = await enqueueRun({ kind: 'redo', batch: store.data.batch, file: im.file, why: im.draft?.why || im.saved?.why || '' }, { now });
    toast(now ? `Redo of #${im.number} runs next. The run going finishes the image it is on, then goes on after it.` : res.position <= 1 ? `Making #${im.number} again, body fixed` : `Redo of #${im.number} queued, number ${res.position}`);
  } catch (err) {
    showError(err);
  } finally {
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
  }
}
const fixOf = (im) => openFixBody({ batch: store.data.batch, file: im.file, label: `#${im.number}`, why: isDown(im) ? im.draft?.why || im.saved?.why || '' : '' });
const styleOf = (im) => im.style && openStyleEdit({ style: im.style, batch: store.data.batch, name: im.name, file: im.file, label: `#${im.number}` });
const setStyleOf = (im) => openSetStyle({ batch: store.data.batch, name: im.name, file: im.file, label: `#${im.number}` });
const noteOn = (im) => openNote({ batch: store.data.batch, name: im.name, file: im.file, label: `#${im.number}`, style: im.style, onSaved: () => document.querySelector('dialog.viewer .note-box')?.redraw() });

// Batches made from this image (variations, remixes), newest last: where its "children" went.
function madeFromThis(im) {
  const kids = (store.data.children || []).filter((c) => c.file === im.file);
  if (!kids.length) return '–';
  return h('ul', { class: 'plain kid-links' }, kids.map((c) => h('li', {},
    KIND[c.kind]?.label || 'Variations', ' · ', batchLink(c.batch),
    h('small', { class: 'muted' }, ` (${c.images})`))));
}

function details(im) {
  const st = store.styles[im.style];
  const rows = [
    ['Style', h('span', {}, styleLink(im.style, store.styles), st && h('span', { class: 'swatches', 'aria-hidden': 'true' },
      st.palette.map((c) => h('i', { style: { background: c } }))))],
    ['Change', im.change ? h('span', {}, h('strong', {}, im.change), h('br'), h('small', { class: 'muted' }, CHANGES[im.change] || '')) : '–'],
    ['Made with', im.model ? h('span', {}, modelTag(im.model), ' ', modelName(im.model)) : '–'],
    ['Made as', im.mode || '–'],
    ['Made from this', madeFromThis(im)],
    ['Seed', im.seed ? h('span', { class: 'seed-cell' },
      store.data.seed && h('img', { src: thumbUrl(store.data.batch, store.data.seed), alt: '' }), im.seed) : '–'],
    ['Size', im.width ? `${im.width} × ${im.height}` : '–'],
    ['Made', [im.date && shortDate(im.date), im.time, im.seconds && `${im.seconds} s`].filter(Boolean).join(' · ') || '–'],
  ];
  return h('section', { class: 'details' },
    h('dl', {}, rows.map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)])),
    h('div', { class: 'prompt-head' }, h('span', {}, 'Prompt'),
      im.prompt && h('button', { class: 'ghost small', onClick: () => copy(im.prompt) }, 'Copy')),
    h('p', { class: 'prompt' }, im.prompt || 'No prompt in runs.csv for this image.'));
}

async function copy(text) {
  await navigator.clipboard.writeText(text);
  toast('Prompt copied', { timeout: 2000 });
}

// The current item changed (a mark): redraw the panel, but never under the cursor of the "why" field.
onChange((name, kind) => {
  if (kind === 'remove' && dlg?.open) return stepAfterRemove(name);
  if (!dlg?.open || name !== order[index] || kind === 'why') return;
  drawPanel(current());
  mark.set(markBadge(current()));
  badge.set(badgesOf(current()));   // Publish puts the ◉ on the picture
});

// A style was set (or taken back) here or in the Gallery's large view: the panel, the badge and the tiles follow.
onStyled(({ batch, names, style, kept }) => {
  if (store.data?.batch !== batch) return;
  for (const name of names) {
    const im = item(name);
    if (!im) continue;
    im.style = style;
    im.kept = kept.includes(name);
    changed(name, 'mark');
  }
  if (dlg?.open && current()) img.alt = `${current().number}. ${styleName(current().style)}, ${kindOf(current())}`;
});

// ------------------------------------------------------------------ actions and keys

// An image was removed (16 Dec 2026): leave it out of the list, show its neighbour, or close when nothing is left.
function stepAfterRemove(name) {
  const i = order.indexOf(name);
  if (i < 0) return;
  order.splice(i, 1);
  if (!order.length) return requestClose();
  index = Math.min(i < index ? index - 1 : index, order.length - 1);
  history.replaceState(history.state, '', viewerHref(order[index]));
  draw();
}

function toggleFit() {
  if (adjusting()) return;   // the picture stays in place under the divider
  fit = !fit;
  draw();
  if (!fit) canvas.scrollTo((canvas.scrollWidth - canvas.clientWidth) / 2, (canvas.scrollHeight - canvas.clientHeight) / 2);
}

// Hold S: the seed replaces the image until the key is released. Flicking between two images in place
// makes differences jump out (change detection), better than looking left and right.
function showSeed(on) {
  const d = store.data;
  if (!dlg?.open || !d?.seed || seedTag.hidden === !on) return;
  seedTag.hidden = !on;
  badge.el.hidden = on;   // the seed was not made by this model
  mark.el.hidden = on;    // nor is the thumb about the seed
  const im = current();
  img.src = on ? imgUrl(d.batch, d.seed) : imgUrl(d.batch, im.file, im.mtime);
}

function onKey(e) {
  if (adjusting()) return;   // no key marks, removes or changes the picture meanwhile
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if ([...document.querySelectorAll('dialog[open]')].some((d) => d !== dlg)) return;   // another dialog on top (or the Gallery large view) has the keys
  if (isTyping(e)) {
    // Esc in the field leaves the field, not the view. (Some browsers still fire "cancel"; skip that one.)
    if (e.key === 'Escape') { skipCancel = true; e.target.blur(); setTimeout(() => { skipCancel = false; }, 0); }
    return;
  }
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const im = current();
  const rating = ratingForKey(key);
  if (rating) toggleMark(im.name, rating);
  else if (key === 'ArrowRight') go(1);
  else if (key === 'ArrowLeft') go(-1);
  else if (key === 'Home') go(-index);
  else if (key === 'End') go(order.length);
  else if (key === 'p') publishOf(im);
  else if (key === 'Delete') removeImage(im.name);
  else if (key === '1') toggleFit();
  else if (key === 'f') toggleFullscreen();
  else if (key === 'v') remixOf(im);   // V and R open the same dialog (habit)
  else if (key === 'r') remixOf(im);
  else if (key === 'c') noteOn(im);
  else if (key === 'e') styleOf(im);
  else if (key === 's') { if (!e.repeat) showSeed(true); }
  else if (key === 'Enter' && !e.target.closest('button, a')) panel.querySelector('.why')?.focus();
  else return;
  e.preventDefault();
}
