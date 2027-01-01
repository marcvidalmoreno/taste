// Change a style from where you are looking at its images (viewer, gallery, the style's page, batch).
// Say what should change ("fewer elements, less repetition"); Codex proposes an edit to the style's fields (read-only,
// ~15 s), shown field by field with the changed words marked; untick what you don't want, then apply. Or skip
// Codex and add your words as they are, as a "lean towards" or an "avoid" line. Applying rewrites
// taste/styles/<style>.json, rebuilds taste.json, and every image made after that uses it. Each edit can be undone.
// Pictures (20 Dec 2026): add 1-8 pictures (choose, drop, paste, or "Use this image" when opened from an image) and
// Codex shifts the style's words towards them in one clear step, the palette moves ~60% towards their colours; the
// pictures join the style's reference images. Words are optional then. Undo takes the pictures out again.
// Widen (28 Dec 2026, the default with pictures): nothing in the style is rewritten, Codex only adds lines, each with its
// own tick; the palette stays. "Move it towards them" is the shift above.
// Edit (1 Jan 2027): every proposed field, and every added line, can be reworded before Apply. The style's page edits its
// whole recipe with the same fields (wordsField, recipeProblem below), and Suggestions (distil.js) has the same Edit on each part.
import { api, styles, archivedStyles, refreshStyles } from './api.js';
import { shrink, readPicture, pictureNote, toastLeftOut } from './newstyle.js';
import { wordDiff } from './remix.js';
import { openFork } from './forkstyle.js';
import { h, thumbUrl, imgUrl, toast, showError, plural, busy } from './ui.js';
import { isLocalOnly, LOCAL_NOTE } from './cost.js';

export const FIELDS = { description: 'Description', light: 'Light', composition: 'Composition', camera_or_medium: 'Medium',
  mood: 'Mood', texture_detail: 'Detail', prefer: 'Lean towards', avoid: 'Avoid', subjects: 'Subjects' };
export const fieldLabel = (k) => (k === 'palette' ? 'Palette' : FIELDS[k] || k);
const MAX = 8;   // MAX_REFS in app.py
const QUICK = ['fewer elements, more empty space', 'less repetition of the same motif', 'more variety between images',
  'simpler compositions', 'less busy detail', 'calmer, fewer colours'];

