"""28 Dec 2026, the first UX review (ux-audit/handoff/TO-CODE.md H-001 to H-005): what each chosen design promises."""
from conftest import B1, go

TALL = "sel => [...document.querySelectorAll(sel)].filter(e => e.checkVisibility()).map(e => [e.textContent.trim().slice(0, 20), Math.round(e.getBoundingClientRect().height)]).filter(([, h]) => h < 44)"


def test_targets_are_at_least_44_px(page, watch):
    """H-003 / F-004: the rating buttons, the header links, New run and a toast's close are 44 px tall or more."""
    go(page, f'/b/{B1}', wait='.tile-marks .mark-btn')
    for sel in ('.tile-marks .mark-btn', '.tile-publish', '.topbar nav a[data-nav]:not(.more-list a)', '#nav-more', '.topbar .nav-new'):
        small = page.evaluate(TALL, sel)
        assert not small, f'{sel} under 44 px: {small}'
    go(page, f'/b/{B1}/quiet-meadow-3', wait='dialog[open] .mark-btn')
    assert not page.evaluate(TALL, 'dialog[open] .mark-btn'), 'large view: a thumb under 44 px'
    page.evaluate("async () => (await import('/js/ui.js')).toast('A message', { timeout: 20000 })")
    box = page.evaluate("() => { const r = document.querySelector('.toast .toast-close').getBoundingClientRect(); return [r.width, r.height]; }")
    assert min(box) >= 44, f'toast close is {box}'
    watch.assert_clean('targets')


def test_phone_header_is_a_menu_and_new_run(page, watch):
    """H-001 / F-001: under 760 px the header is taste, a menu button naming the page, and New run; the menu has all 8 pages."""
    page.set_viewport_size({'width': 390, 'height': 844})
    go(page, '/styles')
    seen = page.eval_on_selector_all('.topbar nav a, .topbar nav button', "els => els.filter(e => e.checkVisibility()).map(e => e.innerText.replace(/\\s+/g, ' ').trim())")
    assert seen == ['taste', 'Menu, on Styles', 'New run'], seen   # 'Menu, on' is for screen readers only
    assert page.evaluate("() => document.querySelector('.topbar .nav-new').getBoundingClientRect().right <= innerWidth")
    page.click('#nav-more')
    page.wait_for_function("() => !!document.querySelector('.more-list:popover-open')")
    links = page.eval_on_selector_all('#nav-more-list a', "els => els.filter(e => e.checkVisibility()).map(e => e.textContent)")
    assert links == ['Batches', 'Gallery', 'Wallpapers', 'Styles', 'Overview', 'Models', 'Guide', 'About'], links
    page.click('#nav-more-list a.nav-narrow[data-nav="gallery"]')
    page.wait_for_function("() => location.hash === '#/gallery' && document.getElementById('nav-here-name').textContent === 'Gallery'")
    page.set_viewport_size({'width': 1280, 'height': 800})   # wide again: the four links are back in the row, not in the menu
    page.click('#nav-more')
    links = page.eval_on_selector_all('#nav-more-list a', "els => els.filter(e => e.checkVisibility()).map(e => e.textContent)")
    assert links == ['Overview', 'Models', 'Guide', 'About'], links
    watch.assert_clean('phone header')


def _open_new_style_with_an_image(page, tmp_path):
    from PIL import Image
    ref = tmp_path / 'ref.png'
    Image.new('RGB', (64, 48), (90, 120, 160)).save(ref)
    go(page, '/styles')
    page.click('button:has-text("New style from images")')
    page.wait_for_selector('dialog[open] .drop-zone')
    page.set_input_files('dialog[open] .drop-zone input[type=file]', [str(ref)])
    page.wait_for_selector('dialog[open] .ref-tile')
    page.fill('#ns-notes', 'the dusk light')


