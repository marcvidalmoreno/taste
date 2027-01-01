"""1 Jan 2027: one tooltip (app/js/tooltip.js, Floating UI) shows every `title`, in place of the browser's own box."""
from conftest import B1, go

TIP = '#tooltip.on'
BOXES = """() => { const r = e => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; };
  return { tip: r(document.querySelector('#tooltip')), arrow: r(document.querySelector('.tip-arrow')), w: innerWidth, h: innerHeight }; }"""


def add(page, html):
    """Hinted elements of our own, so the test does not depend on a page's wording."""
    page.evaluate("""html => { const d = document.createElement('div'); d.id = 'probe'; d.innerHTML = html;
      d.style.cssText = 'position:fixed;inset:200px auto auto 300px;z-index:50;display:flex;gap:20px;background:#161616'; document.body.append(d); }""", html)


def inside(page):
    b = page.evaluate(BOXES)
    left, top, right, bottom = b['tip']
    assert left >= 0 and top >= 0 and right <= b['w'] and bottom <= b['h'], f'the tooltip leaves the window: {b}'
    return b


def test_a_hint_shows_once_and_the_title_comes_back(page, watch):
    page.set_default_timeout(8000)
    go(page, '/styles')
    add(page, '<button id="a" title="First hint">A</button><button id="b" title="Second hint">B</button>')
    page.hover('#a')
    page.wait_for_selector(TIP)
    assert page.inner_text('#tooltip') == 'First hint'
    assert page.get_attribute('#a', 'title') == '', "the browser's own box would show too"
    assert page.get_attribute('#a', 'aria-describedby') == 'tooltip'
    b, box = inside(page), page.locator('#a').bounding_box()
    assert b['tip'][3] <= box['y'], 'above the button'
    assert abs((b['arrow'][0] + b['arrow'][2]) / 2 - (box['x'] + box['width'] / 2)) < 2, 'the arrow points at the middle of the button'
    page.hover('#b')
    page.wait_for_function("document.querySelector('#tooltip.on .tip-text')?.textContent === 'Second hint'", timeout=300)   # at once, no second wait
    assert page.get_attribute('#a', 'title') == 'First hint' and page.get_attribute('#a', 'aria-describedby') is None
    page.click('#b')
    page.wait_for_selector(TIP, state='detached')
    page.wait_for_timeout(600)
    assert not page.locator(TIP).count(), 'a click closes it for as long as the mouse stays'
    assert page.get_attribute('#b', 'title') == 'Second hint'
    watch.assert_clean('tooltip')


def test_a_hint_follows_what_the_app_does(page, watch):
    """The app changes, clears or redraws an element while its hint is open."""
    page.set_default_timeout(8000)
    go(page, '/styles')
    add(page, '<button id="a" title="Before">A</button>')
    page.hover('#a')
    page.wait_for_selector(TIP)
    page.evaluate("document.querySelector('#a').title = 'After'")
    page.wait_for_function("document.querySelector('.tip-text').textContent === 'After'")
    page.evaluate("document.querySelector('#a').title = ''")
    page.wait_for_selector(TIP, state='detached')
    assert page.get_attribute('#a', 'title') == '', 'a cleared hint does not come back'
    page.mouse.move(5, 500)
    page.evaluate("document.querySelector('#a').title = 'Again'")
    page.hover('#a')
    page.wait_for_selector(TIP)
    page.evaluate("document.querySelector('#a').remove()")
    page.wait_for_selector(TIP, state='detached')
    watch.assert_clean('tooltip')


def test_a_hint_that_repeats_the_button_stays_quiet(page, watch):
    page.set_default_timeout(8000)
    go(page, '/styles')
    add(page, """<button id="a" title="Same words">Same words</button>
      <button id="b" title="Words that are cut off" style="width:70px;overflow:hidden;white-space:nowrap">Words that are cut off</button>""")
    page.hover('#a')
    page.wait_for_timeout(700)
    assert not page.locator(TIP).count() and page.get_attribute('#a', 'title') == '', 'neither ours nor the browser\'s'
    page.hover('#b')
    page.wait_for_selector(TIP)
    assert page.inner_text('#tooltip') == 'Words that are cut off'
    assert page.get_attribute('#a', 'title') == 'Same words'
    watch.assert_clean('tooltip')


def test_keyboard_edges_and_disabled_buttons(page, watch):
    page.set_default_timeout(8000)
    go(page, '/styles')
    add(page, '<button id="a">A</button><button id="b" title="By keyboard">B</button><button id="c" disabled title="Why not">C</button>')
    page.focus('#a')
    page.keyboard.press('Tab')
    page.wait_for_selector(TIP)
    assert page.inner_text('#tooltip') == 'By keyboard'
    page.keyboard.press('Escape')
    page.wait_for_selector(TIP, state='detached')
    c = page.locator('#c').bounding_box()
    page.mouse.move(c['x'] + 5, c['y'] + 5)
    page.wait_for_selector(TIP)
    assert page.inner_text('#tooltip') == 'Why not', 'a disabled button says why'
    page.mouse.move(5, 500)
    page.evaluate("""() => { const p = document.querySelector('#probe'); p.style.inset = '0 0 auto auto';
      document.querySelector('#b').title = 'A long hint that has to wrap. '.repeat(8); p.append(document.querySelector('#b')); }""")
    page.hover('#b')
    page.wait_for_selector(TIP)
    b = inside(page)
    assert b['tip'][1] >= page.locator('#b').bounding_box()['y'] + 20, 'no room above: it goes below'
    watch.assert_clean('tooltip')


def test_hints_show_above_the_large_view_and_leave_a_picture_alone(page, watch):
    page.set_default_timeout(8000)
    go(page, f'/b/{B1}/quiet-meadow-3')
    page.wait_for_selector('dialog.viewer[open] .adjust-btn')
    page.hover('dialog.viewer .adjust-btn')
    page.wait_for_selector(TIP)
    assert 'without AI' in page.inner_text('#tooltip')
    inside(page)
    assert page.evaluate("document.querySelector('#tooltip').matches(':popover-open')"), 'in the top layer, so above the dialog'
    box = page.locator('dialog.viewer .canvas').bounding_box()
    page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    page.wait_for_function("document.querySelector('#tooltip.on .tip-text')?.textContent.startsWith('Click: real pixels')")
    page.wait_for_selector(TIP, state='detached', timeout=6000)   # leaves by itself
    page.keyboard.press('ArrowRight')
    page.wait_for_timeout(900)
    assert not page.locator(TIP).count(), 'stepping with the keys does not put a hint on each picture'
    watch.assert_clean('tooltip')


def test_nothing_is_left_to_the_browser(page, watch):
    """Rest on every hinted element of a page: each one opens the tooltip with its own text."""
    page.set_default_timeout(8000)
    go(page, '/styles')
    n = page.evaluate("""async () => {
      const wait = (ms) => new Promise((r) => setTimeout(r, ms)), bad = [];
      const els = [...document.querySelectorAll('#view [title]')].filter((e) => e.title.trim() && e.checkVisibility()).slice(0, 12);
      for (const e of els) {
        const t = e.title;
        e.scrollIntoView({ block: 'center' });
        e.dispatchEvent(new PointerEvent('pointerover', { bubbles: true, pointerType: 'mouse', clientX: Math.random() * 99 + 1, clientY: 9 }));
        await wait(520);
        if (!document.querySelector('#tooltip.on') || document.querySelector('.tip-text').textContent !== t || e.title) bad.push(t);
      }
      return [els.length, bad]; }""")
    assert n[0] >= 3 and not n[1], n
    watch.assert_clean('tooltip')
