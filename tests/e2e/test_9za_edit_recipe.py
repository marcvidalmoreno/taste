"""Edit the words of a recipe (1 Jan 2027): the whole recipe on the style's page, and every proposed field or added line in
"Change the style" before Apply."""
import json

from conftest import BASE, COPY, assert_no_bad_text, go, post
from test_8_pictures import pictures

STYLE = 'tin-harbour'
FILE = COPY / 'taste' / 'styles' / f'{STYLE}.json'
WIDE = 'document.documentElement.scrollWidth - document.documentElement.clientWidth'
APPLY = 'dialog.style-edit[open] footer button:has-text("Apply to the style")'


def style_json():
    return json.loads(FILE.read_text(encoding='utf-8'))


def last_edit():
    return next(e for e in reversed(json.loads((BASE / 'style-edits.json').read_text(encoding='utf-8'))) if e['style'] == STYLE)


def open_page(page):
    page.goto('about:blank')
    go(page, f'/styles/{STYLE}', wait='.sp-versions h2')


def undo_from_message(page):
    page.click('#toasts button:has-text("Undo")')
    page.wait_for_function("() => /Style edit undone/.test(document.body.innerText)", timeout=10000)


def propose(page, change='fewer masts'):
    page.locator(f'#style-{STYLE} button', has_text='Change this style…').click()
    page.fill('#se-change', change)
    page.click('#se-propose')
    page.wait_for_selector('dialog.style-edit[open] [data-edit="prefer"]', timeout=30000)


def test_edit_the_recipe_on_the_style_page_then_undo(page, watch):
    original = style_json()
    open_page(page)
    page.click('.sp-edit')
    save = page.locator('.sp-editor-foot .btn.main')
    assert page.evaluate('document.activeElement.id') == 'sp-edit-description'
    assert save.is_disabled() and 'Nothing changed yet' in page.inner_text('.sp-editor-foot')
    assert page.input_value('#sp-edit-light').split('\n') == original['light']      # one line is one option
    page.fill('#sp-edit-mood', 'quiet\n\n  very   still \n')
    page.fill('#sp-edit-prefer', 'one boat, far away')
    assert page.locator('.sp-editor .words-diff ins').count() >= 1                  # the change is marked under the field
    assert page.locator('.sp-editor .words-diff li:not(:has(ins, del))').count() == 0   # and only the change
    assert 'Changes Mood and Lean towards' in page.inner_text('.sp-editor-foot')
    assert style_json() == original                                                 # nothing is written before Save
    save.click()
    page.wait_for_selector('#toasts button:has-text("Undo")', timeout=15000)
    page.wait_for_selector('.sp-edit')
    now = style_json()
    assert now == {**original, 'mood': ['quiet', 'very still'], 'prefer': ['one boat, far away']}
    assert 'very still' in page.inner_text('.sp-recipe')                             # the new words are there at once
    page.wait_for_selector('.timeline li:has-text("Edited by hand")')               # the version follows with the redraw
    undo_from_message(page)
    assert style_json() == original
    assert_no_bad_text(page, 'style page after an edit')
    watch.assert_clean('edit the recipe')


def test_save_waits_while_a_field_is_empty_or_a_line_too_long(page, watch):
    open_page(page)
    page.click('.sp-edit')
    save = page.locator('.sp-editor-foot .btn.main')
    page.fill('#sp-edit-light', '')
    assert save.is_disabled() and "Light can't be empty" in page.inner_text('.sp-editor-foot')
    page.fill('#sp-edit-light', 'x' * 601)
    assert save.is_disabled() and 'over 600 characters' in page.inner_text('.sp-editor-foot')
    page.fill('#sp-edit-light', 'x' * 600)
    assert save.is_enabled()
    page.click('.sp-editor-foot button:has-text("Cancel")')
    watch.assert_clean('what Save waits for')


def test_edits_survive_a_redraw_another_page_and_cancel(page, watch):
    original = style_json()
    open_page(page)
    page.click('.sp-edit')
    page.fill('#sp-edit-mood', 'kept while away')
    page.click('.sp-back')
    page.wait_for_selector('.style-list')
    post(page, 'style/apply', {'style': STYLE, 'changes': {'light': ['changed elsewhere']}, 'change': 'elsewhere', 'how': 'words'})
    rec = last_edit()
    page.go_back()
    page.wait_for_selector('#sp-edit-mood')
    page.wait_for_function("() => document.querySelector('#sp-edit-light').value === 'changed elsewhere'", timeout=8000)   # an untouched field follows
    assert page.input_value('#sp-edit-mood') == 'kept while away'
    assert 'Changes Mood' in page.inner_text('.sp-editor-foot') and 'Light' not in page.inner_text('.sp-editor-foot')
    page.click('.sp-editor-foot button:has-text("Cancel")')
    assert page.locator('.sp-editor').count() == 0 and 'kept while away' not in page.inner_text('.sp-recipe')
    page.click('#toasts button:has-text("Undo")')                                   # Cancel can be taken back
    page.wait_for_selector('#sp-edit-mood')
    assert page.input_value('#sp-edit-mood') == 'kept while away'
    page.click('.sp-editor-foot button:has-text("Cancel")')
    post(page, 'style/undo', {'id': rec['id']})
    assert style_json() == original
    watch.assert_clean('a draft that survives')