def test_new_style_error_stays_beside_try_again(page, watch, tmp_path):
    """H-002 / F-002: a failed Propose says why in the dialog footer, in plain words, until the next click; the button
    reads Try again; no toast; images and notes stay. 502, 413 and offline each get their own words."""
    watch.strict = False   # the forced 502 and 413 are the point of this test
    answers = [(502, 'codex: the model is busy, try again later'), (413, 'request too large')]
    page.route('**/api/style/new/propose', lambda r: r.abort() if not answers else r.fulfill(status=answers[0][0], json={'error': answers.pop(0)[1]}))
    _open_new_style_with_an_image(page, tmp_path)
    btn = 'dialog[open] footer button:not(.secondary)'
    page.click(btn)
    page.wait_for_selector('dialog[open] footer .ns-error')
    said = page.inner_text('dialog[open] footer .ns-error')
    assert 'Codex is busy right now' in said and 'kept' in said and 'try again later' not in said, said
    assert page.inner_text(btn) == 'Try again'
    assert page.locator('.toast').count() == 0, 'a toast as well'
    assert page.locator('dialog[open] .ref-tile').count() == 1 and page.input_value('#ns-notes') == 'the dusk light'
    box = page.evaluate("() => { const e = document.querySelector('dialog[open] footer .ns-error').getBoundingClientRect(), "
                        "b = document.querySelector('dialog[open] footer button:not(.secondary)').getBoundingClientRect(); "
                        "return [e.right <= b.left + 1, Math.abs((e.top + e.bottom) / 2 - (b.top + b.bottom) / 2) < 30]; }")
    assert box == [True, True], f'error not beside the button: {box}'
    page.click('dialog[open] .ref-tile .ref-remove')   # a redraw keeps the line
    assert 'Codex is busy' in page.inner_text('dialog[open] footer')
    page.set_input_files('dialog[open] .drop-zone input[type=file]', [str(tmp_path / 'ref.png')])
    page.click(btn)
    page.wait_for_function("() => /too large/.test(document.querySelector('dialog[open] footer .ns-error')?.textContent || '')")
    assert 'Remove one or two' in page.inner_text('dialog[open] footer .ns-error')
    page.click(btn)
    page.wait_for_function("() => /isn't answering/.test(document.querySelector('dialog[open] footer .ns-error')?.textContent || '')")
    page.unroute('**/api/style/new/propose')
    page.click(btn)
    page.wait_for_selector('#ns-final-name')   # the dry run answers: on to step 2, no line left behind
    assert page.locator('dialog[open] .ns-error').count() == 0
    watch.problems = [p for p in watch.problems if 'style/new/propose' not in p]
    watch.assert_clean('new style error')


def test_new_style_wait_shows_a_bar_locks_the_form_and_cancels(page, watch, tmp_path):
    """H-004 / F-003: while Propose waits, the body shows a bar with seconds and "usually 30–60 s", the images, name
    and notes are locked, and Cancel goes back to the form as it was; a second Propose that Codex answers reaches step 2."""
    held = []
    page.route('**/api/style/new/propose', lambda r: held.append(r))
    _open_new_style_with_an_image(page, tmp_path)
    page.click('dialog[open] footer button:not(.secondary)')
    page.wait_for_selector('dialog[open] .ns-wait')
    assert page.inner_text('dialog[open] .ns-wait p') == 'Codex is reading the images and writing the look'
    page.wait_for_function("() => /^[2-9] s · usually 30–60 s$/.test(document.querySelector('dialog[open] .ns-wait .muted').textContent)", timeout=5000)
    assert page.evaluate("() => document.querySelector('.ns-wait-bar i').getBoundingClientRect().width > 0")
    locked = page.evaluate("() => ['#ns-name', '#ns-notes', '.ref-remove', '.drop-add'].map(s => document.querySelector('dialog[open] ' + s).disabled)")
    assert locked == [True, True, True, True], locked
    assert page.evaluate("() => document.activeElement.id") == 'ns-cancel'
    page.click('#ns-cancel')
    page.wait_for_selector('dialog[open] .ns-wait', state='detached')
    assert page.locator('dialog[open] .ns-error').count() == 0
    assert page.inner_text('dialog[open] footer button:not(.secondary)') == 'Propose the style'
    assert not page.is_disabled('#ns-notes') and page.input_value('#ns-notes') == 'the dusk light'
    for r in held:
        try:
            r.abort()
        except Exception:
            pass   # the page already dropped it
    held.clear()
    page.unroute('**/api/style/new/propose')
    page.click('dialog[open] footer button:not(.secondary)')
    page.wait_for_selector('#ns-final-name')
    watch.problems = [p for p in watch.problems if 'style/new/propose' not in p]   # the cancelled request
    watch.assert_clean('new style wait')


def test_up_down_span_the_panel(page, watch):
    """H-005 / F-005: in both large views Up and Down share the panel's whole width, the one prominent pair;
    Publish, Remix and More follow (test_9i_panel_buttons checks their 44 px)."""
    for address in (f'/b/{B1}/quiet-meadow-4', f'/gallery/{B1}/quiet-meadow-4'):
        go(page, address, wait='dialog[open] .marks .mark-btn')
        got = page.evaluate("""() => { const g = document.querySelector('dialog[open] .marks').getBoundingClientRect();
          const b = [...document.querySelectorAll('dialog[open] .marks .mark-btn')].map(e => e.getBoundingClientRect());
          return [b.length, Math.round(b[0].left - g.left), Math.round(g.right - b[b.length - 1].right), Math.abs(b[0].width - b[1].width) <= 1]; }""")
        assert got == [2, 0, 0, True], f'{address}: {got}'
    watch.assert_clean('up down width')
