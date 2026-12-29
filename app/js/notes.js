// Notes for Claude Code: feedback on an image or a style, left here instead of typed in chat.
// They wait in generated/codex/claude-notes.json. A Claude Code session in this project offers to go through them
// at its start (scripts/notes.py --status), proposes the style edits as one set for Marc's OK, and answers each
// note; the answer shows on the image (noteBox) and on Overview. "process my app notes" in chat still works.
// Codex never reads them: the taste stays with Claude (CLAUDE.md, "Who owns what").
import { api, allStyles } from './api.js';
import { h, thumbUrl, shortDate, plural, toast, showError } from './ui.js';

const EXAMPLES = ['too pink, more varied light', 'this composition is the one: more like it', 'faces look plastic',
  'never put text in the sky'];

// ctx: {batch, name, file, label, style} for an image, or {style} alone for a style
export async function openNote(ctx) {
  const all = await allStyles();
  const styleName = all[ctx.style]?.name || ctx.style;
  const st = { about: ctx.name ? 'image' : 'style', text: '' };
  const area = h('textarea', { rows: 4, maxlength: 1000, 'aria-label': 'Note',
    placeholder: `e.g. ${EXAMPLES[Math.floor(Math.random() * EXAMPLES.length)]}`, onInput: (e) => { st.text = e.target.value; btn.disabled = !st.text.trim(); } });
  const btn = h('button', { disabled: true, onClick: send }, 'Leave the note');
  const dlg = h('dialog', { class: 'variations note-dialog' }, h('article', {},
    h('header', { class: 'var-head' },
      ctx.file && h('img', { src: thumbUrl(ctx.batch, ctx.file), alt: '' }),
      h('hgroup', {}, h('h3', {}, 'Note for Claude'),
        h('p', {}, 'Claude brings it up the next time you start a session in this project'))),
    ctx.name && ctx.style && h('div', { class: 'rseg about', role: 'group', 'aria-label': 'About' },
      [['image', `This image (${ctx.label})`], ['style', `The style: ${styleName}`]].map(([k, label]) => h('button', {
        type: 'button', class: 'rseg-btn', 'aria-pressed': String(st.about === k),
        onClick: (e) => { st.about = k; e.currentTarget.parentNode.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b === e.currentTarget))); } }, label))),
    !ctx.name && h('p', { class: 'small' }, ctx.style ? `About the style: ${styleName}` : 'A general note, not about one style or image'),
    area,
    h('p', { class: 'muted small' }, 'Claude looks at what the note points at, proposes style edits as one set for your OK, then answers on this image (or on Overview).'),
    h('footer', {}, h('span', { class: 'spacer' }), btn)));
  dlg.addEventListener('close', () => dlg.remove());
  dlg.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !btn.disabled) { e.preventDefault(); send(); } });
  document.body.append(dlg);
  dlg.showModal();
  area.focus();

  async function send() {
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    try {
      const image = st.about === 'image' && ctx.name;
      await api('notes', { method: 'POST', body: { text: st.text, style: ctx.style || '', batch: image ? ctx.batch : '', name: image ? ctx.name : '' } });
      dlg.close();
      ctx.onSaved?.();
      toast('Note saved. Claude brings it up in your next session.', { timeout: 6000 });
    } catch (err) {
      btn.disabled = false;
      btn.removeAttribute('aria-busy');
      showError(err);
    }
  }
}

// The notes card on the Overview page: open ones first (can be taken back), answered ones with Claude's answer.
export async function notesCard() {
  const box = h('article', { class: 'card notes-card' }, h('h2', {}, 'Notes for Claude'), h('p', { 'aria-busy': 'true' }, 'Loading…'));
  const all = await allStyles();
  const draw = async () => {
    let notes;
    try { ({ notes } = await api('notes')); } catch (err) { box.replaceChildren(h('h2', {}, 'Notes for Claude'), h('p', {}, err.message)); return; }
    const open = notes.filter((n) => n.status === 'open').reverse();
    const done = notes.filter((n) => n.status !== 'open').reverse().slice(0, 8);
    const where = (n) => [n.style && (all[n.style]?.name || n.style), n.name && `image ${n.name}`].filter(Boolean).join(' · ') || 'general';
    box.replaceChildren(...[
      h('h2', {}, 'Notes for Claude'),
      h('p', { class: 'big' }, open.length ? plural(open.length, 'open note') : 'No open notes'),
      open.length > 0 && h('p', { class: 'muted small' }, 'Claude brings them up when you next start a session in this project.'),
      h('ul', { class: 'plain note-list' },
        open.map((n) => h('li', {},
          n.batch && n.name && h('img', { src: thumbUrl(n.batch, n.name + '.png'), alt: '' }),
          h('div', {}, h('p', {}, n.text), h('small', { class: 'muted' }, `${where(n)} · ${shortDate(n.created.slice(0, 10))}`)),
          h('button', { class: 'ghost small', onClick: async () => {
            try { await api('notes/delete', { method: 'POST', body: { id: n.id } }); toast('Note taken back'); draw(); } catch (err) { showError(err); }
          } }, 'Take back'))),
        done.map((n) => h('li', { class: 'answered' },
          n.batch && n.name && h('img', { src: thumbUrl(n.batch, n.name + '.png'), alt: '' }),
          h('div', {}, h('p', {}, n.text), h('p', { class: 'answer' }, h('strong', {}, 'Claude: '), n.answer || 'done'),
            h('small', { class: 'muted' }, `${where(n)} · answered ${shortDate(n.answered.slice(0, 10))}`))))),
      h('button', { class: 'secondary outline', onClick: () => openNote({ onSaved: draw }) }, 'General note…')].filter(Boolean));
  };
  draw();
  return box;
}

// The notes left on one image, with Claude's answers: in the large view and the batch viewer (29 Dec 2026).
// Empty (and no space taken) when the image has no note. Call box.redraw() after a note is saved.
export function noteBox(batch, name) {
  const box = h('section', { class: 'note-box', hidden: true });
  box.redraw = async () => {
    let notes;
    try { ({ notes } = await api('notes')); } catch { return; }
    const mine = notes.filter((n) => n.batch === batch && n.name === name).reverse();
    box.hidden = !mine.length;
    box.replaceChildren(...mine.map((n) => h('div', { class: 'note-item' },
      h('p', {}, h('strong', {}, 'Your note: '), n.text),
      n.status === 'open'
        ? h('p', { class: 'muted small' }, 'Waiting for Claude')
        : h('p', { class: 'answer' }, h('strong', {}, 'Claude: '), n.answer || 'done'))));
  };
  box.redraw();
  return box;
}
