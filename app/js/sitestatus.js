// The public site's state, in one quiet line on the Gallery's Published view (30 Dec 2026): live, on its way, or why not.
// Nothing shows while live updates are off (scripts/gallery_sync.py --switch).
import { api } from './api.js';
import { h, plural, shortDate, showError } from './ui.js';

const EVERY = 4000;   // while the line is on screen

const when = (at) => {
  const [day, time] = at.split(' ');
  const now = new Date();
  const today = [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
  return `${day === today ? 'today' : shortDate(day)} ${time}`;
};

// Published here but not on the site: no record of how it was made, or the gallery's filter keeps it off.
const held = (list) => h('span', { class: 'held' },
  ` ${plural(list.length, 'published image')} can't go on the site: `,
  list.slice(0, 3).map((key, i) => [i ? ', ' : '', h('a', { href: '#/gallery/' + key.split('/').map(encodeURIComponent).join('/') + '?pub=1' },
    key.split('/')[1])]), list.length > 3 ? ` and ${list.length - 3} more` : '', '.');

export function siteStatus() {
  const line = h('p', { class: 'site-status muted small', role: 'status', hidden: true });
  let timer, shown = '';
  const draw = (s) => {
    const key = JSON.stringify(s);
    if (key === shown) return;   // unchanged: a screen reader is not told twice, a focused button stays
    shown = key;
    const last = s.at ? `Live: ${plural(s.count, 'image')}, updated ${when(s.at)}` : '';
    const text = {
      live: last && last + (s.held.length ? '.' : ''),
      waiting: `Your changes go live in a few minutes.${last ? ' ' + last + '.' : ''}`,
      updating: `Updating the public site now…${last ? ' ' + last + '.' : ''}`,
      failed: `The public site did not update. ${s.message}${last ? ' ' + last + '.' : ''} `,
    }[s.state];
    line.hidden = !s.on || !text;
    line.classList.toggle('failed', s.state === 'failed');
    if (!line.hidden) {
      line.replaceChildren(text, s.state === 'failed'
        ? h('button', { type: 'button', class: 'secondary outline small-btn retry', onClick: retry }, 'Try again') : '',
        s.held.length ? held(s.held) : '');
    }
  };
  const read = async () => {
    clearTimeout(timer);
    try { draw(await api('gallery-site')); } catch { /* the app is restarting: the next read says it */ }
    timer = setTimeout(() => line.isConnected && read(), EVERY);
  };
  const retry = async (e) => {
    e.target.disabled = true;
    try {
      await api('gallery-site/retry', { method: 'POST', body: {} });
      shown = '';
      line.classList.remove('failed');
      line.replaceChildren('Trying again…');
    } catch (err) {
      e.target.disabled = false;
      showError(err);
    }
  };
  read();
  return line;
}
