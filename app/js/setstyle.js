// Set style… (29 Dec 2026): gives images that have none a style, from the heading of both large views, where the gap
// shows. One click on a style does it, for the whole batch unless the tick is taken off; an image that already has a
// style is never touched. The server writes it on the run log and on past thumbs (POST /api/image/style), and an
// image already rated Up becomes an example of the style, as an Up on a styled image does.
import { api, styles } from './api.js';
import { h, thumbUrl, plural, toast, showError } from './ui.js';

// Told after a style was set or taken back, so an open page follows without a reload: fn({batch, names, style, kept}).
const listeners = [];
export const onStyled = (fn) => listeners.push(fn);
const tell = (d) => listeners.forEach((fn) => fn(d));

// The heading's button. open: () => openSetStyle(...)
export const setStyleButton = (open) => h('button', { type: 'button', class: 'secondary outline set-style', onClick: open,
  title: 'This image has no style yet. Pick one: its thumbs then count for that style' }, 'Set style…');

export async function openSetStyle({ batch, name, file, label }) {
  let all, items;
  try {
    [all, { items }] = await Promise.all([styles(), api('batch/' + encodeURIComponent(batch))]);
  } catch (err) { return showError(err); }
  const none = items.filter((im) => !im.style).map((im) => im.name);
  const keys = Object.keys(all).sort((a, b) => all[a].name.localeCompare(all[b].name));
  let whole = true, busy = false;
  const list = h('div', { class: 'style-picker', role: 'group', 'aria-label': 'Styles' });
  const find = h('input', { type: 'search', placeholder: 'Filter styles', 'aria-label': 'Filter styles', onInput: draw });
  const dlg = h('dialog', { class: 'variations set-style-dialog' }, h('article', {},
    h('header', { class: 'var-head' },
      h('img', { src: thumbUrl(batch, file), alt: '' }),
      h('hgroup', {}, h('h3', {}, `Set the style of ${label}`), h('p', {}, 'Click a style. Past thumbs then count for it, and an Up becomes one of its examples.'))),
    none.length > 1 && h('label', { class: 'whole-batch' },
      h('input', { type: 'checkbox', checked: true, onChange: (e) => { whole = e.target.checked; } }),
      none.length === items.length ? `All ${none.length} images in this batch` : `All ${none.length} images with no style in this batch`),
    find, list));
  dlg.addEventListener('close', () => dlg.remove());
  draw();
  document.body.append(dlg);
  dlg.showModal();
  find.focus();

  function draw() {
    const q = find.value.trim().toLowerCase();
    const shown = keys.filter((k) => all[k].name.toLowerCase().includes(q) || k.includes(q));
    list.replaceChildren(...(shown.length ? shown.map((k) => h('button', { type: 'button', class: 'style-chip', dataset: { style: k }, onClick: (e) => set(k, e.currentTarget) },
      h('span', { class: 'swatches', 'aria-hidden': 'true' }, (all[k].palette || []).slice(0, 5).map((c) => h('i', { style: { background: c } }))),
      h('span', {}, all[k].name))) : [h('p', { class: 'muted small' }, 'No style matches.')]));
  }

  async function set(style, btn) {
    if (busy) return;
    busy = true;
    btn.setAttribute('aria-busy', 'true');
    try {
      const res = await api('image/style', { method: 'POST', body: { batch, names: whole && none.length ? none : [name], style } });
      dlg.close();
      tell({ batch, names: res.names, style, kept: res.kept });
      toast(`${res.names.length > 1 ? plural(res.names.length, 'image') : 'This image'} now in ${all[style].name}${res.kept.length ? `, ${plural(res.kept.length, 'Up')} added to its examples` : ''}.`,
        { action: 'Undo', timeout: 10000, onAction: () => undo(res) });
    } catch (err) {
      busy = false;
      btn.removeAttribute('aria-busy');
      showError(err);
    }
  }

  async function undo(res) {
    try {
      await api('image/style/undo', { method: 'POST', body: { id: res.id } });
      tell({ batch, names: res.names, style: '', kept: [] });
      toast('No style again', { timeout: 2500 });
    } catch (err) { showError(err); }
  }
}
