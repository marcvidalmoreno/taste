// The only place that talks to the server (scripts/app.py). Every view goes through api().
import { ux } from './ux.js';

// Writes carry a custom header. A web page on another site cannot add it without the server's
// permission (CORS preflight), and this server never gives it: only this page can change files.
const WRITE_HEADERS = { 'Content-Type': 'application/json', 'X-Taste-App': '1' };

// The browser's own words when the server can't be reached ("Failed to fetch") said nothing about what to do
// (19 Dec 2026, 8 times in a week): say it in plain words. The server restarts by itself after a run.
export const OFFLINE = "The app isn't answering right now (it may be restarting after a run). Try again in a few seconds.";

// signal: an AbortController's signal, so a read nobody waits for any more (the large view moved on) is dropped.
export async function api(path, { method = 'GET', body, signal } = {}) {
  const t0 = performance.now();
  let res;
  try {
    res = await fetch('/api/' + path, {
      method,
      headers: method === 'GET' ? {} : WRITE_HEADERS,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (err.name === 'AbortError') throw err;
    ux('request', { route: `${method} ${path.split('?')[0]}`, status: 0, ms: Math.round(performance.now() - t0), error: 'offline' });
    throw Object.assign(new Error(OFFLINE), { status: 0 });
  }
  // A cancel that lands while the body is still arriving is a cancel, not an empty answer (20 Dec 2026): returning {}
  // here let "How it got here" cache and draw an answer with no steps.
  const data = await res.json().catch((err) => { if (err.name === 'AbortError') throw err; return {}; });
  // Usage log: every write with its time and outcome (perceived speed, failed actions), and reads slower than 1 s.
  const ms = Math.round(performance.now() - t0);
  if (method !== 'GET' || ms > 1000 || !res.ok) {
    ux('request', { route: `${method} ${path.split('?')[0]}`, status: res.status, ms, ...(!res.ok && { error: String(data.error || '').slice(0, 160) }) });
  }
  if (!res.ok) throw Object.assign(new Error(data.error || `${res.status} ${res.statusText}`), { status: res.status });
  return data;
}

// Styles change rarely: load them once and share.
// styles() is the ones that are on (the picker, edits); allStyles() adds the ones switched off, for labels
// (a switched-off style still names its images in the Gallery and the Overview).
let stylesPromise;
const load = () => (stylesPromise ??= api('styles').catch(() => { stylesPromise = null; return { styles: {}, archived: {} }; }));   // a failed read is not kept
export const styles = () => load().then((d) => d.styles);
export const archivedStyles = () => load().then((d) => d.archived || {});
export const allStyles = () => load().then((d) => ({
  ...Object.fromEntries(Object.entries(d.archived || {}).map(([k, v]) => [k, { ...v, archived: true }])), ...d.styles }));
// After a style edit or a switch: read them again (every caller then gets the new text).
let reads = 0;
export const stylesRead = () => reads;   // a page that keeps what it drew checks this, to draw again after a change
export function refreshStyles() {
  stylesPromise = null;
  reads++;
  return styles();
}
