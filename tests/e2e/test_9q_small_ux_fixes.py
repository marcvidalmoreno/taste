"""31 Dec 2026, nine small findings of the UX review (ux-audit/findings.json F-007, F-008, F-010 to F-016), and the
500 that "More like this" gave when an image was removed while it was measured."""
import re
import types
from pathlib import Path

from conftest import B1, BASE, COPY, URL, api, go, post

CONTRAST = """sel => {
  const rgb = s => (s.match(/[\\d.]+/g) || []).map(Number);
  const over = (a, b) => { const k = a[3] ?? 1; return [0, 1, 2].map(i => a[i] * k + b[i] * (1 - k)); };
  const lum = c => { const [r, g, b] = c.map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
  return [...document.querySelectorAll(sel)].filter(e => e.checkVisibility() && !e.disabled).map(e => {
    let alpha = 1, layers = [];
    for (let n = e; n; n = n.parentElement) { const s = getComputedStyle(n); alpha *= +s.opacity; layers.push(rgb(s.backgroundColor)); }
    const bg = layers.reverse().reduce((b, l) => l.length ? over(l, b) : b, [22, 22, 22]);
    const c = rgb(getComputedStyle(e).color), fg = over([...c.slice(0, 3), (c[3] ?? 1) * alpha], bg);
    const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x);
    return [e.textContent.trim().slice(0, 20), +((a + .05) / (b + .05)).toFixed(2)];
  }); }"""


def new_style(page, files):
    go(page, '/styles')
    page.click('button:has-text("New style from images")')
    page.wait_for_selector('dialog[open] .drop-zone')
    page.set_input_files('dialog[open] .drop-zone input[type=file]', files)
    page.wait_for_selector('dialog[open] .ref-tile')


def picture(folder, name, size):
    from PIL import Image
    Image.new('RGB', size, (90, 120, 160)).save(folder / name)
    return str(folder / name)


def test_more_like_this_leaves_out_an_image_removed_meanwhile(monkeypatch):
    """The list is read, then an image goes to the Recycle Bin: its thumbnail can't be read. Left out, not a 500."""
    import importlib.util
    monkeypatch.syspath_prepend(str(COPY / 'scripts'))
    monkeypatch.setattr('sys.argv', ['app.py', '--dry-run'])
    spec = importlib.util.spec_from_file_location('app_similar_test', COPY / 'scripts' / 'app.py')
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    names = app.image_names(B1)
    item = lambda n: {'batch': B1, 'name': n, 'file': f'{n}.png', 'mtime': 1, 'style': ''}  # noqa: E731
    page = types.SimpleNamespace(gallery_images=lambda: [item(n) for n in names] + [item('gone-meanwhile')])
    measured = []
    monkeypatch.setitem(__import__('sys').modules, 'similar', types.SimpleNamespace(
        update_index=lambda cache, items: measured.extend(k for k, _, _ in items) or {}, nearest=lambda *a: []))
    assert app.Handler.get_similar(page, B1, names[0]) == {'items': []}
    assert f'{B1}/{names[0]}' in measured and f'{B1}/gone-meanwhile' not in measured


def test_asking_about_an_image_just_removed_is_not_an_error(page, watch):
    """Remove takes the image while the large view still asks about it: 'gone', no error; after Undo it answers again."""
    import shutil
    name = 'quiet-meadow-92'
    mine = BASE / B1 / f'{name}.png'
    shutil.copy(BASE / B1 / 'quiet-meadow-4.png', mine)
    try:
        status, res = post(page, 'remove', {'batch': B1, 'name': name})
        assert status == 200, res
        assert api(page, f'similar/{B1}/{name}') == api(page, f'history/{B1}/{name}') == {'gone': True}
        assert page.request.get(f'{URL}/api/similar/{B1}/never-was').status == 404
        post(page, 'remove/undo', {'id': res['id']})
        assert api(page, f'similar/{B1}/{name}')['items'] and api(page, f'history/{B1}/{name}')['steps']
    finally:
        mine.unlink(missing_ok=True)


def test_tiles_are_named_by_what_they_show(page, watch):
    """F-007: a tile's name holds the words on screen, in their order (voice control: "click Quiet meadow")."""
    go(page, f'/b/{B1}', wait='.tile')
    tile = page.locator('.tile').first
    assert tile.get_attribute('aria-label') is None
    seen = ' '.join(page.locator('.tile').first.locator('.caption > :not(.sr-only)').all_inner_texts())
    assert seen in tile.aria_snapshot(), (seen, tile.aria_snapshot())
    go(page, '/gallery', wait='.jtile')
    bad = page.eval_on_selector_all('.jtile', """els => els.map(e => [e.ariaLabel, [...e.querySelectorAll('.img-badges > *')]
      .map(x => x.textContent).filter(t => t !== '◉').join(' ')]).filter(([name, seen]) => !name.startsWith(seen))""")
    assert not bad, bad[:3]
    watch.assert_clean('tile names')


