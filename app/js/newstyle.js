// A new style from reference images (21 Nov 2026), opened from Styles.
// 1. Add 1-8 images that share a look (choose, drop or paste a copied image), a name and what draws you to them.
// 2. Codex looks at them and writes the style in words (~30-60 s); the palette is measured from the pixels.
//    Every field can be edited before anything is written.
// 3. Create style: taste/styles/<key>.json is written, the style is in Styles, a first run is one click away.
// The images stay on this laptop (generated/codex/references/, git-ignored): they are other people's work.
import { api, refreshStyles, OFFLINE } from './api.js';
import { undoEdit, diffValue } from './styleedit.js';
import { h, toast, showError, plural } from './ui.js';
import { isLocalOnly, LOCAL_NOTE } from './cost.js';

const MAX = 8;
const NL = String.fromCharCode(10);
export const TEXTS = [['description', 'Description', 3], ['camera_or_medium', 'Medium', 1], ['texture_detail', 'Detail', 2]];
export const LISTS = [['light', 'Light'], ['composition', 'Composition'], ['mood', 'Mood'], ['prefer', 'Lean towards'],
  ['avoid', 'Avoid'], ['subjects', 'Subjects']];

// Shrink in the browser (longest side 1280 px, JPEG): a phone photo of 8 MB travels as ~300 KB.
export const shrink = async (file) => (await readPicture(file)).src;
export async function readPicture(file) {   // {src, width, height}: the size it had before shrinking
  const bmp = await createImageBitmap(file);
  const { width, height } = bmp;
  const k = Math.min(1, 1280 / Math.max(bmp.width, bmp.height));
  const c = Object.assign(document.createElement('canvas'), { width: Math.round(bmp.width * k), height: Math.round(bmp.height * k) });
  c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close?.();
  return { src: c.toDataURL('image/jpeg', 0.88), width, height };
}

// What Codex may not be able to read a look from, said before the 30-60 s wait (F-012). '' when the picture is fine.
export function pictureNote({ width, height }) {
  const short = Math.min(width, height), long = Math.max(width, height);
  if (long > short * 6) return `Very ${width > height ? 'wide' : 'tall'} (${width} × ${height} px): little of the look may come through`;
  return short < 256 ? `Very small (${width} × ${height} px): Codex may miss the look` : '';
}

// 'a.png, b.png and 3 more' (F-013)
function fileNames(files) {
  const names = files.slice(0, 3).map((f) => (f.name?.length > 40 ? f.name.slice(0, 37) + '…' : f.name || 'an image'));
  if (files.length > 3) return `${names.join(', ')} and ${files.length - 3} more`;
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names[0];
}
// More pictures than fit: how many went in and which were left out. Shared with "Change the style" (styleedit.js).
export function toastLeftOut(pics, room, what = 'images') {
  const out = `left out ${fileNames(pics.slice(room))}`;
  toast(room === 0 ? `${MAX} ${what} at most: ${out}. Remove one to make room.`
    : `${MAX} ${what} at most: added the first${room === 1 ? '' : ` ${room}`}, ${out}.`, { timeout: 10000 });
}

// Shared with the fork dialog (forkstyle.js): the field editors of step 2, what a style still lacks, and the "created" block.
// parent: when given (a fork), each field that differs from it shows the changed words marked under the field.
// A field the style does not have is left out when a parent is given (the fork keeps the parent's shape), or onlyOwn is true (merge).
export function fieldEditors(s, onChange, parent, onlyOwn) {
  const rows = (k) => Math.min(6, Math.max(2, (s[k] || []).length + 1));
  const slot = (k) => {
    const box = h('div', { class: 'fork-diff' });
    const mark = () => {
      const same = JSON.stringify(s[k] ?? null) === JSON.stringify(parent[k] ?? null);
      box.replaceChildren(...(same ? [] : [h('p', { class: 'muted small' }, `Changed from ${parent.name}`), diffValue(parent[k], s[k])]));
    };
    mark();
    return [box, mark];
  };
  const field = (k, label, asList, r) => {
    const [box, mark] = parent ? slot(k) : [null, () => {}];
    const set = asList ? (v) => v.split(NL).map((x) => x.trim()).filter(Boolean) : (v) => v;
    const val = asList ? (s[k] || []).join(NL) : s[k] || '';
    return h('section', { class: 'field-diff' },
      h('label', { class: 'field-head', for: 'ns-' + k }, h('strong', {}, label), asList && h('span', { class: 'muted small' }, plural((s[k] || []).length, 'line'))),
      h('textarea', { id: 'ns-' + k, rows: asList ? rows(k) : r, onInput: (e) => { s[k] = set(e.target.value); mark(); onChange(); } }, val), box);
  };
  const keep = ([k]) => (!parent && !onlyOwn) || k in s;   // onlyOwn (merge): no parent to compare, still only the fields the style has
  return [...TEXTS.filter(keep).map(([k, label, r]) => field(k, label, Array.isArray(s[k]), r)),
    ...LISTS.filter(keep).map(([k, label]) => field(k, label, true))];
}

