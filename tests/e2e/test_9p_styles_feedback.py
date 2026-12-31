"""Styles page feedback (31 Dec 2026): thumbnails and column names on Styles, rename on a style's page, Copy prompt,
the gallery link above Note for Claude, and one style picker for New run and Gallery."""
import csv
import json

from conftest import B1, BASE, COPY, URL, api, assert_no_bad_text, go, post

STYLE = 'paper-lanterns'
LIVE = COPY / 'taste' / 'styles' / f'{STYLE}.json'
WIDE = 'document.documentElement.scrollWidth - document.documentElement.clientWidth'
CHIPS = 'els => els.map(e => e.dataset.style).filter(Boolean)'


def taste(key):
    return json.loads((COPY / 'taste' / 'taste.json').read_text(encoding='utf-8'))['styles'][key]


def made_last(style, n=4):
    """(batch, file) of the style's n images made last, from the run log: other tests add some."""
    with open(BASE / 'runs.csv', encoding='utf-8', newline='') as fh:
        rows = {(r['batch'], r['name']): r for r in csv.DictReader(fh)}   # the last row per image wins
    made = sorted(((f"{r['date']} {r['time'] or '00:00'}", i, b, name) for i, ((b, name), r) in enumerate(rows.items())
                   if r['ok'] == 'yes' and r['style'] == style and (BASE / b / f'{name}.png').is_file()), reverse=True)
    return [(b, f'{name}.png') for _, _, b, name in made[:n]]


def overview(page, key):
    return next(r for r in api(page, 'styles/overview')['styles'] if r['key'] == key)


def test_the_list_shows_each_styles_newest_images_and_names_its_columns(page, watch):
    go(page, '/styles', wait='#row-quiet-meadow')
    srcs = page.eval_on_selector_all('#row-quiet-meadow .style-thumbs img', 'els => els.map(e => e.getAttribute("src"))')
    shown = [tuple(s.split('?')[0].split('/')[2:4]) for s in srcs]
    assert shown == made_last('quiet-meadow'), shown
    heads = page.locator('.style-heads').first.inner_text()
    for word in ('Images', 'rate', 'Examples', 'Last run', 'Trend'):
        assert word.lower() in heads.lower(), heads
    filled = page.eval_on_selector_all('#view button:not(.switch)', """els => els.filter(e => e.checkVisibility()
        && getComputedStyle(e).backgroundColor !== 'rgba(0, 0, 0, 0)').map(e => e.textContent)""")
    assert filled == ['New style from images…'], filled
    heights = [page.locator(s).bounding_box()['height'] for s in ('.new-style-btn', '.head-actions input.find')]
    assert abs(heights[0] - heights[1]) <= 1, heights
    for width, under in ((1280, False), (768, True), (390, True)):
        page.set_viewport_size({'width': width, 'height': 800})
        name = page.locator('#row-quiet-meadow .style-name').bounding_box()
        pics = page.locator('#row-quiet-meadow .style-thumbs').bounding_box()
        assert (pics['y'] > name['y'] + name['height'] - 1) == under, (width, name, pics)
        assert page.evaluate(WIDE) <= 1, width
    page.click('#row-quiet-meadow .style-thumbs')
    page.wait_for_selector('#style-quiet-meadow')
    watch.assert_clean('styles list')