def test_empty_field_is_marked_and_the_reason_stays_in_view(page, watch, tmp_path):
    """F-008: "Needed" on each empty field, and the footer (reason and Create) in view wherever the dialog is scrolled."""
    new_style(page, [picture(tmp_path, 'a.png', (640, 480))])
    page.click('dialog[open] footer button:not(.secondary)')
    page.wait_for_selector('#ns-final-name')
    assert page.locator('dialog[open] .needed').count() == 0
    page.fill('#ns-description', '')
    page.fill('#ns-final-name', ' ')
    for sel in ('#ns-description', '#ns-final-name'):
        assert page.get_attribute(sel, 'aria-invalid') == 'true'
    marked = page.eval_on_selector_all('dialog[open] label:has(.needed)', 'els => els.map(e => e.htmlFor)')
    assert marked == ['ns-final-name', 'ns-description'], marked
    for size in ({'width': 1280, 'height': 800}, {'width': 390, 'height': 700}):
        page.set_viewport_size(size)
        for top in (0, 300, 99999):
            page.evaluate("t => { document.querySelector('dialog[open] > article').scrollTop = t; }", top)
            box = page.evaluate("""() => { const f = document.querySelector('dialog[open] footer').getBoundingClientRect(), a = document.querySelector('dialog[open] > article').getBoundingClientRect();
              return [f.top >= a.top, Math.abs(a.bottom - f.bottom)]; }""")
            assert box[0] and box[1] <= 2, f'footer off the bottom edge at {size}, scrolled {top}: {box}'
        assert 'Needs a name, a description' in page.inner_text('dialog[open] footer')
    page.fill('#ns-description', 'Dusk')
    page.fill('#ns-final-name', 'Marks test')
    assert page.locator('dialog[open] .needed').count() == 0 and page.get_attribute('#ns-description', 'aria-invalid') is None
    assert page.locator('dialog[open] footer button:has-text("Create style")').is_enabled()
    page.keyboard.press('Escape')
    watch.assert_clean('needed fields')


def test_batches_that_do_not_load_offer_try_again(page, watch):
    """F-010: a heading, that nothing is lost, and Try again, which loads the list; no toast as well."""
    watch.strict = False
    page.route('**/api/batches', lambda r: r.fulfill(status=500, json={'error': 'server error'}))
    go(page, '/', wait='.load-again')
    assert page.inner_text('#view h1') == 'Batches'
    assert 'safe on this laptop' in page.inner_text('#view') and 'server error' not in page.inner_text('body')
    assert page.locator('.toast').count() == 0
    page.click('.load-again')
    page.wait_for_function("() => document.activeElement?.classList.contains('load-again')")   # still down: focus stays on the way on
    page.unroute('**/api/batches')
    page.click('.load-again')
    page.wait_for_selector('.batch-row')
    assert page.locator('.load-again').count() == 0
    watch.problems = [p for p in watch.problems if 'api/batches' not in p]
    watch.assert_clean('batches retry')


def test_quiet_text_still_reads(page, watch):
    """F-011: 4.5:1 or more on archived styles, filter counts, segment counts and the large view's arrows."""
    go(page, '/styles', wait='.style-row')
    page.evaluate("() => { document.querySelector('.archived-box').open = true; }")
    page.wait_for_selector('.style-row.is-off')
    found = page.evaluate(CONTRAST, '.style-row :is(.style-name, .cell, .cell .muted, .rate)')
    go(page, f'/b/{B1}', wait='.filters .n')
    found += page.evaluate(CONTRAST, '.filters .n')
    page.evaluate("() => document.querySelectorAll('.tile-marks .mark-btn').forEach((b) => b.setAttribute('aria-pressed', 'true'))")
    page.wait_for_timeout(400)   # the colour eases in
    found += page.evaluate(CONTRAST, '.tile-marks .mark-btn kbd')
    go(page, '/new', wait='.rseg-btn small')
    found += page.evaluate(CONTRAST, '.rseg-btn small, .style-chip small')
    go(page, '/gallery', wait='.jtile')
    found += page.evaluate(CONTRAST, '.rseg-btn small, .tag small, .style-chip small')
    go(page, f'/b/{B1}/quiet-meadow-2', wait='dialog[open] .nav')
    found += page.evaluate(CONTRAST, 'dialog[open] .nav')
    assert len(found) > 10
    assert not [x for x in found if x[1] < 4.5], [x for x in found if x[1] < 4.5]
    watch.assert_clean('contrast')


