// Remix (25 Nov 2026; calmer since 1 Jan 2027, UX review F-009): more images from one image, in its own style.
// Three choices in front, on one line where it fits: how close (one level or several: the count is made for each), how many, what
// changes. The rest waits in four folded rows that say their current value (move, shape, words and ideas, made with), one open at a time (an open row shows no value: its panel does); the footer says what it costs.
// Template prompts, nothing spent before Make. "Words and ideas" also holds: read and edit the prompts first (Codex
// writes them, ~15 s each), or write them yourself. Palette and light are in Adjust (large view), not here.
// wordDiff is also used by the style editor.
import { api, allStyles, styles } from './api.js';
import { allowance, allowanceUnknown, meter, imageWarning, localSeconds, COST, MODELS, LOCAL, isLocalOnly, model, setModel, preselect, resetPreselect, LOCAL_NOTE } from './cost.js';
import { enqueueRun, runNowButton } from './job.js';
import { h, thumbUrl, plural, toast, showError } from './ui.js';

const AXES = {   // the keys are the server's; the name and the button's tooltip
  subject: ['Scene', 'What is in the picture. For colours and light, use Adjust in the large view.'],
  composition: ['Framing', 'The viewpoint, the distance and the crop.'],
};
// Ideas: one flat list (1 Jan 2027). A few at random each time the window opens, all of them behind "See more".
const IDEAS = [...new Set([
  'at night', 'warmer light', 'golden hour', 'blue hour', 'at dawn', 'midday sun', 'overcast, soft light', 'backlit', 'rim light',
  'one light source', 'candlelight', 'moonlight', 'harsh shadows', 'no shadows', 'cooler light', 'fog',
  'a closer view', 'wider, more empty space', 'seen from far above', "worm's-eye view", 'eye level', 'centred', 'off-centre, rule of thirds', 'symmetrical',
  'more negative space', 'tighter crop', 'subject smaller', 'subject larger', 'wide panorama', 'shallow depth of field', 'everything in focus',
  'less busy', 'no people', 'simpler', 'more detail', 'fewer objects', 'one main subject', 'add a person', 'add an animal', 'no text or signs',
  'no buildings', 'more nature', 'add water', 'add sky', 'less background clutter', 'add a path or road',
  'calmer mood', 'calmer', 'more dramatic', 'lonelier', 'more playful', 'mysterious', 'cosy', 'eerie', 'dreamlike', 'hopeful', 'melancholic', 'energetic', 'quiet, still',
  'rain', 'snow', 'after rain, wet surfaces', 'mist', 'storm clouds', 'clear sky', 'autumn', 'spring', 'summer heat', 'winter',
  'surreal', 'impossible scale', 'seen through glass or water', 'as a miniature', 'turned into a pattern',
  'one colour only', 'extreme close-up', 'upside down world', 'made of paper', 'glitch', 'as a dream half-remembered',
  'more painterly', 'more photographic', 'film grain', 'smoother', 'flat, graphic', 'watercolour', 'ink drawing',
  'paper texture', 'less glossy', 'softer edges', 'sharper detail', 'long exposure',
])];
const IDEAS_SHOWN = 12;
// Name, the line under the buttons once picked, and the button's tooltip: what the model works from and when to pick it.
const CLOSE = {
  close: ['Close', 'Your picture, changed only where you ask.', 'The model sees your picture. Best for a small change.'],
  loose: ['Loose', 'The same scene, drawn again.', 'The model gets the prompt, not your picture. Best for a fresh version of the same scene.'],
  wild: ['Wild', 'The same scene and style, with one bold turn in each image. Expect misses and a few surprises.', 'The model gets the prompt, not your picture, plus one bold turn per image. Best for new ideas.'],
};
// The shapes of New run, one for the whole remix. None picked: each model keeps the original's (1 Jan 2027).
const SHAPES = {
  '': ['Same as the original', 'The shape of the picture you started from.'],
  wide: ['Wide', '16:9, desktop backgrounds.'],
  teams: ['Teams', 'Behind you on a call: calm in the middle, detail at the sides. 1920 × 1080.'],
  portrait: ['Portrait', '4:5, LinkedIn posts and phones.'],
  square: ['Square', '1:1, LinkedIn posts.'],
};
// What "Same as the original" comes to (2 Jan 2027): the name of its shape, and what the new images get.
const SAME = {
  wide: ['Wide', 'Your original is wide, so the new images are 16:9.'],
  teams: ['Teams', 'Your original is a Teams background, so the new images are too: 1920 × 1080.'],
  portrait: ['Portrait', 'Your original is portrait, so the new images are 4:5.'],
  square: ['Square', 'Your original is square, so the new images are 1:1.'],
};
// The same rule as image_shape() in scripts/app.py (test_9w checks that they agree). '' until the picture has loaded.
const shapeOf = (w, h, prompt) => (/^Wide 16:9 video-call background/.test(prompt || '') ? 'teams' : !w || !h ? '' : w / h >= 1.3 ? 'wide' : w / h <= 0.9 ? 'portrait' : 'square');
const COUNTS = [1, 2, 3, 4, 6, 8, 12];
const NOTE = { codex: 'best, uses tokens', cloudflare: 'free, daily limit', klein: 'free, laptop', zimage: 'free, laptop', playground: 'free, laptop',
  dreamshaper: 'free, laptop', juggernaut: 'free, laptop', zavychroma: 'free, laptop', animagine: 'free, laptop', dev: `free, ${MODELS.dev.wait}` };
