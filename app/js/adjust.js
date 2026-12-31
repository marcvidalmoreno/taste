// Adjust (31 Dec 2026): basic editing of a finished picture, without AI, in both large views. The right panel becomes a set of
// sliders, a divider compares with the original, and Save makes a new image; the original file is never changed.
// The large view gives its dialog, panel and picture (openAdjust); its own panel is only hidden meanwhile, so a mark or
// a why typed there is as it was on the way back. All pixel work is in adjust-image.js.
import { api, styles } from './api.js';
import { analyse, engine, cropBox, hexOf } from './adjust-image.js';
import { h, toast, showError, plural } from './ui.js';

const WARM = ['#1b1220', '#5a2433', '#b5472f', '#e79a4a', '#f6e3b8'];
const COOL = ['#0b1426', '#1f3f66', '#2f8fa3', '#8fd0c8', '#eef3e6'];
const FIXED = [['original', 'Original'], ['warm', 'Warm', WARM], ['cool', 'Cool', COOL]];
const SHAPES = [['16:9', 16 / 9], ['1:1', 1], ['4:5', 4 / 5], ['9:16', 9 / 16]];
const ZERO = { brightness: 0, contrast: 0, highlights: 0, shadows: 0, warmth: 0, saturation: 0, sharp: 0, grain: 0, vignette: 0, straighten: 0, strength: 100 };
const EDGE = 32;   // the divider stops this far from the picture's sides, so its handle stays whole

let now = null;      // the open session
let resume = null;   // Undo after leaving: {batch, file, state}, picked up when that image is on screen again

export const adjusting = () => !!now;
// What Undo has to bring back on this image, once.
export function takeResume(batch, file) {
  if (resume?.batch !== batch || resume.file !== file) return null;
  const { state } = resume;
  resume = null;
  return state;
}

// Esc closes the palette list first, then Adjust; never the large view. Heard before the dialog does (a cancelled key press
// sends no "cancel"), except when a menu or another popup is open: that one closes.
window.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || !now || document.querySelector('.more-list:popover-open') || [...document.querySelectorAll('dialog[open]')].some((d) => !d.matches('.viewer'))) return;
  e.preventDefault();
  adjustBack();
}, true);
export function adjustBack() {
  if (!now || now.saving) return;
  if (now.listOpen) now.closeList(); else stopAdjust();
}

// The large view moves on, closes, or Marc cancels: back to its own panel. Changes are dropped, with Undo.
export function stopAdjust({ saved = false } = {}) {
  if (!now) return;
  const s = now;
  now = null;
  s.close();
  if (!saved && !s.saving && s.count()) dropped(s);
}

function dropped(s, message = 'Changes dropped.') {
  toast(message, { action: 'Undo', timeout: 8000, onAction: () => {
    if (s.view.here()) return s.view.again(s.state);
    resume = { batch: s.view.batch, file: s.view.im.file, state: s.state };
    location.hash = s.view.address;
  } });
}

// Five palettes for this picture, always the same ones: a list that reshuffles breaks the memory of where things are. Each
// style gets a number from the picture and its own name, and the five lowest win, so a new style replaces one at most.
function pickFive(all, key, own) {
  const rank = (s) => { let x = 2166136261; for (const c of `${key}/${s}`) x = Math.imul(x ^ c.codePointAt(0), 16777619); x ^= x >>> 15; x = Math.imul(x, 0x2c1b3c6d); return (x ^ (x >>> 13)) >>> 0; };
  return all.filter((p) => p.id !== own).map((p) => [rank(p.id), p]).sort((a, b) => a[0] - b[0]).slice(0, 5).map(([, p]) => p);
}

const strip = (colours) => h('span', { class: 'adj-strip', 'aria-hidden': 'true' }, (colours || []).map((c) => h('i', { style: { background: c } })));
const signed = (n) => (n > 0 ? `+${n}` : n < 0 ? `−${-n}` : '0');

