// The style backup's chip (29 Dec 2026). Each style change goes to the private online copy by itself, in the background
// (scripts/style_save.py). Nothing shows while that works; only when it stays stuck does this chip say so, in plain
// words. It leaves by itself once the changes have arrived.
import { api } from './api.js';

const li = document.getElementById('backup-chip');

function words(r) {
  const names = r.names || [];
  if (r.why === 'conflict') {
    const what = names.length ? names.join(' and ') : 'Something in your styles';
    return ['Style backup needs Claude', `${what} was also changed in the online copy, and the two versions don't fit together. The app uses the version you see here and nothing is lost. Claude can join them.`];
  }
  if (r.why === 'online') return ['Style backup is behind', `Your style changes are safe on this laptop, but have not reached the online copy since ${r.since}. The app keeps trying.`];
  return ['Style backup is behind', `Your style changes work and can be undone here, but have not been added to the backup since ${r.since}. The app keeps trying.`];
}

async function check() {
  try {
    const r = await api('style-backup');
    li.hidden = !r.stuck;
    if (r.stuck) {
      const [text, title] = words(r);
      li.replaceChildren(Object.assign(document.createElement('a'), { className: 'local-chip', href: '#/guide/undo', textContent: text, title }));
    }
  } catch { li.hidden = true; }   // an older server without the route: say nothing
}

check();
setInterval(check, 5 * 60 * 1000);
window.addEventListener('focus', check);
