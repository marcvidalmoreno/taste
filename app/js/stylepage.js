// One page per style (31 Dec 2026, Marc's layout C "Fixed rail"): #/styles/<style>. It took over the Taste page and the
// history that opened under a row of Styles, so a style's recipe, images, versions and runs are read in one place.
//   Left, always in view: name, On / Off, 👍 rate, the buttons, palette, the pictures it started from.
//   Right: examples, Up and Down, recipe, how new runs lean, versions (View · Restore · Fork from here · Undo), runs.
// The style's own words are there at once; images and history land a moment later in places kept free for them.
// Looking at a version changes nothing. Restore is a new logged step with Undo.
import { api, allStyles, refreshStyles } from './api.js';
import { h, thumbUrl, batchTitle, batchHref, shortDate, plural, toast, showError, busy } from './ui.js';
import { loadGallery, openLarge, galleryHref } from './gallery.js';
import { openNote } from './notes.js';
import { FIELDS, fieldLabel, diffValue, openStyleEdit, undoEdit, wordsField, recipeProblem, sameWords } from './styleedit.js';
import { openFork } from './forkstyle.js';
import { openMerge } from './mergestyle.js';
import { setKept } from './marks.js';
import { remixRef } from './remix.js';
import { MIN_N, flip, pct, rateText, redraw, styleOnScreen, switchFor } from './styles.js';

const enc = encodeURIComponent;
const USES = { teams: 'Teams background', desktop: 'Desktop', phone: 'Phone', post: 'Post' };
const KIND = { created: 'Created', fork: 'Forked from', 'fork-out': 'Forked into', merge: 'Made from', 'merge-out': 'Merged into',
  commit: 'Committed', edit: 'Edited in the app', distil: 'Distil applied', rename: 'Renamed', restore: 'Restored', pictures: 'Fed pictures', off: 'Switched off', on: 'Switched on' };
const CREATION = { created: 'new', fork: 'fork', merge: 'merge' };   // undoing one of these takes the whole style away
const SHOWN = { examples: 8, up: 6, down: 2, alone: 8, almost: 4, versions: 3, runs: 5 };
const allOpen = new Set();   // styles whose examples are all shown: the star is the way to take one out
const drafts = new Map();    // style -> {base, words}: a recipe being edited; it outlives a redraw and a look at another page
let turn = 0;                // the newest draw wins: an older one that lands late is dropped

const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
const when = (at) => `${shortDate(at.slice(0, 10))} ${at.slice(11)}`;
const words = (list) => (list.length < 2 ? list.join('') : `${list.slice(0, -1).join(', ')} and ${list.at(-1)}`);

// quiet: the page is drawn again after a change, in one go, so nothing blinks. viewing: the version being looked at.
export async function renderStyle(view, key, { quiet = false, viewing = null } = {}) {
  const mine = ++turn;
  const stale = () => mine !== turn || styleOnScreen() !== key;
  let all = await allStyles();
  if (!all[key]) { await refreshStyles(); all = await allStyles(); }   // made outside the page since the styles were read
  if (stale()) return;
  if (!Object.keys(all).length) return view.replaceChildren(h('p', {}, 'Could not load the styles.'));
  if (!all[key]) {
    document.title = 'Styles · taste';
    window.scrollTo(0, 0);
    return view.replaceChildren(h('div', { class: 'style-gone' }, h('h1', {}, 'This style no longer exists.'), h('a', { href: '#/styles' }, '← Back to Styles')));
  }
  document.title = `${all[key].name} · taste`;
  const page = stylePage(key, all[key], stale, viewing);
  if (quiet) await page.filled;
  if (stale()) return;
  view.replaceChildren(page.el);
  if (!quiet) window.scrollTo(0, 0);
}