def test_renaming_a_style_changes_only_its_shown_name(page, watch):
    before, row = json.loads(LIVE.read_text(encoding='utf-8')), overview(page, STYLE)
    kept = [(BASE / f).read_text(encoding='utf-8') for f in ('runs.csv', 'ratings.csv')]
    go(page, f'/styles/{STYLE}', wait='.sp-actions .sp-gallery')
    name = page.locator('.sp-title h1 button')
    name.click()
    page.fill('.sp-title input', 'Never saved')
    page.press('.sp-title input', 'Escape')
    assert name.inner_text() == 'Paper lanterns'
    name.click()
    page.fill('.sp-title input', 'quiet MEADOW')
    watch.strict = False
    page.press('.sp-title input', 'Enter')
    page.wait_for_selector('.toast.error')
    assert 'exists already' in page.inner_text('.toast.error')
    assert json.loads(LIVE.read_text(encoding='utf-8')) == before
    watch.clear()
    watch.strict = True
    name.click()
    page.fill('.sp-title input', 'Night lights')
    page.press('.sp-title input', 'Enter')
    page.wait_for_selector('.sp-title h1:has-text("Night lights")')
    assert page.evaluate('location.hash') == f'#/styles/{STYLE}'
    assert json.loads(LIVE.read_text(encoding='utf-8')) == {**before, 'name': 'Night lights'}
    assert taste(STYLE)['name'] == 'Night lights'
    after = overview(page, STYLE)
    assert {**after, 'name': ''} == {**row, 'name': ''}, 'images, ratings, runs and examples stay'
    assert [(BASE / f).read_text(encoding='utf-8') for f in ('runs.csv', 'ratings.csv')] == kept
    page.wait_for_selector('.timeline li:has-text("Renamed from Paper lanterns to Night lights") button:has-text("Undo")')
    assert page.locator('.timeline li:has-text("Renamed from") button:has-text("View")').count() == 0, 'no recipe to view'
    page.click('.toast button:has-text("Undo")')
    page.wait_for_selector('.sp-title h1:has-text("Paper lanterns")')
    assert json.loads(LIVE.read_text(encoding='utf-8')) == before
    assert_no_bad_text(page, 'after the rename')
    watch.assert_clean('rename')


def test_rename_refuses_no_name_and_a_style_that_is_off(page):
    assert post(page, 'style/rename', {'style': STYLE, 'name': '  '})[0] == 400
    assert post(page, 'style/rename', {'style': STYLE, 'name': 'Old test style'})[0] == 409, 'an archived style has it'
    assert post(page, 'style/rename', {'style': 'old-test-style', 'name': 'Anything'})[0] == 409
    go(page, '/styles/old-test-style', wait='.sp-actions .sp-gallery')
    assert page.locator('.sp-title h1 button').count() == 0


def test_copy_prompt_copies_the_ready_prompt_of_the_recipe_on_screen(page, watch):
    page.context.grant_permissions(['clipboard-read', 'clipboard-write'])
    copied = lambda: page.evaluate('navigator.clipboard.readText()')
    status, rec = post(page, 'style/apply', {'style': STYLE, 'changes': {'mood': ['restless']}, 'change': 'test', 'how': 'words'})
    assert status == 200, rec
    status, later = post(page, 'style/apply', {'style': STYLE, 'changes': {'mood': ['sleepy']}, 'change': 'test 2', 'how': 'words'})
    assert status == 200, later
    try:
        go(page, f'/styles/{STYLE}', wait='.sp-actions .sp-gallery')
        page.click('.sp-copy')
        page.wait_for_selector('.toast:has-text("Prompt copied")')
        now = copied()
        assert now == f'Subject: [your subject]. {taste(STYLE)["prompt"]}' and 'Mood: sleepy.' in now, now
        page.locator('.timeline li:has-text("test") button:has-text("View")').first.click()   # the version before the last change
        page.wait_for_selector('.viewing')
        page.click('.sp-copy')
        old = copied()
        assert old.startswith('Subject: [your subject]. ') and 'Mood: restless.' in old, old
    finally:
        for edit in (later, rec):
            post(page, 'style/undo', {'id': edit['id']})
    watch.assert_clean('copy prompt')


def test_the_gallery_link_sits_above_the_note_in_its_shape(page, watch):
    go(page, f'/styles/{STYLE}', wait='.sp-actions .sp-gallery')
    link = page.locator('.sp-actions .sp-gallery')
    note = page.locator('.sp-actions button:has-text("Note for Claude")')
    a, b = link.bounding_box(), note.bounding_box()
    assert abs(a['x'] - b['x']) <= 1 and abs(a['width'] - b['width']) <= 1 and abs(a['height'] - b['height']) <= 1, (a, b)
    assert a['y'] < b['y'] and link.evaluate('e => getComputedStyle(e).justifyContent') == 'center'
    assert page.locator('.sp-numbers a').count() == 0
    link.click()
    page.wait_for_function('(h) => location.hash === h', arg=f'#/gallery?style={STYLE}')
    watch.assert_clean('gallery link')


