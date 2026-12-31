"""One page per style (31 Dec 2026, layout "Fixed rail"): #/styles/<style> took over the Taste page and the history that
opened under a row of Styles. The list only lists; everything about one style is on its page."""
import pytest

from conftest import BASE, COPY, URL, api, assert_no_bad_text, go, post

STYLE = 'paper-lanterns'
LIVE = COPY / 'taste' / 'styles' / f'{STYLE}.json'
WIDE = 'document.documentElement.scrollWidth - document.documentElement.clientWidth'


@pytest.fixture(autouse=True)
def _back_on(page):
    yield
    page.unroute_all(behavior='ignoreErrors')
    if not LIVE.exists():
        post(page, 'styles/switch', {'style': STYLE, 'on': True})


def test_old_taste_addresses_open_the_style_page(page, watch):
    for old, new in ((f'/taste/{STYLE}', f'#/styles/{STYLE}'), ('/taste', '#/styles')):
        page.goto('about:blank')
        go(page, old)
        page.wait_for_function('(h) => location.hash === h', arg=new)
    assert page.locator('.topbar a[href="#/taste"], #nav-more-list a[href="#/taste"]').count() == 0
    watch.assert_clean('old Taste addresses')


def test_a_style_that_is_gone_says_so(page, watch):
    go(page, '/styles/no-such-style', wait='.style-gone')
    assert 'This style no longer exists.' in page.inner_text('.style-gone')
    page.click('.style-gone a')
    page.wait_for_selector('.style-list')
    watch.assert_clean('gone style')


def test_back_returns_to_the_same_search_and_spot(page, watch):
    page.set_viewport_size({'width': 1280, 'height': 320})   # few fake styles: a low window makes the list scroll
    go(page, '/styles', wait=f'#row-{STYLE}')
    page.locator(f'#row-{STYLE}').scroll_into_view_if_needed()
    y = page.evaluate('scrollY')
    page.click(f'#row-{STYLE} a[href="#/styles/{STYLE}"]')
    page.wait_for_selector(f'#style-{STYLE} .sp-actions .sp-gallery')
    assert page.evaluate('scrollY') == 0, 'the page of a style opens at its top'
    page.go_back()
    page.wait_for_selector(f'#row-{STYLE}')
    page.wait_for_function('(y) => Math.abs(scrollY - y) <= 2', arg=y, timeout=5000)
    box = page.locator('#view input[type=search]').first
    box.fill('lantern')
    page.wait_for_function("() => [...document.querySelectorAll('.style-list [id^=row-]')].filter(e => e.checkVisibility()).length === 1")
    page.click(f'#row-{STYLE} a[href="#/styles/{STYLE}"]')
    page.wait_for_selector(f'#style-{STYLE}')
    page.click('.sp-back')
    page.wait_for_selector(f'#row-{STYLE}')
    assert page.locator('#view input[type=search]').first.input_value() == 'lantern'
    watch.assert_clean('list, style, back')


def test_switch_off_and_on_from_the_page(page, watch):
    pictures = sum(im['style'] == STYLE for im in api(page, 'gallery')['images'])
    go(page, f'/styles/{STYLE}', wait='.sp-actions .sp-gallery')
    page.click('.sp-title button.switch')
    page.wait_for_selector('.off-bar', timeout=8000)
    assert not LIVE.exists()
    off = page.eval_on_selector_all('.sp-actions .btn', 'els => els.map(e => [e.textContent, !!e.disabled])')
    assert off == [['New run', True], ['Change this style…', True], ['Fork…', True], ['Merge…', True], [f'All {pictures} images in the gallery', False], ['Note for Claude…', False]], off
    page.click('.off-bar button')
    page.wait_for_selector('.off-bar', state='detached', timeout=8000)
    page.wait_for_selector('.sp-title button.switch[aria-checked=true]:not([disabled])')
    assert LIVE.exists()
    watch.assert_clean('switch on the style page')


def test_a_locked_switch_says_why(page, watch):
    def busy(route):
        route.fulfill(json={**route.fetch().json(), 'busy': 'a run is using it'})
    page.route(f'**/api/styles/history/{STYLE}', busy)
    go(page, f'/styles/{STYLE}', wait='#switch-why')
    sw = page.locator('.sp-title button.switch')
    assert sw.is_disabled() and sw.get_attribute('aria-describedby') == 'switch-why'
    assert 'Locked while a run uses this style' in page.inner_text('#switch-why')
    watch.assert_clean('locked switch')


def test_history_keeps_the_pictures_on_a_second_read(page):
    from PIL import Image
    folder = BASE / 'references' / STYLE
    made = not folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    pic = folder / 'ref-91.jpg'
    Image.new('RGB', (40, 30), (90, 90, 140)).save(pic)
    try:
        first, second = (api(page, f'styles/history/{STYLE}') for _ in range(2))   # the second comes from the kept answer
        assert first['refs'] == second['refs'] and any('ref-91.jpg' in r for r in second['refs']), second.get('refs')
        assert 'busy' in second
    finally:
        pic.unlink()
        if made:
            folder.rmdir()


def test_older_versions_are_folded_and_undo_works_per_version(page, watch):
    before = LIVE.read_text(encoding='utf-8')
    recs = []
    for i in range(5):
        status, rec = post(page, 'style/apply', {'style': STYLE, 'changes': {'mood': [f'fold mood {i}']}, 'change': f'fold test {i}', 'how': 'words'})
        assert status == 200, rec
        recs.append(rec)
    try:
        go(page, f'/styles/{STYLE}', wait='.sp-versions .older')
        assert page.locator('.timeline > li').count() == 3
        total = int(page.inner_text('.sp-versions h2 small'))
        assert page.inner_text('.sp-versions .older') == f'Show {total - 3} older versions'
        page.click('.sp-versions .older')
        assert page.locator('.timeline > li').count() == total
        page.locator('.timeline > li', has_text='fold test 4').get_by_role('button', name='Undo').click()
        page.wait_for_selector('.sp-recipe :text("fold mood 3")', timeout=8000)
        assert 'fold mood 3' in LIVE.read_text(encoding='utf-8')
        assert_no_bad_text(page, 'versions folded')
        watch.assert_clean('undo one version')
    finally:
        for rec in reversed(recs):
            post(page, 'style/undo', {'id': rec['id']})
    import json
    assert json.loads(LIVE.read_text(encoding='utf-8')) == json.loads(before)


def test_words_show_before_the_images_and_no_width_scrolls_sideways(page, watch):
    held = []
    page.route('**/api/gallery', lambda r: held.append(r))
    page.goto(f'{URL}/#/styles/{STYLE}')
    page.wait_for_selector('.sp-recipe .sp-field')   # the recipe does not wait for the images
    assert 'Loading images' in page.inner_text('.sp-pictures')
    page.wait_for_timeout(100)
    for r in held:
        r.continue_()
    page.wait_for_selector('.sp-pictures .ex-fig', timeout=8000)
    for width in (1920, 1440, 1024, 768, 390):
        page.set_viewport_size({'width': width, 'height': 900})
        page.wait_for_timeout(80)
        assert page.evaluate(WIDE) <= 0, f'{width}px: the page scrolls sideways'
    watch.assert_clean('style page widths')
