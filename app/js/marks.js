// Marking. Optimistic: the screen changes at once, the server is told in the background,
// and if it refuses, the change is rolled back with a message. Rating stays as fast as the key press.
// Since 21 Nov 2026 a mark is saved the moment it is made (no drafts, no Save step) and can be changed or taken
// back at any time; each one also moves how the style's next runs lean (scripts/leaning.py).
import { api } from './api.js';
import { store, item, changed } from './store.js';
import { h, RATINGS, showError, toast } from './ui.js';

const statusOf = (im) => (im.draft?.rating ? 'rated' : 'new');

async function sendMark(im) {
  const res = await api('mark', { method: 'PUT', body: {
    batch: store.data.batch, name: im.name, rating: im.draft?.rating ?? null, why: im.draft?.why ?? '' } });
  im.kept = res.kept;     // an Up made it an example of its style (scripts/examples.py)
  im.moves = res.moves;   // which parts of the style's prompt this mark moves: shown under the buttons
  changed(im.name, 'why');
  return res;
}

// Same mark again clears it, so every mark can be undone with the key that made it.
export async function toggleMark(name, rating) {
  const im = item(name);
  if (!im) return;
  const before = { draft: im.draft, status: im.status, kept: im.kept };
  const next = im.draft?.rating === rating ? null : rating;
  im.draft = next || im.draft?.why ? { rating: next, why: im.draft?.why || '' } : null;
  im.kept = next === 'keep' && !!im.style;
  im.status = statusOf(im);
  store.justRated.add(name);   // stays in the "To rate" grid until the page is read again: no tile jumps away
  changed(name, 'mark');
  try {
    await sendMark(im);
  } catch (err) {
    Object.assign(im, before);
    changed(name, 'mark');
    showError(err);
  }
}

// The "why" is saved a second after the last key (each save is a row in ratings.csv), or when leaving the image.
// A why without a mark waits on the page until a thumb is pressed.
const pending = new Map();
export function setWhy(name, why) {
  const im = item(name);
  if (!im) return;
  im.draft = { rating: im.draft?.rating ?? null, why };
  clearTimeout(pending.get(name));
  if (!im.draft.rating) return;
  pending.set(name, setTimeout(() => { pending.delete(name); sendMark(im).catch(showError); }, 1000));
}

// Send any waiting "why" now (before saving, or when leaving an image).
export async function flushWhy() {
  const jobs = [...pending.keys()].map((name) => {
    clearTimeout(pending.get(name));
    pending.delete(name);
    return sendMark(item(name));
  });
  await Promise.all(jobs).catch(showError);
}

// All removals share one message (23 Dec 2026): each had its own for the full 60 s, so a few in a row covered the
// picture. It names the latest one and leaves 10 s after it; Undo brings back the latest, then offers the one before.
const UNDO_SHOWN = 10000;
let removals = [];   // what the message can still undo, oldest first: {res, label, onBack, until}
let closeRemoved = null;
let redrawing = false;

function showRemoved() {
  if (closeRemoved) { redrawing = true; closeRemoved(); redrawing = false; }
  removals = removals.filter((r) => r.until > Date.now());
  const last = removals.at(-1);
  if (!last) return;
  const rest = removals.slice(0, -1);   // kept here: the Undo button closes the message, which empties the list
  const more = rest.length;
  closeRemoved = toast(`${last.label} removed to the Recycle Bin${more ? `, and ${more} before it` : ''}.`, {
    action: more ? 'Undo last' : 'Undo', timeout: Math.min(UNDO_SHOWN, last.until - Date.now()),
    onAction: () => { removals = rest; showRemoved(); undoRemoval(last); },
    onClose: () => { closeRemoved = null; if (!redrawing) removals = []; },
  });
}

async function undoRemoval(last) {
  try {
    await api('remove/undo', { method: 'POST', body: { id: last.res.id } });
    last.onBack(last.res);
    toast('Back where it was', { timeout: 2500 });
  } catch (err) {
    showError(err);
  }
}

