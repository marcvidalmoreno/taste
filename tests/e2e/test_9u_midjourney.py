"""Copy for Midjourney, Short and Long, beside Copy prompt in both large views (31 Dec 2026, scripts/midjourney.py)."""
import importlib.util
import sys

import pytest

from conftest import B1, COPY, URL, api, assert_no_bad_text, go

STYLE = ('Quiet drawings of open land. Light: low sun. Composition: a wide view. Medium: ink on paper. Mood: calm. Detail: fine lines. '
         'Palette: #101010, #d02020. Lean towards: Keep the lines thin.; Every person has exactly two arms. '
         'Avoid: photorealism; heavy outlines and large planets; revealing clothes; a very long thing nobody can exclude; neon. '
         'No text, no logos, no watermark.')
NOTES = f'Style notes (follow them where the change leaves room): {STYLE}'


@pytest.fixture()
def convert(monkeypatch):
    monkeypatch.syspath_prepend(str(COPY / 'scripts'))
    sys.modules.pop('midjourney', None)
    import midjourney
    return midjourney.convert


def test_long_keeps_the_whole_look_and_short_only_the_main_parts(convert):
    prompt = f'Wide 16:9 desktop wallpaper. Subject: a fox on a hill.. {STYLE}'
    tail = ' --no text, logos, watermark, photorealism, heavy outlines, large planets, neon --ar 16:9'
    assert convert(prompt, 1672, 941) == ('A fox on a hill. Quiet drawings of open land. Ink on paper. Low sun. A wide view. Calm. Fine lines. '
                                          'Colour palette of near-black, red. Keep the lines thin.' + tail)
    assert convert(prompt, 1672, 941, short=True) == ('A fox on a hill. Ink on paper. Low sun. A wide view. Calm. '
                                                      'Colour palette of near-black, red.' + tail)
    assert convert(prompt, 1024, 1024).endswith('--ar 1:1') and convert(prompt, 1122, 1402).endswith('--ar 4:5')


def test_a_remix_says_its_change_and_never_mentions_the_seed(convert):
    out = convert(f'Wide 16:9 desktop wallpaper. Keep everything else of the seed as it is; change only the composition to a high '
                  f'viewpoint. In every image, and above the style notes: more fog. {NOTES}', 1672, 941, 'a fox on a hill')
    assert out.startswith('A fox on a hill. ') and 'A high viewpoint.' in out and 'More fog.' in out
    assert 'A wide view' not in out and 'seed' not in out and 'style notes' not in out.lower()
    out = convert(f'Wide 16:9 desktop wallpaper. Subject: a fox. {STYLE} Keep everything else of the original prompt as it is; '
                  f'change only the subject to: a heron. {NOTES}', 1672, 941)
    assert out.startswith('A heron. ') and 'fox' not in out and out.count('Ink on paper.') == 1, out


def test_a_long_prompt_is_cut_at_a_sentence_to_what_midjourney_takes(convert):
    lean = '; '.join(f'Detail number {i} of the drawing stays small.' for i in range(200))
    out = convert(f'Subject: a fox. {STYLE.replace("Keep the lines thin.", lean)}', 1672, 941)
    assert len(out) <= 4096 and out.startswith('A fox. ') and 'stays small. --no ' in out and out.endswith('--ar 16:9')


def test_the_scene_comes_from_the_image_it_started_from(monkeypatch):
    monkeypatch.syspath_prepend(str(COPY / 'scripts'))
    monkeypatch.setattr('sys.argv', ['app.py', '--dry-run'])
    spec = importlib.util.spec_from_file_location('app_midjourney_test', COPY / 'scripts' / 'app.py')
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    rows = {'first': {'1': {'prompt': f'Subject: a fox on a hill. {STYLE}'}},
            'second': {'1-light': {'prompt': f'Keep everything else of the seed as it is; change only the light. {NOTES}'}}}
    monkeypatch.setattr(app, 'is_batch', lambda b: b in rows)
    monkeypatch.setattr(app, 'batch_runs', lambda b: rows.get(b, {}))
    monkeypatch.setattr(app, 'batch_images', lambda b: [{'name': n, 'file': f'{n}.png', 'width': '1024', 'height': '1024', **r} for n, r in rows[b].items()])
    monkeypatch.setattr(app, 'lineage', lambda: {'second': {'batch': 'first', 'file': '1.png'}})
    r = app.Handler.get_midjourney(None, 'second', '1-light')
    assert r['short'].startswith('A fox on a hill. ') and r['long'].startswith('A fox on a hill. ')


@pytest.mark.parametrize('where', ['batch', 'gallery'])
def test_copy_for_midjourney_in_both_large_views(page, watch, where):
    page.context.grant_permissions(['clipboard-read', 'clipboard-write'])
    copied = lambda: page.evaluate('navigator.clipboard.readText()')  # noqa: E731
    if where == 'batch':
        go(page, f'/b/{B1}/quiet-meadow-1', wait='dialog[open] .mj-row')
    else:
        go(page, '/gallery', wait='.jgrid .jtile')
        page.click(f'.jtile[data-key="{B1}/quiet-meadow-1"]')
        page.wait_for_selector('dialog[open] .mj-row')
    page.evaluate('window.open = (url) => { window.opened = url; return null; }')   # never leaves this laptop
    want = api(page, f'midjourney/{B1}/quiet-meadow-1')
    for kind in ('Short', 'Long'):
        page.click(f'dialog[open] .mj-row button:has-text("{kind}")')
        page.wait_for_selector(f'.toast:has-text("{kind} prompt for Midjourney copied")')
        assert copied() == want[kind.lower()] and copied().endswith('--no text, logos, watermark --ar 16:9'), copied()
    page.locator('.toast button:has-text("Open Midjourney")').last.click()
    assert page.evaluate('window.opened') == 'https://www.midjourney.com/imagine'
    page.click('dialog[open] .prompt-head button:has-text("Copy prompt")')
    page.wait_for_selector('.toast:has-text("Prompt copied")')
    assert copied() == 'Fake prompt 1 for quiet-meadow.'
    for width in (1280, 390):
        page.set_viewport_size({'width': width, 'height': 800})
        assert page.locator('dialog[open] .panel').evaluate('e => e.scrollWidth - e.clientWidth') <= 1, width
    assert page.request.get(f'{URL}/api/midjourney/{B1}/never-was').status == 404
    assert_no_bad_text(page, 'large view')
    watch.assert_clean('copy for Midjourney')
