// Merge styles (20 Dec 2026): a new style made from 2-4 existing ones, opened from a style's page ("Merge…").
// 1. The clicked style is preselected; pick 1-3 more (only styles that are on) and, if you like, say what to take from each.
//    "Propose the merge": Codex writes one style from them (read-only, ~30 s, nothing is made yet).
// 2. Every field can be edited. The new style has every field any of them has; the palette can be taken from any source.
// 3. Create merge: taste/styles/<key>.json, with no images or ratings; the sources stay as they are. First run / Undo.
import { api, styles, refreshStyles } from './api.js';
import { fieldEditors, markMissing, createdBlock } from './newstyle.js';
import { undoEdit } from './styleedit.js';
import { h, showError } from './ui.js';
import { isLocalOnly, LOCAL_NOTE } from './cost.js';

const MAX = 4;

// ctx: {style, onCreated?(key | null)}: null after Undo.
export async function openMerge(ctx) {
  const all = await styles();
  if (!all[ctx.style]) return showError(new Error('Only a style that is on can be merged: switch it on in Styles first.'));
  const keys = Object.keys(all).sort((a, b) => all[a].name.localeCompare(all[b].name));
  const st = { step: 1, picked: [ctx.style], name: '', note: '', busy: 0, proposal: null, style: null, rec: null, key: '' };
  const body = h('div');
  const foot = h('footer');
  let mainBtn, hint;
  const cameFrom = location.hash;   // Undo goes back there: the new style's own page is gone with it
  const done = (key) => (ctx.onCreated ? ctx.onCreated(key) : location.hash !== (key ? '#/styles/' + encodeURIComponent(key) : cameFrom)
    ? (location.hash = key ? '#/styles/' + encodeURIComponent(key) : cameFrom) : window.dispatchEvent(new HashChangeEvent('hashchange')));
  const dlg = h('dialog', { class: 'variations style-edit new-style' }, h('article', {},
    h('header', { class: 'var-head' },
      h('hgroup', {}, h('h3', {}, `Merge styles: ${all[ctx.style].name} + …`),
        h('p', {}, 'A new style made from two to four styles you already have. They stay exactly as they are'))),
    body, foot));
  dlg.addEventListener('close', () => dlg.remove());
  dlg.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && mainBtn && !mainBtn.disabled) { e.preventDefault(); mainBtn.click(); } });
  document.body.append(dlg);
  dlg.showModal();
  draw();

  function draw(focus) {
    const steps = { 1: [stepOne, footOne], 2: [stepTwo, footTwo], 3: [stepThree, footThree] }[st.step];
    body.replaceChildren(...steps[0]().filter(Boolean));
    foot.replaceChildren(...steps[1]().filter(Boolean));
    dlg.querySelector(focus)?.focus();
  }

  function names() { return st.picked.map((k) => all[k].name); }

  // ------------------------------------------------------------ step 1: pick the styles

  function stepOne() {
    return [
      h('p', { class: 'nr-label' }, `Styles to merge (${st.picked.length} of 2 to ${MAX})`),
      h('ul', { class: 'plain merge-pick', role: 'list' }, keys.map((k) => {
        const on = st.picked.includes(k);
        return h('li', {}, h('label', { class: 'merge-row' },
          h('input', { type: 'checkbox', class: 'mg-pick', value: k, checked: on, disabled: k === ctx.style || (!on && st.picked.length >= MAX),
            onChange: (e) => { st.picked = e.target.checked ? [...st.picked, k] : st.picked.filter((x) => x !== k); draw(); } }),
          h('span', { class: 'mini-swatch', 'aria-hidden': 'true' }, all[k].palette.slice(0, 4).map((c) => h('i', { style: { background: c } }))),
          h('span', {}, all[k].name)));
      })),
      h('label', { class: 'nr-label', for: 'mg-name' }, 'Name of the new style (optional)'),
      h('input', { id: 'mg-name', maxlength: 60, value: st.name, placeholder: names().join(' + ').slice(0, 60), onInput: (e) => { st.name = e.target.value; } }),
      h('label', { class: 'nr-label', for: 'mg-note' }, 'What to take from each (optional)'),
      h('textarea', { id: 'mg-note', rows: 3, maxlength: 400, placeholder: 'e.g. the colours of the first, the composition of the second',
        onInput: (e) => { st.note = e.target.value; } }, st.note),
      h('p', { class: 'muted small' }, 'Codex reads every style and writes one blend; you check every field before anything is made. The new style starts with no images or ratings. The first style you picked wins where they clash.'),
      isLocalOnly() && h('p', { class: 'notice small local-note' }, LOCAL_NOTE, ' ', h('a', { href: '#/models' }, 'Models page')),
    ];
  }

  function footOne() {
    mainBtn = h('button', { id: 'mg-propose', onClick: propose });
    queueMicrotask(drawFoot);
    return [h('span', { class: 'spacer' }), mainBtn];
  }

  function drawFoot() {
    if (st.step !== 1 || !mainBtn) return;
    mainBtn.disabled = st.picked.length < 2 || !!st.busy || isLocalOnly();
    mainBtn.title = isLocalOnly() ? LOCAL_NOTE : st.picked.length < 2 ? 'Pick at least one more style' : '';
    mainBtn.setAttribute('aria-busy', st.busy ? 'true' : 'false');
    mainBtn.textContent = st.busy ? `Codex is writing the merge… ${st.busy} s` : 'Propose the merge';
  }

  async function propose() {
    const t0 = Date.now();
    st.busy = 1;
    drawFoot();
    const tick = setInterval(() => { st.busy = Math.max(1, Math.round((Date.now() - t0) / 1000)); drawFoot(); }, 1000);
    try {
      st.proposal = await api('style/merge/propose', { method: 'POST', body: { styles: st.picked, name: st.name, note: st.note } });
      st.style = structuredClone(st.proposal.style);
      st.step = 2;
    } catch (err) {
      showError(err);
    } finally {
      clearInterval(tick);
      st.busy = 0;
      draw(st.step === 2 ? '#mg-final-name' : null);
    }
  }

  // ------------------------------------------------------------ step 2: check every field

  function takePalette(src) {
    st.style.palette = [...src.palette];
    if (st.style.palettes) st.style.palettes = [st.style.palette, ...st.style.palettes.slice(1)];
    draw();
  }

  function stepTwo() {
    const p = st.proposal, s = st.style;
    return [
      p.summary && h('p', { class: 'remix-summary' }, h('strong', {}, 'Codex: '), p.summary, p.dry_run ? '' : h('span', { class: 'muted' }, ` · ${p.seconds} s`)),
      h('p', { class: 'muted small' }, `Nothing is made yet. Merged from ${names().join(' + ')}. In the lists, one line is one option.`),
      h('label', { class: 'nr-label', for: 'mg-final-name' }, 'Name'),
      h('input', { id: 'mg-final-name', maxlength: 60, value: s.name, onInput: (e) => { s.name = e.target.value; drawCreate(); } }),
      h('section', { class: 'field-diff' },
        h('div', { class: 'field-head' }, h('strong', {}, 'Palette'), h('span', { class: 'muted small' }, 'take the colours of one source instead:'),
          p.sources.map((src) => h('button', { type: 'button', class: 'ghost small', disabled: JSON.stringify(src.palette) === JSON.stringify(s.palette) || null,
            onClick: () => takePalette(src) }, src.name))),
        h('div', { class: 'swatches ns-palette', role: 'list' }, s.palette.map((c) => h('span', { role: 'listitem', title: c }, h('i', { style: { background: c } }), h('code', {}, c))))),
      ...fieldEditors(s, drawCreate, null, true),
    ];
  }

  function footTwo() {
    mainBtn = h('button', { id: 'mg-create', onClick: create }, 'Create merge');
    hint = h('span', { class: 'muted small' });
    queueMicrotask(drawCreate);
    return [h('button', { class: 'secondary', onClick: () => { st.step = 1; draw('#mg-note'); } }, '← Back'),
      h('span', { class: 'spacer' }), hint, mainBtn];
  }

  function drawCreate() {
    if (st.step !== 2 || !mainBtn) return;
    const m = markMissing(dlg, st.style, 'mg-final-name');
    mainBtn.disabled = m.length > 0;
    hint.textContent = m.length ? `Needs ${m.join(', ')}` : '';
  }

  async function create() {
    mainBtn.disabled = true;
    mainBtn.setAttribute('aria-busy', 'true');
    try {
      st.rec = await api('style/merge/create', { method: 'POST',
        body: { from: st.picked, style: st.style, note: st.note, summary: st.proposal.summary } });
      st.key = st.rec.style;
      await refreshStyles();
      done(st.key);
      st.step = 3;
      draw('#mg-first-run');
    } catch (err) {
      mainBtn.disabled = false;
      mainBtn.removeAttribute('aria-busy');
      showError(err);
    }
  }

  // ------------------------------------------------------------ step 3: created

  function stepThree() {
    return [createdBlock(st.style, `Made from ${names().join(' + ')}, which stay as they are. It starts with no images or ratings: a first run shows whether the blend came through.`)];
  }

  function footThree() {
    mainBtn = h('a', { id: 'mg-first-run', role: 'button', href: '#/new?mode=batch&style=' + encodeURIComponent(st.key), onClick: () => dlg.close() }, 'First run');
    return [
      h('button', { class: 'ghost small', id: 'mg-undo', onClick: () => { dlg.close(); undoEdit(st.rec, () => done(null)); } }, 'Undo'),
      h('span', { class: 'spacer' }),
      h('button', { class: 'secondary', onClick: () => dlg.close() }, 'Done'), mainBtn];
  }
}