// ctx: {style, batch?, file?, name?, label?, onApplied?}
export async function openStyleEdit(ctx) {
  const all = await styles();
  const s = all[ctx.style];
  if (!s) {
    const off = (await archivedStyles())[ctx.style];
    return showError(new Error(off ? `${off.name} is switched off. Switch it on in Styles to change it.` : 'This image has no style on record.'));
  }
  const st = { step: 1, change: '', busy: 0, proposal: null, how: 'codex', words: 'prefer', skip: new Set(), images: [], useThis: false, shown: [],
    mode: 'widen', skipLines: new Set(), editing: new Set(), codex: null };   // editing: fields and lines open as text; codex: the proposal as it came
  const body = h('div');
  const foot = h('footer');
  let mainBtn;
  const dlg = h('dialog', { class: 'variations style-edit' }, h('article', {},
    h('header', { class: 'var-head' },
      ctx.file ? h('img', { src: thumbUrl(ctx.batch, ctx.file), alt: '' })
        : h('span', { class: 'swatches big', 'aria-hidden': 'true' }, (s.palette || []).slice(0, 5).map((c) => h('i', { style: { background: c } }))),
      h('hgroup', {}, h('h3', {}, `Change the style: ${s.name}`),
        h('p', {}, 'Every image made in this style after you apply it'))),
    body, foot));
  dlg.addEventListener('close', () => dlg.remove());
  dlg.addEventListener('paste', (e) => {
    const files = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith('image/'));
    if (files.length && st.step === 1) { e.preventDefault(); add(files); }
  });
  dlg.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && mainBtn && !mainBtn.disabled) { e.preventDefault(); mainBtn.click(); } });
  document.body.append(dlg);
  dlg.showModal();
  draw('#se-change');

  function draw(focus) {
    body.replaceChildren(...(st.step === 1 ? stepOne() : stepTwo()).filter(Boolean));
    foot.replaceChildren(...(st.step === 1 ? footOne() : footTwo()).filter(Boolean));
    const el = focus && dlg.querySelector(focus);
    if (el) { el.focus(); if (el.tagName === 'TEXTAREA') el.setSelectionRange(el.value.length, el.value.length); }
  }

  // ------------------------------------------------------------ step 1: what should change

  function stepOne() {
    return [
      h('label', { class: 'nr-label', for: 'se-change' }, `What should change in ${s.name}?`),
      h('textarea', { id: 'se-change', rows: 3, maxlength: 400,
        placeholder: count() ? 'Optional: what to take from the pictures, e.g. their light and calm, not the subject' : 'e.g. fewer elements in the frame, less repetition of the same tower',
        onInput: (e) => { st.change = e.target.value; drawFoot(); } }, st.change),
      h('div', { class: 'quick', role: 'group', 'aria-label': 'Quick picks: add to the change' }, QUICK.map((q) => h('button', { type: 'button', class: 'chip-btn',
        onClick: () => { st.change = st.change.trim() ? `${st.change.trim().replace(/[,.]$/, '')}, ${q}` : q; draw('#se-change'); } }, '+ ', q))),
      picturesArea(),
      count() > 0 && h('div', { class: 'se-mode' }, h('span', { class: 'nr-label' }, 'What the pictures do to the style'),
        h('div', { class: 'rseg', role: 'group', 'aria-label': 'What the pictures do to the style' },
          [['widen', 'Widen it'], ['shift', 'Move it towards them']].map(([k, label]) => h('button', { type: 'button', class: 'rseg-btn', 'data-mode': k,
            'aria-pressed': String(st.mode === k), onClick: () => { st.mode = k; draw(`[data-mode="${k}"]`); } }, label)))),
      h('p', { class: 'muted small' }, count() ? (st.mode === 'widen'
        ? 'Everything in the style stays, colours too. Codex adds what the pictures bring as new options, and you keep or drop each line. The pictures then stay with the style as its references.'
        : 'Codex rewrites the style towards the pictures: words and colours, so some of today\'s look goes. You see it before anything changes; the pictures then stay with the style as its references.')
        : 'Codex reads the whole style and proposes the smallest edit that makes this felt in every image. You see it before anything changes.'),
      isLocalOnly() && h('p', { class: 'notice small local-note' }, LOCAL_NOTE, ' ', h('a', { href: '#/models' }, 'Models page')),
      h('details', { class: 'small current' }, h('summary', {}, 'How the style reads now'), currentFacts()),
    ];
  }

  // ------------------------------------------------------------ pictures that shift the style

  function count() { return st.images.length + (st.useThis ? 1 : 0); }

  const small = new Map();   // picture -> its note when it is very small, wide or tall, as in New style from images
  async function add(files) {
    const room = Math.max(0, MAX - count());
    const pics = [...files].filter((f) => f.type.startsWith('image/'));
    if (!pics.length) return toast('Only images can be added.', { tone: 'error' });
    if (pics.length > room) toastLeftOut(pics, room, 'pictures');
    for (const f of pics.slice(0, room)) {
      try { const p = await readPicture(f); st.images.push(p.src); small.set(p.src, pictureNote(p)); } catch { toast(`${f.name || 'An image'} could not be read.`, { tone: 'error' }); }
    }
    draw();
  }

  function picturesArea() {
    const input = h('input', { type: 'file', accept: 'image/*', multiple: true, hidden: true, id: 'se-pics',
      onChange: (e) => { add(e.target.files); e.target.value = ''; } });
    const zone = h('div', { class: 'drop-zone se-pics' + (st.images.length ? ' has-images' : ''),
      onDragover: (e) => { e.preventDefault(); zone.classList.add('is-over'); },
      onDragleave: () => zone.classList.remove('is-over'),
      onDrop: (e) => { e.preventDefault(); zone.classList.remove('is-over'); add(e.dataTransfer.files); } },
      st.images.map((src, i) => h('figure', { class: 'ref-tile' }, h('img', { src, alt: `Picture ${i + 1}` }),
        h('button', { type: 'button', class: 'ref-remove', 'aria-label': `Remove picture ${i + 1}`,
          onClick: () => { st.images.splice(i, 1); draw(); } }, '×'),
        small.get(src) && h('figcaption', { class: 'ref-note' }, small.get(src)))),
      count() < MAX && h('button', { type: 'button', class: 'drop-add', onClick: () => input.click() },
        h('strong', {}, st.images.length ? '+ Add another' : 'Add pictures'),
        h('span', { class: 'muted small' }, st.images.length ? `up to ${MAX}` : `choose, drop or paste · up to ${MAX}`)),
      input);
    return h('div', { class: 'se-pictures' },
      h('span', { class: 'nr-label' }, 'Pictures that show where it should go (optional)', count() ? h('span', { class: 'muted small' }, ` · ${count()} of ${MAX}`) : ''),
      ctx.file && h('label', { class: 'nr-check se-use' }, h('input', { type: 'checkbox', id: 'se-use-this', checked: st.useThis, disabled: !st.useThis && count() >= MAX,
        onChange: (e) => { st.useThis = e.target.checked; draw(); } }), h('img', { src: thumbUrl(ctx.batch, ctx.file), alt: '' }), ' Use this image'),
      zone);
  }

  function currentFacts() {
    return h('dl', { class: 'facts-mini' }, Object.entries(FIELDS).filter(([k]) => s[k]?.length).map(([k, label]) => [
      h('dt', {}, label), h('dd', {}, Array.isArray(s[k]) ? h('ul', { class: 'plain' }, s[k].map((x) => h('li', {}, x))) : s[k])]));
  }

  function footOne() {
    mainBtn = h('button', { onClick: propose, id: 'se-propose' });
    const words = h('button', { class: 'secondary outline', onClick: () => { st.how = 'words'; st.step = 2; draw(); },
      title: 'No Codex: your words go into the style as they are' }, 'Add my words as they are');
    queueMicrotask(drawFoot);
    const fork = h('button', { class: 'ghost small', title: `Make a new style from ${s.name} with this change, and leave ${s.name} as it is`,
      onClick: () => { dlg.close(); openFork({ style: ctx.style, change: st.change.trim(), onCreated: ctx.onForked }); } }, 'As a new style…');
    return [fork, h('span', { class: 'spacer' }), words, mainBtn];
  }

  function drawFoot() {
    if (st.step !== 1 || !mainBtn) return;
    const ready = !!st.change.trim() || count() > 0;
    mainBtn.disabled = !ready || !!st.busy || isLocalOnly();
    mainBtn.title = isLocalOnly() ? LOCAL_NOTE : '';
    mainBtn.setAttribute('aria-busy', st.busy ? 'true' : 'false');
    mainBtn.textContent = st.busy ? `Codex is ${count() ? 'looking at the pictures' : 'reading the style'}… ${st.busy} s` : 'Propose the edit';
    const words = foot.querySelector('.secondary.outline');   // words as they are: words only, never with pictures
    words.disabled = !st.change.trim() || !!st.busy || count() > 0;
    words.title = count() ? 'Pictures need Codex: remove them to add your words as they are' : 'No Codex: your words go into the style as they are';
    const fork = foot.querySelector('.ghost.small');
    if (fork) fork.disabled = count() > 0 || !!st.busy;
  }

  async function propose() {
    const t0 = Date.now();
    st.busy = 1;
    drawFoot();
    const tick = setInterval(() => { st.busy = Math.max(1, Math.round((Date.now() - t0) / 1000)); drawFoot(); }, 1000);
    try {
      const images = [...(st.useThis ? [await thisImage()] : []), ...st.images];
      st.proposal = await api('style/propose', { method: 'POST', body: { style: ctx.style, change: st.change, ...(images.length ? { images, mode: st.mode } : {}) } });
      st.how = st.proposal.draft ? 'pictures' : 'codex';
      st.shown = images;
      st.skip = new Set();
      st.skipLines = new Set();
      st.editing = new Set();
      st.codex = structuredClone({ changes: st.proposal.changes || {}, added: st.proposal.added || {} });
      st.step = 2;
    } catch (err) {
      showError(err);
    } finally {
      clearInterval(tick);
      st.busy = 0;
      draw();
    }
  }

  async function thisImage() {   // the image the dialog was opened from, shrunk like the others
    const r = await fetch(imgUrl(ctx.batch, ctx.file));
    if (!r.ok) throw new Error('This image could not be read.');
    return shrink(await r.blob());
  }

  // ------------------------------------------------------------ step 2: read the edit, choose, apply

  function changes() {
    if (st.how === 'words') {
      const k = st.words;
      return { [k]: [...(s[k] || []), st.change.trim()] };
    }
    if (st.proposal.added) {   // widen: today's value first, then the ticked lines
      return Object.fromEntries(Object.entries(st.proposal.added).map(([k, lines]) => {
        const keep = lines.filter((x, i) => x && !st.skipLines.has(`${k}:${i}`));   // a line edited to nothing is left out
        const now = st.proposal.before[k];
        return [k, keep, typeof now === 'string' ? joinText(now, keep) : [...(now || []), ...keep]];
      }).filter(([, keep]) => keep.length).map(([k, , v]) => [k, v]));
    }
    return Object.fromEntries(Object.entries(st.proposal.changes).filter(([k, v]) => !st.skip.has(k) && !sameWords(v, st.proposal.before[k])));
  }

  function stepTwo() {
    if (st.how === 'words') {
      return [
        h('p', { class: 'remix-summary' }, h('strong', {}, 'Your words, as they are: '), `“${st.change.trim()}”`),
        h('span', { class: 'nr-label' }, 'Add them as'),
        h('div', { class: 'rseg', role: 'group', 'aria-label': 'Add as' }, [['prefer', 'Lean towards'], ['avoid', 'Avoid']].map(([k, label]) => h('button', {
          type: 'button', class: 'rseg-btn', 'aria-pressed': String(st.words === k), onClick: () => { st.words = k; draw(); } }, label))),
        h('p', { class: 'muted small' }, st.words === 'prefer' ? 'Write it as what you want: “one main subject, quiet areas around it”.'
          : 'Write it as what to leave out: “rows of identical towers”.'),
        fieldDiff(st.words, s[st.words] || [], changes()[st.words], false),
      ];
    }
    const p = st.proposal;
    return [
      st.how === 'pictures' && h('div', { class: 'ref-strip', role: 'group', 'aria-label': 'Your pictures' }, st.shown.map((src) => h('img', { src, alt: '' }))),
      st.how === 'pictures' && h('p', { class: 'muted small' }, `${plural(st.shown.length, 'picture')} will join ${s.name}'s reference images. Undo takes them out again.`),
      p.summary && h('p', { class: 'remix-summary' }, h('strong', {}, 'Codex: '), p.summary, p.dry_run ? '' : h('span', { class: 'muted' }, ` · ${p.seconds} s`)),
      h('p', { class: 'muted small' }, p.added ? 'Nothing is removed. Untick a line you don\'t want, or edit its words.'
        : 'Added words marked, removed ones struck through. Untick a field to leave it as it is, or edit its words.'),
      ...(p.added ? Object.entries(p.added).map(([k, lines]) => fieldAdds(k, p.before[k], lines)) : []),
      ...Object.entries(p.changes || {}).map(([k, v]) => fieldDiff(k, p.before[k], v, true)),
    ];
  }

  // Widen: only the new lines, each with its tick; what stays is one folded line, so the eye goes to what is new.
  function fieldAdds(k, before, lines) {
    const kept = typeof before === 'string' ? [before] : before || [];
    return h('section', { class: 'field-diff' },
      h('div', { class: 'field-head' }, h('strong', {}, fieldLabel(k))),
      kept.length > 0 && h('details', { class: 'small muted' },
        h('summary', {}, typeof before === 'string' ? 'Today\'s text stays, this is added to its end' : `${plural(kept.length, 'line')} ${kept.length === 1 ? 'stays' : 'stay'} as today`),
        h('ul', {}, kept.map((x) => h('li', {}, x)))),
      lines.map((x, i) => {
        const id = `${k}:${i}`;
        const on = !st.skipLines.has(id), open = on && st.editing.has(id), area = `se-edit-${k}-${i}`;
        const tick = h('input', { type: 'checkbox', checked: on, 'data-line': id, 'aria-label': open ? `Keep this line in ${fieldLabel(k)}` : null,
          onChange: (e) => { e.target.checked ? st.skipLines.delete(id) : st.skipLines.add(id); draw(`[data-line="${id}"]`); } });
        return h('div', { class: 'se-line-row' },
          h('label', { class: 'nr-check se-line' }, tick, !open && h('span', { class: x ? '' : 'muted' }, x || 'Empty: left out')),
          open && h('textarea', { id: area, rows: 1, maxlength: LINE_MAX, 'aria-label': `New line in ${fieldLabel(k)}`,
            onInput: (e) => { lines[i] = oneLine(e.target.value); drawApply(); } }, x),
          on && partButtons(id, `${fieldLabel(k)}, line ${i + 1}`, area, x !== st.codex.added[k][i], () => { lines[i] = st.codex.added[k][i]; }));
      }));
  }

  function partButtons(id, name, area, edited, reset) {
    const open = st.editing.has(id), sel = `[data-edit="${id}"]`;
    return editButtons(id, name, { open, edited, onReset: () => { reset(); draw(sel); },
      onToggle: () => { if (open) st.editing.delete(id); else st.editing.add(id); draw(open ? sel : '#' + area); } });
  }

  function drawApply() {   // Apply waits while nothing would change, or a field could not be saved; the footer says which
    const c = changes(), problem = recipeProblem(c);
    mainBtn.disabled = !Object.keys(c).length || !!problem;
    hint.textContent = problem;
  }

  function fieldDiff(k, before, after, tickable) {
    const on = !st.skip.has(k), can = tickable && on && k !== 'palette', open = can && st.editing.has(k);
    return h('section', { class: 'field-diff' + (on ? '' : ' is-off') },
      h('div', { class: 'field-head' },
        tickable ? h('label', { class: 'nr-check' }, h('input', { type: 'checkbox', checked: on, 'data-field': k,
          onChange: (e) => { e.target.checked ? st.skip.delete(k) : st.skip.add(k); draw(`[data-field="${k}"]`); } }), h('strong', {}, fieldLabel(k)),
          k === 'palette' && h('span', { class: 'muted small' }, ' · about 60% of the way towards the pictures'))
          : h('strong', {}, fieldLabel(k)),
        can && partButtons(k, fieldLabel(k), `se-edit-${k}`, !sameWords(after, st.codex.changes[k]), () => { st.proposal.changes[k] = structuredClone(st.codex.changes[k]); })),
      open ? wordsField(k, `se-edit-${k}`, after, before, (v) => { st.proposal.changes[k] = v; drawApply(); })
        : sameWords(after, before) ? h('p', { class: 'muted small' }, 'As it is today: nothing changes here.') : changeDiff(k, before, after));
  }

  let hint;

  function footTwo() {
    mainBtn = h('button', { onClick: apply }, 'Apply to the style');
    hint = h('span', { class: 'muted small se-hint', role: 'status' });
    drawApply();
    return [h('button', { class: 'secondary', onClick: () => { st.step = 1; draw('#se-change'); } }, '← Back'),
      h('span', { class: 'spacer' }), hint, mainBtn];
  }

  async function apply() {
    const ready = busy(mainBtn, 'Applying…');
    try {
      const rec = await api('style/apply', { method: 'POST', body: { style: ctx.style, changes: changes(), change: st.change,
        summary: st.how === 'words' ? '' : st.proposal.summary, how: st.how, draft: st.how === 'pictures' ? st.proposal.draft : undefined,
        source: ctx.batch ? { batch: ctx.batch, name: ctx.name } : null } });
      await refreshStyles();
      dlg.close();
      ctx.onApplied?.(rec);
      toast(`${s.name} updated: the next images use it.`, { action: 'Undo', timeout: 12000, onAction: () => undoEdit(rec, ctx.onApplied) });
    } catch (err) {
      ready();
      showError(err);
    }
  }
}