// Remove (16 Dec 2026): the image goes to the Windows Recycle Bin. The server holds it 60 s,
// so Undo is a move back; a rating already given stays. Not optimistic: a file really moves, so the screen changes
// when the server says yes. body: {name}; onGone / onBack redraw the page that asked.
export const PUBLISHED_MSG = 'Take it out of the public gallery first';
export async function removeWithUndo(batch, body, label, { onGone, onBack }) {
  let res;
  try {
    res = await api('remove', { method: 'POST', body: { batch, ...body } });
  } catch (err) {
    showError(err);
    return null;
  }
  onGone(res);
  removals.push({ res, label, onBack, until: Date.now() + res.seconds * 1000 });
  showRemoved();
  return res;
}

// Batch page.
export async function removeImage(name) {
  const im = item(name);
  if (!im) return null;
  if (im.published) return toast(PUBLISHED_MSG);
  return removeWithUndo(store.data.batch, { name }, `#${im.number}`, {
    onGone: () => { store.data.items = store.data.items.filter((x) => x.name !== name); changed(name, 'remove'); },
    onBack: () => changed(null, 'reload'),
  });
}

// The star on a style's page: take an image out of its style's examples, or put it back, its rating untouched. An Up
// makes the image an example by itself (22 Dec 2026: Up and Keep are one button). New runs send up to 2 with each image.
export async function setKept(im, batch, kept) {
  const before = im.kept;
  im.kept = kept;
  try {
    const res = await api('keep', { method: 'POST', body: { batch, name: im.name, kept } });
    toast(kept ? `An example of its style (${res.count} now): new runs send up to 2 along with each image. Press the star again to undo.`
      : 'No longer an example; its rating stays. Press the star again to undo.',
      { timeout: 3500 });
    return res;
  } catch (err) {
    im.kept = before;
    showError(err);
    throw err;
  }
}

// Pick (or take back) an image for the public gallery site (23 Nov 2026). Quiet and reversible, like a thumb.
export async function setPublished(im, batch, published) {
  const before = im.published;
  im.published = published;
  try {
    const res = await api('publish', { method: 'POST', body: { batch, name: im.name, published } });
    const soon = res.live ? ' The site updates in about 5 minutes.' : '';
    toast(published ? `Picked for the public gallery (${res.count} picked).${soon} Press the button again to take it back.` : `Taken back from the public gallery.${soon}`,
      { timeout: res.live ? 5000 : 3500 });
    return res;
  } catch (err) {
    im.published = before;
    showError(err);
    throw err;
  }
}

export function publishButton(im, onClick) {
  return h('button', { type: 'button', class: 'secondary outline publish-btn', 'aria-pressed': String(!!im.published), onClick,
    title: 'Show this image on the public gallery site: only the image, its style name, date and subject, never the style text' },
  h('span', { 'aria-hidden': 'true' }, im.published ? '◉' : '○'), im.published ? ' In public gallery ' : ' Publish ', h('kbd', {}, 'P'));
}

// Up / Down buttons, the same in the large view and under each grid tile.
// In the grid they stay out of the Tab order (tabindex -1): the keyboard already marks the focused tile with U / D.
export function markButtons(im, { inGrid = false } = {}) {
  const r = im.draft?.rating;
  return h('div', { role: 'group', class: `marks${inGrid ? ' tile-marks' : ''}`,
                    'aria-label': inGrid ? `Mark image ${im.number}` : 'Mark' },
    Object.entries(RATINGS).map(([key, m]) => h('button', {
      type: 'button', class: `mark-btn ${key}`, 'aria-pressed': String(r === key),
      tabindex: inGrid ? '-1' : null,
      onClick: () => toggleMark(im.name, key),
    }, h('span', { 'aria-hidden': 'true' }, m.glyph), ' ', m.label, ' ', h('kbd', {}, m.key.toUpperCase()))));
}
