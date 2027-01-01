"""Edit in Suggestions (1 Jan 2027): each part Codex proposes can be reworded before Apply, as in "Change the style"."""
import csv
import json
from contextlib import contextmanager

from conftest import B1, B3, BASE, COPY, api, assert_no_bad_text, go, post
from test_9za_edit_recipe import Held

MEADOW, HARBOUR = 'quiet-meadow', 'tin-harbour'
RATINGS = BASE / 'ratings.csv'
ROUND = [BASE / 'distil-run.dry.json', BASE / 'distil-run.dry.last.json']
WIDE = 'document.documentElement.scrollWidth - document.documentElement.clientWidth'


def style_json(style):
    return json.loads((COPY / 'taste' / 'styles' / f'{style}.json').read_text(encoding='utf-8'))


def card(page, name):
    return page.locator('.distil-card', has=page.locator('h2', has_text=name))


@contextmanager
def rated():
    """Two ratings for each of two styles and no round open; the ratings are put back afterwards."""
    before = RATINGS.read_bytes()
    with open(RATINGS, encoding='utf-8', newline='') as fh:
        header = csv.DictReader(fh).fieldnames
    with open(RATINGS, 'w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, header, restval='')
        w.writeheader()
        for batch, style in ((B1, MEADOW), (B3, HARBOUR)):
            for i, mark in ((1, 'keep'), (2, 'no')):
                w.writerow({'date': '2026-01-05', 'batch': batch, 'number': i, 'name': f'{style}-{i}', 'style': style, 'mode': 'batch', 'rating': mark})
    try:
        yield
    finally:
        RATINGS.write_bytes(before)


def close_round(page):
    """Skip what still waits, so the round closes and the next test starts clean."""
    for style, c in ((api(page, 'distil/state')['run'] or {}).get('styles') or {}).items():
        if c['status'] == 'ready':
            post(page, 'distil/decide', {'style': style, 'action': 'skip'})
    for f in ROUND:
        f.unlink(missing_ok=True)


def test_edit_a_suggestion_then_apply_and_undo(page, watch):
    original, other = style_json(MEADOW), style_json(HARBOUR)
    now = original.get('prefer') or []
    with rated():
        try:
            go(page, '/suggestions', wait='.distil-page')
            page.click('button:has-text("Look now")')
            page.wait_for_function("() => document.querySelectorAll('.distil-card [data-edit]').length === 2", timeout=30000)
            one = card(page, 'Quiet meadow')
            apply, hint = one.locator('[data-focus$="-apply"]'), one.locator('.se-hint')
            box = one.locator('textarea')
            one.locator('[data-edit]').click()
            assert page.evaluate('document.activeElement.id') == f'sg-edit-{MEADOW}-prefer'
            assert card(page, 'Tin harbour').locator('textarea').count() == 0            # one part opens, not the other card's
            proposed = box.input_value().split('\n')
            assert proposed[:-1] == now and proposed[-1].startswith('dry run')
            box.fill('\n'.join([*now, 'one tree, far away']))
            assert 'one tree, far away' in one.locator('.words-diff ins').inner_text()
            one.locator('[data-edit]').click()                                           # Done: marked again, with a way back
            assert page.evaluate('document.activeElement.dataset.edit') == f'{MEADOW}-prefer'
            one.locator('[data-reset]').click()
            assert 'dry run' in one.locator('.field-diff').inner_text() and one.locator('[data-reset]').count() == 0
            one.locator('[data-edit]').click()
            box.fill('\n'.join(now))
            assert apply.is_disabled() and hint.inner_text() == 'Nothing would change'
            box.fill('x' * 601)
            assert apply.is_disabled() and 'over 600 characters' in hint.inner_text()
            box.fill('one tree, far away')
            assert apply.is_enabled() and hint.inner_text() == ''
            one.locator('input[type=checkbox]').uncheck()
            assert box.count() == 0 and one.locator('[data-edit]').count() == 0
            assert apply.is_disabled() and hint.inner_text() == 'Nothing is ticked'
            one.locator('input[type=checkbox]').check()
            assert box.input_value() == 'one tree, far away'                             # unticking loses nothing
            go(page, '/styles')
            go(page, '/suggestions', wait='.distil-card')
            assert box.input_value() == 'one tree, far away'                             # nor does another page
            assert style_json(MEADOW) == original                                        # nothing is written before Apply
            held = Held(page, 'distil/decide')
            apply.click()
            held.wait()
            assert apply.inner_text() == 'Applying…' and apply.is_disabled() and one.locator('[data-focus$="-skip"]').is_disabled()   # the click is answered at once
            held.go()
            one.locator('button:has-text("Undo")').wait_for(timeout=15000)
            assert style_json(MEADOW) == {**original, 'prefer': ['one tree, far away']} and style_json(HARBOUR) == other
            one.locator('button:has-text("Undo")').click()
            page.wait_for_function("() => /Style edit undone/.test(document.body.innerText)", timeout=10000)
            assert style_json(MEADOW) == original
            assert_no_bad_text(page, 'Suggestions after an edit')
            watch.assert_clean('edit a suggestion')
        finally:
            close_round(page)


def test_typing_survives_codex_still_working(page, watch):
    """While Codex works the page reads the round every 2 s and draws it again: not under an open text box that has the cursor."""
    before = {'description': 'A calm field.', 'light': ['soft', 'low']}
    ready = {'status': 'ready', 'n': 2, 'up': 1, 'down': 1, 'summary': 'Calmer.', 'before': before,
             'changes': {'description': 'A calm, wide field.', 'light': ['soft', 'low and warm']}}
    state = {'run': {'started': '2026-01-05 10:00', 'running': True, 'styles': {MEADOW: ready, HARBOUR: {'status': 'thinking', 'n': 2, 'up': 1, 'down': 1}}},
             'last': None, 'since': {}, 'total': 4, 'due': 20, 'min': 2, 'marked': None, 'dry_run': True}
    reads = []
    page.route('**/api/distil/state', lambda r: (reads.append(1), r.fulfill(json=state)))

    def next_read():
        n = len(reads)
        with page.expect_response('**/api/distil/state', timeout=6000):
            pass
        page.wait_for_timeout(150)
        assert len(reads) > n

    go(page, '/suggestions', wait='.distil-card')
    page.set_viewport_size({'width': 390, 'height': 844})
    light = page.locator(f'#sg-edit-{MEADOW}-light')
    page.click(f'[data-edit="{MEADOW}-light"]')
    light.evaluate('(e) => { e.setSelectionRange(4, 4); window.box = e; }')
    page.keyboard.type(' dawn\n')                                                       # an empty line in the middle of typing
    state['run']['styles'][HARBOUR] = {**ready, 'n': 1}                                # the second answer arrives meanwhile
    next_read()
    assert page.evaluate('document.activeElement === window.box && window.box.isConnected')
    page.keyboard.type('x')
    assert light.input_value() == 'soft dawn\nx\nlow and warm'
    assert page.evaluate(WIDE) <= 1
    state['run']['running'] = False
    next_read()
    assert light.input_value() == 'soft dawn\nx\nlow and warm'
    page.click(f'[data-edit="{MEADOW}-light"]')                                         # Done: the page catches up, the words stay
    page.wait_for_selector('.distil-card:has-text("Tin harbour") [data-edit]', timeout=6000)
    assert 'soft dawn' in card(page, 'Quiet meadow').inner_text()
    page.click(f'[data-edit="{MEADOW}-description"]')
    page.fill(f'#sg-edit-{MEADOW}-description', 'x' * 300)                              # one long word stays inside a phone
    assert page.evaluate(WIDE) <= 1
    page.fill(f'#sg-edit-{MEADOW}-description', '')
    one = card(page, 'Quiet meadow')
    assert one.locator('[data-focus$="-apply"]').is_disabled() and one.locator('.se-hint').inner_text() == "Description can't be empty"
    state['run'] = {**state['run'], 'started': '2026-01-06 10:00'}                      # a new round starts without the old words
    go(page, '/styles')
    go(page, '/suggestions', wait='.distil-card')
    assert page.locator('.distil-card textarea').count() == 0 and 'soft dawn' not in page.inner_text('.distil-page')
    watch.assert_clean('typing while Codex works')