const NEED = [['name', 'a name'], ['description', 'a description'], ['light', 'light'], ['composition', 'composition'],
  ['mood', 'mood'], ['camera_or_medium', 'a medium'], ['texture_detail', 'detail'], ['avoid', 'an avoid line']];
// What the style still lacks, in words for the footer; each empty field in the dialog gets "Needed" beside its label (F-008).
// nameId: the id of the dialog's own name field.
export function markMissing(dlg, s, nameId) {
  const empty = NEED.filter(([k]) => k in s && !(Array.isArray(s[k]) ? s[k].length : String(s[k] || '').trim()));
  for (const [k] of NEED) {
    const el = dlg.querySelector(k === 'name' ? '#' + nameId : '#ns-' + k);
    if (!el) continue;
    const label = el.labels[0], on = empty.some(([x]) => x === k), was = label.querySelector('.needed');
    if (on) el.setAttribute('aria-invalid', 'true'); else el.removeAttribute('aria-invalid');
    if (on && !was) label.append(h('span', { class: 'needed' }, 'Needed')); else if (!on) was?.remove();
  }
  return empty.map(([, w]) => w);
}

export function createdBlock(s, line) {
  return h('div', { class: 'ns-done' },
    h('span', { class: 'swatches big', 'aria-hidden': 'true' }, s.palette.slice(0, 5).map((c) => h('i', { style: { background: c } }))),
    h('div', {}, h('p', {}, h('strong', {}, s.name), ' is in Styles.'), h('p', { class: 'muted small' }, line)));
}

// Why Propose failed, in plain words with the next step (UX review H-002 / F-002, 28 Dec 2026). It stays in the dialog
// footer next to the button until the next try: a toast at the bottom of the screen was missed, then gone.
const KEPT = 'Your images and notes are kept.';
export function plainError(err) {
  const msg = String(err?.message || err || '');
  if (err?.status === 0) return OFFLINE.replace('Try again', `${KEPT} Try again`);
  if (err?.status === 413) return `The images are too large to send together. ${KEPT} Remove one or two, or use smaller ones, then try again.`;
  if (err?.status === 502) return /usage limit/i.test(msg) ? `${msg} ${KEPT}` : `Codex is busy right now. ${KEPT} Try again in a minute.`;
  return `That didn't work: ${msg.replace(/\.$/, '')}. ${KEPT}`;
}