function stylePage(key, s, stale, viewing) {
  const on = !s.archived;
  let d = null, imgs = null, showAll = !!viewing;   // history and images: null until read
  const redo = () => redraw(styleOnScreen() === key ? { viewing } : {});   // also after leaving: an Undo in a message can come late
  const seen = () => d?.events.find((e) => e.id === viewing && e.version) || null;
  const isNew = () => imgs && d && !imgs.length && !d.batches.length;

  // ---- places, filled below; an empty one takes no room
  const bar = h('div', { class: 'viewing-slot' }), why = h('div'), switchBox = h('span'), origin = h('div'), numbers = h('div'), actions = h('div'), palette = h('div'),
    pictures = h('div', { class: 'sp-pictures' }), recipe = h('section', { class: 'sp-recipe' }), lean = h('div'), versions = h('section', { class: 'sp-versions' }), runs = h('div');
  const el = h('div', { class: `style-page${on ? '' : ' is-off'}`, id: 'style-' + key },
    !on && h('div', { class: 'off-bar', role: 'status' },
      h('span', {}, h('strong', {}, 'This style is off.'), ' ', h('span', {}, 'New runs won\'t use it until you switch it on.')),
      h('button', { type: 'button', class: 'btn', onClick: () => flip({ key, name: s.name, on }, el.querySelector('button.switch'), redo) }, 'Switch on')),
    h('a', { class: 'sp-back', href: '#/styles' }, '← Styles'), bar,
    h('div', { class: 'sp-cols' },
      h('div', { class: 'sp-rail' },
        h('div', { class: 'sp-head' }, h('div', { class: 'sp-title' }, nameHeading(), switchBox), why, origin),
        numbers, actions, palette, startedFrom()),
      h('div', { class: 'sp-main' }, pictures,
        h('div', { class: 'sp-part' }, recipe, lean), h('div', { class: 'sp-part' }, versions), runs)));

  drawSwitch(''); drawActions(); drawPalette(); drawRecipe(); waiting();
  api('style/edits/' + enc(key)).then(({ edits }) => origin.replaceChildren(...madeFrom(edits))).catch(() => {});
  api('leaning/' + enc(key)).then((r) => lean.replaceChildren(...leanings(r.leaning?.[key]))).catch(() => {});
  const filled = Promise.all([
    api('styles/history/' + enc(key)).then((r) => { d = r; drawHistory(); }, (err) => { if (!stale()) showError(err); versions.replaceChildren(h('h2', {}, 'Versions'), h('p', { class: 'muted' }, 'Could not read the history.')); numbers.replaceChildren(); runs.replaceChildren(); }),
    loadGallery().then((g) => { imgs = g.images.filter((im) => im.style === key); drawPictures(); }, (err) => { if (!stale()) showError(err); pictures.replaceChildren(h('p', { class: 'muted' }, 'Could not load the images.')); }),
  ]).then(() => { if (d && imgs) { drawNumbers(); drawActions(); drawPictures(); } });
  return { el, filled };

  function drawHistory() {
    drawSwitch(d.busy || '');
    if (viewing && !seen()) viewing = null;   // that version was undone meanwhile
    drawViewing();
    drawRuns();
    if (imgs) drawNumbers();
  }
  function drawViewing() {   // everything that follows the version being looked at
    const e = seen();
    el.classList.toggle('is-viewing', !!e);
    bar.replaceChildren(...(e ? [viewingBar(e)] : []));
    drawActions(); drawPalette(); drawRecipe(); drawVersions();
  }

  // ---- the rail
  // Click the name and type, as with a batch's title (titles.js): Enter saves, Esc cancels, the message offers Undo.
  // Only the shown name changes; the style's key stays, so its address, images, ratings and runs stay too.
  function nameHeading() {
    if (!on) return h('h1', {}, s.name);
    const open = h('button', { type: 'button', class: 'title-edit-btn', title: 'Click to rename', 'aria-label': `Rename the style: ${s.name}`, onClick: begin },
      h('span', { class: 'title-text' }, s.name));
    const heading = h('h1', { class: 'title-edit' }, open);
    return heading;
    function begin() {
      const input = h('input', { type: 'text', class: 'title-input', maxlength: 80, value: s.name, 'aria-label': 'Style name' });
      let done = false;
      const close = () => { done = true; input.replaceWith(open); open.focus(); };
      const save = async () => {
        if (done) return;
        const name = input.value.trim().replace(/\s+/g, ' ');
        if (!name || name === s.name) return close();
        done = true;
        input.disabled = true;
        try {
          const rec = await api('style/rename', { method: 'POST', body: { style: key, name } });
          await refreshStyles();
          toast(`Renamed to ${name}.`, { action: 'Undo', timeout: 12000, onAction: () => undoEdit(rec, () => redo()) });
          redo();
        } catch (err) {
          input.disabled = false;
          close();
          showError(err);
        }
      };
      input.addEventListener('keydown', (ev) => {
        ev.stopPropagation();
        if (ev.key === 'Enter') { ev.preventDefault(); save(); }
        else if (ev.key === 'Escape') { ev.preventDefault(); close(); }
      });
      input.addEventListener('blur', save);
      open.replaceWith(input);
      input.focus();
      input.select();
    }
  }

  function drawSwitch(busy) {
    switchBox.replaceChildren(switchFor({ key, name: s.name, on, busy }, redo, { whyId: 'switch-why' }));
    const text = !on || !busy ? '' : /queue/.test(busy) ? 'Locked while a run that uses this style waits in the queue. You can switch it off when that run ends.'
      : /Codex/.test(busy) ? 'Locked while Codex works on suggestions for this style. You can switch it off when they are ready.'
        : 'Locked while a run uses this style. You can switch it off when the run ends.';
    why.replaceChildren(...(text ? [h('p', { id: 'switch-why', class: 'sp-why' }, text)] : []));
  }

  function madeFrom(edits) {
    const e = edits.find((x) => (x.how === 'fork' || x.how === 'merge') && !x.undone);
    if (!e) return [];
    const from = [e.source.from].flat(), names = [e.source.from_names || e.source.from_name || from].flat();
    return [h('p', { class: 'sp-origin' }, e.how === 'fork' ? 'Forked from ' : 'Made from ',
      from.map((k, i) => [i ? ' + ' : '', h('a', { href: '#/styles/' + enc(k) }, names[i] || k)]))];
  }

  function drawNumbers() {
    if (isNew()) return numbers.replaceChildren(h('p', { class: 'muted' }, 'No images, ratings or runs yet'));
    const t = d.total, unrated = imgs.filter((im) => !im.rating).length;
    numbers.replaceChildren(h('div', { class: 'sp-numbers' },
      t.n ? h('span', { title: `${t.up} 👍 · ${t.down} 👎${t.n < MIN_N ? ` (under ${MIN_N} rated: only a hint)` : ''}` },
        h('strong', { class: `sp-rate${t.n < MIN_N ? ' faint' : ''}` }, `👍 ${pct(t.rate)}`), ' ', h('small', {}, `n ${t.n}`))
        : h('span', { class: 'muted' }, 'Not rated yet'),
      h('span', {}, h('strong', {}, t.images), t.images === 1 ? ' image' : ' images', t.n && unrated ? h('small', {}, ` · ${unrated} not rated yet`) : ''),
      h('span', {}, h('span', { class: 'sp-star', 'aria-hidden': 'true' }, '★'), ' ', h('strong', {}, kept().length), kept().length === 1 ? ' example' : ' examples')));
  }

  function newRun(main, cls = '') {
    const c = `btn${main ? ' main' : ''}${cls}`;
    return on ? h('a', { class: c, role: 'button', href: '#/new?mode=batch&style=' + enc(key), 'aria-label': 'New run in this style' }, 'New run')
      : h('button', { type: 'button', class: c, disabled: true }, 'New run');
  }
  function drawActions() {
    const b = (label, onClick, cls = '', always = false) => h('button', { type: 'button', class: 'btn' + cls, disabled: !on && !always, onClick }, label);
    actions.replaceChildren(h('div', { class: 'sp-actions' },
      !on && h('p', { class: 'sp-why wide' }, 'This style is off. Switch it on to run, change, fork, merge or restore it.'),
      newRun(!isNew() && !seen(), ' wide'),   // one filled button on screen: the empty page and an old version have their own
      b('Change this style…', () => openStyleEdit({ style: key, onApplied: () => redo() }), ' wide'),
      b('Fork…', () => openFork({ style: key })), b('Merge…', () => openMerge({ style: key })),
      galleryLink(),
      b('Note for Claude…', () => openNote({ style: key }), ' quiet wide', true)));
  }

  // Just above Note for Claude, in its shape. Until the images are read it only holds its place, so nothing jumps.
  function galleryLink() {
    if (!imgs || !d) return h('span', { class: 'btn quiet wide sp-gallery-wait', 'aria-hidden': 'true' }, 'All images in the gallery');
    if (isNew()) return null;
    return h('a', { class: 'btn quiet wide sp-gallery', href: galleryHref({ style: key }) },
      imgs.length === 1 ? 'Its image in the gallery' : `All ${imgs.length} images in the gallery`);
  }

  function drawPalette() {
    const cols = seen()?.version.recipe.palette || d?.palette || s.palette || [];
    palette.replaceChildren(...(cols.length ? [h('ul', { class: 'sp-palette', 'aria-label': 'Palette' }, cols.map((c) => h('li', { title: c }, h('i', { style: { background: c } }), c)))] : []));
  }

  function startedFrom() {
    if (!s.refs?.length) return null;
    return h('section', { class: 'sp-started' }, h('h2', {}, 'Started from'),
      h('ul', { class: s.refs.length > 3 ? 'many' : '' }, s.refs.map((f, i) => {
        const src = `/ref/${enc(key)}/${enc(f)}`;
        return h('li', {}, h('a', { href: src, target: '_blank', rel: 'noopener', title: 'Open the picture' }, h('img', { src, alt: `Reference ${i + 1}`, loading: 'lazy' })),
          h('button', { type: 'button', class: 'lk ref-remix', 'aria-label': `Remix reference ${i + 1}…`,
            title: 'More images from this picture: same Remix as for your images (Close keeps its composition)', onClick: () => remixRef(key, f) }, 'Remix…'));
      })));
  }

  // ---- images
  function kept() { return imgs.filter((im) => im.kept); }

  function waiting() {
    const boxes = (n) => h('div', { class: 'ex-row' }, Array.from({ length: n }, () => h('span', { class: 'sk-tile' })));
    const lines = (...w) => w.map((x) => h('span', { class: 'sk-line', style: { width: x } }));
    numbers.replaceChildren(h('div', { class: 'sp-numbers sk-numbers', 'aria-hidden': 'true' }, lines('130px', '80px', '100px')));
    pictures.replaceChildren(h('section', { 'aria-busy': 'true' }, h('h2', {}, h('span', { class: 'sp-star', 'aria-hidden': 'true' }, '★'), ' Examples ', h('small', { role: 'status' }, 'Loading images…')), boxes(8)));
    versions.replaceChildren(h('div', { 'aria-busy': 'true' }, h('h2', {}, 'Versions ', h('small', {}, 'Loading…')), h('div', { class: 'sk-versions' }, [1, 2].map(() => h('div', {}, lines('min(420px, 100%)', '160px', 'min(320px, 100%)'))))));
  }

  function tile(im, label, caption) {
    const said = `${label}${im.why ? ': ' + im.why : ''}`;
    return h('figure', { class: 'ex-fig' },
      h('div', { class: 'ex-pic' },
        h('button', { type: 'button', class: 'ex', 'aria-label': said, title: im.why || null, onClick: () => openLarge(imgs.indexOf(im), imgs) },
          h('img', { src: thumbUrl(im.batch, im.file, im.mtime), alt: '', loading: 'lazy' })),
        h('button', { type: 'button', class: 'star-btn', 'aria-pressed': String(!!im.kept), title: im.kept ? 'An example of this style: click to take it out' : 'Make it an example of this style',
          'aria-label': im.kept ? 'Take out of the examples' : 'Make it an example', 'data-im': `${im.batch}/${im.name}`,
          onClick: () => setKept(im, im.batch, !im.kept).then(() => {
            drawPictures(); if (d) drawNumbers();
            pictures.querySelector(`[data-im="${CSS.escape(`${im.batch}/${im.name}`)}"]`)?.focus({ preventScroll: true });
          }).catch(() => {}) }, im.kept ? '★' : '☆')),
      caption && im.why && h('figcaption', {}, im.why));
  }

  function drawPictures() {
    if (isNew()) {
      return pictures.replaceChildren(h('section', { class: 'sp-empty' }, h('h2', {}, 'No images yet'), h('p', {}, 'Start a first run to see what this recipe makes.'), newRun(true)));
    }
    const ex = kept(), rest = imgs.filter((im) => !im.kept);
    const up = rest.filter((im) => im.rating === 'keep'), down = rest.filter((im) => im.rating === 'no'), almost = rest.filter((im) => im.rating === 'almost');
    const open = allOpen.has(key), both = up.length && down.length;
    const head = (mark, cls, label, n) => h('h2', {}, mark && [h('span', { class: cls, 'aria-hidden': 'true' }, mark), ' '], label, ' ', h('small', {}, n));
    const group = (cls, title, list, max, rating, caption = true) => h('section', { class: cls }, title,
      h('div', { class: 'ex-row' }, list.slice(0, max).map((im) => tile(im, cls === 'sp-down' ? 'Down' : cls === 'sp-up' ? 'Up' : 'Image', caption))),
      list.length > max && h('a', { class: 'sp-more', href: galleryHref({ style: key, rating }) }, `All ${rating === 'keep' ? 'Up' : rating === 'no' ? 'Down' : 'of them'} in the gallery`));
    const none = !ex.length && !up.length && !down.length && !almost.length;
    pictures.replaceChildren(...[
      ex.length > 0 && h('section', { class: 'sp-examples' }, head('★', 'sp-star', 'Examples', ex.length),
        h('div', { class: 'ex-row' }, ex.slice(0, open ? ex.length : SHOWN.examples).map((im) => tile(im, 'Example'))),
        ex.length > SHOWN.examples && h('button', { type: 'button', class: 'btn ex-all', 'aria-expanded': String(open), onClick: () => {
          open ? allOpen.delete(key) : allOpen.add(key);
          drawPictures();
          pictures.querySelector('.ex-all')?.focus({ preventScroll: true });
        } }, open ? 'Show fewer' : `Show all ${ex.length} examples`)),
      (up.length > 0 || down.length > 0) && h('div', { class: `sp-rated${both ? ' both' : ''}` },
        up.length > 0 && group('sp-up', head('▲', 'c-up', 'Up', up.length), up, both ? SHOWN.up : SHOWN.alone, 'keep'),
        down.length > 0 && group('sp-down', head('▼', 'c-down', 'Down', down.length), down, both ? SHOWN.down : SHOWN.alone, 'no')),
      almost.length > 0 && group('sp-almost', head('', '', 'Almost (old)', almost.length), almost, SHOWN.almost, 'almost'),
      none && imgs.length > 0 && group('sp-newest', head('', '', 'Newest images', imgs.length), imgs, SHOWN.alone, ''),
      !imgs.length && h('p', { class: 'muted' }, 'Its images are no longer here.'),
    ].filter(Boolean));
  }

  // ---- recipe: as it is now, or as it was in the version being looked at
  function drawRecipe() {
    const v = seen()?.version, now = d?.recipe || s, r = v ? v.recipe : now;
    if (!v && on && drafts.has(key)) return drawEditor(now);
    const has = (x) => x != null && x.length > 0;
    const body = (x) => (Array.isArray(x) ? h('ul', {}, x.map((t) => h('li', {}, t))) : h('p', {}, x));
    const fields = Object.entries(FIELDS).filter(([k]) => has(r[k]) || (v && has(now[k]))).map(([k, label]) => {
      const changed = v?.changed.includes(k);
      return h('div', { class: 'sp-field' }, h('h3', {}, label, changed ? h('span', { class: 'sp-tag' }, 'changed here') : v && !same(r[k], now[k]) && h('span', { class: 'sp-tag quiet' }, 'not as now')),
        !has(r[k]) ? h('p', { class: 'muted' }, 'not in this version') : changed && has(v.prev[k]) ? diffValue(v.prev[k], r[k]) : body(r[k]));
    });
    if (s.use?.length) fields.push(h('div', { class: 'sp-field' }, h('h3', {}, 'Good for'), h('p', {}, s.use.map((u) => USES[u] || u).join(' · '))));
    // the same recipe as the fields below: the one being looked at, or today's
    const full = v ? r : { ...s, ...r, palette: d?.palette || s.palette, palettes: s.palettes };
    const copy = h('button', { type: 'button', class: 'btn sp-copy', onClick: () => copyPrompt(full),
      title: 'One text to paste into ChatGPT or Gemini: write your subject where it says so' }, 'Copy prompt');
    const edit = !v && h('button', { type: 'button', class: 'btn sp-edit', disabled: !on, title: on ? 'Change the words yourself, here' : 'Switch the style on first',
      onClick: () => { drafts.set(key, { base: wordsOf(now), words: wordsOf(now) }); drawRecipe(); recipe.querySelector('textarea').focus({ preventScroll: true }); } }, 'Edit');
    recipe.replaceChildren(h('div', { class: 'sp-recipe-head' }, h('h2', {}, 'Recipe'), fields.length > 0 && copy, edit), fields.length ? h('div', { class: 'sp-fields' }, fields) : h('p', { class: 'muted' }, 'No recipe on record.'));
  }

  // Edit the recipe in place (1 Jan 2027): every field as text, saved together as one version with Undo. The colours are not
  // words: they change with pictures ("Change this style…").
  function wordsOf(r) { return Object.fromEntries(Object.keys(FIELDS).map((k) => [k, structuredClone(r[k] ?? (k === 'prefer' ? [] : null))]).filter(([, x]) => x != null)); }
  function drawEditor(r) {
    const draft = drafts.get(key), now = wordsOf(r);
    if (recipe.querySelector('.sp-editor') && same(draft.base, now)) return;   // the history landing must not take the cursor away
    for (const k of Object.keys(now)) if (same(draft.words[k], draft.base[k])) draft.words[k] = structuredClone(now[k]);   // changed elsewhere meanwhile: untouched fields follow
    draft.base = now;
    const edited = () => Object.fromEntries(Object.entries(draft.words).filter(([k, x]) => !sameWords(x, now[k])));
    const hint = h('span', { class: 'muted', role: 'status' });
    const save = h('button', { type: 'button', class: 'btn main', onClick: () => saveWords(edited(), save) }, 'Save');
    const check = () => {
      const c = edited(), keys = Object.keys(c), problem = recipeProblem(c);
      save.disabled = !keys.length || !!problem;
      hint.textContent = problem || (keys.length ? `Changes ${words(keys.map(fieldLabel))}` : 'Nothing changed yet');
    };
    const cancel = () => {
      const lost = Object.keys(edited()).length > 0;
      drafts.delete(key);
      drawRecipe();
      recipe.querySelector('.sp-edit').focus({ preventScroll: true });
      if (lost) toast('Your edits were dropped.', { action: 'Undo', timeout: 12000, onAction: () => { drafts.set(key, draft); if (styleOnScreen() === key) redo(); } });
    };
    const editor = h('div', { class: 'sp-editor', onKeydown: (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !save.disabled) { e.preventDefault(); save.click(); } } },
      Object.keys(FIELDS).filter((k) => k in now).map((k) => h('div', { class: 'sp-field' }, h('h3', {}, fieldLabel(k)),
        wordsField(k, `sp-edit-${k}`, draft.words[k], now[k], (x) => { draft.words[k] = x; check(); }))),
      h('div', { class: 'sp-editor-foot' }, hint, h('button', { type: 'button', class: 'btn', onClick: cancel }, 'Cancel'), save));
    recipe.replaceChildren(h('div', { class: 'sp-recipe-head' }, h('h2', {}, 'Recipe')), editor);
    check();
  }
  async function saveWords(changes, btn) {
    const editor = btn.closest('.sp-editor'), ready = busy(btn, 'Saving…');
    const lock = (on) => { editor.classList.toggle('is-saving', on); for (const x of editor.querySelectorAll('textarea')) x.readOnly = on; btn.previousElementSibling.disabled = on; };
    lock(true);   // what is being saved can't change under it
    try {
      const rec = await api('style/apply', { method: 'POST', body: { style: key, changes, change: 'Edited by hand', summary: '', how: 'words' } });
      drafts.delete(key);
      await refreshStyles();
      toast(`${s.name} updated: the next images use it.`, { action: 'Undo', timeout: 12000, onAction: () => undoEdit(rec, () => redo()) });
      Object.assign(d?.recipe || s, changes);   // the new words show at once; versions and numbers follow with the redraw
      drawRecipe();
      redo();
    } catch (err) {
      ready();
      lock(false);
      showError(err);
    }
  }

  async function copyPrompt(r) {
    try {
      await navigator.clipboard.writeText(readyPrompt(r));
      toast('Prompt copied', { timeout: 2000 });
    } catch (err) { showError(err); }
  }

  // ---- versions
  function viewingBar(e) {
    return h('div', { class: 'viewing', role: 'status', tabindex: '-1' },
      h('span', {}, `Looking at ${when(e.at)} – ${e.version.current ? 'this is the current recipe' : 'nothing changed yet'}`),
      h('span', { class: 'viewing-actions' },
        !e.version.current && on && h('button', { type: 'button', class: 'btn main', onClick: (ev) => restore(e, ev.currentTarget) }, 'Restore this version'),
        h('button', { type: 'button', class: 'btn', onClick: () => {
          viewing = null; drawViewing();
          const b = versions.querySelector(`[data-view="${CSS.escape(e.id)}"]`);
          b?.focus({ preventScroll: true }); b?.scrollIntoView({ block: 'center' });   // back at the row you came from
        } }, 'Back to now')));
  }
  function look(e) {
    viewing = e.id;
    drawViewing();
    bar.firstElementChild.focus({ preventScroll: true });
    recipe.scrollIntoView({ block: 'start' });   // the bar stays under the header, the words it is about below it
  }
  async function restore(e, btn) {
    const ready = busy(btn, 'Restoring…');
    try {
      const rec = await api('style/restore', { method: 'POST', body: { style: key, id: e.id } });
      await refreshStyles();
      toast(`${s.name} is back to the ${when(e.at)} version: the next images use it.`, { action: 'Undo', timeout: 12000, onAction: () => undoEdit(rec, () => redo()) });
      redo();
    } catch (err) { ready(); showError(err); }
  }
  function undo(e) {
    const how = CREATION[e.kind];
    if (how && !confirm(`Undo the creation of "${s.name}"? The style leaves the app; its file is set aside and its images stay in the Gallery.`)) return;
    undoEdit({ id: e.id, how: how || (['pictures', 'rename'].includes(e.kind) ? e.kind : '') }, () => (how ? styleOnScreen() === key && (location.hash = '#/styles') : redo()));
  }
  // The version's words a Fork starts from: every editable field, null where it did not have it (the fork drops it too)
  function recipeOf(r) { return Object.fromEntries(Object.keys(FIELDS).filter((k) => k in r || k in d.recipe).map((k) => [k, k in r ? r[k] : null])); }

  function titleOf(e) {
    const what = [...new Set((e.version?.changed || []).map((k) => fieldLabel(k === 'palettes' ? 'palette' : k)))];
    if (e.kind === 'pictures') return `Fed ${plural(e.fed_n || 0, 'picture')}`;
    if (e.kind === 'restore' || e.kind === 'rename') return e.title || KIND[e.kind];
    if (e.kind === 'edit' && what.length) return `Changed ${words(what)}`;
    if (e.kind === 'distil' && what.length) return `Distil changed ${words(what)}`;
    return `${KIND[e.kind] || e.kind}${e.of ? ` ${e.of}${e.of_version ? ', ' + shortDate(e.of_version.slice(0, 10)) : ''}` : ''}`;
  }

  function drawVersions() {
    const evs = d.events, hide = showAll || evs.length <= SHOWN.versions + 1 ? 0 : evs.length - SHOWN.versions;
    const seg = (x) => (x?.images ? [rateText(x), h('small', {}, ` · ${plural(x.images, 'image')}`)] : 'no images');
    const lk = (label, title, onClick, more = {}) => h('button', { type: 'button', class: 'lk', title, onClick, ...more }, label);
    const off = 'Switch the style on first';
    const row = (e, i) => h('li', { class: e.undone ? 'is-undone' : '' }, h('span', { class: 'ev-num', 'aria-hidden': 'true' }, i + 1),
      h('div', { class: 'ver' },
        h('div', { class: 'ver-text' }, h('h3', {}, titleOf(e)),
          h('p', { class: 'ver-when' }, when(e.at), e.undone ? ' · undone' : '', viewing && e.id === viewing ? [' · ', h('strong', {}, 'you are looking at this one')] : e.version?.current ? [' · ', h('strong', {}, 'current')] : ''),
          e.title && !['restore', 'off', 'on', 'rename'].includes(e.kind) && h('p', {}, e.title),
          e.fed?.length > 0 && h('div', { class: 'ref-strip fed-strip', role: 'group', 'aria-label': 'The pictures it was fed' }, e.fed.map((u, n) => h('a', { href: u, target: '_blank', rel: 'noopener', title: `Picture ${n + 1}` }, h('img', { src: u, alt: `Fed picture ${n + 1}`, loading: 'lazy' })))),
          e.detail && h('p', { class: 'ver-when' }, e.detail),
          e.before && h('p', { class: 'ba' }, e.before.n || e.after.n || e.before.images || e.after.images ? ['Before ', seg(e.before), ' → After ', seg(e.after)] : 'No ratings yet')),
        e.version && h('div', { class: 'ver-actions' },
          e.id !== viewing && lk('View', 'Read the recipe as it was: nothing changes', () => look(e), { 'data-view': e.id }),
          !e.version.current && lk('Restore', on ? 'Make this the current recipe, as a new step you can undo' : off, (ev) => restore(e, ev.currentTarget), { disabled: !on }),
          lk('Fork from here', on ? 'A new style that starts from this version' : off, () => openFork({ style: key, version: { at: e.at, label: when(e.at), recipe: recipeOf(e.version.recipe) } }), { disabled: !on }),
          lk('Undo', !on ? off : CREATION[e.kind] ? 'Undo the creation: the style leaves the app' : 'Take this change back', () => undo(e), { disabled: !on })),
        e.kind === 'rename' && !e.undone && h('div', { class: 'ver-actions' },
          lk('Undo', on ? 'Give the style its old name back' : off, () => undo(e), { disabled: !on }))));
    versions.replaceChildren(...[h('h2', {}, 'Versions ', h('small', {}, evs.length || '')),
      !evs.length && h('p', { class: 'muted' }, 'No recorded versions.'),
      hide > 0 && h('button', { type: 'button', class: 'btn older', onClick: () => { showAll = true; drawVersions(); versions.querySelector('.timeline button')?.focus({ preventScroll: true }); } }, `Show ${hide} older versions`),
      evs.length > 0 && h('ol', { class: 'timeline', start: hide + 1 }, evs.map(row).slice(hide)),
      evs.some((e) => !e.version && !e.undone && ['commit', 'created'].includes(e.kind)) && h('p', { class: 'versions-note' }, 'Steps without buttons were made outside the app: there is no version to view or restore.'),
    ].filter(Boolean));
  }

  function drawRuns() {
    const rows = [...d.batches].reverse(), body = h('tbody');
    if (!rows.length) return runs.replaceChildren();
    const draw = (n) => body.replaceChildren(...rows.slice(0, n).map((b) => h('tr', {}, h('th', { scope: 'row' }, h('a', { href: batchHref(b.batch) }, batchTitle(b.batch))), h('td', {}, shortDate(b.date)), h('td', {}, b.images))));
    draw(SHOWN.runs);
    const more = rows.length > SHOWN.runs && h('button', { type: 'button', class: 'btn', onClick: () => { draw(rows.length); body.rows[SHOWN.runs].querySelector('a').focus({ preventScroll: true }); more.remove(); } }, `Show all ${rows.length} runs`);
    runs.replaceChildren(h('details', { class: 'runs-list' }, h('summary', {}, h('h2', {}, 'Runs ', h('small', {}, rows.length))),
      h('table', {}, h('thead', {}, h('tr', {}, ['Batch', 'Date', 'Images'].map((t) => h('th', { scope: 'col' }, t)))), body), more));
  }
}