def test_an_older_version_has_no_edit_and_a_phone_has_no_sideways_scroll(page, watch):
    status, rec = post(page, 'style/apply', {'style': STYLE, 'changes': {'mood': ['for the phone']}, 'change': 'phone', 'how': 'words'})
    assert status == 200, rec
    page.set_viewport_size({'width': 390, 'height': 844})
    open_page(page)
    page.click('.sp-edit')
    page.fill('#sp-edit-mood', 'a long mood ' * 20)
    assert page.evaluate(WIDE) <= 1
    foot = page.locator('.sp-editor-foot').bounding_box()
    assert foot['y'] + foot['height'] <= 845, foot                                  # Save stays in the window
    page.locator('.timeline li', has_text='phone').locator('button', has_text='View').first.click()
    page.wait_for_selector('.viewing')
    assert page.locator('.sp-edit, .sp-editor').count() == 0                        # looking at a version: reading only
    page.click('.viewing button:has-text("Back to now")')
    page.wait_for_selector('.sp-editor')                                            # the edit is still there
    page.click('.sp-editor-foot button:has-text("Cancel")')
    post(page, 'style/undo', {'id': rec['id']})
    watch.assert_clean('versions and a phone')


def test_edit_a_proposed_field_before_applying(page, watch):
    original = style_json()
    open_page(page)
    propose(page)
    page.click('dialog[open] [data-edit="prefer"]')
    box = page.locator('#se-edit-prefer')
    assert box.input_value().split('\n') == [*(original.get('prefer') or []), 'fewer masts']
    box.fill('\n'.join([*(original.get('prefer') or []), 'two masts at most']))
    assert 'two masts at most' in page.inner_text('dialog[open] .words-diff ins')
    page.click('dialog[open] [data-edit="prefer"]')                                 # Done: marked again, with a way back
    page.click('dialog[open] [data-reset="prefer"]')
    assert 'fewer masts' in page.inner_text('dialog[open] .field-diff')
    page.click('dialog[open] [data-edit="prefer"]')
    page.locator('#se-edit-prefer').fill('\n'.join(original.get('prefer') or []))
    assert page.locator(APPLY).is_disabled()                                        # back to today's words: nothing to apply
    page.locator('#se-edit-prefer').fill('two masts at most')
    page.uncheck('dialog[open] [data-field="prefer"]')
    assert page.locator('#se-edit-prefer, dialog[open] [data-edit="prefer"]').count() == 0 and page.locator(APPLY).is_disabled()
    page.check('dialog[open] [data-field="prefer"]')
    assert page.locator('#se-edit-prefer').input_value() == 'two masts at most'     # unticking loses nothing
    page.click(APPLY)
    page.wait_for_selector('#toasts button:has-text("Undo")', timeout=15000)
    assert style_json() == {**original, 'prefer': ['two masts at most']} and last_edit()['how'] == 'codex'
    undo_from_message(page)
    assert style_json() == original
    watch.assert_clean('edit a proposed field')


def test_edit_an_added_line_before_applying(page, watch, tmp_path):
    original = style_json()
    open_page(page)
    page.locator(f'#style-{STYLE} button', has_text='Change this style…').click()
    page.set_input_files('dialog[open] #se-pics', pictures(tmp_path, 1))
    page.wait_for_selector('dialog[open] [data-mode="widen"][aria-pressed="true"]')
    page.click('#se-propose')
    page.wait_for_selector('dialog[open] [data-edit="light:0"]', timeout=30000)
    page.click('dialog[open] [data-edit="light:0"]')
    page.fill('#se-edit-light-0', 'low sun through fog')
    page.click('dialog[open] [data-edit="light:0"]')
    page.click('dialog[open] [data-edit="composition:0"]')
    page.fill('#se-edit-composition-0', '')                                         # an emptied line is left out
    page.click(APPLY)
    page.wait_for_selector('#toasts button:has-text("Undo")', timeout=15000)
    now = style_json()
    assert now['light'] == original['light'] + ['low sun through fog']
    assert now['composition'] == original['composition'] + ['dry run: a second new framing']
    undo_from_message(page)
    assert style_json() == original
    watch.assert_clean('edit an added line')


