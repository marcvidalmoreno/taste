"""Adjust (31 Dec 2026): sliders in both large views, without AI. A new image is saved; the original file never changes."""
import csv, json, shutil

import pytest
from PIL import Image, ImageChops, ImageStat

from conftest import B1, BASE, COPY, api, go, ratings_rows

NAME = 'quiet-meadow-3'   # not rated in the fake data
LARGE = {'batch': f'/b/{B1}/{NAME}', 'gallery': f'/gallery/{B1}/{NAME}'}
RECT = """() => { const i = document.querySelector('dialog[open] .canvas img'), r = i.getBoundingClientRect(), k = Math.min(r.width / i.naturalWidth, r.height / i.naturalHeight);
  return [r.x + (r.width - i.naturalWidth * k) / 2, r.y + (r.height - i.naturalHeight * k) / 2, i.naturalWidth * k, i.naturalHeight * k]; }"""


def open_adjust(page, address):
    go(page, address, wait='dialog[open] .adjust-btn')
    page.wait_for_function("() => document.querySelector('dialog[open] .canvas img').naturalWidth > 0")
    page.click('dialog[open] .adjust-btn')
    page.wait_for_selector('.adj-view canvas')
    page.wait_for_selector('.adj-five button:nth-child(2)')


def slide(page, key, value):
    page.eval_on_selector(f'.adj-slider[data-key={key}] input', "(i, v) => { i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); }", value)


count = lambda page: page.inner_text('.adj-count')  # noqa: E731
changed = lambda page: page.eval_on_selector_all('.adj-slider.changed', 'e => e.map(x => x.dataset.key)')  # noqa: E731


@pytest.fixture
def clean_up():
    """Images a test saved leave the copy again: other tests count batches."""
    before = {p.name for p in BASE.iterdir()}
    log = (BASE / 'runs.csv').read_bytes()
    yield
    for p in BASE.iterdir():
        if p.name not in before and p.name.endswith('-adjusted'):
            shutil.rmtree(p)
    (BASE / 'runs.csv').write_bytes(log)


@pytest.mark.parametrize('view', LARGE)
def test_adjust_controls_reset_cancel_undo_and_esc(page, watch, view):
    page.set_viewport_size({'width': 1440, 'height': 900})
    go(page, LARGE[view], wait='dialog[open] .adjust-btn')
    page.wait_for_function("() => document.querySelector('dialog[open] .canvas img').naturalWidth > 0")
    before = page.evaluate(RECT)
    open_adjust(page, LARGE[view])
    assert page.evaluate('document.activeElement.textContent') == 'Adjust', 'focus on the heading'
    assert page.evaluate(RECT) == before, 'the picture moved'
    drawn = page.eval_on_selector('.adj-view canvas', 'e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }')
    assert all(abs(a - b) <= 1 for a, b in zip(before, drawn)), (before, drawn)
    mid = page.eval_on_selector('.adj-controls', 'e => [e.scrollHeight, e.clientHeight]')
    assert mid[0] <= mid[1], f'the controls do not fit at 1440 x 900: {mid}'
    small = page.eval_on_selector_all('.adjust-panel :is(button, input)', 'e => e.filter(x => x.checkVisibility() && x.getBoundingClientRect().height < 44).map(x => x.textContent || x.ariaLabel)')
    assert not small, f'lower than 44 px: {small}'
    assert count(page) == '0 changes' and page.is_disabled('.adjust-panel header .adj-btn:last-child')
    slide(page, 'contrast', 20)
    slide(page, 'shadows', -10)
    assert count(page) == '2 changes' and changed(page) == ['contrast', 'shadows']
    assert page.inner_text('.adj-slider[data-key=shadows] .adj-num b') == '−10'
    page.click('.adj-slider[data-key=shadows] .adj-num')   # Reset one
    assert changed(page) == ['contrast'] and page.evaluate("document.activeElement.ariaLabel") == 'Shadows'
    page.click('.adjust-panel header .adj-btn:last-child')   # Reset all
    assert count(page) == '0 changes' and not changed(page)
    slide(page, 'warmth', 15)
    page.keyboard.press('Escape')   # Esc is Cancel, not the way out of the large view
    page.wait_for_selector('.adjust-panel', state='detached')
    assert page.is_visible('dialog[open] .mark-btn') and 'adjust-btn' in page.evaluate('document.activeElement.className')
    page.click('.toast:has-text("Changes dropped.") button:has-text("Undo")')
    page.wait_for_selector('.adj-view canvas')
    assert changed(page) == ['warmth'] and count(page) == '1 change'
    page.click('.adjust-panel header .adj-btn:last-child')
    page.click('.adjust-panel footer .adj-btn:first-child')   # Cancel, nothing changed: no message
    page.wait_for_selector('.adjust-panel', state='detached')
    assert page.locator('.toast').count() == 0
    watch.assert_clean('adjust')


