// The head of the prompt box in both large views: Copy prompt, and Copy for Midjourney, Short or Long (31 Dec 2026).
// The server rewrites the prompt (scripts/midjourney.py): no AI, no cost. Midjourney has no link that fills in a
// prompt, so the message offers to open it and Marc pastes.
import { api } from './api.js';
import { h, toast, showError } from './ui.js';

const SITE = 'https://www.midjourney.com/imagine';
const KINDS = [['short', 'Short', 'Scene, medium, light, framing, mood and colours: Midjourney gets more room'],
  ['long', 'Long', 'The scene and every style note: closer to this image']];

export function promptHead(im, batch) {
  return [
    h('div', { class: 'prompt-head' }, h('span', {}, 'Prompt'),
      im.prompt && h('button', { type: 'button', class: 'ghost small', onClick: () => copyPrompt(im.prompt) }, 'Copy prompt')),
    im.prompt && h('div', { class: 'prompt-head mj-row', role: 'group', 'aria-label': 'Copy for Midjourney' },
      h('span', {}, 'Copy for Midjourney'),
      h('span', { class: 'mj-kinds' }, KINDS.map(([kind, label, title]) =>
        h('button', { type: 'button', class: 'ghost small', title, onClick: (e) => copyFor(im, batch, kind, label, e.currentTarget) }, label)))),
  ].filter(Boolean);
}

async function copyPrompt(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast('Prompt copied', { timeout: 2000 });
  } catch (err) { showError(err); }
}

async function copyFor(im, batch, kind, label, btn) {
  btn.setAttribute('aria-busy', 'true');
  try {
    const r = await api(`midjourney/${encodeURIComponent(batch)}/${encodeURIComponent(im.name)}`);
    await navigator.clipboard.writeText(r[kind]);
    toast(`${label} prompt for Midjourney copied`, { timeout: 8000, action: 'Open Midjourney',
      onAction: () => window.open(SITE, '_blank', 'noopener') });
  } catch (err) { showError(err); } finally { btn.removeAttribute('aria-busy'); }
}
