"""22 Dec 2026, simpler screens: the More menus (header and both large views), the number buttons in New run, and no
Ignore any more (Remove covers it)."""
import pytest

from conftest import B1, B4, api, assert_no_bad_text, go, post

LARGE = (f'/b/{B1}/quiet-meadow-4', f'/gallery/{B1}/quiet-meadow-4')
OPEN = "() => !!document.querySelector('.more-list:popover-open')"


def test_the_header_keeps_the_rare_pages_under_more(page, watch):
    go(page, '/')
    row = page.eval_on_selector_all('.topbar nav > ul:last-child > li:not([hidden])', "els => els.map(e => e.firstElementChild.firstChild.textContent.trim())")
    assert row[-5:] == ['Batches', 'Gallery', 'Styles', 'More', 'New run'], row
    for nav, title in (('overview', 'Overview'), ('models', 'Models'), ('guide', 'Guide'), ('about', 'About')):
        page.click('#nav-more')
        page.wait_for_function(OPEN)
        assert page.get_attribute('#nav-more', 'aria-expanded') == 'true'
        page.wait_for_function("() => getComputedStyle(document.querySelector('#nav-more')).color === 'rgb(228, 228, 228)'", timeout=3000)   # readable while open (Pico darkens text in buttons)
        page.click(f'#nav-more-list a[data-nav="{nav}"]')
        page.wait_for_function(f"() => location.hash === '#/{nav}' && !document.querySelector('.more-list:popover-open')")
        page.wait_for_selector('#nav-more[data-here]')   # More is marked: the page on screen is under it
    page.click('.topbar a[data-nav="gallery"]')
    page.wait_for_selector('#nav-more:not([data-here])')
    page.focus('#nav-more')   # by keyboard: Enter opens, arrows walk, Esc closes
    page.keyboard.press('Enter')
    page.keyboard.press('ArrowDown')
    page.keyboard.press('ArrowDown')
    assert page.evaluate('document.activeElement.dataset.nav') == 'models'
    page.keyboard.press('Escape')
    page.wait_for_function("() => !document.querySelector('.more-list:popover-open')")
    assert page.evaluate('document.activeElement.id') == 'nav-more'
    watch.assert_clean('header menu')


@pytest.mark.parametrize('width', [1280, 1024, 768])
def test_the_menus_stay_on_screen(page, watch, width):
    page.set_viewport_size({'width': width, 'height': 800})
    for address, btn in (('/', '#nav-more'), *((a, 'dialog[open] .actions .more-btn') for a in LARGE)):
        go(page, address, wait=btn)
        page.click(btn)
        page.wait_for_function(OPEN)
        box = page.evaluate("() => { const r = document.querySelector('.more-list:popover-open').getBoundingClientRect(); return [r.left, r.top, innerWidth - r.right, innerHeight - r.bottom]; }")
        assert min(box) >= 0, (address, width, box)
        page.set_viewport_size({'width': width, 'height': 780})   # a resize closes it, without an error
        page.wait_for_function("() => !document.querySelector('.more-list:popover-open')")
        page.set_viewport_size({'width': width, 'height': 800})
    watch.assert_clean(f'menus at {width}')


@pytest.mark.parametrize('address', LARGE)
def test_large_view_shows_publish_remix_and_more(page, watch, address):
    go(page, address, wait='dialog[open] .actions .more-btn')
    seen = lambda: page.eval_on_selector_all('dialog[open] .actions button', "els => els.filter(e => e.checkVisibility()).map(e => e.textContent.replace(/[○◉▾…]/g, '').trim())")
    assert seen() == ['Publish P', 'Remix R', 'Adjust', 'More'], seen()
    at = page.url
    page.click('dialog[open] .actions .more-btn')
    page.wait_for_function(OPEN)
    assert [x.split('…')[0] for x in page.locator('dialog[open] .actions .more-list button').all_inner_texts()][:3] == ['Fix the body', 'Change the style', 'Note for Claude']
    for key in ('ArrowDown', 'ArrowDown', 'ArrowRight'):   # the arrows walk the menu, the image stays
        page.keyboard.press(key)
    assert page.url == at
    page.keyboard.press('Escape')   # Esc closes the menu, not the view
    page.wait_for_function("() => !document.querySelector('.more-list:popover-open')")
    assert page.locator('dialog.viewer[open]').count() == 1
    try:
        page.keyboard.press('d')   # Redo still shows on a Down
        page.wait_for_selector('dialog[open] .actions button:has-text("Redo, fix the body")')
        assert seen()[:4] == ['Publish P', 'Remix R', 'Adjust', 'More'], 'nothing moved'
    finally:
        page.keyboard.press('d')
    page.wait_for_selector('dialog[open] .actions button:has-text("Redo, fix the body")', state='detached')
    page.keyboard.press('e')   # the keys of what moved still work
    page.wait_for_function("() => document.querySelectorAll('dialog[open]').length === 2")
    watch.assert_clean('large view actions')


def test_ignore_is_gone_and_its_old_address_still_opens(page, watch):
    go(page, f'/b/{B4}?show=ignored', wait='.grid .tile')   # a bookmark from before
    assert page.locator('.filters a').all_inner_texts() and 'Ignored' not in page.inner_text('.filters')
    assert page.get_attribute('.filters a:has-text("All")', 'aria-current') == 'page'
    n = page.locator('.grid .tile').count()
    page.focus('.grid .tile')
    page.keyboard.press('i')
    page.wait_for_timeout(300)
    assert page.locator('.grid .tile').count() == n
    assert {i['status'] for i in api(page, f'batch/{B4}')['items']} <= {'new', 'rated'}
    status, _ = post(page, 'remove', {'batch': B4, 'ignored': True})   # the old "all ignored" request removes nothing
    assert status == 404
    assert_no_bad_text(page, 'old filter')


def test_new_run_number_buttons(page, watch):
    go(page, '/new?style=quiet-meadow', wait='.count-seg')
    on = lambda: page.inner_text('.count-seg [aria-pressed=true]')
    n = lambda: page.evaluate("JSON.parse(sessionStorage.getItem('taste-newrun') || '{}').n")
    assert page.locator('.count-seg button').all_inner_texts() == ['3', '4', '6', '8', '10', '12', 'Other']
    assert on() == '4' and page.locator('.count-seg input').count() == 0
    page.click('.count-seg button:text-is("8")')
    assert on() == '8' and n() == 8 and 'of 8 written' in page.inner_text('.count-note')
    page.click('.count-seg button:has-text("Other")')
    page.keyboard.type('20')   # the field has the focus and its number is selected
    assert n() == 20 and 'of 20 written' in page.inner_text('.count-note')
    assert '= 20 images' in page.inner_text('.newrun-summary') or '20 images' in page.inner_text('.newrun-summary')
    page.fill('.count-seg input', '99')
    page.keyboard.press('Tab')
    assert page.input_value('.count-seg input') == '24' and n() == 24, 'no more than the server takes'
    page.fill('.count-seg input', '5')
    page.click('.rseg-btn:has-text("Wide")')   # one click, straight from the field
    assert page.get_attribute('.rseg-btn:has-text("Wide")', 'aria-pressed') == 'true'
    page.reload()
    page.wait_for_selector('.count-seg input')
    assert on() == 'Other' and page.input_value('.count-seg input') == '5', 'a number of your own is remembered'
    page.click('.count-seg button:text-is("4")')
    assert on() == '4' and page.locator('.count-seg input').count() == 0
    watch.assert_clean('number buttons')