@pytest.mark.parametrize('view', LARGE)
def test_adjust_keys_never_mark_or_change_the_picture(page, watch, view):
    marks = ratings_rows()
    open_adjust(page, LARGE[view])
    at = page.evaluate('location.hash')
    src = page.get_attribute('dialog[open] .canvas img', 'src')
    page.focus('.adj-slider[data-key=contrast] input')
    for k in ('ArrowRight', 'ArrowRight', 'd', 'u', 'Delete', 'p', '1', 'r', 'e', 'c', 'f', 's', 'ArrowRight'):
        page.keyboard.press(k)
    assert page.input_value('.adj-slider[data-key=contrast] input') == '3'
    page.focus('.adj-divider')
    for k in ('d', 'ArrowRight', 'End', 'Backspace', 'Delete'):
        page.keyboard.press(k)
    page.focus('.adj-split')
    page.keyboard.press('ArrowRight')
    assert page.input_value('.adj-split') == '50.5'
    page.click('dialog[open] .adj-line', position={'x': 0, 'y': 5}, force=True)   # a click on the picture moves the divider, no zoom
    assert page.evaluate("document.querySelector('dialog[open] .canvas').className") == 'canvas fit'
    assert page.evaluate('location.hash') == at and page.get_attribute('dialog[open] .canvas img', 'src') == src
    assert page.locator('dialog[open]').count() == 1 and ratings_rows() == marks
    page.keyboard.press('Escape')
    page.wait_for_selector('.adjust-panel', state='detached')
    page.keyboard.press('ArrowLeft')   # and the keys are back
    page.wait_for_function('(h) => location.hash !== h', arg=at)
    watch.assert_clean('adjust keys')


def test_adjust_palettes_stay_the_same_five_and_the_list_closes_first(page, watch):
    open_adjust(page, LARGE['batch'])
    five = page.eval_on_selector_all('.adj-five button', 'e => e.map(x => x.title)')
    assert five and 'Quiet meadow' not in five and 'Old test style' not in five, five   # not its own, none that is off
    assert page.is_disabled('.adj-slider[data-key=strength] input')
    page.click('.adj-more')
    assert page.evaluate('document.activeElement.textContent') == 'Close'
    page.click('.adj-all button:has-text("Quiet meadow")')   # its own style is in the list only
    assert page.is_visible('.adj-list')
    page.keyboard.press('Escape')
    assert page.is_hidden('.adj-list') and page.evaluate("document.activeElement.className").startswith('adj-btn adj-more')
    assert page.inner_text('.adj-more') == 'More: Quiet meadow…' and count(page) == '1 change'
    assert page.is_enabled('.adj-slider[data-key=strength] input')
    page.click('.adj-small button:has-text("Original")')
    page.keyboard.press('Escape')
    page.wait_for_selector('.adjust-panel', state='detached')
    open_adjust(page, LARGE['gallery'])
    assert page.eval_on_selector_all('.adj-five button', 'e => e.map(x => x.title)') == five
    watch.assert_clean('adjust palettes')


@pytest.mark.parametrize('view', LARGE)
def test_adjust_saves_a_new_image_and_leaves_the_original(page, watch, clean_up, view):
    file = BASE / B1 / f'{NAME}.png'
    original = file.read_bytes()
    open_adjust(page, LARGE[view])
    page.click('.adj-small button:has-text("Warm")')
    slide(page, 'strength', 80)
    slide(page, 'brightness', 12)
    page.click('.adj-shapes button:has-text("1:1")')
    page.click('text=Mirror')
    page.click('.adj-divider')   # the edited picture alone, to compare it with the file
    page.wait_for_timeout(300)
    x, y, w, h = (round(v) for v in page.eval_on_selector('.adj-crop', 'e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }'))
    shot = COPY / 'adjust-preview.png'
    page.screenshot(path=shot)
    at = page.evaluate('location.hash')
    with page.expect_response(lambda r: r.url.endswith('/api/adjust')) as got:
        page.click('.adj-save')
    res = got.value.json()
    page.wait_for_selector('.adjust-panel', state='detached')
    assert page.evaluate('location.hash') == at, 'stays on the original'
    assert file.read_bytes() == original
    with Image.open(BASE / res['batch'] / res['file']) as im:
        saved = im.convert('RGB')
    assert saved.size == (180, 180)   # the picture is 320 x 180
    cut = 12
    inner = (cut, cut, w - cut, h - 60)   # without the badge row at the bottom
    seen = Image.open(shot).convert('RGB').crop((x, y, x + w, y + h)).crop(inner)
    diff = ImageStat.Stat(ImageChops.difference(seen, saved.resize((w, h), Image.BILINEAR).crop(inner))).mean
    assert max(diff) < 3, f'the file does not look like the preview: {diff}'
    rec = json.loads((BASE / res['batch'] / 'run.json').read_text(encoding='utf-8'))
    assert rec['kind'] == 'adjust' and rec['source'] == {'batch': B1, 'file': f'{NAME}.png'}
    assert (rec['settings']['palette'], rec['settings']['strength'], rec['settings']['brightness'], rec['settings']['shape'], rec['settings']['mirror']) == ('Warm', 80, 12, '1:1', True)
    row = [r for r in csv.DictReader(open(BASE / 'runs.csv', encoding='utf-8')) if r['batch'] == res['batch']]
    assert len(row) == 1 and (row[0]['style'], row[0]['route'], row[0]['seed']) == ('quiet-meadow', 'own', f'{NAME}.png')
    page.click('.toast a:has-text("Saved as a new image")')
    page.wait_for_function('(b) => location.hash.includes(b)', arg=res['batch'])
    page.wait_for_selector('dialog[open] .lineage-list li:nth-child(2)')
    steps = page.inner_text('dialog[open] .lineage-list')
    assert 'Adjusted' in steps and 'This image' in steps, steps
    assert page.locator('dialog.viewer[open]').count() == 1
    im = api(page, f'batch/{res["batch"]}')['items'][0]
    assert im['style'] == 'quiet-meadow' and not im['draft'] and not im['kept'] and not im['published'] and not im['model']
    watch.assert_clean('adjust save')


