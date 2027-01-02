// Runs: what is being made now, what waits in the queue, and telling Marc when it's done.
// The server (scripts/app.py) keeps one queue and runs one image run at a time: batches, single images,
// remixes, retries and variations started here, plus batch.py / variations.py runs started from chat
// (read from generated/codex/.progress.json). While a run goes, the page asks every 3 s how far it is and
// shows it in the header (visible from any page), in the tab title and on the Batches page.
import { api } from './api.js';
import { store, changed } from './store.js';
import { h, batchHref, batchTitle, plural, toast, showError } from './ui.js';

export let job = { running: false, queue: [] };
let timer;
let seen = -1;             // images made at the last look
let settle = 0;            // polls left that should re-read the open batch
let followId = null;       // the run Marc just started: when its folder appears and he is still where he was, go there
let followHash = null;
const mine = new Set();    // runs started from this page (ids): report their end
let reportFor = null;      // a run from chat seen running here (by start time): report its end too
let lastReported = null;  // the run from chat already reported (by start time)
let logBox = null;         // the open log dialog's parts, refreshed on every poll
const subs = new Set();    // views that redraw on every poll (the Batches page's "Now and next")
export const onJob = (fn) => { subs.add(fn); return () => subs.delete(fn); };

// Plain words for each kind of run.
export const KIND = {
  batch: { label: 'Batch', noun: 'image' },
  single: { label: 'Single image', noun: 'image' },
  remix: { label: 'Remix', noun: 'remix', nounMany: 'remixes' },
  retry: { label: 'Retry', noun: 'image' },
  finish: { label: 'Finish', noun: 'image' },
  resume: { label: 'Resume', noun: 'image' },
  variations: { label: 'Variations', noun: 'variation' },
  adjust: { label: 'Adjusted', noun: 'image' },   // the sliders of the large view (adjust.js): no run, no model
  list: { label: 'Run', noun: 'image' },
};
const noun = (k, n) => plural(n, KIND[k]?.noun || 'image', KIND[k]?.nounMany);
export const runTitle = (r) => (r.from_chat ? `${r.kind === 'variations' ? 'Variations' : 'Batch'} started from chat` : r.title)
  || batchTitle(r.batch || '');