// ------------------------------------------------------------ a field's words as text (1 Jan 2027), here and on the style's page

const NL = String.fromCharCode(10);
const LINE_MAX = 600, TEXT_MAX = 1200;   // LINE_MAX and check_changes in app.py
const MAY_BE_EMPTY = ['prefer', 'subjects'];
const oneLine = (v) => v.trim().replace(/\s+/g, ' ');
export const sameWords = (a, b) => JSON.stringify(a?.length ? a : null) === JSON.stringify(b?.length ? b : null);

// Edit opens a part's words as text, Done shows them marked again; once they differ from Codex's, one click brings those
// back. Also on Suggestions (distil.js).
export function editButtons(id, name, { open, edited, onToggle, onReset }) {
  return h('span', { class: 'se-edit' },
    edited && !open && h('button', { type: 'button', class: 'ghost small', 'data-reset': id, title: 'Put back what Codex wrote', 'aria-label': `Undo my edit: ${name}`,
      onClick: onReset }, 'Undo my edit'),
    h('button', { type: 'button', class: 'ghost small', 'data-edit': id, 'aria-label': `${open ? 'Done' : 'Edit'}: ${name}`, onClick: onToggle }, open ? 'Done' : 'Edit'));
}

// A text box for one field (a list: one line is one option), with the changed words marked under it as you type.
// onChange gets the value as the style file keeps it: one text, or a list without empty lines.
export function wordsField(k, id, value, before, onChange) {
  const list = Array.isArray(value), box = h('div', { class: 'words-diff' }), note = list && h('p', { class: 'muted small words-note' });
  const mark = (v) => {
    box.replaceChildren(...(sameWords(v, before) ? [] : [diffValue(before, v)]));
    for (const li of box.querySelectorAll('li:not(:has(ins, del))')) li.remove();   // the whole list is in the box above: only what changes
    if (list) note.textContent = `${plural(v.length, 'option')}, one per line`;   // long lines wrap: the count says where one ends
  };
  mark(value);
  return [h('textarea', { id, class: 'words-field', rows: list ? Math.min(8, Math.max(2, value.length)) : 2, maxlength: list ? null : TEXT_MAX, 'aria-label': fieldLabel(k),
    onInput: (e) => { const v = list ? e.target.value.split(NL).map(oneLine).filter(Boolean) : oneLine(e.target.value); mark(v); onChange(v); } },
    list ? value.join(NL) : value || ''),
  note, box];
}

