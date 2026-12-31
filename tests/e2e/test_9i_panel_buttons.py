"""28 Dec 2026, after F-005: the row under the thumbs in both large views is 44 px tall and quieter than Up / Down."""
import pytest

from conftest import B1, go

LARGE = (f'/b/{B1}/quiet-meadow-4', f'/gallery/{B1}/quiet-meadow-4')
ROW = """() => { const lum = (s) => { const [r, g, b] = s.match(/[\\d.]+/g).map((v) => { v /= 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
  const page = lum(getComputedStyle(document.querySelector('dialog[open] .panel')).backgroundColor);
  return [...document.querySelectorAll('dialog[open] .mark-btn, dialog[open] .actions .outline')].filter((e) => e.checkVisibility()).map((e) => {
    const r = e.getBoundingClientRect(), c = getComputedStyle(e);
    return { name: e.textContent.replace(/[○◉…]/g, '').trim(), thumb: e.matches('.mark-btn'), x: Math.round(r.x), y: Math.round(r.y), h: r.height,
      border: lum(c.borderTopColor), contrast: (lum(c.color) + .05) / (page + .05) }; }); }"""


@pytest.mark.parametrize('width', [1440, 390])
@pytest.mark.parametrize('address', LARGE)
def test_panel_buttons_are_44_px_and_quieter_than_the_thumbs(page, watch, address, width):
    def busy(route):   # something waits in the queue, so Run now shows beside Redo
        job = route.fetch().json()
        route.fulfill(json={**job, 'queue': [{'id': 'x', 'kind': 'batch', 'title': 'Waiting', 'n': 1}]})
    page.route('**/api/job', busy)
    page.set_viewport_size({'width': width, 'height': 900})
    go(page, address, wait='dialog[open] .actions .more-btn')
    page.mouse.move(2, 2)
    page.wait_for_timeout(400)   # Pico fades colours in
    before = page.evaluate(ROW)
    row = [b for b in before if not b['thumb']]
    thumb = min(b['border'] for b in before if b['thumb'])
    assert [b['name'] for b in row] == ['Publish P', 'Remix R', 'Adjust', 'More'], row
    assert all(b['h'] >= 44 for b in row), row
    assert all(b['border'] <= thumb for b in row), f'an outline brighter than an unpressed thumb: {row}'
    assert all(b['contrast'] >= 4.5 for b in row), row
    page.click('dialog[open] .actions .more-btn')   # an open More lights its outline
    page.wait_for_function("() => getComputedStyle(document.querySelector('dialog[open] .actions .more-btn[aria-expanded=true]')).borderTopColor === 'rgb(85, 85, 85)'")
    page.keyboard.press('Escape')
    page.wait_for_function("() => !document.querySelector('.more-list:popover-open')")
    saved = lambda: page.expect_response(lambda r: r.url.endswith('/api/mark'))
    try:
        with saved():
            page.keyboard.press('d')
        page.wait_for_selector('dialog[open] .actions .run-now')
        after = [b for b in page.evaluate(ROW) if not b['thumb']]
        assert [(b['name'], b['x'], b['y']) for b in after[:4]] == [(b['name'], b['x'], b['y']) for b in row], 'the row moved'
        assert [b['name'] for b in after[4:]] == ['Redo, fix the body', 'Run now'], after
        assert {b['h'] for b in after} == {row[0]['h']}, f'uneven row: {after}'
    finally:
        with saved():   # taken back, and saved, before the page closes: the next view starts unrated
            page.keyboard.press('d')
    page.wait_for_selector('dialog[open] .actions .run-now', state='detached')
    page.unroute_all(behavior='ignoreErrors')
    watch.assert_clean('panel buttons')


def test_style_page_buttons_are_one_height(page, watch):
    """29 Dec 2026: New run on a style's page is a link, and was shorter than the buttons beside it."""
    go(page, '/styles/quiet-meadow', wait='.sp-actions .sp-gallery')
    row = page.eval_on_selector_all('#style-quiet-meadow .sp-actions .btn:not(.quiet)', "els => els.map(e => [e.textContent, e.getBoundingClientRect().height, getComputedStyle(e).fontSize])")
    assert [r[0] for r in row] == ['New run', 'Change this style…', 'Fork…', 'Merge…'], row
    assert len({(r[1], r[2]) for r in row}) == 1, f'uneven row: {row}'
    watch.assert_clean('style page buttons')
