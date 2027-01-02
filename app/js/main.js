// Router: the address after # says which view to show, so Back, Forward and reload all work.
//   #/                          all batches
//   #/b/<batch>?show=...        one batch (show = all | to-rate | rated; all by default)
//   #/b/<batch>/<image>?show=   the same, with the large view open on one image
//   #/overview                  ratings per style
//   #/gallery?style=&rating=&batch=   every image; the large view has the thumbs
//   #/gallery/<batch>/<image>?...     the same, with the large view open on one image
//   #/wallpapers[/<id>]         your wallpaper folders in one grid; the large view has the thumbs
//   #/styles                    every style, on / off, with its 👍 rate
//   #/styles/<style>            one style: images, recipe, versions, runs (old #/taste links land here, 31 Dec 2026)
//   #/models[/<style>]          the models side by side, Local only, each style's default model
//   #/guide[/<section>]         how to use the app, page by page, and use cases
//   #/about[/<section>]         why the project exists
//   #/new?style=a,b             start a run (a batch with fresh subjects)
//   #/suggestions (#/distil)    Codex's style suggestions from the latest ratings; apply or skip
import { wireMenu } from './menu.js';
import './ux.js';   // usage log for UX research: first, so it sees every popup and click
import { renderBatches } from './batches.js';
import { renderBatch } from './grid.js';
import { renderOverview } from './overview.js';
import { renderGallery, closeGalleryLarge } from './gallery.js';
import { renderStyles } from './styles.js';
import { renderAbout, renderGuide } from './about.js';
import { renderNewRun } from './newrun.js';
import { renderDistil } from './distil.js';
import { renderModels } from './models.js';
import { renderWallpapers, closeWallpaperLarge } from './wallpapers.js';
import { modelInfo, isLocalOnly } from './cost.js';
import { api } from './api.js';
import { setTitles } from './ui.js';
import { closeViewer } from './viewer.js';
import './tooltip.js';   // every title shows as one tooltip, not the browser's
import './job.js';   // picks up a run that may already be going
import './backup.js';   // the chip that says style changes can't reach their backup
import './e2e.js';   // the chip that says the regression check found a break

const view = document.getElementById('view');

function parseHash() {
  const [path, query = ''] = location.hash.slice(1).split('?');
  const parts = path.split('/').filter(Boolean).map(decodeURIComponent);
  return { parts, query: new URLSearchParams(query) };
}

const navMore = document.getElementById('nav-more');
wireMenu(navMore, document.getElementById('nav-more-list'));

async function route() {
  if (/^#\/taste(?=[/?]|$)/.test(location.hash)) history.replaceState(null, '', location.hash.replace('#/taste', '#/styles'));   // the Taste page is gone: its links open the style
  await api('titles').then((d) => setTitles(d.titles || {})).catch(() => {});   // batch titles first: every page names batches by them
  const { parts, query } = parseHash();
  const pages = { overview: 'overview', b: 'batch', gallery: 'gallery', wallpapers: 'wallpapers', styles: 'styles', models: 'models', about: 'about', guide: 'guide', new: 'new', distil: 'overview', suggestions: 'overview' };
  const page = pages[parts[0]] || 'batches';
  const here = page === 'batch' ? 'batches' : page;   // a batch lives under Batches
  document.body.dataset.page = page;   // the run strip hides on the Batches list (app.css)
  for (const a of document.querySelectorAll('[data-nav]')) {
    a.toggleAttribute('aria-current', a.dataset.nav === here);
  }
  navMore.toggleAttribute('data-here', !!document.querySelector('#nav-more-list [aria-current]:not(.nav-narrow)'));   // the page on screen is under More
  document.getElementById('nav-here-name').textContent = document.querySelector(`#nav-more-list [data-nav="${here}"]`)?.textContent || 'Menu';   // the phone's menu button names the page
  if (page !== 'batch' && closeViewer({ refocus: false })) window.scrollTo(0, 0);   // left the large view for another page
  if (page !== 'gallery') closeGalleryLarge();
  if (page !== 'wallpapers') closeWallpaperLarge();
  if (page === 'batch' && parts[1]) return renderBatch(view, parts[1], query.get('show'), parts[2], query.get('at'));
  if (parts[0] === 'distil' || parts[0] === 'suggestions') return renderDistil(view);   // under Overview in the header
  if (page === 'overview') return renderOverview(view);
  if (page === 'gallery') return renderGallery(view, query, parts[1] && parts[2] ? `${parts[1]}/${parts[2]}` : '');
  if (page === 'styles') return renderStyles(view, parts[1]);
  if (page === 'wallpapers') return renderWallpapers(view, parts[1]);
  if (page === 'models') return renderModels(view, parts[1]);
  if (page === 'about') return renderAbout(view, parts[1]);
  if (page === 'guide') return renderGuide(view, parts[1]);
  if (page === 'new') return renderNewRun(view, query);
  await renderBatches(view);
}

// The header chip says when Local only is on (25 Nov 2026): no ChatGPT tokens, only the models on this laptop.
const chip = document.getElementById('local-chip');
const drawChip = () => { chip.hidden = !isLocalOnly(); };
document.addEventListener('taste-local-only', drawChip);
drawChip();
modelInfo().then(drawChip).catch(() => {});

window.addEventListener('hashchange', route);
// A menu link to the page already on screen changes no address, so nothing was read again and the page looked
// cached until Ctrl+F5 (15 Dec 2026): read it again instead.
document.addEventListener('click', (e) => {
  const a = e.target.closest?.('.topbar a[href^="#/"]');
  if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;
  const same = a.getAttribute('href') === location.hash;
  const large = a.closest('dialog.viewer[open]');
  if (large) {   // a header link inside the large view leaves it for that page
    if (same) { e.preventDefault(); closeLarge(large); route(); }
    else window.addEventListener('hashchange', () => { if (large.open) closeLarge(large); }, { once: true });   // after the router
  } else if (same && a.matches('[data-nav]')) { e.preventDefault(); route(); }
});

// The header rides along in the large view (17 Dec 2026): it covered the whole window, so the only way out was
// its Back. The same element moves to the top of the open large view and back to the page when it closes, so
// the chips stay live. The Gallery's view rebuilds its content on every image, hence the watch on its children.
const header = document.querySelector('.topbar');
new ResizeObserver(() => document.documentElement.style.setProperty('--topbar-h', `${header.offsetHeight}px`)).observe(header);   // a run's status adds a row; sticky parts sit under it
const closeLarge = (d) => (d.classList.contains('glarge') ? d.close() : closeViewer({ refocus: false }));
let largeViews = [];   // open large views, newest last (the Gallery's can open over a batch's)
new MutationObserver(() => {
  largeViews = largeViews.filter((d) => d.open);
  for (const d of document.querySelectorAll('dialog.viewer[open]')) if (!largeViews.includes(d)) largeViews.push(d);
  const top = largeViews.at(-1);
  if (top ? top.firstElementChild !== header : header.parentNode !== document.body) (top || document.body).prepend(header);
}).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['open'] });
route();
