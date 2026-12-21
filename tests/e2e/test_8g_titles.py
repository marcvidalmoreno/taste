"""Batch titles (21 Dec 2026): a short title per batch in generated/codex/titles.json (titles.dry.json in this dry-run
copy). Click a title on Batches or on the batch page to type your own: Enter saves, Esc cancels, empty goes back to the
automatic one. The namer (local model) never replaces a title Marc typed, and a stale titles file breaks nothing."""
import importlib.util
import json
import time

from conftest import B1, B2, BASE, COPY, assert_no_bad_text, go, post

TITLES = BASE / 'titles.dry.json'
ROW = f'a.batch-row[data-batch="{B1}"]'   # the link loses its href while the title is edited


def retry(fn):
    """Windows: the app swaps the file in (os.replace) while the test reads or removes it for a moment."""
    for _ in range(40):
        try:
            return fn()
        except PermissionError:
            time.sleep(0.1)
    return fn()


def saved():
    return retry(lambda: json.loads(TITLES.read_text(encoding='utf-8'))) if TITLES.exists() else {}


def clear():
    retry(lambda: TITLES.unlink(missing_ok=True))


def app():
    spec = importlib.util.spec_from_file_location('app_titles_under_test', COPY / 'scripts' / 'app.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.DRY_RUN = True
    return mod


def test_edit_a_title_on_batches_and_on_the_batch_page(page, watch):
    clear()
    # A stale file: a deleted batch and an entry that is not an object. Nothing may break or show "undefined".
    TITLES.write_text(json.dumps({'2020-01-01-gone': {'title': 'Gone batch', 'by': 'auto'}, B2: 'oops'}), encoding='utf-8')
    try:
        go(page, '/', '.batch-row')
        assert_no_bad_text(page, 'Batches with a stale titles file')
        before = page.inner_text(f'{ROW} strong')

        # Esc cancels
        page.click(f'{ROW} strong .title-text')
        assert page.url.endswith('/#/'), 'a click on the title edits, it does not open the batch'
        page.fill(f'{ROW} input.title-input', 'Not saved')
        page.keyboard.press('Escape')
        assert page.inner_text(f'{ROW} strong') == before
        assert B1 not in saved()

        # Enter saves, and it is still there after a reload
        page.click(f'{ROW} strong .title-text')
        page.fill(f'{ROW} input.title-input', '  Meadow   at dusk ')
        page.keyboard.press('Enter')
        page.wait_for_function("(s) => document.querySelector(s).innerText.trim() === 'Meadow at dusk'", arg=f'{ROW} strong')
        assert saved()[B1] == {'title': 'Meadow at dusk', 'by': 'marc'}
        go(page, '/', '.batch-row')
        assert page.inner_text(f'{ROW} strong') == 'Meadow at dusk'
        assert page.locator('input.title-input').count() == 0

        # The batch page header shows the title, not the folder name; editing it there works the same
        go(page, f'/b/{B1}', 'h1')
        assert page.inner_text('h1') == 'Meadow at dusk'
        assert 'Meadow at dusk' in page.title()
        page.click('h1 button.title-edit-btn')
        page.fill('h1 input.title-input', 'Quiet meadow, warmer')
        page.keyboard.press('Enter')
        page.wait_for_function("() => document.querySelector('h1').innerText.trim() === 'Quiet meadow, warmer'")
        assert 'Quiet meadow, warmer' in page.inner_text('.crumbs')
        assert saved()[B1]['title'] == 'Quiet meadow, warmer'
        go(page, f'/b/{B1}', 'h1')
        assert page.inner_text('h1') == 'Quiet meadow, warmer'
        assert_no_bad_text(page, 'batch page')

        # Esc on the header cancels; empty goes back to the automatic title (the entry goes)
        page.click('h1 button.title-edit-btn')
        page.fill('h1 input.title-input', 'Nope')
        page.keyboard.press('Escape')
        assert page.inner_text('h1') == 'Quiet meadow, warmer'
        page.click('h1 button.title-edit-btn')
        page.fill('h1 input.title-input', '')
        page.keyboard.press('Enter')
        page.wait_for_selector('h1 input.title-input', state='detached')   # saved: the input is gone
        assert page.inner_text('h1') != 'Quiet meadow, warmer'
        assert B1 not in saved()
        assert_no_bad_text(page, 'after the reset')
        status, _ = post(page, 'batch/title', {'batch': 'no-such-batch', 'title': 'x'})
        assert status == 404
        watch.assert_clean('editing titles')
    finally:
        clear()


def test_the_namer_never_replaces_a_title_marc_wrote():
    a = app()
    clear()
    try:
        assert a.set_title(B1, 'My own name', 'marc')['by'] == 'marc'
        assert a.set_title(B1, 'Auto name', 'auto')['title'] == 'My own name', 'an auto title never replaces an entry'
        assert a.auto_title(B1) is True and a.title_of(B1) == 'My own name', 'the namer skips a named batch'
        assert saved()[B1] == {'title': 'My own name', 'by': 'marc'}
        assert a.set_title(B1, '', 'marc') is None and B1 not in saved(), 'empty = back to the automatic one'
        assert a.auto_title(B1) is True, 'the dry-run stand-in names it again'
        assert saved()[B1]['by'] == 'auto' and saved()[B1]['title']
        assert a.set_title(B1, 'Mine again', 'marc')['title'] == 'Mine again', 'Marc may rename an auto title'
        assert not any(p.name.endswith('.tmp') for p in BASE.iterdir())
    finally:
        clear()


def test_no_two_batches_share_a_title():
    """22 Dec 2026: on a clash the namer adds what tells the batch apart (model, day, then a number)."""
    a = app()
    clear()
    try:
        a.set_title(B2, 'Glass dome, warmer light', 'marc')
        t = a.distinct_title(B1, 'Glass dome, warmer light')
        assert t != 'Glass dome, warmer light' and t.startswith('Glass dome, warmer light · '), t
        assert a.distinct_title(B1, 'glass dome, WARMER light').lower() != 'glass dome, warmer light'
        assert a.distinct_title(B1, 'Something else') == 'Something else'
        assert a.distinct_title(B2, 'Glass dome, warmer light') == 'Glass dome, warmer light', 'its own title is no clash'
    finally:
        clear()


def test_the_namer_reads_colours_as_words():
    import sys
    sys.path.insert(0, str(COPY / 'scripts'))
    import codex_text
    line = 'the colour palette to these colours, dark to light: #2a221f, #7c6256, #b69983, #e2ccb9, #fbf9f6'
    assert codex_text.hex_words(line) == 'the colour palette to these colours, dark to light: brown, tan, cream, white'
    assert codex_text.colour_word('#0f1f4a') == 'dark blue' and codex_text.colour_word('#808080') == 'grey'
