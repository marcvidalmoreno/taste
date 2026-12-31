// The style picker of New run and Gallery (31 Dec 2026, Marc): the same chips in the same order on both.
// Order: the style created last first, or A–Z; the choice is kept in localStorage, so it holds on both pages.
import { h } from './ui.js';

const SORT_KEY = 'taste-style-sort';
export const styleSort = () => (localStorage.getItem(SORT_KEY) === 'az' ? 'az' : 'new');

const nameOf = (map, k) => map[k]?.name || k;
// 'YYYY-MM-DD HH:MM' from the server; a style with no date on record (deleted, only its images are left) comes last
const byNewest = (map) => (a, b) => (map[b]?.created || '').localeCompare(map[a]?.created || '') || nameOf(map, a).localeCompare(nameOf(map, b));
export const newestKeys = (keys, map) => [...keys].sort(byNewest(map));
export const sortStyles = (keys, map) => (styleSort() === 'az'
  ? [...keys].sort((a, b) => nameOf(map, a).localeCompare(nameOf(map, b))) : newestKeys(keys, map));

export const matchesStyle = (map, k, q) => !q || nameOf(map, k).toLowerCase().includes(q.toLowerCase()) || k.includes(q.toLowerCase());

// The Newest / A–Z switch. onChange draws the chips again.
export function sortControl(onChange) {
  const group = h('div', { class: 'rseg style-sort', role: 'group', 'aria-label': 'Order of the styles' });
  const press = () => group.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.sort === styleSort())));
  group.append(...[['new', 'Newest'], ['az', 'A–Z']].map(([v, label]) => h('button', {
    type: 'button', class: 'rseg-btn', dataset: { sort: v }, 'data-focus': 'sort-' + v,
    onClick: () => { localStorage.setItem(SORT_KEY, v); press(); onChange(); },
  }, label)));
  press();
  return group;
}

export const styleChip = (map, k, { pressed, onClick, count, focus }) => h('button', {
  type: 'button', class: 'style-chip', 'aria-pressed': String(pressed), 'data-focus': focus, dataset: { style: k }, onClick,
},
h('span', { class: 'swatches', 'aria-hidden': 'true' }, (map[k]?.palette || []).slice(0, 5).map((c) => h('i', { style: { background: c } }))),
h('span', {}, nameOf(map, k)),
count != null && h('small', {}, count));