// view: {dlg, panel, canvas, img, im, batch, address, here(), again(state), onSaved(res)}. state: from Undo.
export async function openAdjust(view, state) {
  if (now) return;
  const { dlg, panel, canvas, img, im, batch } = view;
  const s = now = { view, saving: false, listOpen: false };
  const W = img.naturalWidth, H = img.naturalHeight;
  const own = SHAPES.find(([, r]) => Math.abs(W / H / r - 1) < 0.01)?.[0] || 'Original';
  const shapes = own === 'Original' ? [['Original', 0], ...SHAPES] : SHAPES;
  const fresh = () => ({ v: { ...ZERO }, palette: 'original', mode: 'apart', shape: own, mirror: false });
  const st = s.state = state || fresh();
  let eng, look, split = 50, divider = true, palettes = [], five = [], raf = 0;
  const draws = [];   // each control's own redraw
  const known = (id) => FIXED.find((p) => p[0] === id) || (palettes.find((p) => p.id === id) && [id, palettes.find((p) => p.id === id).name, palettes.find((p) => p.id === id).colours]);
  const colours = () => known(st.palette)?.[2] || null;
  const settings = () => ({ ...st.v, mirror: st.mirror, mode: st.mode, colours: colours(), shape: shapes.find(([n]) => n === st.shape)?.[1] || 0 });
  s.count = () => Object.keys(ZERO).filter((k) => k !== 'strength' && st.v[k] !== ZERO[k]).length + (st.palette !== 'original') + (st.shape !== own) + st.mirror;

  // ---------------------------------------------------------------- the picture
  const screen = h('canvas', { 'aria-hidden': 'true' });
  const crop = h('div', { class: 'adj-crop', 'aria-hidden': 'true' });
  const line = h('div', { class: 'adj-line', 'aria-hidden': 'true' }, h('span', { class: 'before' }, 'Original'), h('span', { class: 'after' }, 'Edited'), h('span', { class: 'drag' }, '‹ Drag ›'));
  const drag = h('input', { type: 'range', class: 'adj-split', min: 0, max: 100, step: 0.5, value: split, 'aria-label': 'Divider between original and edited',
    onInput: (e) => { split = +e.target.value; paint(); } });
  const box = h('div', { class: 'adj-view' }, screen, crop, line, drag);

  // Exactly over the picture as the large view draws it (object-fit: contain), on whole screen pixels.
  function place() {
    if (!eng) return;
    const r = img.getBoundingClientRect(), c = canvas.getBoundingClientRect(), dpr = devicePixelRatio, k = Math.min(r.width / W, r.height / H);
    const snap = (x) => Math.round(x * dpr), left = snap(r.left + (r.width - W * k) / 2), top = snap(r.top + (r.height - H * k) / 2);
    const w = snap(r.left + (r.width + W * k) / 2) - left, hh = snap(r.top + (r.height + H * k) / 2) - top;
    if (w < 1 || hh < 1) return;
    Object.assign(box.style, { left: `${left / dpr - c.left}px`, top: `${top / dpr - c.top}px`, width: `${w / dpr}px`, height: `${hh / dpr}px` });
    if (screen.width !== w || screen.height !== hh) { screen.width = w; screen.height = hh; }
    render();
  }
  function render() {
    if (!eng) return;
    const w = box.clientWidth, x = (EDGE + (w - 2 * EDGE) * split / 100) / w, set = settings(), c = cropBox(W, H, set.shape);
    eng.preview(set, divider ? x : 0);
    line.style.left = `${x * 100}%`;
    Object.assign(crop.style, { left: `${c.x / W * 100}%`, top: `${c.y / H * 100}%`, width: `${c.w / W * 100}%`, height: `${c.h / H * 100}%` });
  }
  const paint = () => { raf ||= requestAnimationFrame(() => { raf = 0; if (now === s) render(); }); };   // one drawing per screen refresh

  // ---------------------------------------------------------------- the panel
  const say = (text) => { status.textContent = text; };
  const sync = () => { draws.forEach((d) => d()); paint(); };
  const change = (fn) => { fn(); say('The original is never changed.'); sync(); };

  // A slider with its number. Changed: white, a line from zero, and the number is the button that puts it back.
  function slider(key, label, min, max, unit = '') {
    const off = () => key === 'strength' && st.palette === 'original';
    const input = h('input', { type: 'range', min, max, step: 1, 'aria-label': label, onInput: (e) => change(() => { st.v[key] = +e.target.value; }) });
    const number = h('b'), word = h('small', {}, 'Reset');
    const reset = h('button', { type: 'button', class: 'adj-num', onClick: () => { change(() => { st.v[key] = ZERO[key]; }); input.focus(); } }, number, word);
    const el = h('div', { class: 'adj-slider', dataset: { key } }, h('div', { class: 'adj-track' }, h('span', { class: 'adj-label', 'aria-hidden': 'true' }, label), h('i', { class: 'fill' }), input), reset);
    const base = key === 'strength' ? 0 : ZERO[key], at = (n) => (n - min) / (max - min);
    draws.push(() => {
      const v = st.v[key], changed = !off() && v !== ZERO[key], text = off() ? '–' : (min < 0 ? signed(v) : v) + unit;
      input.value = v;
      input.disabled = off();
      input.setAttribute('aria-valuetext', text);
      el.classList.toggle('changed', changed);
      el.classList.toggle('on', changed || (key === 'strength' && !off()));
      el.style.setProperty('--zero', at(base));
      el.style.setProperty('--from', off() ? at(base) : Math.min(at(v), at(base)));
      el.style.setProperty('--span', off() ? 0 : Math.abs(at(v) - at(base)));
      number.textContent = text;
      word.hidden = !changed;
      reset.disabled = !changed;
      reset.setAttribute('aria-label', changed ? `Reset ${label}, now ${text}` : `${label} ${text}`);
    });
    return el;
  }
  const choice = (isOn, pick, attrs, ...inside) => {
    const b = h('button', { type: 'button', ...attrs, class: `adj-choice ${attrs.class || ''}`, onClick: () => change(pick) }, ...inside);
    draws.push(() => b.setAttribute('aria-pressed', String(isOn())));
    return b;
  };
  const palette = (id, attrs, ...inside) => choice(() => st.palette === id, () => { st.palette = id; }, attrs, ...inside);
  const part = (name, ...inside) => h('section', { class: 'adj-part' }, h('div', { class: 'adj-head' }, h('h3', {}, name)), ...inside);

  const title = h('h2', { tabindex: '-1' }, 'Adjust');
  const count = h('span', { class: 'adj-count', 'aria-live': 'polite' });
  const showLine = h('button', { type: 'button', class: 'adj-btn adj-divider', onClick: () => { divider = !divider; sync(); } });
  const resetAll = h('button', { type: 'button', class: 'adj-btn', onClick: () => { Object.assign(st, fresh()); say('All changes reset.'); sync(); title.focus(); } }, 'Reset all');
  const status = h('p', { class: 'adj-status', 'aria-live': 'polite' }, 'The original is never changed.');
  const small = FIXED.map(([id, name]) => [id, h('canvas', { width: 200, height: 112, 'aria-hidden': 'true' }), name]);
  const strips = h('div', { class: 'adj-five', role: 'group', 'aria-label': 'Palettes of your styles' });
  const more = h('button', { type: 'button', class: 'adj-btn adj-more', 'aria-expanded': 'false', onClick: () => openList() });
  const cancel = h('button', { type: 'button', class: 'adj-btn', onClick: () => stopAdjust() }, 'Cancel');
  const saveBtn = h('button', { type: 'button', class: 'adj-btn adj-save', onClick: save }, 'Save as new image');
  const list = h('div', { class: 'adj-list', role: 'group', 'aria-label': 'All palettes', hidden: true });
  const controls = h('div', { class: 'adj-controls' },
    part('Light', h('div', { class: 'adj-two' }, slider('brightness', 'Brightness', -100, 100), slider('contrast', 'Contrast', -100, 100), slider('highlights', 'Highlights', -100, 100), slider('shadows', 'Shadows', -100, 100))),
    part('Colour', h('div', { class: 'adj-two' }, slider('warmth', 'Warmth', -100, 100), slider('saturation', 'Saturation', -100, 100))),
    h('section', { class: 'adj-part' }, h('div', { class: 'adj-head tall' }, h('h3', {}, 'Palette'), more),
      h('div', { class: 'adj-small', role: 'group', 'aria-label': 'Palette' }, small.map(([id, pic, name]) => palette(id, {}, pic, name))),
      strips,
      h('div', { class: 'adj-two' }, slider('strength', 'Strength', 0, 100),
        h('div', { class: 'adj-modes', role: 'group', 'aria-label': 'How the palette is used' },
          choice(() => st.mode === 'mood', () => { st.mode = 'mood'; previews(); }, { title: 'Colours follow light and dark: the whole picture in one palette' }, 'One mood'),
          choice(() => st.mode === 'apart', () => { st.mode = 'apart'; previews(); }, { title: 'Each main colour of the picture moves to its own colour of the palette' }, 'Keep colours apart')))),
    part('Crop', h('div', { class: 'adj-shapes', role: 'group', 'aria-label': 'Crop shape' }, shapes.map(([name]) => choice(() => st.shape === name, () => { st.shape = name; }, {}, name))),
      h('div', { class: 'adj-two' }, slider('straighten', 'Straighten', -45, 45, '°'), choice(() => st.mirror, () => { st.mirror = !st.mirror; }, {}, 'Mirror'))),
    part('Finish', h('div', { class: 'adj-two' }, slider('sharp', 'Soft to sharp', -100, 100), slider('grain', 'Grain', 0, 100), slider('vignette', 'Vignette', 0, 100))));
  const mine = h('aside', { class: 'panel adjust-panel', 'aria-label': 'Adjust' },
    h('header', {}, title, count, showLine, resetAll),
    h('div', { class: 'adj-mid' }, controls, list),
    h('footer', {}, h('div', {}, cancel, saveBtn), status));
  draws.push(() => {
    const n = s.count(), other = palettes.find((p) => p.id === st.palette && !five.includes(p));
    count.textContent = plural(n, 'change');
    resetAll.disabled = !n;
    showLine.textContent = divider ? 'Hide divider' : 'Show divider';
    line.hidden = drag.hidden = !divider;
    more.replaceChildren(h('span', {}, other ? `More: ${other.name}…` : 'More palettes…'));
    more.classList.toggle('picked', !!other);
    more.title = other ? other.name : 'Every palette of your styles';
  });

  // Every palette over the controls; picking one keeps it open, so several can be tried in a row.
  function openList() {
    s.listOpen = true;
    list.hidden = false;
    controls.inert = true;
    more.setAttribute('aria-expanded', 'true');
    list.querySelector('.adj-close').focus();
  }
  s.closeList = () => {
    s.listOpen = false;
    list.hidden = true;
    controls.inert = false;
    more.setAttribute('aria-expanded', 'false');
    more.focus();
  };
  function previews() {   // Original, Warm and Cool as this picture, in the mode that is on
    if (!eng) return;
    for (const [id, pic] of small) {
      const p = eng.small({ ...ZERO, mode: st.mode, colours: known(id)[2] || null }, pic.width, pic.height);
      pic.getContext('2d').putImageData(new ImageData(p.data, p.width, p.height), 0, 0);
    }
    paint();
  }

  async function save() {
    if (s.saving) return;
    if (!s.count()) return say('Nothing is changed yet.');
    if (!eng) return say('The picture is still loading.');
    s.saving = true;
    mine.inert = box.inert = true;
    saveBtn.setAttribute('aria-busy', 'true');
    say('Saving…');
    try {
      await new Promise((done) => setTimeout(done, 30));   // the page shows "Saving" before the picture is drawn
      const { v, palette: id, ...rest } = st, file = eng.file(settings()), out = h('canvas', { width: file.width, height: file.height });
      out.getContext('2d').putImageData(new ImageData(file.data, file.width, file.height), 0, 0);
      const res = await api('adjust', { method: 'POST', body: { batch, file: im.file, image: out.toDataURL('image/png'),
        settings: { ...v, ...rest, palette: known(id)?.[1] || 'Original', colours: colours()?.slice(0, 5) || [] } } });
      toast(h('span', {}, h('a', { href: `#/b/${encodeURIComponent(res.batch)}/${encodeURIComponent(res.name)}` }, 'Saved as a new image'), '. The original is the same.'), { timeout: 10000 });
      view.onSaved?.(res);   // first: it may redraw the hidden panel, and closing puts the focus back on its button
      if (now === s) stopAdjust({ saved: true });
    } catch (err) {
      s.saving = false;
      if (now !== s) return dropped(s, `Not saved: ${err.message || err}`);   // the view was left meanwhile
      mine.inert = box.inert = false;
      saveBtn.removeAttribute('aria-busy');
      say('Not saved. Your changes are still here.');
      showError(err);
      saveBtn.focus();
    }
  }

  // ---------------------------------------------------------------- open and close
  const quiet = [...dlg.querySelectorAll('.nav, .stage-bar .zoom-btn, .stage-bar .fs-btn')].filter((b) => !b.disabled);
  quiet.forEach((b) => { b.disabled = true; });
  dlg.classList.add('adjusting');
  panel.hidden = true;
  panel.after(mine);
  const watch = new ResizeObserver(place);
  const lost = (e) => { e.preventDefault(); eng = null; };   // the graphics card was reset: the settings are all here
  const back = () => { if (now === s) start(); };
  s.close = () => {
    watch.disconnect();
    cancelAnimationFrame(raf);
    screen.removeEventListener('webglcontextlost', lost);
    screen.removeEventListener('webglcontextrestored', back);
    const hadFocus = mine.contains(document.activeElement) || box.contains(document.activeElement) || document.activeElement === document.body;
    eng?.stop();
    eng = null;
    box.remove();
    mine.remove();
    panel.hidden = false;
    dlg.classList.remove('adjusting');
    quiet.forEach((b) => { b.disabled = false; });
    if (dlg.open && hadFocus) panel.querySelector('.adjust-btn')?.focus();
  };
  let pixels;
  function start() {
    eng = engine(screen, pixels, look);
    if (!box.isConnected) canvas.append(box);
    place();
    previews();
  }
  sync();
  title.focus();
  try {
    const [on] = await Promise.all([styles(), img.decode().catch(() => {}), new Promise((done) => setTimeout(done, 30))]);   // the panel shows first
    if (now !== s) return;
    palettes = Object.entries(on).filter(([, p]) => p.palette?.length).map(([k, p]) => ({ id: `style:${k}`, name: p.name, colours: p.palette.slice(0, 5) }))
      .sort((a, b) => a.name.localeCompare(b.name));
    five = pickFive(palettes, `${batch}/${im.name}`, `style:${im.style}`);
    if (!known(st.palette)) st.palette = 'original';   // its style was switched off since
    const flat = h('canvas', { width: W, height: H }).getContext('2d', { willReadFrequently: true });
    flat.drawImage(img, 0, 0);
    pixels = flat.getImageData(0, 0, W, H);
    look = analyse(pixels.data);
    strips.replaceChildren(...five.map((p) => palette(p.id, { title: p.name, 'aria-label': p.name }, strip(p.colours), h('span', {}, p.name))));
    list.replaceChildren(h('div', { class: 'adj-list-head' }, h('h3', {}, 'All palettes'), h('button', { type: 'button', class: 'adj-btn adj-close', onClick: () => s.closeList() }, 'Close')),
      h('div', { class: 'adj-all' }, FIXED.map(([id, name, c]) => palette(id, {}, h('span', {}, name), strip(c || look.colours.map(hexOf)))),
        palettes.map((p) => palette(p.id, { title: p.name, 'aria-label': p.name }, h('span', {}, p.name), strip(p.colours)))));
    screen.addEventListener('webglcontextlost', lost);
    screen.addEventListener('webglcontextrestored', back);
    start();
    watch.observe(canvas);
    sync();
  } catch (err) {
    if (now !== s) return;
    stopAdjust({ saved: true });   // nothing to bring back: it never started
    showError(err);
  }
}
