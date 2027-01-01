// One tooltip for every hint (1 Jan 2027), in the look of Bootstrap's. Code keeps writing plain `title` attributes;
// this shows them in place of the browser's own small box. Floating UI only works out where it goes.
// While a hint shows, its element's title is blank (so the browser doesn't show it too, nor a parent's); hiding
// puts it back. At rest every title is where the code left it.
import { computePosition, autoUpdate, offset, flip, shift, arrow, hide as hidden } from '/vendor/floating-ui.dom.min.js';
import { h } from './ui.js';

const WAIT = 400;        // a mouse passing over the page sets nothing off
const WARM = 300;        // just after one closed, the next opens at once: reading along a row of buttons
const BIG_STAYS = 4000;  // over a picture the hint leaves by itself: the picture is what Marc came to see

const arrowEl = h('div', { class: 'tip-arrow' });
const textEl = h('div', { class: 'tip-text' });
const tip = h('div', { id: 'tooltip', role: 'tooltip', popover: 'manual' }, textEl, arrowEl);
document.body.append(tip);

let cur = null;          // { el, by: 'pointer' | 'focus', open, title, big, aria, … }: the element waited on or shown
let dismissed = null;    // clicked or Esc: quiet until the pointer or focus leaves it
let closedAt = -Infinity;
let at = { x: -1, y: -1 };

// The nearest element with a hint. An empty title stops the search, as in the browser.
function hinted(node) {
  const el = node?.closest?.('[title]');
  return el && (el === cur?.el || el.title.trim()) ? el : null;
}

const isBig = (el) => { const r = el.getBoundingClientRect(); return r.width > 240 && r.height > 160; };

function aim(el, by) {
  if (cur?.el === el) return;
  drop();
  if (!el || el === dismissed) return;
  const big = by === 'pointer' && isBig(el);
  cur = { el, by, big };
  cur.timer = setTimeout(show, !big && performance.now() - closedAt < WARM ? 0 : WAIT);
}

function take(c) {       // borrow the title; anything the app writes to it meanwhile is its new text
  c.title = c.el.title;
  c.el.title = '';
  c.watch.takeRecords();
  textEl.textContent = c.title;
}

function show() {
  const c = cur, el = c.el;
  if (!el.isConnected || !el.title.trim()) return drop();
  c.watch = new MutationObserver(() => {
    if (!el.title.trim()) { c.title = null; return drop(); }   // the app cleared its hint
    take(c);
  });
  c.watch.observe(el, { attributes: true, attributeFilter: ['title'] });
  c.open = true;
  // A hint that only repeats the words on the button, all of them in view, is noise: kept from the browser, not shown.
  if (el.title.trim() === el.textContent.trim() && el.scrollWidth <= el.clientWidth) return take(c);
  // Screen readers: the hint describes the element, or names it when nothing else does.
  const named = el.hasAttribute('aria-label') || el.hasAttribute('aria-labelledby') || el.textContent.trim() || el.querySelector('img[alt]:not([alt=""])');
  c.aria = named ? 'aria-describedby' : 'aria-labelledby';
  c.ariaWas = el.getAttribute(c.aria);
  el.setAttribute(c.aria, [c.ariaWas, tip.id].filter(Boolean).join(' '));
  take(c);
  // Over a big picture the hint sits by the pointer: its edge can be far from where the eye is.
  const { x, y } = at;
  const ref = c.big ? { contextElement: el, getBoundingClientRect: () => ({ x, y, left: x, right: x, top: y, bottom: y, width: 0, height: 0 }) } : el;
  tip.showPopover();     // last into the top layer: above dialogs and menus
  c.stop = autoUpdate(ref, tip, () => place(c, ref));
  if (c.big) c.timer = setTimeout(() => dismiss(), BIG_STAYS);
}

async function place(c, ref) {
  const p = await computePosition(ref, tip, { strategy: 'fixed', placement: c.el.closest('.more-list') ? 'left' : 'top',   // beside a menu: above would cover the item before it
    middleware: [offset(c.big ? 12 : 8), flip({ padding: 8 }), shift({ padding: 8 }), arrow({ element: arrowEl, padding: 8 }), hidden()] });
  if (cur !== c) return;
  if (!c.el.isConnected || p.middlewareData.hide?.referenceHidden) return drop();   // redrawn or scrolled away
  Object.assign(tip.style, { left: `${p.x}px`, top: `${p.y}px` });
  tip.dataset.side = p.placement;
  const { x, y } = p.middlewareData.arrow || {};
  Object.assign(arrowEl.style, { left: x == null ? '' : `${x}px`, top: y == null ? '' : `${y}px` });
  tip.classList.add('on');
}

function drop() {
  const c = cur;
  if (!c) return;
  cur = null;
  clearTimeout(c.timer);
  if (!c.open) return;
  c.stop?.();
  c.watch.disconnect();
  if (c.title != null) c.el.title = c.title;
  if (c.ariaWas) c.el.setAttribute(c.aria, c.ariaWas); else if (c.aria) c.el.removeAttribute(c.aria);
  tip.classList.remove('on');
  tip.hidePopover();
  closedAt = performance.now();
}

function dismiss() {
  dismissed = cur?.el || dismissed;
  drop();
  closedAt = -Infinity;
}

document.addEventListener('pointerover', (e) => {
  if (e.pointerType === 'touch') return;
  const moved = e.clientX !== at.x || e.clientY !== at.y;
  at = { x: e.clientX, y: e.clientY };
  const el = hinted(e.target);
  if (!moved && dismissed && !dismissed.isConnected) {   // the click redrew the button under a still mouse: stay quiet on the new one
    if (!el) return;                                     // the browser may report what is behind it first
    dismissed = el;
  }
  if (dismissed && el !== dismissed) dismissed = null;
  if (!el && cur?.by === 'focus') return;      // a page sliding under a still mouse doesn't close a keyboard hint
  if (el && el !== cur?.el && !moved && isBig(el)) return drop();   // stepping through images with the keys: the mouse is not asking
  aim(el, 'pointer');
});
document.addEventListener('pointermove', (e) => { at = { x: e.clientX, y: e.clientY }; }, { passive: true });
document.documentElement.addEventListener('pointerleave', () => { dismissed = null; if (cur?.by === 'pointer') drop(); });
document.addEventListener('focusin', (e) => { if (e.target.matches?.('[title]:focus-visible')) aim(hinted(e.target), 'focus'); });
document.addEventListener('focusout', () => { if (cur?.by === 'focus') drop(); });
// Before the page's own handlers: a click or key may redraw the element, or read its title.
window.addEventListener('pointerdown', (e) => { dismissed = hinted(e.target); drop(); closedAt = -Infinity; }, true);
window.addEventListener('keydown', (e) => { if (e.key === 'Escape') dismiss(); }, true);   // Esc still does its usual job too
window.addEventListener('blur', drop);
new MutationObserver(() => { if (cur && !cur.el.isConnected) drop(); }).observe(document.body, { subtree: true, childList: true });
