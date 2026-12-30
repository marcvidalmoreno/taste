"""Merge styles (20 Dec 2026): a new style made from 2-4 existing ones, from a style's page ("Merge…"). Codex is never
asked here (the check's app runs with --dry-run, which gives a stand-in blend); the sources must not change."""
import hashlib, json

from conftest import BASE, COPY, api, assert_no_bad_text, go, post

A, B, C = 'quiet-meadow', 'paper-lanterns', 'tin-harbour'
NEW = 'merge-test-blend'


def sha(key):
    return hashlib.sha256((COPY / 'taste' / 'styles' / f'{key}.json').read_bytes()).hexdigest()


def test_merge_two_styles_from_the_style_page(page, watch):
    status, edit = post(page, 'style/apply', {'style': A, 'changes': {'prefer': ['a field only one source has']},
                                              'change': 'merge test: one source has a field the other lacks', 'how': 'words'})
    assert status == 200, edit
    rec = None
    try:
        before = {A: sha(A), B: sha(B), C: sha(C)}
        go(page, f'/styles/{A}')
        page.locator(f'#style-{A}').locator('button', has_text='Merge…').click()
        page.wait_for_selector('dialog[open] #mg-propose')
        boxes = page.locator('dialog[open] .mg-pick')
        assert boxes.count() == 3, 'only styles that are on can be picked (the archived one is not listed)'
        assert page.locator(f'dialog[open] .mg-pick[value="{A}"]').is_checked() and page.locator(f'dialog[open] .mg-pick[value="{A}"]').is_disabled()
        assert page.locator('#mg-propose').is_disabled()   # one style is not a merge
        page.check(f'dialog[open] .mg-pick[value="{B}"]')
        assert page.locator('#mg-propose').is_enabled()
        page.fill('#mg-note', 'the colours of the first, the light of the second')
        page.click('#mg-propose')
        page.wait_for_selector('#mg-final-name', timeout=20000)
        assert 'a field only one source has' in page.input_value('#ns-prefer'), 'the blend has every field any source has'
        page.fill('#mg-final-name', 'Merge test blend')
        page.fill('#ns-mood', 'blended calm')
        page.click('#mg-create')
        page.wait_for_selector('#mg-first-run', timeout=15000)

        made = json.loads((COPY / 'taste' / 'styles' / f'{NEW}.json').read_text(encoding='utf-8'))
        assert made['name'] == 'Merge test blend' and made['mood'] == ['blended calm'] and 'prefer' in made
        assert made['palette'] and len(made['palette']) >= 3
        assert {A: sha(A), B: sha(B), C: sha(C)} == before, 'the source styles must stay as they are'
        assert not (BASE / 'references' / NEW).exists()   # no images or ratings

        hist = api(page, f'styles/history/{NEW}')
        ev = next(e for e in hist['events'] if e['kind'] == 'merge')
        assert ev['of'] == 'Quiet meadow + Paper lanterns', ev
        rec = next(e for e in json.loads((BASE / 'style-edits.json').read_text(encoding='utf-8')) if e['id'] == ev['id'])
        assert rec['how'] == 'merge' and rec['source']['from'] == [A, B]
        for src in (A, B):
            out = [e for e in api(page, f'styles/history/{src}')['events'] if e['kind'] == 'merge-out']
            assert out and out[0]['of'] == 'Merge test blend'
        assert not [e for e in api(page, f'styles/history/{C}')['events'] if e['kind'] == 'merge-out']

        page.keyboard.press('Escape')
        go(page, f'/styles/{NEW}', wait='.timeline li')
        assert 'Made from Quiet meadow + Paper lanterns' in page.inner_text('.timeline')
        go(page, f'/styles/{B}', wait='.timeline li')
        assert 'Merged into Merge test blend' in page.inner_text('.timeline')
        go(page, f'/styles/{NEW}', wait='.sp-origin')
        assert page.inner_text('.sp-origin') == 'Made from Quiet meadow + Paper lanterns'
        for where in ('/styles', '/guide'):
            go(page, where)
            assert_no_bad_text(page, where)

        status, _ = post(page, 'style/undo', {'id': rec['id']})
        assert status == 200
        assert not (COPY / 'taste' / 'styles' / f'{NEW}.json').exists(), 'Undo sets the new style aside'
        assert {A: sha(A), B: sha(B), C: sha(C)} == before
        assert not [e for e in api(page, f'styles/history/{B}')['events'] if e['kind'] == 'merge-out' and not e['undone']]
        rec = None
        watch.assert_clean('merge')
    finally:
        if rec:
            post(page, 'style/undo', {'id': rec['id']})
        post(page, 'style/undo', {'id': edit['id']})


def test_merge_needs_two_to_four_styles_that_are_on(page):
    for styles in ([A], [A, A], [A, B, C, 'x', 'y'], [A, 'old-test-style'], [A, 'no-such-style'], 'quiet-meadow'):
        status, body = post(page, 'style/merge/propose', {'styles': styles})
        assert status == 400, (styles, status, body)
    status, body = post(page, 'style/merge/create', {'from': [A], 'style': {'name': 'x'}})
    assert status == 400, body
    status, body = post(page, 'style/merge/create', {'from': [A, B], 'style': {'name': ''}})
    assert status == 400, body