def test_a_new_style_is_the_newest(page):
    status, rec = post(page, 'style/fork/create', {'from': STYLE, 'style': {**json.loads(LIVE.read_text(encoding='utf-8')), 'name': 'Fork for order'}})
    assert status == 200, rec
    try:
        styles = api(page, 'styles')['styles']
        assert styles[rec['style']]['created'] == rec['at'] == max(s['created'] for s in styles.values())
    finally:
        post(page, 'style/undo', {'id': rec['id']})


# Twenty more styles, only in what the page reads: each with a date and one image, so the Gallery has 23 chips.
EXTRA = {f'extra-{i:02d}': {'name': f'Extra {chr(122 - i)}', 'palette': ['#111111', '#888888', '#eeeeee'], 'subjects': [],
                            'created': f'2026-02-{i + 1:02d} 10:00'} for i in range(20)}


def _many_styles(page):
    def styles(route):
        body = route.fetch().json()
        body['styles'] = {**{k: {**v, 'created': '2026-01-01 10:00'} for k, v in body['styles'].items()}, **EXTRA}
        route.fulfill(json=body)

    def gallery(route):
        images = route.fetch().json()['images']
        one = next(im for im in images if im['batch'] == B1)
        route.fulfill(json={'images': images + [{**one, 'name': f'{k}-1', 'style': k} for k in EXTRA]})
    page.route('**/api/styles', styles)
    page.route('**/api/gallery', gallery)


def test_new_run_and_gallery_share_one_style_picker(page, watch):
    _many_styles(page)
    newest = sorted(EXTRA, reverse=True)
    go(page, '/new', wait='button.style-chip')
    in_new_run = page.eval_on_selector_all('.newrun button.style-chip', CHIPS)
    assert in_new_run[:20] == newest, in_new_run
    go(page, '/gallery', wait='.gallery-styles .style-chip')
    assert page.eval_on_selector_all('.gallery-styles .style-chip', CHIPS) == newest[:16]
    name = page.locator('.gallery-styles .style-chip[data-style="extra-19"]')
    swatch, word = name.locator('.swatches').bounding_box(), name.locator('.swatches + span').bounding_box()
    assert swatch['x'] + swatch['width'] <= word['x'], 'the colours never cover the name'
    page.click('.show-styles')
    assert page.eval_on_selector_all('.gallery-styles .style-chip', CHIPS) == in_new_run + ['old-test-style']
    page.click('.show-styles')
    page.fill('.styles-find input', 'paper')   # an older style, past the newest 16
    assert page.eval_on_selector_all('.gallery-styles .style-chip', CHIPS) == ['paper-lanterns']
    page.click('.gallery-styles .style-chip[data-style="paper-lanterns"]')
    page.wait_for_selector('.gallery-styles .style-chip[data-style="paper-lanterns"][aria-pressed=true]')
    assert page.evaluate('location.hash') == '#/gallery?style=paper-lanterns'
    page.fill('.styles-find input', '')
    assert page.eval_on_selector_all('.gallery-styles .style-chip', CHIPS) == newest[:16] + ['paper-lanterns'], 'picked ones show'

    page.click('.style-sort button[data-sort="az"]')
    names = lambda sel: page.eval_on_selector_all(sel, 'els => els.filter(e => e.dataset.style).map(e => e.querySelector(".swatches + span").textContent)')
    shown = names('.gallery-styles .style-chip')
    assert shown == sorted(shown, key=str.lower) and len(shown) == 17, shown
    page.reload()
    page.wait_for_selector('.gallery-styles .style-chip')
    assert names('.gallery-styles .style-chip') == shown, 'A–Z is remembered'
    go(page, '/new', wait='button.style-chip')
    assert page.locator('.style-sort button[data-sort="az"]').get_attribute('aria-pressed') == 'true'
    listed = names('.newrun button.style-chip')
    assert listed == sorted(listed, key=str.lower), listed
    for width in (1920, 1280, 768, 390):
        page.set_viewport_size({'width': width, 'height': 800})
        for address in ('/gallery', '/styles', f'/styles/{STYLE}'):
            go(page, address)
            assert page.evaluate(WIDE) <= 1, (width, address)
    watch.assert_clean('style picker')
