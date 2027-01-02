// What a run costs. New run (1 Jan 2027, Marc: "how many images, how long, and are we close to a limit"): those three
// lines, and the meters behind a click. Remix has its own line and uses the meters and warnings from here.
// Numbers are measured (README "Allowance"), never typed by hand.
import { api } from './api.js';
import { h, plural } from './ui.js';

// What one image costs: about a minute; the share of the five-hour window depends on the Codex model in use, so
// the server says it (GET /api/allowance, from runs.csv). The figures here only stand until it has answered.
export const COST = { minutes: 1, fiveLow: 0.6, fiveHigh: 0.67 };

let cached = null;
let at = 0;
// The allowance read costs a subprocess: share one answer for a minute.
export async function allowance(fresh = false) {
  if (!fresh && cached && Date.now() - at < 60_000) return cached;
  await modelInfo(fresh).catch(() => null);   // defaults per style and Local only, for the Model choice
  cached = await api('allowance');
  if (cached.five_per_image) [COST.fiveLow, COST.fiveHigh] = cached.five_per_image;
  at = Date.now();
  return cached;
}

// A used-percentage meter: one thin bar, the number written next to it (never colour alone).
// add: what this run would add (Remix): a hatched stretch after the used part, and "used → after %".
// num: other words than the percentage (the daily image limit counts images).
export function meter(label, used, add = 0, num = '') {
  const pct = Math.max(0, Math.min(100, Number(used) || 0));
  const more = Math.max(0, Math.min(100 - pct, Number(add) || 0));
  return h('div', { class: 'meter' },
    h('span', {}, label),
    h('span', { class: 'bar', role: 'meter', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': pct,
                'aria-label': `${label}: ${num || `${pct} % used`}` }, h('i', { style: { width: pct + '%' } }),
      more > 0 && h('i', { class: 'add', style: { left: pct + '%', width: more + '%' } })),
    h('span', { class: 'num' }, num || (more > 0 && Math.round(pct + more) > pct ? `${pct} → ${Math.round(pct + more)} %` : `${pct} % used`)));
}

// ---------------------------------------------------------------- Codex's daily image limit (28 Dec 2026)
// d: what scripts/image_day.py counts (GET api/image-limit, and image_day in the allowance): images made in this
// 24-hour window, about how many fit (an estimate from the last stops, or null) and when it resets. It only informs.
const clock = (s) => { const t = new Date(s * 1000); const hm = t.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
  return t.toDateString() === new Date().toDateString() ? hm : `${hm} on ${t.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })}`; };
const about = (x) => (x >= 20 ? Math.round(x / 10) * 10 : x);

// [the meter, when it resets]. add: images this run and the queue would make.
function imageMeter(d, add) {
  if (!d) return [];   // the server is older than this page
  const resets = d.reset ? `resets ${clock(d.reset)}` : 'the 24 hours start with the next image';
  if (d.used_up) return [meter('Images today', 100, 0, 'used up'), `Images today: ${resets}.`];
  if (!d.cap) return [null, `Images today: ${d.images}, ${resets}. Codex doesn't say how many fit.`];
  return [meter('Images today', Math.round((d.images / d.cap) * 100), (add / d.cap) * 100, `${d.images} of about ${d.cap}`),
    `Images today: ${resets}; ${d.cap} is an estimate.`];
}

// "57 images, about 30 left today. The rest would wait until 23:52." or '' when the run fits (or nobody can tell).
export function imageWarning(d, n) {
  if (!d || !n) return '';
  const until = d.reset ? `until ${clock(d.reset)}` : 'about a day';
  if (d.used_up) return `Codex's daily image limit is used up. ${n === 1 ? 'This image' : `These ${n} images`} would wait ${until}.`;
  if (d.left == null || n <= d.left - d.going) return '';
  const free = Math.max(0, d.left - d.going);
  const after = d.going ? ' after the runs already waiting' : '';
  return free ? `${plural(n, 'image')}, about ${about(free)} left today${after}. The rest would wait ${until}.`
    : `${plural(n, 'image')}, probably none left today${after}. ${n === 1 ? 'It' : 'They'} would wait ${until}.`;
}