export function openNewStyle({ onCreated } = {}) {
  const small = new Map();   // image -> its note (F-012); kept apart, so what is sent stays a list of images
  const st = { step: 1, images: [], name: '', notes: '', busy: 0, error: '', proposal: null, style: null, rec: null, key: '' };
  const body = h('div');
  const foot = h('footer');
  let mainBtn;
  const dlg = h('dialog', { class: 'variations style-edit new-style' }, h('article', {},
    h('header', {}, h('hgroup', {}, h('h3', {}, 'New style from images'),
      h('p', {}, 'Images that share a look you like: Codex writes the look in words, you check it, then make images in it'))),
    body, foot));
  let ctrl;   // the Propose request while it is out: Cancel, Esc or × drop it
  dlg.addEventListener('close', () => { ctrl?.abort(); dlg.remove(); });
  dlg.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && mainBtn && !mainBtn.disabled) { e.preventDefault(); mainBtn.click(); } });
  dlg.addEventListener('paste', (e) => {
    const files = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith('image/'));
    if (files.length && st.step === 1 && !st.busy) { e.preventDefault(); add(files); }
  });
  document.body.append(dlg);
  dlg.showModal();
  draw();

  function draw(focus) {
    const steps = { 1: [stepOne, footOne], 2: [stepTwo, footTwo], 3: [stepThree, footThree] }[st.step];
    body.replaceChildren(...steps[0]().filter(Boolean));
    foot.replaceChildren(...steps[1]().filter(Boolean));
    const el = focus && dlg.querySelector(focus);
    el?.focus();
  }

  async function add(files) {
    const room = MAX - st.images.length;
    const pics = [...files].filter((f) => f.type.startsWith('image/'));
    if (!pics.length) return toast('Only images can be added.', { tone: 'error' });
    if (pics.length > room) toastLeftOut(pics, room);
    for (const f of pics.slice(0, room)) {
      try { const p = await readPicture(f); st.images.push(p.src); small.set(p.src, pictureNote(p)); } catch { toast(`${f.name || 'An image'} could not be read.`, { tone: 'error' }); }
    }
    draw();
  }

  // ------------------------------------------------------------ step 1: the references

  // The wait (UX review H-004 / F-003, 28 Dec 2026): Codex gives no progress signal, so the bar runs on a timer
  // (towards 90 % by ~45 s, then it holds) with the elapsed seconds and the usual time beside it. What was sent can't
  // change during the wait, so the fields are locked; Cancel is in the footer.
  let wait;
  function waitPanel() {
    wait = { bar: h('i', {}), secs: h('span', { class: 'muted small' }) };
    const panel = h('section', { class: 'ns-wait' },
      h('p', { role: 'status' }, h('strong', {}, 'Codex is reading the images and writing the look')),
      h('div', { class: 'ns-wait-bar', 'aria-hidden': 'true' }, wait.bar), wait.secs);
    queueMicrotask(drawWait);
    return panel;
  }

  function drawWait() {
    if (!wait || !st.busy) return;
    const t = st.busy;
    wait.bar.style.width = `${Math.round(90 * (1 - Math.exp(-t / 20)))}%`;
    wait.secs.textContent = t > 75 ? `${t} s · longer than usual, still working` : `${t} s · usually 30–60 s`;
  }

  function stepOne() {
    const busy = !!st.busy;
    const input = h('input', { type: 'file', accept: 'image/*', multiple: true, hidden: true,
      onChange: (e) => { add(e.target.files); e.target.value = ''; } });
    const zone = h('div', { class: 'drop-zone' + (st.images.length ? ' has-images' : ''),
      onDragover: (e) => { e.preventDefault(); if (!busy) zone.classList.add('is-over'); },
      onDragleave: () => zone.classList.remove('is-over'),
      onDrop: (e) => { e.preventDefault(); zone.classList.remove('is-over'); if (!busy) add(e.dataTransfer.files); } },
      st.images.map((src, i) => h('figure', { class: 'ref-tile' }, h('img', { src, alt: `Reference ${i + 1}` }),
        h('button', { type: 'button', class: 'ref-remove', 'aria-label': `Remove reference ${i + 1}`, disabled: busy,
          onClick: () => { st.images.splice(i, 1); draw(); } }, '×'),
        small.get(src) && h('figcaption', { class: 'ref-note' }, small.get(src)))),
      st.images.length < MAX && h('button', { type: 'button', class: 'drop-add', disabled: busy, onClick: () => input.click() },
        h('strong', {}, st.images.length ? '+ Add another' : 'Choose images'),
        h('span', { class: 'muted small' }, st.images.length ? `up to ${MAX}` : `or drop them here, or paste a copied image · 1 to ${MAX}`)),
      input);
    return [
      busy && waitPanel(),
      zone,
      h('p', { class: 'muted small' }, 'Two to eight images with one look in common work best: Codex keeps what they share. They stay on this laptop.'),
      h('label', { class: 'nr-label', for: 'ns-name' }, 'Name (optional: Codex suggests one)'),
      h('input', { id: 'ns-name', maxlength: 60, value: st.name, disabled: busy, placeholder: 'e.g. Twilight tales', onInput: (e) => { st.name = e.target.value; } }),
      h('label', { class: 'nr-label', for: 'ns-notes' }, 'What draws you to them? (optional)'),
      h('textarea', { id: 'ns-notes', rows: 2, maxlength: 400, disabled: busy, placeholder: 'e.g. the muted dusk colours, flat shapes, one small figure in a big space',
        onInput: (e) => { st.notes = e.target.value; } }, st.notes),
      isLocalOnly() && h('p', { class: 'notice small local-note' }, LOCAL_NOTE, ' ', h('a', { href: '#/models' }, 'Models page')),
    ];
  }

  function footOne() {
    mainBtn = h('button', { onClick: propose });
    queueMicrotask(drawFoot);
    const error = st.error && h('p', { class: 'ns-error', role: 'alert' }, h('span', { class: 'ns-error-icon', 'aria-hidden': 'true' }, '!'), h('span', {}, st.error));
    const cancel = st.busy && h('button', { id: 'ns-cancel', class: 'secondary', onClick: () => ctrl?.abort() }, 'Cancel');
    return [error || h('span', { class: 'spacer' }), cancel, mainBtn];
  }

  function drawFoot() {
    if (st.step !== 1 || !mainBtn) return;
    mainBtn.disabled = !st.images.length || !!st.busy || isLocalOnly();
    mainBtn.title = isLocalOnly() ? LOCAL_NOTE : '';
    mainBtn.setAttribute('aria-busy', st.busy ? 'true' : 'false');
    mainBtn.textContent = st.busy ? 'Proposing…' : st.error ? 'Try again' : 'Propose the style';
  }

  async function propose() {
    const t0 = Date.now();
    st.busy = 1;
    st.error = '';
    ctrl = new AbortController();
    draw('#ns-cancel');
    const tick = setInterval(() => { st.busy = Math.max(1, Math.round((Date.now() - t0) / 1000)); drawWait(); }, 1000);
    try {
      st.proposal = await api('style/new/propose', { method: 'POST', body: { images: st.images, name: st.name, notes: st.notes }, signal: ctrl.signal });
      st.style = structuredClone(st.proposal.style);
      st.step = 2;
    } catch (err) {
      // Cancel: back to the form as it was. Codex may still finish on the laptop; its answer is dropped.
      if (err.name !== 'AbortError') st.error = plainError(err);
    } finally {
      clearInterval(tick);
      ctrl = null;
      st.busy = 0;
      wait = null;
      if (dlg.open) draw(st.step === 2 ? '#ns-final-name' : 'footer button:last-child');
    }
  }

  // ------------------------------------------------------------ step 2: read and edit the proposal

  function stepTwo() {
    const p = st.proposal, s = st.style;
    const lines = (k) => (s[k] || []).join('\n');
    const rows = (k) => Math.min(6, Math.max(2, (s[k] || []).length + 1));
    return [
      h('div', { class: 'ref-strip', role: 'group', 'aria-label': 'Your references' }, st.images.map((src) => h('img', { src, alt: '' }))),
      p.summary && h('p', { class: 'remix-summary' }, h('strong', {}, 'Codex: '), p.summary,
        p.dry_run ? '' : h('span', { class: 'muted' }, ` · ${p.seconds} s`)),
      h('p', { class: 'muted small' }, 'Nothing is written yet. Change any word; in the lists, one line is one option (light, composition and mood get one option picked per image).'),
      h('label', { class: 'nr-label', for: 'ns-final-name' }, 'Name'),
      h('input', { id: 'ns-final-name', maxlength: 60, value: s.name, onInput: (e) => { s.name = e.target.value; drawCreate(); } }),
      h('section', { class: 'field-diff' },
        h('div', { class: 'field-head' }, h('strong', {}, 'Palette'),
          h('span', { class: 'muted small' }, p.measured ? 'measured from your images' : 'as Codex read it')),
        h('div', { class: 'swatches ns-palette', role: 'list' }, s.palette.map((c) => h('span', { role: 'listitem', title: c },
          h('i', { style: { background: c } }), h('code', {}, c))))),
      ...fieldEditors(s, drawCreate),
    ];
  }

  let hint;
  function footTwo() {
    mainBtn = h('button', { onClick: create }, 'Create style');
    hint = h('span', { class: 'muted small' });
    queueMicrotask(drawCreate);
    return [h('button', { class: 'secondary', onClick: () => { st.step = 1; draw(); } }, '← Back'),
      h('span', { class: 'spacer' }), hint, mainBtn];
  }

  function drawCreate() {
    if (st.step !== 2 || !mainBtn) return;
    const m = markMissing(dlg, st.style, 'ns-final-name');
    mainBtn.disabled = m.length > 0;
    hint.textContent = m.length ? `Needs ${m.join(', ')}` : '';
  }

  async function create() {
    mainBtn.disabled = true;
    mainBtn.setAttribute('aria-busy', 'true');
    try {
      st.rec = await api('style/new/create', { method: 'POST',
        body: { draft: st.proposal.draft, style: st.style, notes: st.notes, summary: st.proposal.summary } });
      st.key = st.rec.style;
      await refreshStyles();
      onCreated?.(st.key);
      st.step = 3;
      draw('#ns-first-run');
    } catch (err) {
      mainBtn.disabled = false;
      mainBtn.removeAttribute('aria-busy');
      showError(err);
    }
  }

  // ------------------------------------------------------------ step 3: created, make the first images

  function stepThree() {
    return [createdBlock(st.style, 'A first run shows whether the words caught the look. Your thumbs then steer it, like every other style.')];
  }

  function footThree() {
    mainBtn = h('a', { id: 'ns-first-run', role: 'button', href: '#/new?mode=batch&style=' + encodeURIComponent(st.key),
      onClick: () => dlg.close() }, 'First run');
    return [
      h('button', { class: 'ghost small', onClick: () => { dlg.close(); undoEdit(st.rec, () => onCreated?.(null)); } }, 'Undo'),
      h('span', { class: 'spacer' }),
      h('button', { class: 'secondary', onClick: () => dlg.close() }, 'Done'), mainBtn];
  }
}