// The ready prompt of a recipe: what scripts/build_taste.py writes as a style's "prompt" (the first option of every
// part) with the subject in front, as codex_run.py composes it. A test compares the two, so they cannot drift.
function readyPrompt(r) {
  const first = (v) => (Array.isArray(v) ? v[0] : v);
  return ['Subject: [your subject].', r.description, `Light: ${first(r.light)}.`, `Composition: ${first(r.composition)}.`,
    `Medium: ${r.camera_or_medium}.`, `Mood: ${first(r.mood)}.`, `Detail: ${first(r.texture_detail)}.`,
    `Palette: ${(r.palettes?.[0] || r.palette || []).join(', ')}.`,
    r.prefer?.length && `Lean towards: ${r.prefer.join('; ')}.`,
    `Avoid: ${(r.avoid || []).join('; ')}. No text, no logos, no watermark.`].filter(Boolean).join(' ');
}

// How the thumbs steer this style's next runs (scripts/leaning.py): the options rated up come up more often, the ones
// rated down less, every option keeps a chance. Shown so the score is never a hidden mechanism.
const AXES = { light: 'Light', composition: 'Framing', mood: 'Mood', palette: 'Palette', detail: 'Detail' };
function leanings(l) {
  const rows = l ? Object.entries(l.axes).flatMap(([axis, opts]) => (opts.length < 2 ? []
    : opts.filter((o) => o.up || o.down).map((o) => ({ axis, ...o })))) : [];
  if (!rows.length) return [];
  rows.sort((a, b) => b.weight - a.weight);
  const side = (w) => (w >= 1.05 ? 'up' : w <= 0.95 ? 'down' : '');   // nearer than that reads as 1.0×: even
  const odds = (w) => (w >= 1 ? `${w.toFixed(1)}× as likely` : `${(1 / w).toFixed(1)}× less likely`);
  return [h('details', { class: 'leaning' },
    h('summary', {}, `How new runs lean, from ${plural(l.ratings, 'rating')}`),
    h('ul', { class: 'lean-list' }, rows.map((o) => h('li', { class: side(o.weight) },
      h('span', { class: 'lean-odds' }, side(o.weight) ? odds(o.weight) : 'even'),
      h('span', {}, h('span', { class: 'muted' }, `${AXES[o.axis] || o.axis} · `), o.text.replace(/^[A-Za-z]+: /, '').replace(/\.$/, '')),
      h('span', { class: 'muted small' }, `👍 ${o.up} · 👎 ${o.down}`)))),
    l.liked_subjects.length > 0 && h('p', { class: 'small' }, h('span', { class: 'muted' }, 'Subjects you liked (Codex writes new ones in this direction): '),
      l.liked_subjects.slice(0, 4).join('; ')))];
}