// The same line for a button that has no cost block (Resume all, Start again): it fills in once the count is read.
let day = null;
let dayAt = 0;
export function imageNote(n) {
  const el = h('span', { class: 'image-note small over', role: 'status' });
  const fill = () => { const text = imageWarning(day, n); el.replaceChildren(...(text ? [h('br'), text] : [])); };
  fill();
  if (Date.now() - dayAt > 20_000) api('image-limit').then((d) => { day = d; dayAt = Date.now(); fill(); }).catch(() => {});
  return el;
}

// No reading of the allowance (F-014): the plain fact, and why behind a click.
export const allowanceUnknown = (why) => h('details', { class: 'small allowance-unknown' }, h('summary', {}, 'Allowance not known right now'),
  h('p', { class: 'muted small' }, why || 'There is no reading yet.'));

// ---------------------------------------------------------------- New run: how many, how long, close to a limit?

const NEAR = 80;   // % of a limit, after this run and the queue, from which the line names it
const WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MO = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const when = (iso) => { const d = new Date(iso); return `${iso.slice(11, 16)} on ${WD[d.getDay()]} ${d.getDate()} ${MO[d.getMonth()]}`; };

// Minutes for n images with each of these models (they go one after the other), plus the seconds Codex writes first.
export function runMinutes(a, n, list, writeSecs = 0) {
  const secs = (m) => (MODELS[m].local ? n * localSeconds(a, m) + 60 : m === 'cloudflare' ? n * 5 : n * COST.minutes * 60);
  return Math.max(1, Math.round((list.reduce((sum, m) => sum + secs(m), 0) + writeSecs) / 60));
}
export const minutesText = (m) => (m < 100 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`);

// Codex: how full each limit would be after this run and what already waits. {line, over, more}
function codexLimits(a, n) {
  const d = a.image_day, add = (a.queued_images || 0) + n;
  const five = add * COST.fiveHigh, week = add * (a.week_per_image || 0.1);
  const [dayMeter, dayLine] = imageMeter(d, (d?.going || 0) + n);
  const full = [a.now && ['the five-hour limit', a.now.five_hour + five], a.now && ['the weekly limit', a.now.weekly + week],
    d?.cap && ["today's image limit", ((d.images + d.going + n) / d.cap) * 100]].filter(Boolean).sort((x, y) => y[1] - x[1]);
  const [name, pct] = full[0] || ['', 0];
  const wait = imageWarning(d, n);
  const line = wait || (pct > 100 ? `This run may go past ${name}. The rest would wait until it resets.`
    : pct >= NEAR ? `Close to ${name}: about ${Math.round(pct)} % after this run.` : '');
  const resets = a.now?.weekly_resets ? `The week: resets ${when(a.now.weekly_resets)}.` : '';
  return { line, over: !!line, day: !!wait, known: !!a.now, more: h('div', { class: 'meters image-day' },
    a.now ? [meter('Five-hour window', a.now.five_hour, five), meter('This week', a.now.weekly, week)]
      : h('p', { class: 'muted small' }, a.unknown_reason || 'There is no reading of the five-hour window and the week yet.'),
    dayMeter,
    h('p', { class: 'muted small' }, [dayLine, resets].filter(Boolean).join(' '))) };
}

function cloudflareLimits(a, n, onRoute) {
  const cf = a.cloudflare;
  const line = cf.used_up ? "FLUX's free images are used up for now. A run made now stops at once; Start again on the batch makes it later."
    : n > cf.images_left ? `About ${cf.images_left} free FLUX images left today. The rest would wait for Start again on the batch.` : '';
  return { line, over: !!line, known: true, more: h('div', { class: 'meters image-day' },
    !cf.used_up && meter('FLUX today', Math.round((cf.neurons_used / cf.daily) * 100), (n * cf.per_image / cf.daily) * 100, `about ${cf.images_left} left`),
    h('p', { class: 'muted small' }, cf.used_up ? `Used up since ${cf.used_up_since}. Last checked ${cf.checked_at}; the app checks every hour. ` : 'FLUX is free; the number is an estimate. ',
      h('button', { class: 'ghost small', onClick: async () => { await api('cloudflare/disconnect', { method: 'POST', body: {} }); await allowance(true); onRoute(); } },
        'Disconnect Cloudflare'))) };
}

// a: GET /api/allowance (or {error}), n: images per model, onRoute: redraw callback.
// One line that says whether a limit is near; a click opens the meters. It opens only on a click, also when a limit is near.
let limitsOpen = false;
export function limitsBlock(a, n, onRoute) {
  const list = models();
  if (!a) return h('section', { class: 'cost', 'aria-busy': 'true' }, h('p', { class: 'muted small' }, 'Reading the limits…'));
  if (a.error) return h('section', { class: 'cost' }, allowanceUnknown(a.error));
  const fold = (cls, line, ...inside) => h('details', { class: `limits small ${cls}`, open: limitsOpen, onToggle: (e) => { limitsOpen = e.target.open; } },
    h('summary', {}, line), inside);
  const flux = list.includes('cloudflare');
  const parts = [];
  if (list.includes('codex')) parts.push(codexLimits(a, n));
  if (flux && a.cloudflare?.connected) parts.push(cloudflareLimits(a, n, onRoute));
  const near = parts.filter((p) => p.over), unknown = parts.some((p) => !p.known);
  const laptop = list.some((m) => MODELS[m].local);
  const line = near.length ? 'See the limits' : unknown ? 'Allowance not known right now' : !parts.length && laptop ? 'Free, no limit'
    : flux && !list.includes('codex') ? 'Free, well within today\'s limit' : 'Well within your limits';
  return h('section', { class: 'cost' },
    a.dry_run && h('p', { class: 'notice' }, 'Dry run: nothing will be generated or spent.'),
    flux && !a.cloudflare && h('p', { class: 'small' }, 'Cloudflare status unknown: restart the app once.'),
    flux && a.cloudflare && !a.cloudflare.connected && connectCard(onRoute),
    near.map((p) => h('p', { class: `small over${p.day ? ' image-note' : ''}` }, p.line)),
    (parts.length > 0 || laptop) && fold(unknown ? 'allowance-unknown' : '', line, parts.map((p) => p.more),
      laptop && h('p', { class: 'muted small' }, 'The models on this laptop use no tokens. The laptop works hard meanwhile and frees the memory after the run.')));
}

// ---------------------------------------------------------------- which model makes the images (23 Nov 2026)
// "Model" in New run and Remix: ten models since 24 Dec 2026. ChatGPT through Codex, FLUX on Cloudflare's free daily allowance
// (docs/cloudflare-route.md) and eight open models on this laptop through ComfyUI (docs/local-route.md). The choice
// is remembered in this browser; a style's default model (Models page) is picked for you when the style comes up.
// Local only (Models page) leaves only the local models.
export const MODELS = {
  codex: { badge: 'GPT Image', name: 'GPT Image through Codex (ChatGPT plan)', note: 'Best quality and closest to the style. Uses the Codex allowance.' },
  cloudflare: { badge: 'FLUX', name: 'FLUX on Cloudflare', tag: 'free', note: 'Free, about 80 a day. Quick drafts; simpler scenes come out best.' },
  klein: { badge: 'FLUX local', name: 'FLUX klein on this laptop', local: true, seed: 'edit',
    note: 'Free, no tokens, no daily limit. The same FLUX, on this laptop. Edits a seed image.' },
  zimage: { badge: 'Z-Image', name: 'Z-Image Turbo on this laptop', local: true, seed: 'prompt',
    note: 'Free, no tokens. Rich, photographic detail. Words only: it can\'t take an image.' },
  playground: { badge: 'Playground', name: 'Playground v2.5 on this laptop', local: true, seed: 'img2img',
    note: 'Free, no tokens. Painterly and colourful. Starts from a seed image.' },
  // SDXL community fine-tunes (26 Nov 2026)
  dreamshaper: { badge: 'DreamShaper', name: 'DreamShaper XL on this laptop', local: true, seed: 'img2img',
    note: 'Free, no tokens. All-rounder: painted, poster and print styles; fast. Starts from a seed image.' },
  juggernaut: { badge: 'Juggernaut', name: 'Juggernaut XL on this laptop', local: true, seed: 'img2img',
    note: 'Free, no tokens. Photographic and calm, good with people; the fastest. Starts from a seed image.' },
  zavychroma: { badge: 'ZavyChroma', name: 'ZavyChroma XL on this laptop', local: true, seed: 'img2img',
    note: 'Free, no tokens. Rich, saturated colour; slower. Starts from a seed image.' },
  animagine: { badge: 'Animagine', name: 'Animagine XL on this laptop', local: true, seed: 'img2img',
    note: 'Free, no tokens. Anime look; often drifts from the subject. Starts from a seed image.' },
  // Picked on purpose only (24 Dec 2026): last in the list, its wait shown wherever it can be picked (wait).
  dev: { badge: 'FLUX dev', name: 'FLUX.1 dev on this laptop', local: true, seed: 'img2img', wait: '~7 min each',
    note: 'Free, no tokens. The slowest: about 7 min per image, and it fills the laptop\'s memory. Starts from a seed image.' },
};
// Who made each model and on what terms (26 Nov 2026), from the makers' own pages only (model cards, licences,
// announcements); each entry lists its sources. "Open weights": the files can be downloaded and run; the licence
// says what else is allowed. Not confirmed by the maker is said in the text, never filled in.
const SDXL_LINE = 'Stability AI\'s SDXL 1.0 (July 2023) is the open base model behind it.';
export const ABOUT = {
  codex: { by: 'OpenAI (USA)', released: 'GPT Image 2: Apr 2026 · Images 2.5: Sep 2026', open: 'Closed',
    licence: 'OpenAI\'s terms; no weights to download',
    history: 'OpenAI\'s GPT Image line, built into ChatGPT and Codex. ChatGPT Images 2.0 came in April 2026, '
      + 'Images 2.5 in September 2026. OpenAI does not say which version Codex\'s image tool runs.',
    good: 'Precise control, text in many languages, posters and infographics (OpenAI\'s examples).',
    sources: [['OpenAI: ChatGPT Images 2.0', 'https://openai.com/index/introducing-chatgpt-images-2-0/'],
      ['OpenAI: GPT Image 2 model page', 'https://developers.openai.com/api/docs/models/gpt-image-2']] },
  cloudflare: { by: 'Black Forest Labs (made it) · Cloudflare (hosts it)', released: 'Jan 2026', open: 'Open weights',
    licence: 'Apache 2.0 weights; the hosted service runs on Cloudflare\'s and Black Forest Labs\' terms',
    history: 'FLUX.2 [klein] 4B, the smallest and fastest model of FLUX.2, Black Forest Labs\' second FLUX '
      + 'generation. Cloudflare runs it on Workers AI.',
    good: 'Quick, interactive work: previews, drafts, making and editing in one model (Cloudflare).',
    sources: [['Cloudflare: FLUX.2 klein 4B', 'https://developers.cloudflare.com/workers-ai/models/flux-2-klein-4b/'],
      ['Black Forest Labs: FLUX.2 klein', 'https://bfl.ai/blog/flux2-klein-towards-interactive-visual-intelligence']] },
  klein: { by: 'Black Forest Labs', released: 'Jan 2026', open: 'Open weights',
    licence: 'Apache 2.0 (commercial use allowed; the bigger 9B klein is non-commercial)',
    history: 'FLUX.2 [klein] 4B: the smallest, distilled model of FLUX.2, Black Forest Labs\' second FLUX '
      + 'generation. Its own design, not built on SDXL.',
    good: 'Fast text-to-image and editing on ordinary graphics cards (Black Forest Labs).',
    sources: [['Hugging Face: FLUX.2-klein-4B', 'https://huggingface.co/black-forest-labs/FLUX.2-klein-4B'],
      ['Black Forest Labs: FLUX.2 klein', 'https://bfl.ai/blog/flux2-klein-towards-interactive-visual-intelligence']] },
  zimage: { by: 'Tongyi-MAI, Z-Image team (Alibaba, from its contact address)', released: 'Nov 2025', open: 'Open weights',
    licence: 'Apache 2.0 (commercial use allowed)',
    history: 'Z-Image Turbo is the quick, distilled version of the 6-billion-parameter Z-Image model: '
      + 'about 8 steps per image instead of dozens. Its own design, not built on SDXL.',
    good: 'Photorealism, text in English and Chinese, following instructions (Tongyi-MAI).',
    sources: [['Hugging Face: Z-Image-Turbo', 'https://huggingface.co/Tongyi-MAI/Z-Image-Turbo'],
      ['GitHub: Tongyi-MAI/Z-Image', 'https://github.com/Tongyi-MAI/Z-Image']] },
  playground: { by: 'Playground (Playground AI, USA)', released: 'Feb 2024', open: 'Open weights',
    licence: 'Playground v2.5 Community License: commercial use free up to 1 million monthly users; '
      + 'images may not train other image models',
    history: 'Successor to Playground v2, trained by Playground on the SDXL design (about 3 billion parameters), '
      + 'tuned for aesthetic quality.',
    good: 'Good-looking images in many aspect ratios, people included (Playground).',
    sources: [['Hugging Face: Playground v2.5', 'https://huggingface.co/playgroundai/playground-v2.5-1024px-aesthetic'],
      ['Licence', 'https://huggingface.co/playgroundai/playground-v2.5-1024px-aesthetic/blob/main/LICENSE.md']] },
  dreamshaper: { by: 'Lykon (independent creator)', released: 'Feb 2024', open: 'Open weights',
    licence: 'OpenRAIL++ (use limits; commercial use allowed per its Civitai page)',
    history: 'A community fine-tune: DreamShaper XL began in July 2023 on SDXL. '
      + 'This Lightning build is tuned to draw in about 4–6 steps. ' + SDXL_LINE,
    good: 'An all-rounder in few steps: art, illustration and photo looks (Lykon).',
    sources: [['Hugging Face: dreamshaper-xl-lightning', 'https://huggingface.co/Lykon/dreamshaper-xl-lightning'],
      ['Civitai: DreamShaper XL', 'https://civitai.com/models/112902']] },
  juggernaut: { by: 'KandooAI, with RunDiffusion', released: 'Feb 2024', open: 'Open weights',
    licence: 'CreativeML Open RAIL-M; paid API use needs a licence from RunDiffusion',
    history: 'Juggernaut XL is a long-running photographic fine-tune of SDXL. This build is version 9 + RDPhoto2 '
      + '(its Civitai name), made with SDXL Lightning to draw in 4–6 steps. ' + SDXL_LINE,
    good: 'Photorealism, fast enough for live iteration on modest hardware (KandooAI).',
    sources: [['Hugging Face: Juggernaut-XL-Lightning', 'https://huggingface.co/RunDiffusion/Juggernaut-XL-Lightning'],
      ['Civitai: Juggernaut XL', 'https://civitai.com/models/133005']] },
  zavychroma: { by: 'Zavy (independent creator)', released: 'Oct 2024', open: 'Open weights',
    licence: 'Creator\'s own terms on Civitai: images may be sold, image services need a licence from Zavy, no derivatives',
    history: 'A community fine-tune of SDXL. Version 10 brings back the variety of styles of earlier versions, '
      + 'a little less steady than v9 (Zavy). ' + SDXL_LINE,
    good: 'Photographic quality with a wide range of styles (Zavy).',
    sources: [['Civitai: ZavyChromaXL', 'https://civitai.com/models/119229']] },
  animagine: { by: 'Cagliostro Research Lab', released: 'Jan 2025 (Opt: Feb 2025)', open: 'Open weights',
    licence: 'CreativeML Open RAIL++-M, same as SDXL (use limits; commercial use allowed)',
    history: 'The latest Animagine XL, retrained from SDXL 1.0 on about 8.4 million anime images. '
      + 'The Opt version improves stability, anatomy and colour. ' + SDXL_LINE,
    good: 'Anime-style images from tag prompts (Cagliostro).',
    sources: [['Hugging Face: animagine-xl-4.0', 'https://huggingface.co/cagliostrolab/animagine-xl-4.0']] },
  dev: { by: 'Black Forest Labs', released: 'Aug 2024', open: 'Open weights', checked: '24 Dec 2026',
    licence: 'FLUX.1 [dev] Non-Commercial License v1.1.1: the model is for non-commercial use; the images may be used '
      + 'for any purpose, with exceptions (such as training a competing model)',
    history: 'FLUX.1 [dev], 12 billion parameters, from Black Forest Labs\' first FLUX generation, distilled from '
      + 'their FLUX.1 [pro]. This laptop runs a community 4-bit version by city96, small enough for its memory.',
    good: 'Image detail, following the prompt, many styles, complex scenes (Black Forest Labs, on FLUX.1).',
    sources: [['Hugging Face: FLUX.1-dev', 'https://huggingface.co/black-forest-labs/FLUX.1-dev'],
      ['Black Forest Labs: announcement', 'https://bfl.ai/blog/24-08-01-bfl'],
      ['Licence', 'https://github.com/black-forest-labs/flux/blob/main/model_licenses/LICENSE-FLUX1-dev'],
      ['Hugging Face: the 4-bit version (city96)', 'https://huggingface.co/city96/FLUX.1-dev-gguf']] },
};
// "Black Forest Labs · Open weights · Jan 2026": the short line under the picker and on hover.
export const aboutLine = (k) => { const a = ABOUT[k]; return a ? `${a.by} · ${a.open} · ${a.released}` : ''; };

export const LOCAL = ['klein', 'zimage', 'playground', 'dreamshaper', 'juggernaut', 'zavychroma', 'animagine', 'dev'];
// seconds per image, measured 24-26 Nov 2026, dev 24 Dec (until runs.csv says more)
const SPEED = { klein: 109, zimage: 185, playground: 75, dreamshaper: 40, juggernaut: 30, zavychroma: 81, animagine: 70, dev: 399 };
export const modelBadge = (k) => MODELS[k]?.badge || (k === 'local' ? 'Local' : 'GPT Image');
export const modelName = (k) => MODELS[k]?.name || (k === 'local' ? 'A local model (blind test)' : 'GPT Image through Codex (ChatGPT plan)');

// Shown where a feature needs ChatGPT to look at images or edit a style, while Local only is on.
export const LOCAL_NOTE = 'Uses ChatGPT tokens – turn off Local only.';

const MKEY = 'taste-model';
const LKEY = 'taste-local-only';
export const isLocalOnly = () => localStorage.getItem(LKEY) === '1';
export function setLocalOnly(on) {
  if (isLocalOnly() === !!on) return;
  localStorage.setItem(LKEY, on ? '1' : '0');
  document.dispatchEvent(new CustomEvent('taste-local-only'));
}
export function model() {
  let m = localStorage.getItem(MKEY) || (localStorage.getItem('taste-route') === 'cloudflare' ? 'cloudflare' : 'codex');
  if (!MODELS[m]) m = 'codex';
  if (isLocalOnly() && !MODELS[m].local) m = 'klein';
  return m;
}
export function setModel(m) { if (MODELS[m]) localStorage.setItem(MKEY, m); }
// New batch with several models (26 Nov 2026): the first is model(), the others are kept here, in pick order.
const MOREKEY = 'taste-models-more';
const more = () => { try { return JSON.parse(localStorage.getItem(MOREKEY)) || []; } catch { return []; } };
const setMore = (list) => localStorage.setItem(MOREKEY, JSON.stringify(list));
export function models() {
  const m = model();
  return [m, ...more().filter((k) => MODELS[k] && k !== m && (!isLocalOnly() || MODELS[k].local))];
}
// A chip in the several-models picker: on adds it, off drops it (the last one stays: a run needs a model).
function toggleModel(k) {
  const list = models();
  if (!list.includes(k)) { setMore([...list.slice(1), k]); return; }
  if (list.length === 1) return;
  const rest = list.filter((x) => x !== k);
  setModel(rest[0]);
  setMore(rest.slice(1));
}
// The route codex_run.py takes: codex, cloudflare or local (kept for older callers)
export const route = () => (MODELS[model()].local ? 'local' : model());

// The Models page's facts (defaults per style, Local only), shared for a minute like the allowance.
let info = null;
let infoAt = 0;
export async function modelInfo(fresh = false) {
  if (!fresh && info && Date.now() - infoAt < 60_000) return info;
  info = await api('models');
  infoAt = Date.now();
  setLocalOnly(info.local_only);
  return info;
}
export const styleDefault = (style) => (style && info?.defaults?.[style]) || '';

// A style's default model is picked once each time that style comes up in a dialog; Marc's own pick then holds.
let lastStyle = null;
export function preselect(style, multi = false) {
  if (!style || style === lastStyle || !info) return;
  lastStyle = style;
  if (multi && models().length > 1) return;   // several models picked by hand (New batch): that pick holds
  const d = info.defaults?.[style];
  if (d && MODELS[d] && (!isLocalOnly() || MODELS[d].local)) setModel(d);
}
export const resetPreselect = () => { lastStyle = null; };

// New run's choice: several models can be on at once.
export function modelPicker(onRoute, style) {
  const m = model();
  const on = models();
  const keys = isLocalOnly() ? LOCAL : Object.keys(MODELS);
  const def = styleDefault(style);
  const pick = (k) => { toggleModel(k); onRoute(); };
  const several = on.length > 1;
  return h('div', { class: 'route-pick' },
    h('div', { class: 'rseg rseg-wrap', role: 'group', 'aria-label': 'Model' },
      keys.map((k) => h('button', { type: 'button', class: 'rseg-btn', 'aria-pressed': String(on.includes(k)), 'data-focus': `model-${k}`, onClick: () => pick(k),
        title: `${MODELS[k].name}${def === k ? ' (default for this style)' : ''}\n${aboutLine(k)}` },
        MODELS[k].badge, MODELS[k].tag && h('small', {}, ' ' + MODELS[k].tag), def === k && h('small', { class: 'def-dot' }, ' · default')))),
    h('p', { class: 'muted small' }, several ? 'One batch per model, same subjects. Click a model again to drop it.'
      : [MODELS[m].note, ' Pick more than one to compare them.', isLocalOnly() ? ' Local only is on (Models page).' : '']));
}

// The make button: FLUX and the local models cost nothing, so it says so instead of "spend allowance".
export function makeLabel(n) {
  const m = model();
  if (MODELS[m].local) return `Make ${plural(n, 'image')} on this laptop`;
  return m === 'cloudflare' ? `Make ${plural(n, 'free image')}` : `Spend allowance: make ${plural(n, 'image')}`;
}

// Why Start can't go yet with this model ('' = it can).
export function routeBlocker(a, multi = false) {
  return (multi ? models() : [model()]).includes('cloudflare') && a && !a.error && !a.cloudflare?.connected ? 'Connect Cloudflare first.' : '';
}

// Seconds per image of a local model: measured from runs.csv, else the 24 Nov test.
export const localSeconds = (a, m) => a?.local?.speed?.[m]?.median || SPEED[m] || 120;

// Connect once: account ID and an API token, kept on this laptop outside the repo (never shown again).
function connectCard(onRoute) {
  const id = h('input', { type: 'text', placeholder: 'Account ID', 'aria-label': 'Cloudflare account ID', autocomplete: 'off', spellcheck: 'false' });
  const token = h('input', { type: 'password', placeholder: 'API token', 'aria-label': 'Cloudflare API token', autocomplete: 'off' });
  const msg = h('p', { class: 'small', role: 'status' });
  const save = h('button', { class: 'small-btn', onClick: async () => {
    if (!id.value.trim() || !token.value.trim()) { msg.textContent = 'Paste both, then Save.'; return; }
    save.setAttribute('aria-busy', 'true'); save.disabled = true; msg.textContent = '';
    try {
      await api('cloudflare/connect', { method: 'POST', body: { account_id: id.value.trim(), token: token.value.trim() } });
      await allowance(true);
      onRoute();
    } catch (err) {
      msg.textContent = err.message;
      save.removeAttribute('aria-busy'); save.disabled = false;
    }
  } }, 'Save');
  return h('div', { class: 'cf-connect' },
    h('p', {}, h('strong', {}, 'Connect Cloudflare once'), h('span', { class: 'muted' }, ' · about 5 minutes, free, no card')),
    h('ol', { class: 'small' },
      h('li', {}, h('a', { href: 'https://dash.cloudflare.com/sign-up', target: '_blank', rel: 'noopener' }, 'Make a free Cloudflare account'), '.'),
      h('li', {}, h('a', { href: 'https://dash.cloudflare.com/profile/api-tokens', target: '_blank', rel: 'noopener' }, 'Create an API token'),
        ' from the "Workers AI" template, and copy it.'),
      h('li', {}, 'Copy your Account ID: on the ', h('a', { href: 'https://dash.cloudflare.com/', target: '_blank', rel: 'noopener' }, 'dashboard'),
        ', in the account menu, "Copy account ID".')),
    h('div', { class: 'nr-row' }, id, token, save),
    msg,
    h('p', { class: 'muted small' }, 'Saved on this laptop only, outside the project. Nothing else is sent to Cloudflare but the prompts.'));
}

// "Try with" for images ChatGPT's filter blocked (25 Nov 2026): FLUX on Cloudflare or a local model, remembered here.
const TKEY = 'taste-blocked-model';
export function tryModel() {
  const keys = isLocalOnly() ? LOCAL : ['cloudflare', ...LOCAL];
  const m = localStorage.getItem(TKEY);
  return keys.includes(m) ? m : keys[0];
}
export function tryPicker(onPick = () => {}) {
  const keys = isLocalOnly() ? LOCAL : ['cloudflare', ...LOCAL];
  return h('select', { class: 'try-with', 'aria-label': 'Try with which model',
    onChange: (e) => { localStorage.setItem(TKEY, e.target.value); onPick(e.target.value); } },
  keys.map((k) => h('option', { value: k, selected: tryModel() === k }, MODELS[k].badge + (MODELS[k].wait ? ` (this laptop, ${MODELS[k].wait})` : MODELS[k].local ? ' (this laptop)' : ' (free)'))));
}

// A model's small label on a tile or in a details row.
export const modelTag = (k, cls = 'route-badge') => k && h('span', { class: cls, title: `Made with ${modelName(k)}` }, modelBadge(k));