// Why these changes can't be saved yet, in words for the footer; '' when they can. The server checks again.
export function recipeProblem(changes) {
  for (const [k, v] of Object.entries(changes)) {
    if (!v?.length && !MAY_BE_EMPTY.includes(k)) return `${fieldLabel(k)} can't be empty`;
    if (k !== 'palette' && Array.isArray(v) && v.some((x) => x.length > LINE_MAX)) return `${fieldLabel(k)}: a line is over ${LINE_MAX} characters`;
  }
  return '';
}

// One more sentence (or phrase) at the end of a text field.
function joinText(now, lines) {
  const t = now.trim();
  return `${t}${/[.!?]$/.test(t) ? ' ' : /^[A-Z]/.test(lines[0] || '') ? '. ' : ', '}${lines.join(' ')}`;
}

export async function undoEdit(rec, after) {
  const close = toast('Undoing…', { timeout: 0 });   // the message with Undo left at the click: something has to answer it
  try {
    await api('style/undo', { method: 'POST', body: { id: rec.id } });
    await refreshStyles();
    after?.();
    toast(['new', 'fork', 'merge'].includes(rec.how) ? 'New style undone: it is no longer in Styles'
      : rec.how === 'pictures' ? 'Style edit undone: its pictures are out of the references'
        : rec.how === 'rename' ? 'The old name is back' : 'Style edit undone');
  } catch (err) { showError(err); } finally { close(); }
}