def test_adjust_keeps_the_settings_when_saving_fails_and_undo_finds_the_way_back(page, watch):
    open_adjust(page, LARGE['batch'])
    slide(page, 'grain', 30)
    page.route('**/api/adjust', lambda r: r.fulfill(status=503, json={'error': 'the image could not be written: try again in a moment'}))
    page.click('.adj-save')
    page.wait_for_selector('.toast.error')
    assert changed(page) == ['grain'] and 'still here' in page.inner_text('.adj-status') and page.is_enabled('.adj-save')
    page.unroute('**/api/adjust')
    page.click('dialog[open] .topbar a[data-nav=styles]:visible')   # away to another page with changes
    page.wait_for_selector('.style-list')
    assert page.locator('dialog[open]').count() == 0
    page.click('.toast:has-text("Changes dropped.") button:has-text("Undo")')
    page.wait_for_selector('.adj-view canvas')
    assert changed(page) == ['grain'] and f'{B1}/{NAME}' in page.evaluate('location.hash')
    watch.problems = [p for p in watch.problems if '503' not in p]
    watch.assert_clean('adjust save fails')


@pytest.mark.parametrize('width,height', [(1280, 600), (768, 1024), (390, 844)])
def test_adjust_fits_low_and_narrow_windows(page, watch, width, height):
    page.set_viewport_size({'width': width, 'height': height})
    open_adjust(page, LARGE['batch'])
    assert page.evaluate("() => { const p = document.querySelector('.adjust-panel'); return p.scrollWidth - p.clientWidth + document.documentElement.scrollWidth - document.documentElement.clientWidth; }") <= 0
    foot = page.locator('.adj-save').bounding_box()
    assert foot['y'] + foot['height'] <= height, 'Save is off the screen'
    page.locator('.adj-slider[data-key=vignette] input').scroll_into_view_if_needed()
    assert page.locator('.adj-slider[data-key=vignette] input').bounding_box()['y'] < foot['y']
    watch.assert_clean(f'adjust at {width}')


def test_adjust_palette_shader_matches_the_approved_colours(page, watch):
    """The graphics card and the approved maths (tests/fixtures/palette_reference.js) give the same picture, to 2 levels in 255."""
    go(page, '/guide')
    code = (COPY / 'tests' / 'fixtures' / 'palette_reference.js').read_text(encoding='utf-8')
    worst = page.evaluate("""async (code) => {
      const { analyse, engine } = await import('/js/adjust-image.js'), { recolour } = await import(URL.createObjectURL(new Blob([code], { type: 'text/javascript' })));
      const w = 160, h = 90, data = new Uint8ClampedArray(w * h * 4);
      for (let i = 0; i < w * h; i++) { const x = i % w, y = Math.floor(i / w); data.set([x * 1.6, y * 2.8, (x * y * 7) % 256, 255], i * 4); }
      const look = analyse(data), eng = engine(document.createElement('canvas'), { data, width: w, height: h }, look);
      const zero = { brightness: 0, contrast: 0, highlights: 0, shadows: 0, warmth: 0, saturation: 0, sharp: 0, grain: 0, vignette: 0, straighten: 0, mirror: false, colours: null, mode: 'apart', strength: 100, shape: 0 };
      const off = (a, b) => a.reduce((m, v, i) => Math.max(m, Math.abs(v - b[i])), 0), out = { untouched: off(eng.file(zero).data, data) };
      for (const mode of ['mood', 'apart']) for (const colours of [['#1b1220', '#5a2433', '#b5472f', '#e79a4a', '#f6e3b8'], ['#2b3a2f', '#6b8f5e', '#c9d8a6'], ['#777777']])
        out[mode + colours.length] = off(eng.file({ ...zero, mode, colours, strength: 80 }).data, recolour(new Uint8ClampedArray(data), look, colours, mode, .8));
      eng.stop();
      return out;
    }""", code)
    assert worst['untouched'] == 0 and max(worst.values()) <= 2, worst
    watch.assert_clean('adjust shader')