export const clock = (secs) => { const s = Math.max(0, Math.round(secs)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };

// Queue a run. body: {kind, ...}; go: a page to show right away (the Batches page, where the run is listed).
// now: Run now (20 Dec 2026), first in the queue; the run going finishes its image, steps aside and goes on after.
// Returns the server's answer (position 1 = starts now). If it starts now and Marc stays on that page, the
// page moves on to the new batch as soon as its folder exists, where the placeholders fill in.
export async function enqueueRun(body, { go, now = false } = {}) {
  askToNotify();
  if (now) body = { ...body, now: true };
  const res = await api(body.kind === 'variations' ? 'variations' : body.kind === 'remix' && body.close ? 'remix' : 'run', { method: 'POST', body });
  (res.queued_ids || [res.queued_id]).forEach((id) => mine.add(id));   // Remix with several models: one run each
  if (go && location.hash !== go) location.hash = go;
  if (res.position <= 1) { followId = res.queued_id; followHash = location.hash; }
  job = res;
  seen = -1;
  poll();
  return res;
}

// Resume every run Codex's usage limit cut short: one queued run per batch (23 Nov 2026).
export async function resumeAll() {
  askToNotify();
  const res = await api('resume-all', { method: 'POST', body: {} });
  res.queued_ids.forEach((id) => mine.add(id));
  job = res;
  seen = -1;
  poll();
  return res;
}

// Start again (20 Dec 2026) on a paused or unfinished batch: its queued rest goes first (a Pause lifts), or
// the images it never made are queued. Never a second run for the batch.
export async function startAgain(batch, { now = false } = {}) {
  askToNotify();
  const res = await api('batch/start-again', { method: 'POST', body: { batch, now } });
  if (res.queued_id) mine.add(res.queued_id);
  job = res;
  seen = -1;
  poll();
  return res;
}

// "Run now" next to a place a run starts: only while something runs or waits (else the one button starts it now).
export const busyNow = () => !!(job.running || job.queue?.length);
export function runNowButton(onClick, { cls = 'secondary outline' } = {}) {
  if (!busyNow()) return null;
  return h('button', { type: 'button', class: `${cls} run-now`, onClick,
    title: 'First in the queue: the run going finishes the image it is on, waits, and goes on by itself after this one' }, 'Run now');
}

async function runNowQueued(id) {
  try { job = await api('queue/now', { method: 'POST', body: { id } }); poll(); } catch (err) { showError(err); }
}

export async function stopRun() {
  try { job = await api('stop', { method: 'POST', body: {} }); poll(); } catch (err) { showError(err); }
}

// Pause (26 Nov 2026): the image being made finishes, then what is left waits at the top of the queue until
// Resume. A second click ("Pause now") stops at once; that image is made again on Resume.
async function pauseRun(now) {
  try { job = await api('pause', { method: 'POST', body: { now } }); poll(); } catch (err) { showError(err); }
}

export async function cancelQueued(id, title) {
  try {
    job = await api('queue/cancel', { method: 'POST', body: { id } });
    mine.delete(id);
    toast(`Removed from the queue: ${title}`);
    poll();
  } catch (err) { showError(err); }
}

// Up / down in the queue (24 Nov 2026). The list redraws, so focus goes back to the same arrow on the moved
// row (or its other arrow once it reaches the top or bottom): pressing it again keeps moving it.
async function moveQueued(id, delta) {
  try {
    await api('queue/move', { method: 'POST', body: { id, delta } });
    await poll();
    const dir = delta < 0 ? 'up' : 'down';
    for (const box of document.querySelectorAll(`.qrow[data-id="${CSS.escape(id)}"]`)) {
      if (!box.isConnected) continue;
      const btn = box.querySelector(`[data-move="${dir}"]:not([disabled])`) || box.querySelector('[data-move]:not([disabled])');
      btn?.focus();
    }
  } catch (err) { showError(err); }
}

// Ask once, at the moment it makes sense (Marc just started a run), never on page load.
function askToNotify() {
  if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission().catch(() => {});
}

export async function poll() {
  clearTimeout(timer);
  const wasRunning = job.running;
  try {
    job = await api('job');
  } catch {
    job = { running: false, queue: [] };
  }
  job.queue ||= [];
  if (job.running && job.from_chat && reportFor === null) reportFor = job.started;
  drawChip();
  drawSuggest();
  drawLog();
  drawTitle();
  if (job.batch) {
    if (followId && job.id === followId && job.exists) {
      if (location.hash === followHash) location.hash = batchHref(job.batch);
      followId = null;
    }
    // An image file lands a few seconds before codex_run.py writes its runs.csv row (style, prompt):
    // read the batch again on the next two polls too, and once more when the run ends.
    if (job.made.length !== seen || (wasRunning && !job.running)) settle = 3;
    if (settle > 0 && store.data?.batch === job.batch) changed(null, 'reload');
    settle = Math.max(0, settle - 1);
    seen = job.made.length;
    changed(null, 'job');
  }
  subs.forEach((fn) => fn(job));
  // Every 3 s while a run goes (or waits), every 10 s otherwise: a run started from chat shows up without a reload.
  timer = setTimeout(poll, job.running || job.queue.length ? 3000 : 10000);
  // Runs started here: the server keeps the last finished ones, so each is reported even if the next queued
  // run (or a run from chat) took over the header before this page looked.
  // What a run could not make is tried again by itself (2 Jan 2027): those runs are followed too, and speak at the end.
  for (const r of job.recent || []) if (mine.has(r.id)) { mine.delete(r.id); (r.retry_ids || []).forEach((id) => mine.add(id)); report(r); }
  // A run from chat seen running here: report its end too.
  if (job.from_chat && !job.running && job.finished && reportFor === job.started && lastReported !== job.started) {
    lastReported = job.started;
    reportFor = null;
    report(job);
  }
}

function report(job) {
  const made = job.made.length, total = job.expected.length, missing = total - made;
  const title = runTitle(job);
  const open = () => { location.hash = batchHref(job.batch); };
  let text;
  if (job.yielded && missing) {
    text = `${title} made way after ${made} of ${total}: it goes on by itself after the run you started.`;
    toast(text, { timeout: 6000 });
    return;
  } else if (job.dry_run) {
    text = `Dry run finished: ${title}. Nothing made, nothing spent.`;
    toast(text, { action: 'What it would do', onAction: () => showLog(job), timeout: 10000 });
  } else if (job.error) {
    text = `${title} could not start: ${job.error}`;
    toast(text, { action: 'Details', onAction: () => showLog(job), tone: 'error', timeout: 0 });
  } else if (job.paused && missing) {
    text = `${title} paused: ${made} of ${total} made. The rest waits at the top of the queue.`;
    toast(text, { action: 'Resume', onAction: resumeQueue, timeout: 0 });
  } else if (job.stopped) {
    text = `${title} stopped: ${made} of ${total} made.`;
    toast(text, { action: made ? 'See them' : 'Details', onAction: made ? open : () => showLog(job), timeout: 0 });
  } else if (missing && job.retrying?.length >= missing) {   // nothing for Marc to do: the rest is on its way
    if (job.auto_note) return;   // one of the tries in between: only the last one speaks
    text = `${title}: ${made} of ${total} made. The other ${missing === 1 ? 'one is' : `${missing} are`} tried again at the end of the queue.`;
    toast(text, { action: made ? 'See them' : 'Details', onAction: made ? open : () => showLog(job), timeout: 8000 });
  } else if (!missing) {
    text = `${noun(job.kind, made)} ready: ${title}`;
    toast(text, { action: 'Rate them', onAction: open, timeout: 12000 });
  } else {
    text = reportFailed(job);
  }
  // Marc is in another window or tab: a desktop notification, and a mark in the tab title until he's back.
  if (document.hidden || !document.hasFocus()) {
    if ('Notification' in window && Notification.permission === 'granted' && !job.dry_run) {
      const n = new Notification('taste', { body: text, tag: 'taste-run' });
      n.onclick = () => { window.focus(); open(); n.close(); };
    }
    doneMark = job.error || job.stopped || missing ? '! ' : '✓ ';
    drawTitle();
  }
}

// ---------------------------------------------------------------- failed runs
// Failed runs share one toast that updates as more end (23 Nov 2026): ten queued runs failing for one reason
// (a Resume all while a script was broken) stacked ten toasts over the page, each saying the same thing.
let failedRuns = [];       // runs reported as failed since Marc last closed that toast
let closeFailed = null;
let replacing = false;

// Why images of a run failed, from its log's last "FAILED name: reason" line, in plain words where we know them.
// Images the safety filter blocked are counted apart (r.blocked): the run goes on past them (1 Jan 2027).
function failReason(r) {
  const line = [...(r.log || [])].reverse().find((l) => /(^| )FAILED [^:]+:/.test(l) && !/safety filter/.test(l));
  const why = line ? line.replace(/^(.*? )?FAILED [^:]+:\s*/, '').trim().replace(/\.$/, '') : '';
  if (/^(SyntaxError|IndentationError|NameError|ImportError|ModuleNotFoundError|Traceback)\b/.test(why)) {
    return 'a bug in the image script, so nothing reached Codex and nothing was spent';
  }
  return why.length > 120 ? `${why.slice(0, 117)}…` : why;
}

function reportFailed(r) {
  failedRuns.push(r);
  const runs = failedRuns;
  const made = runs.reduce((n, x) => n + x.made.length, 0);
  const total = runs.reduce((n, x) => n + x.expected.length, 0);
  const blocked = runs.reduce((n, x) => n + (x.blocked?.length || 0), 0);
  const again = runs.reduce((n, x) => n + (x.retrying?.length || 0), 0);   // tried again by itself: not Marc's to do
  const failed = total - made - blocked;
  const reasons = [...new Set(runs.filter((x) => x.expected.length > x.made.length + (x.blocked?.length || 0)).map(failReason))];
  const same = reasons.length === 1 && reasons[0];
  const missing = (blocked ? `, ${blocked} blocked by the safety filter` : '') + (failed ? `, ${failed} not made` : '')
    + (failed && same ? `: ${same}.` : '.') + (again ? ` ${again} of them ${again === 1 ? 'is' : 'are'} tried again automatically.` : blocked ? ' Blocked ones wait in the batch, ready to retry.' : '');
  let text, action, onAction;
  if (runs.length === 1) {
    text = `${runTitle(r)}: ${made} of ${total} made${missing}`;
    // Nothing made: there is no batch to open, so the button shows what went wrong instead.
    [action, onAction] = made ? ['See them', () => { location.hash = batchHref(r.batch); }] : ['Details', () => showLog(r)];
  } else {
    text = `${runs.length} runs with images missing: ${made} of ${total} made${missing}`;
    [action, onAction] = ['Details', () => showFailed(runs)];
  }
  if (closeFailed) { replacing = true; closeFailed(); replacing = false; }
  closeFailed = toast(text, { action, onAction, tone: 'error', timeout: 0,
    onClose: () => { if (!replacing) { failedRuns = []; closeFailed = null; } } });
  return text;
}

// The failed runs behind a grouped toast: each with what it made, why it failed, and its log.
// One shared reason is said once, under the heading, not on every line.
function showFailed(runs) {
  const why = (r) => [r.blocked?.length && `${r.blocked.length} blocked by the safety filter`, failReason(r)].filter(Boolean).join(' · ');
  const reasons = [...new Set(runs.map(why))];
  const same = reasons.length === 1 ? reasons[0] : '';
  const dlg = h('dialog', { class: 'review log-dialog' }, h('article', {},
    h('header', {}, h('hgroup', {}, h('h3', {}, `${plural(runs.length, 'run')} with images missing`),
      same && h('p', { class: 'muted small' }, `Same reason for all: ${same}.`))),
    h('ul', { class: 'failed-runs' }, runs.map((r) => h('li', {},
      h('strong', {}, runTitle(r)), ' ',
      h('span', { class: 'muted small' }, `${r.made.length} of ${r.expected.length} made` + (!same && why(r) ? ` · ${why(r)}` : '')), ' ',
      r.made.length > 0 && h('a', { href: batchHref(r.batch), onClick: () => dlg.close() }, 'See them'), ' ',
      h('button', { class: 'ghost small', onClick: () => showLog(r) }, 'Log'))))));
  dlg.addEventListener('close', () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
}

// ---------------------------------------------------------------- tab title
// Views set document.title; this keeps a short prefix in front of it: "3/8 · " while a run goes, "✓ " when
// one ended while Marc was away (cleared when he comes back).
let doneMark = '';
let prefix = '';
const titleEl = document.querySelector('title');
new MutationObserver(() => {
  if (prefix && !document.title.startsWith(prefix)) { const t = document.title; prefix = ''; document.title = t; drawTitle(); }
}).observe(titleEl, { childList: true });
document.addEventListener('visibilitychange', () => { if (!document.hidden) { doneMark = ''; drawTitle(); } });
window.addEventListener('focus', () => { doneMark = ''; drawTitle(); });

function drawTitle() {
  const base = prefix && document.title.startsWith(prefix) ? document.title.slice(prefix.length) : document.title;
  const p = job.running && !job.dry_run && job.expected?.length ? `${job.made.length}/${job.expected.length} · ` : doneMark;
  if (p === prefix && document.title === prefix + base) return;
  prefix = p;
  document.title = p + base;
}

// ---------------------------------------------------------------- log dialog

// The live log of the current run, and the queue. With a finished run (from a "Details" button), that run's
// own last lines instead, unless it is still the current one.
export function showLog(r = null) {
  const pre = h('pre', { class: 'log' });
  const head = h('div', { class: 'log-head' });
  const queue = h('div');
  const dlg = h('dialog', { class: 'review log-dialog' }, h('article', {},
    h('header', {}, head),
    pre, queue));
  logBox = { pre, head, queue, fixed: r?.id && r.id !== job.id ? r : null };
  dlg.addEventListener('close', () => { dlg.remove(); logBox = null; });
  document.body.append(dlg);
  drawLog();
  dlg.showModal();
}

function drawLog() {
  if (!logBox) return;
  const { pre, head, queue, fixed } = logBox;
  const r = fixed || job;
  keepFocus(head, () => head.replaceChildren(...[
    h('hgroup', {}, h('h3', {}, r.batch ? runTitle(r) : 'Nothing running'),
      h('p', { class: 'muted small' }, r.batch ? statusLine(r) : 'Runs you start show their progress here.')),
    !fixed && r.running && stopButton('secondary outline big'), !fixed && bigButton(job)].filter(Boolean)));
  const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 8;
  const lines = [...(r.log || [])];
  if (r.running && r.current) lines.push(`          … ${r.current.name}, ${clock(Date.now() / 1000 - r.current.since)} so far`);
  pre.textContent = lines.join('\n') || '(no output yet)';
  if (atEnd) pre.scrollTop = pre.scrollHeight;
  keepFocus(queue, () => queue.replaceChildren(!fixed && job.queue.length ? queueList(job.queue) : ''));
}

export function statusLine(r) {
  if (r.running) {
    if (r.phase && r.phase !== 'Making images') return `${r.phase}…`;
    const doing = Math.min(r.made.length + 1, r.expected.length);
    return (r.pausing ? (r.yielding ? 'Making way after this image · ' : 'Pausing after this image · ') : '') + `Making ${doing} of ${r.expected.length}` + (r.failed?.length ? ` · ${r.failed.length} failed` : '')
      + ` · ${clock(Date.now() / 1000 - r.started)}` + (r.dry_run ? ' · dry run' : '');
  }
  if (r.dry_run) return 'Dry run finished: nothing made, nothing spent';
  if (r.error) return `Could not start: ${r.error}`;
  const missing = r.expected.length - r.made.length;
  return (r.paused && missing ? 'Paused · ' : r.stopped ? 'Stopped · ' : 'Finished · ') + `${r.made.length} of ${r.expected.length} made`
    + (missing && !r.stopped ? ` · ${missing} failed` : '');
}

// Stopping loses the image being made: say so in the confirmation, keep the default on "Keep going".
export function stopButton(cls = 'secondary outline small-btn') {
  return h('button', { class: cls, 'data-key': 'stop', onClick: () => {
    const what = job.from_chat ? 'This run was started from chat. ' : '';
    if (confirm(`${what}Stop "${runTitle(job)}"?\n\nThe image being made now is lost; the ${job.made.length} already made stay.`)) stopRun();
  } }, 'Stop');
}

// The one big button (20 Dec 2026): what matters next, in "Now and next", the Log window and the top-bar chip.
// Pause while the app's run goes ("Pause now" once pausing), Resume while paused, Run while a hold waits for Marc.
// Runs started from chat have no pause (the app can only stop them): no big button then.
export function bigButton(j = job, cls = 'big') {
  let label, title, onClick;
  if (j.running && !j.from_chat) {
    [label, title, onClick] = j.pausing && !j.yielding
      ? ['Pause now', 'Stop now: the image being made is made again on Resume', () => pauseRun(true)]
      : ['Pause', 'Finish the image being made, then wait until Resume', () => pauseRun(false)];
  } else if (!j.running && j.queue?.length && j.hold?.paused) {
    [label, title, onClick] = ['Resume', 'Start the queue again', resumeQueue];
  } else if (!j.running && j.queue?.length && j.hold && !j.hold.auto) {
    [label, title, onClick] = ['Run', 'Try the queue again', resumeQueue];
  } else return null;
  return h('button', { type: 'button', class: cls, title, 'data-key': 'big', onClick }, label);
}

// What the state line next to the big button says.
export function queueState(j = job) {
  const n = j.queue?.length || 0, waiting = n ? ` · ${n} waiting` : '';
  if (j.running && j.from_chat) return `Making images, started from chat${waiting}`;
  if (j.running) return (j.pausing ? (j.yielding ? 'Making way after this image' : 'Pausing after this image') : 'Making images') + waiting;
  if (n && j.hold?.paused) return 'Paused · nothing starts until you resume';
  if (n && j.hold) return `On hold${waiting}`;
  if (n) return `Starting${waiting}`;
  return 'Nothing running';
}

function holdNote(j = job) {
  if (!j.hold || j.hold.paused || !j.queue?.length) return null;
  return h('p', { class: 'hold-note muted small' }, `${j.hold.reason}. `,
    j.hold.auto ? 'Nothing starts until the script compiles again; then the queue goes on by itself.' : 'Run tries the next one.');
}

// The subject writer (28 Nov 2026) writes a queued New batch's subjects while another run draws.
const SUBJECTS = { writing: ' · writing subjects…', ready: ' · subjects ready' };
const slot = () => h('span', { class: 'slot', 'aria-hidden': 'true' });

// One row for every run (20 Dec 2026): live (the run going: green dot and edge), paused, queued, or done (just
// finished). Same columns in every state; the four control slots keep their places, so nothing moves under the hand.
export function runRow(r, state, { first = true, last = true } = {}) {
  const total = r.total || r.expected?.length || 0;
  const before = Math.max(0, total - (r.expected?.length || 0));           // made by earlier parts of a paused run
  const made = before + (state === 'live' || state === 'done' ? r.made?.length || 0 : 0);
  const kind = KIND[r.kind]?.label || 'Run';
  const title = runTitle(r);
  const status = state === 'live' ? `${statusLine(r)} · ${kind}`
    : state === 'done' ? `${statusLine(r)} · ${kind}`
    : state === 'paused' ? `Paused · ${kind} · ${made} of ${total} made`
    : (r.now ? (job.running && job.yielding ? 'Starts next, once the image being made is done · ' : 'Run now · ') : r.rest ? `Goes on: ${made} of ${total} made · ` : '') + `${kind} · ${noun(r.kind, r.expected.length)}${SUBJECTS[r.subjects_state] || ''}`;
  const btn = (key, label, onClick, attrs = {}) => h('button', { type: 'button', 'data-key': `${r.id}:${key}`, onClick, ...attrs }, label);
  let ctl;
  if (state === 'live') {
    const pause = !r.from_chat && h('button', { type: 'button', 'data-key': 'row-pause', onClick: () => pauseRun(!!(r.pausing && !r.yielding)),
      disabled: r.yielding || null,
      title: r.yielding ? 'Making way for the next run after this image' : r.pausing ? 'Stop now: the image being made is made again on Resume' : 'Finish the image being made, then wait until Resume' },
      r.pausing && !r.yielding ? 'Pause now' : 'Pause');
    ctl = [slot(), slot(), pause || slot(), stopButton('quiet')];
  } else if (state === 'done') {
    ctl = [slot(), slot(), r.exists ? h('a', { href: batchHref(r.batch), role: 'button', 'data-key': 'done-open' }, r.made.length ? 'Rate them' : 'Open') : slot(),
      h('button', { type: 'button', class: 'quiet', 'data-key': 'done-log', onClick: () => showLog() }, 'Log')];
  } else {
    const remove = btn('remove', 'Remove', () => cancelQueued(r.id, r.title), { class: 'quiet', 'aria-label': `Remove ${r.title} from the queue` });
    ctl = state === 'paused'
      ? [slot(), slot(), btn('start', 'Start', () => startAgain(r.batch).catch(showError), { title: 'Go on with this run now' }), remove]
      : [first ? slot() : btn('up', '↑ Up', () => moveQueued(r.id, -1), { class: 'quiet', 'data-move': 'up', 'aria-label': `Move ${r.title} up` }),
        last ? slot() : btn('down', '↓ Down', () => moveQueued(r.id, 1), { class: 'quiet', 'data-move': 'down', 'aria-label': `Move ${r.title} down` }),
        btn('now', 'Run now', () => runNowQueued(r.id), { title: 'Next: the run going finishes the image it is on, waits, and goes on by itself after this one' }),
        remove];
  }
  const pct = total ? Math.round((100 * made) / total) : 0;
  return h('li', { class: `qrow is-${state}`, 'data-id': r.id || '' },
    h('span', { class: `dot ${state === 'live' ? 'live' : state === 'paused' ? 'paused' : ''}`, 'aria-hidden': 'true' }),
    h('span', { class: 'qtext' },
      h('strong', {}, (state === 'live' || state === 'done') && r.exists ? h('a', { href: batchHref(r.batch) }, title) : title),
      h('span', { title: r.current?.subject ? `Now: ${r.current.subject}` : null }, status)),
    h('span', { class: 'prog' },
      h('span', { class: 'bar', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': total, 'aria-valuenow': made, 'aria-label': `Images made: ${title}` },
        h('i', { style: { width: pct + '%' } })),
      h('span', {}, state === 'queued' && !made ? 'not started' : `${made} of ${total}`)),
    h('span', { class: 'ctl' }, ctl));
}

// The queued (and paused) runs as rows. live: the run going (or just finished) on top as well.
export function runRows(j = job, { live = null } = {}) {
  const q = j.queue || [];
  const rows = q.map((x, i) => runRow(x, j.hold?.paused && x.rest ? 'paused' : 'queued', { first: i === 0, last: i === q.length - 1 }));
  if (live) rows.unshift(runRow(j, live));
  return h('ol', { class: 'rows' }, rows);
}

// The Log window's queue: the same rows under the log.
export function queueList(queue) {
  return h('section', { class: 'queue' },
    h('h4', {}, `Next (${queue.length})` + (job.hold?.paused ? ' · paused' : job.hold ? ' · on hold' : '')),
    holdNote(),
    runRows(job));
}

// "Now and next" on the Batches page: state line, the big button, then one row per run.
export function nowAndNext(j = job, { recent = false } = {}) {
  return [
    h('div', { class: 'nn-head' },
      h('h2', {}, 'Now and next'),
      h('span', { class: 'nn-state muted' }, recent && !j.running && !j.queue?.length ? 'Nothing running' : queueState(j)),
      h('button', { type: 'button', class: 'ghost small', 'data-key': 'nn-log', onClick: () => showLog() }, 'Log'),
      bigButton(j)),
    holdNote(j),
    h('div', { class: 'queue' }, runRows(j, { live: j.batch && j.running ? 'live'
      // a paused run whose rest waits in the queue shows once, as that row
      : j.batch && recent && !(j.paused && j.queue?.some((q) => q.batch === j.batch)) ? 'done' : null }))];
}

// Every poll redraws these parts: keep keyboard focus on the same control (by its data-key) across the redraw.
export function keepFocus(box, draw) {
  const key = box.contains(document.activeElement) ? document.activeElement.getAttribute('data-key') : null;
  draw();
  if (key) box.querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus();
}

// ---------------------------------------------------------------- header chip

function drawChip() {
  const chip = document.getElementById('job-chip');
  if (!job.running && !job.queue.length) { chip.hidden = true; return; }
  chip.hidden = false;
  // Built once, then only the text changes: the Log button stays put for clicks and keyboard focus.
  if (!chip.querySelector('.chip-log')) {
    chip.replaceChildren(h('span', { class: 'job-chip' },
      h('a', {}, h('span', { class: 'dot', 'aria-hidden': 'true' }), h('span', { class: 'label' })),
      h('span', { class: 'chip-main-slot' }),
      h('button', { class: 'chip-log', onClick: () => showLog(), title: 'The live log of this run, and the queue' }, 'Log')));
  }
  const link = chip.querySelector('.job-chip > a');
  const queued = job.queue.length ? ` · +${job.queue.length} queued` : '';
  if (job.running) {
    const doing = Math.min(job.made.length + 1, job.expected.length);
    const now = job.current?.name && job.expected.length > 1 ? ` · ${job.current.name}` : '';
    const failed = job.failed?.length ? ` · ${job.failed.length} failed` : '';
    const busy = job.phase && job.phase !== 'Making images';
    link.href = job.exists ? batchHref(job.batch) : '#/';
    link.title = runTitle(job) + (job.current?.subject ? `\nNow: ${job.current.subject}` : '');
    link.querySelector('.label').replaceChildren(
      job.dry_run ? 'Dry run…' : job.phase?.startsWith('Waiting for ComfyUI') ? 'Waiting for ComfyUI…'
        : busy ? 'Writing subjects…' : `Making ${doing} of ${job.expected.length}`,
      h('span', { class: 'muted' }, `${busy ? '' : now}${failed} · ${clock(Date.now() / 1000 - job.started)}${queued}${job.pausing ? ' · pausing' : ''}`));
  } else if (job.hold?.paused) {
    link.href = '#/';
    link.title = 'Paused: nothing starts until you resume';
    link.querySelector('.label').replaceChildren('Paused', h('span', { class: 'muted' }, ` · ${plural(job.queue.length, 'run')} waiting`));
  } else if (job.hold) {
    // On hold (23 Nov 2026): a script error would fail every queued run in turn. Auto holds lift by themselves.
    link.href = '#/';
    link.title = `On hold: ${job.hold.reason}`;
    link.querySelector('.label').replaceChildren(`${plural(job.queue.length, 'run')} on hold`,
      h('span', { class: 'muted' }, job.hold.auto ? ' · waits for a script fix' : ' · stopped on a script error'));
  } else {
    link.href = '#/';
    link.title = 'Waiting to start';
    link.querySelector('.label').replaceChildren(`${plural(job.queue.length, 'run')} waiting`,
      h('span', { class: 'muted' }, ' · starting…'));
  }
  chip.querySelector('.job-chip > a .dot').className = `dot ${job.running ? 'live' : job.hold?.paused ? 'paused' : ''}`;
  // The big button (20 Dec 2026), after the status: rebuilt only when its label changes, so focus stays put.
  const slotEl = chip.querySelector('.chip-main-slot');
  const want = bigButton(job, 'chip-main');
  if ((want?.textContent || '') !== (slotEl.firstChild?.textContent || '')) keepFocus(slotEl, () => slotEl.replaceChildren(want || ''));
}

export async function resumeQueue() {
  try { job = await api('queue/resume', { method: 'POST', body: {} }); poll(); } catch (err) { showError(err); }
}

// A run may already be going when the page opens (reload, second tab, a run started from chat): pick it up.
poll();

// ---------------------------------------------------------------- suggestions chip
// Shown only when Codex has a style suggestion waiting for Marc (it looks by itself every 20 ratings); nothing
// while it works. One click to the Suggestions page.
function drawSuggest() {
  const li = document.getElementById('suggest-chip');
  const n = job.suggest?.ready || 0;
  li.hidden = !n;
  if (!n) return;
  li.replaceChildren(h('a', { href: '#/suggestions', class: 'suggest-chip', title: 'From your latest ratings: apply what you agree with' },
    h('span', { class: 'dot', 'aria-hidden': 'true' }), `${plural(n, 'style suggestion')}`));
}
