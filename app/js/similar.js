// "More like this": the nearest existing images by colour and framing (scripts/similar.py). Free: no images spent.
// A row under "How it got here" in both large views. A click opens the neighbour in the Gallery large view, stepping
// through the row with the arrows; that view has its own row, so a look can be followed from image to image.
import { api } from './api.js';
import { onStyled } from './setstyle.js';
import { h, thumbUrl, showError } from './ui.js';
import { openLarge } from './gallery.js';

const cache = new Map();   // "batch/name/mode" -> items
onStyled(() => cache.clear());   // what is kept here names styles
let sameStyle = false;     // the chip: remembered while the page is open
// Flicking through the large view (19 Dec 2026): each step asked the server to measure, 5–40 s each while a batch
// ran, and the open requests held up the next picture, so Next seemed dead. Now the row waits until the image
// stays on screen a moment, and a step drops the request of the image left behind. Only one large view is open.
export const SETTLE_MS = 400;
let inFlight = null;

export function similarRow(im, batch, hasStyle) {
  inFlight?.abort(); inFlight = null;   // the image before this one: nobody waits for its row any more
  const box = h('section', { class: 'similar', 'aria-label': 'More like this' });
  const key = () => `${batch}/${im.name}/${sameStyle ? 'same' : 'all'}`;
  const head = () => h('div', { class: 'similar-head' },
    h('strong', {}, 'More like this'), h('span', { class: 'muted small' }, 'by colour and framing'),
    hasStyle && h('button', { type: 'button', class: 'chip-btn small', 'aria-pressed': String(sameStyle),
      onClick: () => { sameStyle = !sameStyle; load(true); } }, 'Same style only'));
  const show = (body) => box.replaceChildren(head(), body);
  async function load(now = false) {
    const k = key();
    if (!cache.has(k)) {
      show(h('p', { class: 'muted small', 'aria-busy': 'true' }, 'Looking…'));
      if (!now) {
        await new Promise((r) => setTimeout(r, SETTLE_MS));
        if (!box.isConnected || key() !== k) return;   // moved on to another image (or the chip) meanwhile
      }
      const ctl = new AbortController();
      inFlight?.abort(); inFlight = ctl;
      try {
        const r = await api(`similar/${encodeURIComponent(batch)}/${encodeURIComponent(im.name)}${sameStyle ? '/same' : ''}`, { signal: ctl.signal });
        if (r.gone) return;   // removed meanwhile: nothing to show, and not kept, so Undo reads it afresh
        cache.set(k, r.items);
      } catch (err) {
        if (err.name === 'AbortError') return;
        // A server started before this feature existed doesn't know the route: say so once, quietly, no toast.
        if (err.status === 404 && err.message === 'not found')
          return show(h('p', { class: 'muted small' }, 'Shows up the next time the app starts.'));
        show(h('p', { class: 'muted small' }, 'Could not look: ' + err.message)); return showError(err);
      } finally {
        if (inFlight === ctl) inFlight = null;
      }
    }
    const items = cache.get(k);
    if (key() !== k) return;   // the chip moved on while this was loading
    show(items.length
      ? h('div', { class: 'similar-row' }, items.map((x, i) => h('button', { type: 'button', class: 'similar-thumb',
          'aria-label': `Open ${x.style || 'image'} from ${x.batch}`, title: x.style || '',
          onClick: () => openLarge(i, items) },
        h('img', { src: thumbUrl(x.batch, x.file, x.mtime), alt: '', loading: 'lazy' }))))
      : h('p', { class: 'muted small' }, sameStyle ? 'No other image of this style yet.' : 'Nothing to compare with yet.'));
  }
  load();
  return box;
}
