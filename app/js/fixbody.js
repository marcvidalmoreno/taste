// Fix the body (31 Dec 2026): a third arm or a cut hand on an image that is otherwise right. Marc says what is wrong
// and that part is repaired; the picture goes along and the rest stays as close as it can. In More, on every image.
// "Redo, fix the body" (thumbs-down images) is the other way: a new picture from the same prompt.
import { h, thumbUrl, toast, showError } from './ui.js';
import { enqueueRun } from './job.js';
import { isLocalOnly, modelName } from './cost.js';

const FAULTS = ['extra arm or hand', 'arm or hand cut off', 'fingers wrong', 'extra leg or foot', 'leg or foot cut off', 'body goes through an object'];

// ctx: {batch, file, label, why}
export function openFixBody(ctx) {
  const input = h('input', { type: 'text', maxlength: 200, value: ctx.why || '', 'aria-label': 'What is wrong with the body',
    placeholder: 'e.g. the right arm is cut', onInput: ready });
  const btn = h('button', { class: 'make', onClick: send }, 'Fix the body');
  const chip = (t) => h('button', { type: 'button', class: 'rx-chip', onClick: () => {
    const now = input.value.trim().replace(/[,;]$/, '');
    if (!now.toLowerCase().includes(t)) input.value = (now ? `${now}, ${t}` : t).slice(0, 200);
    ready();
    input.focus();
  } }, t);
  const dlg = h('dialog', { class: 'variations note-dialog fix-dialog' }, h('article', {},
    h('header', { class: 'var-head' }, h('img', { src: thumbUrl(ctx.batch, ctx.file), alt: '' }),
      h('hgroup', {}, h('h3', {}, 'Fix the body'), h('p', {}, `Repairs ${ctx.label} and keeps the rest as close as it can`))),
    h('div', { class: 'rx-chips', role: 'group', 'aria-label': 'Common faults' }, FAULTS.map(chip)),
    input,
    h('p', { class: 'muted small' }, `Makes 1 new image with ${isLocalOnly() ? modelName('klein') : 'ChatGPT'}. This one stays as it is.`),
    h('footer', {}, h('span', { class: 'spacer' }), btn)));
  dlg.addEventListener('close', () => dlg.remove());
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !btn.disabled) { e.preventDefault(); send(); } });
  document.body.append(dlg);
  ready();
  dlg.showModal();
  input.focus();

  function ready() { btn.disabled = !input.value.trim(); }

  async function send() {
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    try {
      const res = await enqueueRun({ kind: 'fix', batch: ctx.batch, file: ctx.file, what: input.value });
      dlg.close();
      toast(res.position <= 1 ? `Fixing the body of ${ctx.label}` : `Body fix of ${ctx.label} queued, number ${res.position}`);
    } catch (err) {
      btn.removeAttribute('aria-busy');
      ready();
      showError(err);
    }
  }
}