// A palette as before / after swatches; every other field as marked words (diffValue).
export function changeDiff(k, before, after) {
  if (k !== 'palette') return diffValue(before, after);
  const row = (label, cols) => h('div', { class: 'pal-row' }, h('span', { class: 'muted small' }, label),
    h('div', { class: 'swatches ns-palette', role: 'list', 'aria-label': label }, (cols || []).map((c) => h('span', { role: 'listitem', title: c }, h('i', { style: { background: c } }), h('code', {}, c)))));
  return h('div', { class: 'pal-diff' }, row('Before', before), row('After', after));
}

// Before / after of one field: text with words marked; a list item by item (same length: paired; else kept,
// added and removed items).
export function diffValue(before, after) {
  if (!Array.isArray(after) && !Array.isArray(before)) return h('p', { class: 'diff prompt' }, wordDiff(before || '', after || ''));
  const a = Array.isArray(before) ? before : before ? [before] : [];
  const b = Array.isArray(after) ? after : after ? [after] : [];
  let rows;
  if (a.length === b.length) rows = b.map((x, i) => (x === a[i] ? h('li', {}, x) : h('li', {}, wordDiff(a[i], x))));
  else {
    rows = [...b.map((x) => (a.includes(x) ? h('li', {}, x) : h('li', {}, h('ins', {}, x)))),
      ...a.filter((x) => !b.includes(x)).map((x) => h('li', {}, h('del', {}, x)))];
  }
  return h('ul', { class: 'diff prompt diff-list' }, rows);
}