def test_a_long_line_is_kept_whole(page):
    """A list line over 300 characters was cut on Apply, also when only another line of its list had changed."""
    original, long = style_json(), 'calm ' * 80 + 'sea'
    status, rec = post(page, 'style/apply', {'style': STYLE, 'changes': {'mood': [long, 'still']}, 'change': 'long', 'how': 'words'})
    assert status == 200 and style_json()['mood'] == [long, 'still'], rec
    post(page, 'style/undo', {'id': rec['id']})
    assert style_json() == original


class Held:
    """A request that waits until let go, so what the page shows meanwhile can be read."""
    def __init__(self, page, path):
        self.page, self.path, self.routes = page, f'**/api/{path}', []
        page.route(self.path, lambda route: self.routes.append(route))

    def wait(self):
        for _ in range(50):
            if self.routes:
                return self
            self.page.wait_for_timeout(50)
        raise AssertionError('the request was never sent')

    def go(self, **fail):
        for r in self.routes:
            r.fulfill(**fail) if fail else r.continue_()
        self.page.unroute(self.path)


def spinner(page, sel):
    return page.eval_on_selector(sel, "e => { const s = getComputedStyle(e, '::before'); return s.display !== 'none' && s.backgroundImage !== 'none' && parseFloat(s.width) > 0; }")


def test_every_save_answers_the_click_at_once(page, watch):
    """Save looked dead until the style was written (Marc, 1 Jan 2027)."""
    original, save = style_json(), '.sp-editor-foot .btn.main'
    watch.strict = False                                                            # one save fails on purpose
    open_page(page)
    page.click('.sp-edit')
    page.fill('#sp-edit-mood', 'answers at once')
    held = Held(page, 'style/apply')
    page.click(save)
    held.wait()
    assert page.inner_text(save) == 'Saving…' and page.locator(save).is_disabled() and spinner(page, save)
    assert page.locator('#sp-edit-mood').get_attribute('readonly') is not None and page.locator('.sp-editor-foot button').first.is_disabled()
    held.go(status=500, json={'error': 'the disk is full'})                         # it fails: everything is back, nothing is lost
    page.wait_for_function("(s) => document.querySelector(s).textContent === 'Save' && !document.querySelector(s).disabled", arg=save)
    assert page.input_value('#sp-edit-mood') == 'answers at once' and page.locator('#sp-edit-mood').is_editable()
    slow = Held(page, f'styles/history/{STYLE}')                                    # the page's own reading is slow: the new words don't wait for it
    page.click(save)
    page.wait_for_selector('.sp-edit')
    assert 'answers at once' in page.inner_text('.sp-recipe')
    slow.wait().go()
    held = Held(page, 'style/undo')
    page.click('#toasts button:has-text("Undo")')
    held.wait()
    assert 'Undoing…' in page.inner_text('#toasts')
    held.go()
    page.wait_for_function("() => /Style edit undone/.test(document.body.innerText) && !/Undoing/.test(document.body.innerText)", timeout=10000)
    assert style_json() == original

    open_page(page)                                                                 # without the first undo's message
    propose(page)
    held = Held(page, 'style/apply')
    page.click(APPLY)
    held.wait()
    main = 'dialog.style-edit[open] footer button[aria-busy=true]'
    assert page.inner_text(main) == 'Applying…' and spinner(page, main)
    held.go()
    page.wait_for_selector('#toasts button:has-text("Undo")', timeout=15000)
    undo_from_message(page)
    assert style_json() == original


def test_restore_answers_the_click_at_once(page, watch):
    original = style_json()
    recs = [post(page, 'style/apply', {'style': STYLE, 'changes': {'mood': [m]}, 'change': m, 'how': 'words'})[1] for m in ('restore one', 'restore two')]
    open_page(page)
    page.locator('.timeline li', has_text='restore one').locator('button', has_text='Restore').click(trial=True)
    held = Held(page, 'style/restore')
    page.locator('.timeline li', has_text='restore one').locator('button', has_text='Restore').click()
    held.wait()
    assert page.inner_text('.timeline button[aria-busy=true]') == 'Restoring…'
    held.go()
    undo_from_message(page)
    for rec in reversed(recs):
        post(page, 'style/undo', {'id': rec['id']})
    assert style_json() == original
    watch.assert_clean('restore answers')