def test_small_and_wide_references_say_so_and_left_out_files_are_named(page, watch, tmp_path):
    """F-012 and F-013."""
    new_style(page, [picture(tmp_path, 'tiny.png', (8, 8)), picture(tmp_path, 'strip.png', (4000, 200)), picture(tmp_path, 'fine.png', (640, 480))])
    page.wait_for_function("() => document.querySelectorAll('dialog[open] .ref-tile').length === 3")
    notes = page.eval_on_selector_all('dialog[open] .ref-tile', "els => els.map(e => e.querySelector('.ref-note')?.textContent || '')")
    assert 'Very small (8 × 8 px)' in notes[0] and 'Very wide (4000 × 200 px)' in notes[1] and notes[2] == '', notes
    page.click('dialog[open] .ref-remove >> nth=0')   # the notes follow their pictures
    notes = page.eval_on_selector_all('dialog[open] .ref-tile', "els => els.map(e => e.querySelector('.ref-note')?.textContent || '')")
    assert 'Very wide' in notes[0] and notes[1] == '', notes
    page.set_input_files('dialog[open] .drop-zone input[type=file]', [picture(tmp_path, f'more-{i}.png', (300, 300)) for i in range(8)])
    page.wait_for_function("() => document.querySelectorAll('dialog[open] .ref-tile').length === 8")
    assert '8 images at most: added the first 6, left out more-6.png and more-7.png.' in page.inner_text('#toasts')
    page.keyboard.press('Escape')
    watch.assert_clean('reference notes')


def test_no_paths_or_tool_words_in_new_run(page, watch):
    """F-014: New run says where images show and what is known, without folders or notes meant for a tool."""
    go(page, '/new', wait='.newrun-summary .cost')
    text = page.inner_text('#view')
    assert not re.search(r'generated/codex|~/|sessions|report usage', text), text[-600:]
    assert 'The images show up in Batches' in text and 'Allowance not known right now' in text
    page.click('.allowance-unknown summary')
    assert 'its usage' in page.inner_text('.allowance-unknown')
    assert '~' not in (api(page, 'allowance')['unknown_reason'] or '')
    watch.assert_clean('new run words')


def test_names_and_roles_go_together(page, watch, tmp_path):
    """F-015: no name on an element without a role, and no button that claims to be a list item."""
    wrong = """() => [...document.querySelectorAll('div[aria-label]:not([role]), span[aria-label]:not([role]), button[role=listitem]')].map(e => e.outerHTML.slice(0, 120))"""
    new_style(page, [picture(tmp_path, 'a.png', (640, 480))])
    page.click('dialog[open] footer button:not(.secondary)')
    page.wait_for_selector('.ref-strip[role=group]')
    assert not page.evaluate(wrong)
    page.keyboard.press('Escape')
    go(page, f'/b/{B1}/quiet-meadow-2', wait='.similar-thumb')
    assert not page.evaluate(wrong)
    watch.assert_clean('roles')


def test_page_says_loading_before_the_scripts_are_here(page):
    """F-016: the page as sent already holds a loading line; every view replaces it."""
    page.route('**/js/main.js', lambda r: r.abort())
    page.goto(URL)
    assert page.inner_text('#view') == 'Loading…'
    page.unroute('**/js/main.js')
    page.goto('about:blank')
    for hash_ in ('/', '/gallery', '/styles', '/overview', '/models', '/guide', '/about', '/new', '/suggestions', f'/b/{B1}'):
        go(page, hash_)
        assert page.locator('#view > p:text-is("Loading…")').count() == 0, hash_


def test_change_the_style_says_what_is_small_and_what_was_left_out(page, watch, tmp_path):
    """F-012 and F-013 in Change the style with pictures: the same note and the same message as New style."""
    go(page, '/styles/tin-harbour')
    page.locator('#style-tin-harbour').locator('button', has_text='Change this style…').click()
    page.wait_for_selector('dialog.style-edit[open] .se-pics')
    tiles = page.locator('dialog.style-edit[open] .se-pics .ref-tile')
    page.set_input_files('#se-pics', [picture(tmp_path, 'tiny.png', (64, 64)), picture(tmp_path, 'fine.png', (600, 400))])
    page.wait_for_function("() => document.querySelectorAll('dialog.style-edit[open] .ref-tile').length === 2")
    assert '64' in tiles.nth(0).locator('.ref-note').inner_text()
    assert tiles.nth(1).locator('.ref-note').count() == 0
    page.set_input_files('#se-pics', [picture(tmp_path, f'more-{i}.png', (300, 300 + i)) for i in range(1, 9)])   # room for 6
    toast = page.locator('#toasts', has_text='left out')
    toast.wait_for()
    assert '8 pictures at most: added the first 6, left out more-7.png and more-8.png.' in toast.inner_text()
    page.wait_for_function("() => document.querySelectorAll('dialog.style-edit[open] .ref-tile').length === 8")
    page.set_input_files('#se-pics', picture(tmp_path, 'late.png', (300, 320)))
    page.locator('#toasts', has_text='left out late.png. Remove one to make room.').wait_for()
    assert tiles.count() == 8
    tiles.nth(0).locator('.ref-remove').click()   # the note leaves with its picture
    assert page.locator('dialog.style-edit[open] .ref-note').count() == 0
