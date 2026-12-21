// Click a batch title to rename it (21 Dec 2026). Enter saves, Esc cancels, an empty title gives the batch back to the
// automatic one. The title is Marc's own once he has typed one: the local model never replaces it.
import { api } from './api.js';
import { h, folderName, setTitle, showError } from './ui.js';

// tag: the element to draw ('strong', 'span'); shown: the text on screen now; onSaved(result): the page updates
// what else shows the title. focusable: a real button inside (the batch page), else a mouse-only click target
// (the Batches row is one link, so a button cannot sit inside it).
export function editableTitle(tag, props, batch, shown, { focusable = false, onSaved = () => {} } = {}) {
  const text = h('span', { class: 'title-text' }, shown);
  const el = h(tag, { ...props, class: ((props && props.class) || '') + ' title-edit', title: 'Click to rename' });
  const open = focusable
    ? h('button', { type: 'button', class: 'title-edit-btn', 'aria-label': `Rename the batch: ${shown}`, onClick: begin }, text)
    : text;
  if (!focusable) text.addEventListener('click', begin);
  el.append(open);
  return el;

  function begin(e) {
    e?.preventDefault();
    e?.stopPropagation();
    const current = text.textContent;
    const link = el.closest('a');
    const href = link?.getAttribute('href');
    link?.removeAttribute('href');   // no navigation, no link-drag while typing
    const input = h('input', { type: 'text', class: 'title-input', maxlength: 60, value: current,
      'aria-label': 'Batch title (empty: the automatic title)', placeholder: folderName(batch) });
    let done = false;
    const close = (t) => {
      if (done) return;
      done = true;
      if (t != null) text.textContent = t;
      input.replaceWith(open);
      if (href) link.setAttribute('href', href);
      if (focusable) open.focus();
    };
    const save = async () => {
      if (done) return;
      const v = input.value.trim().replace(/\s+/g, ' ');
      if (v === current.trim()) return close();
      done = true;
      input.disabled = true;
      try {
        const r = await api('batch/title', { method: 'POST', body: { batch, title: v } });
        setTitle(batch, r.by ? r.title : '');
        done = false;
        el.classList.toggle('titled', !!r.by);   // a written title keeps its own capitals
        close(r.title || folderName(batch));
        onSaved(r);
      } catch (err) {
        done = false;
        close();
        showError(err);
      }
    };
    input.addEventListener('keydown', (ev) => {
      ev.stopPropagation();   // Esc here is not "close the page"
      if (ev.key === 'Enter') { ev.preventDefault(); save(); }
      else if (ev.key === 'Escape') { ev.preventDefault(); close(); }
    });
    input.addEventListener('click', (ev) => { ev.preventDefault(); ev.stopPropagation(); });
    input.addEventListener('blur', save);
    open.replaceWith(input);
    input.focus();
    input.select();
  }
}