const KEEPABLE = ['subject', 'palette', 'composition', 'light'];

// Moves (21 Dec 2026): a second dial next to the style, from the AI art atlas (impossible physics, ordered view…).
// One at a time; its sentence goes into every image. The list (and Marc's example image of each) comes from the server.
const MOVE_KEY = 'taste-remix-moves';   // {move: times picked}: the ones you use most come first
let MOVES = null;
const loadMoves = () => (MOVES ||= api('moves').then((r) => r.moves || []).catch(() => []));

const moveUse = () => { try { return JSON.parse(localStorage.getItem(MOVE_KEY)) || {}; } catch { return {}; } };

// src: {batch, file, label, style, prompt}
// A picture of yours (20 Dec 2026): Remix needs an image in a batch, so the picture is first saved as one
// (generated/codex/<today>-my-pictures/picture-N.png), then the usual dialog opens on it. remixRef: a picture a
// style started from (its page); remixFile: one chosen, dropped or pasted (Batches).
export async function remixRef(style, ref) {
  try {
    const r = await api('picture', { method: 'POST', body: { style, ref } });
    openRemix({ batch: r.batch, file: r.file, label: 'your picture', style: r.style });
  } catch (e) { showError(e); }
}

export async function remixFile(file) {
  if (!file || !/^image\//.test(file.type)) { toast('That is not a picture'); return; }
  const image = await new Promise((ok, no) => { const fr = new FileReader(); fr.onload = () => ok(fr.result); fr.onerror = no; fr.readAsDataURL(file); });
  try {
    const r = await api('picture', { method: 'POST', body: { image } });
    openRemix({ batch: r.batch, file: r.file, label: 'your picture', style: r.style });
  } catch (e) { showError(e); }
}

// The Batches button: click to choose, or drop a picture on it.
export function remixPictureButton() {
  const input = h('input', { type: 'file', accept: 'image/*', hidden: true, onChange: (e) => { remixFile(e.target.files[0]); e.target.value = ''; } });
  const btn = h('button', { class: 'secondary outline small-btn', title: 'More images from a picture of yours: choose one or drop it here, then the usual Remix',
    onClick: () => input.click(),
    onDragover: (e) => { e.preventDefault(); btn.classList.add('drop-on'); },
    onDragleave: () => btn.classList.remove('drop-on'),
    onDrop: (e) => { e.preventDefault(); btn.classList.remove('drop-on'); remixFile(e.dataTransfer.files[0]); } }, 'Remix a picture…');
  return h('span', {}, btn, input);
}

export async function openRemix(src) {
  const [all, moves] = await Promise.all([allStyles(), loadMoves()]);
  // A picture with no style (one of yours, or an older image): a Style picker at the top, "No style" first
  // (20 Dec 2026). The pick goes into every image, so Keep works and the scenes come from it.
  src = { ...src, style: src.style || '' };
  const pickable = src.style ? null : await styles();
  const styleName = () => all[src.style]?.name || '';
  const sub = () => (styleName() ? `${styleName()} · more images from this one, in its style` : 'more images from this one');
  const subP = h('p', {}, sub());
  resetPreselect();
  const st = { move: '', shape: '', same: '', axes: [], combo: 'separate', extra: '', close: ['close'], n: 4, models: [model()], touched: false, review: false, own: false,
    open: '', allIdeas: false, alw: null, step: 1, kinds: [], turns: [], prompts: {}, editing: {}, base: src.prompt || '', busy: '', sent: false };
  const u = moveUse();   // read once: the cards keep their place while the window is open
  const moveList = [...moves].sort((a, b) => (u[b.key] || 0) - (u[a.key] || 0));   // stable: the server's order breaks ties
  const someIdeas = IDEAS.map((x) => [Math.random(), x]).sort((a, b) => a[0] - b[0]).slice(0, IDEAS_SHOWN).map((x) => x[1]);
  const dlg = h('dialog', { class: 'variations remix' });
  const body = h('div', { class: 'rx-body' });
  const foot = h('footer');
  dlg.append(h('article', {},
    h('header', { class: 'var-head' },
      h('img', { src: thumbUrl(src.batch, src.file), alt: '', onLoad: (e) => {   // the small picture has the original's proportions
        st.same = shapeOf(e.target.naturalWidth, e.target.naturalHeight, src.prompt);
        const at = document.activeElement?.dataset.focus;
        if (st.step === 1 && body.childElementCount) draw(at && `[data-focus="${at}"]`);
      } }),
      h('hgroup', {}, h('h3', {}, `Remix ${src.label}`),
        subP)),
    body, foot));
  dlg.addEventListener('close', () => dlg.remove());
  dlg.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); foot.querySelector('button.make:not(:disabled)')?.click(); }
  });
  // Some ideas hold a comma ("quiet, still"), so an idea is looked up in the whole line, between commas.
  const line = () => `, ${st.extra.split(',').map((x) => x.trim()).filter(Boolean).join(', ')}, `;
  const has = (s) => line().includes(`, ${s}, `);
  const without = (s) => line().replace(`, ${s}, `, ', ').replace(/^, |, $/g, '');
  const keys = () => (isLocalOnly() ? LOCAL : Object.keys(MODELS));
  const moveOf = () => moves.find((m) => m.key === st.move) || null;
  const needsBase = () => !src.prompt && !st.base;
  const blockedLocal = () => !src.prompt && isLocalOnly() && !st.own;

  // How close: one level or several. Each makes the whole count, so a set is count × levels (per model).
  const only = (c) => st.close.length === 1 && st.close[0] === c;
  const perSet = () => st.n * st.close.length;
  const axes = () => Object.keys(AXES).filter((a) => st.axes.includes(a));

  // ------------------------------------------------------------ the form
  function draw(focus) {
    if (st.step === 2) return drawPrompts();
    if (src.style && !st.touched && !(st.alw == null)) { preselect(src.style); st.models = [model()]; }
    const fresh = h('div', {}, [
      pickable && stylePanel(),
      h('div', { class: 'rx-front' },
        h('div', { class: 'rx-row' },
          h('span', { class: 'rx-label', id: 'rx-lbl-close' }, 'How close to the original'),
          h('div', { class: 'rx-chips', role: 'group', 'aria-labelledby': 'rx-lbl-close' }, Object.entries(CLOSE).map(([c, [label, , tip]]) => h('button', {
            type: 'button', class: 'rx-chip', title: tip, 'aria-pressed': String(st.close.includes(c)), 'data-focus': `close-${c}`,
            onClick: () => { st.close = Object.keys(CLOSE).filter((x) => (x === c) !== st.close.includes(x)); draw(`[data-focus="close-${c}"]`); } }, label)))),
        h('div', { class: 'rx-row' },
          h('span', { class: 'rx-label', id: 'rx-lbl-n' }, st.close.length > 1 ? 'How many images of each' : 'How many images'),
          seg('rx-lbl-n', COUNTS.map((n) => [`n-${n}`, String(n), st.n === n, () => { st.n = n; }]))),
        h('div', { class: 'rx-row' },
          h('span', { class: 'rx-label', id: 'rx-lbl-change' }, 'What changes'),
          h('div', { class: 'rx-chips', role: 'group', 'aria-labelledby': 'rx-lbl-change' }, Object.entries(AXES).map(([a, [label, tip]]) => h('button', {
            type: 'button', class: 'rx-chip', title: tip, 'aria-pressed': String(st.axes.includes(a)), 'data-focus': `axis-${a}`,
            onClick: () => { st.axes = st.axes.includes(a) ? st.axes.filter((x) => x !== a) : [...st.axes, a]; draw(`[data-focus="axis-${a}"]`); } }, label))))),
      frontNotes(),
      blockedLocal() && h('p', { class: 'notice' }, 'This image has no prompt on record, and looking at it uses ChatGPT tokens – turn off Local only, or write the prompt yourself (Words and ideas).'),
      h('div', { class: 'rx-folds' },
        moves.length && fold('move', 'Move', moveOf()?.name || 'None', movePanel),
        fold('shape', 'Shape', !st.shape && st.same ? `${SAME[st.same][0]}, same as the original` : SHAPES[st.shape][0], shapePanel),
        fold('words', 'Words and ideas', wordsValue(), wordsPanel),
        fold('model', 'Made with', st.models.length ? st.models.map((m) => MODELS[m].badge).join(', ') : 'Pick at least one model', modelPanel)),
      windowMeters(),
    ]);
    const words = body.querySelector('#rx-extra'), twin = fresh.querySelector('#rx-extra');
    if (words && twin) renewAround(body, fresh, words, twin); else body.replaceChildren(...fresh.childNodes);
    drawFootOne();
    if (focus) {
      const t = body.querySelector(focus);
      t?.focus();
      if (t?.id === 'rx-extra') t.setSelectionRange(t.value.length, t.value.length);   // go on after the words already there
    }
  }

  // The text field you type in stays the same element through every redraw (2 Jan 2027): a new one starts with an empty
  // undo history, so Ctrl + Z did nothing. Everything around it is replaced, level by level.
  function renewAround(old, fresh, kept, twin) {
    if (old === kept) return;
    const a = [...old.childNodes].find((x) => x.contains(kept)), b = [...fresh.childNodes].find((x) => x.contains(twin));
    const all = [...fresh.childNodes], at = all.indexOf(b);
    [...old.childNodes].forEach((x) => { if (x !== a) x.remove(); });
    a.before(...all.slice(0, at));
    a.after(...all.slice(at + 1));
    renewAround(a, b, kept, twin);
  }

  // An idea goes into the field the way typing does, so Ctrl + Z takes it out again. The field's own input event redraws.
  function setWords(text) {
    const t = body.querySelector('#rx-extra');
    t.focus();
    t.select();
    document.execCommand(text ? 'insertText' : 'delete', false, text);
  }

  // One choice out of a few, side by side. items: [focus key, label, on, set]
  const seg = (labelledby, items) => h('div', { class: 'rx-seg', role: 'group', 'aria-labelledby': labelledby }, items.map(([key, label, on, set]) => h('button', {
    type: 'button', 'aria-pressed': String(on), 'data-focus': key, onClick: () => { set(); draw(`[data-focus="${key}"]`); } }, label)));

  // A folded row: its name and its value now. Opening one closes the other, so there is one thing to look at.
  // An open row leaves its value out (the panel under it says the same), and Words opens ready to type.
  function fold(key, name, value, panel) {
    const open = st.open === key;
    return h('div', { class: 'rx-fold' },
      h('button', { type: 'button', class: 'rx-fold-head', 'aria-expanded': String(open), 'aria-controls': open ? `rx-p-${key}` : null, 'data-focus': `row-${key}`,
        onClick: () => { st.open = open ? '' : key; draw(!open && key === 'words' ? '#rx-extra' : `[data-focus="row-${key}"]`); body.querySelector('.rx-fold-body')?.parentElement.scrollIntoView({ block: 'nearest' }); } },
      h('span', { class: 'rx-fold-name' }, name), h('span', { class: 'rx-fold-value' }, open ? '' : value), h('span', { class: 'rx-fold-mark', 'aria-hidden': 'true' })),
      open && h('div', { class: 'rx-fold-body', id: `rx-p-${key}` }, panel()));
  }

  // ------------------------------------------------------------ what changes
  const idle = () => !st.axes.length && !st.extra.trim() && !st.move && !st.shape;   // nothing picked anywhere
  function changeValue() {
    const names = axes().map((a) => AXES[a][0]);
    if (names.length > 1) return st.combo === 'together' ? 'Scene and framing, together' : 'Scene and framing, in turn';
    if (names.length) return names[0];
    if (only('wild')) return 'One bold turn in each image';
    const shapeOnly = st.shape && !st.extra.trim() && !st.move;
    return (idle() ? 'Scene and framing, in turn' : shapeOnly ? 'Only the shape' : 'Only what you ask for') + (st.close.includes('wild') ? '; a bold turn in Wild' : '');
  }

  // Under the three choices, the full width of the window: what each pick means now. Scene and Framing together add one more choice.
  function frontNotes() {
    const two = st.axes.length > 1;
    const note = (name, ...text) => h('p', { class: 'muted small rx-hint' }, h('strong', {}, `${name}: `), ...text);
    const why = two ? (st.combo === 'together' ? ' Further from the original, and harder to tell which change did what.'
      : st.n === 1 ? ' One image: only the scene changes.' : ' You see what each change does.') : '';
    return h('div', { class: 'rx-notes' },
      st.close.length ? st.close.map((c) => note(CLOSE[c][0], CLOSE[c][1] + (st.models.includes('zimage') && c === 'close' ? " Z-Image can't take a picture, so its set works from the prompt only." : '')))
        : h('p', { class: 'muted small rx-hint' }, 'Pick one or more levels.'),
      h('div', { id: 'rx-change-now' }, note('What changes', `${changeValue()}.`, why)),
      two && h('div', { class: 'rx-combine' }, h('div', { class: 'rx-seg', role: 'group', 'aria-label': 'How the changes combine' },
        [['separate', 'One per image'], ['together', 'Both in every image']].map(([c, label]) => h('button', { type: 'button', 'aria-pressed': String(st.combo === c), 'data-focus': `combo-${c}`,
          onClick: () => { st.combo = c; draw(`[data-focus="combo-${c}"]`); } }, label)))));
  }

  // ------------------------------------------------------------ move: picture cards, one at a time
  // Recognition over recall: each card shows Marc's own example of the move, so he picks by what it looks like.
  function movePanel() {
    const m = moveOf();
    return [
      h('div', { class: 'rx-moves', role: 'group', 'aria-label': 'Move' }, moveList.map((x) => h('button', {
        type: 'button', class: 'rx-move', 'aria-pressed': String(st.move === x.key), 'data-focus': `move-${x.key}`, title: x.sentence,
        onClick: () => {
          const on = st.move === x.key;
          st.move = on ? '' : x.key;
          if (!on) { const v = moveUse(); v[x.key] = (v[x.key] || 0) + 1; localStorage.setItem(MOVE_KEY, JSON.stringify(v)); }
          draw(`[data-focus="move-${x.key}"]`);
        } },
        x.thumb ? h('img', { src: thumbUrl(x.thumb.batch, x.thumb.file), alt: '', loading: 'lazy' }) : h('span', { class: 'rx-move-blank', 'aria-hidden': 'true' }),
        h('span', {}, x.name)))),
      h('p', { class: 'muted small rx-hint' }, m ? `${m.sentence}.` : 'One twist on top of the style, in every image. Pick one, or none.'),
    ];
  }

  // ------------------------------------------------------------ shape: one for every image
  function shapePanel() {
    return [
      h('div', { class: 'rx-chips', role: 'group', 'aria-label': 'Shape' }, Object.entries(SHAPES).map(([k, [label]]) => h('button', {
        type: 'button', class: 'rx-chip', 'aria-pressed': String(st.shape === k), 'data-focus': `shape-${k || 'same'}`,
        onClick: () => { st.shape = k; draw(`[data-focus="shape-${k || 'same'}"]`); } }, label, !k && st.same && ` (${SAME[st.same][0].toLowerCase().replace('teams', 'Teams')})`))),
      h('p', { class: 'muted small rx-hint' }, !st.shape && st.same ? SAME[st.same][1] : SHAPES[st.shape][1],
        st.shape && st.close.includes('close') ? ' In Close, the scene is carried on or trimmed to fill it.' : ''),
    ];
  }

  // ------------------------------------------------------------ words and ideas
  const wordsValue = () => [st.extra.trim() || (st.review || st.own ? '' : 'None'), st.review && 'you read the prompts first', st.own && 'you write the prompt'].filter(Boolean).join(' · ');

  function ideaChip(s) {
    const on = has(s);
    return h('button', { type: 'button', class: 'rx-chip rx-idea', 'aria-pressed': String(on), 'data-focus': `idea-${s}`, onClick: () => {
      setWords(on ? without(s) : (st.extra.trim() ? `${st.extra.trim().replace(/[,.]$/, '')}, ${s}` : s));
      draw(`[data-focus="idea-${s}"]`);
    } }, s);
  }

  function wordsPanel() {
    const used = IDEAS.filter(has);
    const shown = st.allIdeas ? IDEAS : [...someIdeas, ...used.filter((x) => !someIdeas.includes(x))];
    const check = (id, on, set, label, why) => h('label', { class: 'nr-check' }, h('input', { type: 'checkbox', id, checked: on, onChange: (e) => { set(e.target.checked); draw(`#${id}`); } }),
      h('span', {}, label, h('span', { class: 'muted small' }, ` · ${why}`)));
    return [
      h('label', { class: 'rx-sublabel', for: 'rx-extra' }, 'Your words, for every image'),
      h('textarea', { id: 'rx-extra', rows: 2, maxlength: 400, placeholder: 'e.g. a red-orange sun, no planet in the sky',
        onInput: (e) => { st.extra = e.target.value; draw(); } }, st.extra),
      h('div', { class: 'rx-chips rx-ideas', role: 'group', 'aria-label': 'Ideas: click to add to your words, click again to take out' }, shown.map(ideaChip),
        h('button', { type: 'button', class: 'rx-link', 'aria-expanded': String(st.allIdeas), 'data-focus': 'more-ideas', onClick: () => { st.allIdeas = !st.allIdeas; draw('[data-focus="more-ideas"]'); } },
          st.allIdeas ? 'See fewer' : `See more (${IDEAS.length})`)),
      h('div', { class: 'rx-checks' },
        check('rx-review', st.review, (on) => { st.review = on; if (on) st.own = false; }, 'Review the prompts before making',
          `${isLocalOnly() ? 'the local model' : 'Codex'} writes them (about 15 s each, nothing spent), you read and edit`),
        check('rx-own', st.own, (on) => { st.own = on; if (on) st.review = false; }, 'Write the prompt myself', 'start from the original prompt, change what you like')),
    ];
  }

  // ------------------------------------------------------------ made with
  function modelPanel() {
    return [
      h('div', { class: 'rx-chips', role: 'group', 'aria-label': 'Made with' }, keys().map((m) => h('button', {
        type: 'button', class: 'rx-chip', 'aria-pressed': String(st.models.includes(m)), 'data-focus': `model-${m}`,
        onClick: () => { st.models = keys().filter((x) => (x === m ? !st.models.includes(m) : st.models.includes(x))); st.touched = true; if (st.models.length === 1) setModel(st.models[0]); draw(`[data-focus="model-${m}"]`); } },
      MODELS[m].badge, h('small', {}, NOTE[m])))),
      h('p', { class: 'muted small rx-hint' }, st.models.length > 1 ? `Each model makes the same ${plural(perSet(), 'image')}, in its own batch, so you can compare them.`
        : 'Pick more than one to compare: each makes the same set.', isLocalOnly() ? ' Local only is on: only the models on this laptop.' : ''),
      st.models.length > 1 && st.alw && !st.alw.error && h('div', { class: 'rx-costs small' }, st.models.map((m) => { const [what, more] = costOf(m); return h('p', {}, h('strong', {}, `${MODELS[m].badge}: `), what, h('span', { class: 'muted' }, more)); })),
    ];
  }

  // ------------------------------------------------------------ the footer: what it costs, Make
  function drawFootOne() {
    const blocked = blocker();
    const run = !st.review && !st.own && !blocked && !st.busy && runNowButton(() => make(true));
    const btn = h('button', { class: 'make', type: 'button', disabled: !!blocked || !!st.busy, title: blocked || 'Ctrl + Enter', 'aria-keyshortcuts': 'Control+Enter', 'aria-busy': st.busy ? 'true' : 'false', onClick: () => make() },
      st.busy || (st.review ? 'Write the prompts' : st.own ? 'Next: write the prompt' : `Make ${plural(perSet() * st.models.length, 'image')}`));
    const row = h('div', { class: 'rx-btns' }, run, btn);   // h() skips false / null; the DOM's own replaceChildren prints them
    foot.replaceChildren(h('div', { class: 'rx-sum' }, costBox(blocked)), row);
  }

  function blocker() {
    const a = st.alw;
    if (!st.close.length) return 'Pick how close to the original.';
    if (!st.models.length) return 'Pick at least one model.';
    if (blockedLocal()) return LOCAL_NOTE;
    if (st.models.includes('cloudflare') && a && !a.error && !a.cloudflare?.connected) return 'Connect Cloudflare first (New run, Made with: FLUX).';
    return '';
  }

  // ------------------------------------------------------------ style (only when the image has none)
  function stylePanel() {
    const keys = Object.keys(pickable).sort((a, b) => pickable[a].name.localeCompare(pickable[b].name));
    const info = pickable[src.style];
    return h('div', { class: 'rx-row' },
      h('label', { class: 'rx-label', for: 'rx-style' }, 'Style ', h('span', { class: 'muted small' }, '· this picture has none yet')),
      h('select', { id: 'rx-style', onChange: (e) => {
        src.style = e.target.value;
        subP.textContent = sub();
        if (src.style && !st.touched) { preselect(src.style); st.models = [model()]; }
        draw('#rx-style');
      } },
      h('option', { value: '', selected: !src.style }, 'No style'),
      keys.map((k) => h('option', { value: k, selected: k === src.style }, pickable[k].name))),
      h('p', { class: 'muted small rx-hint' }, info ? (info.description || `Every image follows the ${info.name} style.`)
        : 'Kept close to the picture, with no style rules. Pick a style to make the images in it (an Up then makes them its examples).'));
  }

  // ------------------------------------------------------------ cost: one calm line; the meters only when they matter
  function costOf(m) {   // [what it takes, the rest in grey]
    const a = st.alw, n = perSet();
    if (m === 'codex') {
      const [low, high] = a.remix_cost?.five || [COST.fiveLow, COST.fiveHigh];   // remixes may use their own model
      return [`≈ ${(n * low).toFixed(1)}–${(n * high).toFixed(1)} % of the five-hour window`, ` · about ${n * COST.minutes} min`];
    }
    if (m === 'cloudflare') return a.cloudflare?.connected ? ['Free', ` · ${n} of about ${a.cloudflare.images_left} left today`] : ['Free, but connect Cloudflare first (New run)', ''];
    return ['Free, no tokens', ` · about ${Math.max(1, Math.round((n * localSeconds(a, m)) / 60) + 1)} min on this laptop`];
  }

  // The five-hour window once it is over 70 % used: {now, add}, else null.
  function tight() {
    const a = st.alw, five = a?.now?.five_hour;
    return !a || a.error || !st.models.includes('codex') || five == null || five < 70 ? null : { now: five, add: perSet() * (a.remix_cost?.five?.[1] ?? COST.fiveHigh) };
  }

  function costBox(blocked = blocker()) {
    const a = st.alw;
    const box = (...x) => h('section', { class: 'rx-cost', 'aria-label': 'Cost', 'aria-busy': a ? null : 'true' }, x);
    if (blocked) return box(h('p', { class: 'over' }, blocked));
    if (!a) return box(h('p', {}, 'Reading the allowance…'));
    if (a.error) return box(allowanceUnknown(a.error));
    const many = st.models.length > 1, gpt = st.models.includes('codex');
    const [what, more] = costOf(gpt ? 'codex' : st.models[0]);
    const wait = imageWarning(a.image_day, gpt ? perSet() : 0);   // the daily image limit (28 Dec 2026)
    const w = tight();
    return box(h('p', {}, !many ? [what, more] : gpt ? `${what} for ${MODELS.codex.badge}, the rest free` : 'Free, no tokens'),
      needsBase() && !st.own && h('p', {}, 'Codex looks at the picture first (about 30 s).'),
      wait && h('p', { class: 'over image-note' }, wait),
      w && w.now + w.add > 90 && h('p', { class: 'over' }, 'This would bring the five-hour window close to full. FLUX or a laptop model is free.'),
      a.dry_run && h('p', {}, 'Dry run: nothing will be generated or spent.'));
  }

  function windowMeters() {
    const w = tight(), a = st.alw;
    return w && h('div', { class: 'meters' }, meter('Five-hour window', w.now, w.add), meter('This week', a.now.weekly, perSet() * (a.remix_cost?.week ?? a.week_per_image ?? 0.1)),
      h('p', { class: 'small muted' }, 'Shown because the window is over 70 % used.'));
  }

  // ------------------------------------------------------------ making it
  const request = (extra = {}) => ({ batch: src.batch, file: src.file, style: src.style || '', changes: axes(),
    combine: st.combo, extra: st.extra.trim(), move: st.move, shape: st.shape, close: st.close.length > 1 ? st.close : st.close[0], n: st.n, prompt: st.base || '', models: st.models, model: st.models[0], ...extra });

  const timed = async (label, work) => {   // a slow step (Codex reads the image, writes a prompt): the button counts the seconds
    const t0 = Date.now();
    const tick = setInterval(() => { st.busy = `${label}… ${Math.max(1, Math.round((Date.now() - t0) / 1000))} s`; draw(); }, 1000);
    st.busy = `${label}… 1 s`;
    draw();
    try { return await work(); } finally { clearInterval(tick); st.busy = ''; }
  };

  // No prompt on record: Codex reads the image and writes one (about 30 s), then every prompt can start from it.
  async function ensureBase() {
    if (src.prompt || st.base) return;
    const who = isLocalOnly() ? 'The local model' : 'Codex';
    await timed(`${who} is looking at the image`, async () => {
      const r = await api('text/rewrite', { method: 'POST', body: { batch: src.batch, file: src.file, style: src.style, keep: [],
        change: 'describe this image exactly as it is, as a prompt, changing nothing' } });
      st.base = r.prompt;
    });
  }

  async function make(now = false) {
    try {
      await ensureBase();
      if (st.review || st.own) { await toPrompts(); return; }
      await send({}, now);
    } catch (err) {
      st.busy = '';
      draw();
      showError(err);
    }
  }

  async function send(prompts, now = false) {
    const res = await enqueueRun({ kind: 'remix', ...request({ prompts, turns: st.step === 2 ? st.turns : [] }) }, { now });
    dlg.close();
    const k = st.models.length;
    toast(now ? `Remix of ${src.label} runs next. The run going finishes the image it is on, then goes on after it.` : k > 1 ? `${plural(k, 'set')} of remixes of ${src.label} queued, one per model`
      : res.position <= 1 ? `Remixing ${src.label}: ${plural(perSet(), 'image')}` : `Remix of ${src.label} queued, number ${res.position}`);
  }

  // ------------------------------------------------------------ read and edit the prompts first
  async function toPrompts() {
    const p = await api('remix/plan', { method: 'POST', body: request() });
    st.kinds = p.kinds;
    st.turns = p.turns || [];   // Wild: the same turns again when it is made
    st.base = st.base || p.prompt || '';
    const start = st.shape && p.prompt ? p.prompt : st.base;   // opens with the shape picked, so the text you read is what is sent
    st.prompts = {}; st.editing = {};
    if (st.own) {
      for (const k of st.kinds) { st.prompts[k.key] = start; st.editing[k.key] = true; }
    } else {
      const who = isLocalOnly() ? 'The local model' : 'Codex';
      await timed(`${who} is writing the prompts`, async () => {
        for (const k of st.kinds) {
          const keep = k.axes.length && k.level !== 'wild' ? KEEPABLE.filter((a) => !k.axes.includes(a)) : [];
          const r = await api('text/rewrite', { method: 'POST', body: { prompt: start, batch: src.batch, file: src.file, style: src.style, change: k.change, keep } });
          st.prompts[k.key] = r.prompt;
        }
      });
    }
    st.step = 2;
    draw();
    foot.querySelector('.make').focus();   // the button pressed is gone: keep the focus (and Ctrl + Enter) in the window
  }

  function drawPrompts() {
    const noted = st.own ? 'Start from the original prompt and change what you like.' : 'Added words are marked, removed ones struck through. Edit to change.';
    body.replaceChildren(
      h('p', { class: 'remix-summary' }, h('strong', {}, st.own ? 'Your prompt: ' : `${isLocalOnly() ? 'Local model' : 'Codex'}: `),
        st.kinds.length > 1 ? `one prompt per kind of image (${st.kinds.length}); every image of a kind shares it.` : 'one prompt for the whole set.', ' ', noted),
      ...st.kinds.map((k) => {
        const area = st.editing[k.key] || !st.base;
        return h('div', { class: 'rx-row' },
          h('div', { class: 'prompt-head' },
            h('span', {}, `${plural(k.images, 'image')}${st.close.length > 1 ? `, ${CLOSE[k.level][0].toLowerCase()}` : ''}: `, h('strong', {}, k.axes.length ? k.axes.map((a) => AXES[a][0]).join(' + ') : k.level === 'wild' ? 'a bold turn' : k.key.endsWith('shape') ? 'the shape' : 'your words'),
              h('span', { class: 'muted' }, ` · ${k.change.slice(0, 90)}${k.change.length > 90 ? '…' : ''}`)),
            st.base && h('button', { class: 'ghost small', type: 'button', onClick: () => { st.editing[k.key] = !st.editing[k.key]; drawPrompts(); } }, area ? 'Show the changes' : 'Edit')),
          area ? h('textarea', { rows: 6, maxlength: 4000, 'aria-label': `Prompt: ${k.key}`, onInput: (e) => { st.prompts[k.key] = e.target.value; } }, st.prompts[k.key])
            : h('div', { class: 'diff prompt', 'aria-label': 'Changes against the original prompt' }, wordDiff(st.base, st.prompts[k.key])));
      }));
    const total = perSet() * st.models.length;
    const sendEdited = async (now) => {
      try { await send(Object.fromEntries(Object.entries(st.prompts).filter(([, v]) => v.trim())), now); } catch (err) { showError(err); }
    };
    foot.replaceChildren(h('div', { class: 'rx-sum' }, costBox()), h('div', { class: 'rx-btns' },
      h('button', { class: 'secondary', type: 'button', onClick: () => { st.step = 1; draw(); foot.querySelector('.make').focus(); } }, '← Back'),
      !blocker() && runNowButton(() => sendEdited(true)),
      h('button', { class: 'make', type: 'button', disabled: !!blocker(), title: 'Ctrl + Enter', onClick: () => sendEdited(false) }, `Make ${plural(total, 'image')}`)));
  }

  document.body.append(dlg);
  dlg.showModal();
  draw();
  allowance().then((a) => { st.alw = a; }).catch((e) => { st.alw = { error: e.message }; }).finally(() => draw());
}

// Word-level diff (longest common subsequence): kept words plain, added in <ins>, removed in <del>.
// Seeing only what moved is change detection, far easier than comparing two paragraphs by eye.
export function wordDiff(a, b) {
  const x = a.split(/(\s+)/).filter((t) => t.trim()), y = b.split(/(\s+)/).filter((t) => t.trim());
  const n = x.length, m = y.length;
  if (n * m > 400_000) return [b];
  const L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = [];
  let i = 0, j = 0;
  const push = (tag, w) => {
    const last = out[out.length - 1];
    if (last && last.tag === tag) last.words.push(w); else out.push({ tag, words: [w] });
  };
  while (i < n && j < m) {
    if (x[i] === y[j]) { push('', x[i]); i++; j++; } else if (L[i + 1][j] >= L[i][j + 1]) push('del', x[i++]); else push('ins', y[j++]);
  }
  while (i < n) push('del', x[i++]);
  while (j < m) push('ins', y[j++]);
  return out.flatMap((r, k) => [k ? ' ' : '', r.tag ? h(r.tag, {}, r.words.join(' ')) : r.words.join(' ')]);
}
