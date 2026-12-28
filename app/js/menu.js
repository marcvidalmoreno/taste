// "More" menus (22 Dec 2026): what Marc uses rarely sits one press away, so the rest is quicker to scan. Used by the
// header and both large views. The list is a popover: it draws above dialogs and closes on Esc or a click elsewhere.
import { h } from './ui.js';

let count = 0;

export function wireMenu(btn, list) {
  btn.setAttribute('aria-expanded', 'false');
  const place = () => {   // under the button; above it when there is no room
    const r = btn.getBoundingClientRect(), below = innerHeight - r.bottom, up = below < 220 && r.top > below;
    const right = r.left > innerWidth / 2;
    Object.assign(list.style, {
      top: up ? 'auto' : `${r.bottom + 6}px`, bottom: up ? `${innerHeight - r.top + 6}px` : 'auto',
      left: right ? 'auto' : `${r.left}px`, right: right ? `${document.documentElement.clientWidth - r.right}px` : 'auto' });
  };
  const close = (e) => { if (!(e?.target instanceof Node && list.contains(e.target)) && list.matches(':popover-open')) list.hidePopover(); };
  list.addEventListener('beforetoggle', (e) => {
    const open = e.newState === 'open';
    if (open) place();
    btn.setAttribute('aria-expanded', String(open));
    for (const [on, opts] of [['scroll', true], ['resize', false]]) window[open ? 'addEventListener' : 'removeEventListener'](on, close, opts);
  });
  list.addEventListener('click', (e) => { if (e.target.closest('a, button')) close(); });
  // Arrows walk the list; they must not reach the large view, where they change the image.
  const onArrow = (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!list.matches(':popover-open') || !(step || ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key))) return;
    e.preventDefault();
    e.stopPropagation();
    const all = [...list.querySelectorAll('a, button')].filter((e) => e.checkVisibility()), at = all.indexOf(document.activeElement);
    if (step) all[at < 0 ? (step > 0 ? 0 : all.length - 1) : (at + step + all.length) % all.length].focus();
  };
  btn.addEventListener('keydown', onArrow);
  list.addEventListener('keydown', onArrow);
}

// moreMenu(buttons...) -> the More button and its list.
export function moreMenu(...items) {
  const id = `more-${++count}`;
  const list = h('div', { id, class: 'more-list', popover: 'auto' }, items);
  const btn = h('button', { type: 'button', class: 'secondary outline more-btn', popovertarget: id }, 'More', h('span', { class: 'more-caret', 'aria-hidden': 'true' }));
  wireMenu(btn, list);
  return h('span', { class: 'more-menu' }, btn, list);
}
