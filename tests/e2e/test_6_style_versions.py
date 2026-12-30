"""Style page A (18 Dec 2026): a style's recipe at any recorded version, Restore (a new logged step with Undo), Fork from
here, palette and reference images on top. Versions are rebuilt from the app's edit log (generated/codex/style-edits.json)."""
import hashlib, json

from conftest import BASE, COPY, api, assert_no_bad_text, go, post

STYLE = 'paper-lanterns'
FILE = COPY / 'taste' / 'styles' / f'{STYLE}.json'


def sha():
    return hashlib.sha256(FILE.read_bytes()).hexdigest()


def edit(page, change, **fields):
    status, rec = post(page, 'style/apply', {'style': STYLE, 'changes': fields, 'change': change, 'how': 'words'})
    assert status == 200, rec
    return rec


def undo_all(page, recs):
    for rec in reversed(recs):
        post(page, 'style/undo', {'id': rec['id']})


def open_versions(page, key=STYLE):
    """The style's page with every version on screen: over 4, the older ones are folded."""
    page.goto('about:blank')   # the same address again would keep the version being looked at
    go(page, f'/styles/{key}', wait='.sp-versions .timeline li')
    if page.locator('.sp-versions .older').count():
        page.click('.sp-versions .older')


def row(page, text):
    return page.locator('.timeline li', has_text=text).first


def test_view_restore_and_undo_leave_the_file_as_it_was(page, watch):
    original = json.loads(FILE.read_text(encoding='utf-8'))   # the fixture is not in the app's file format: compare the content
    recs = [edit(page, 'versions test one', mood=['quiet harbour']),
            edit(page, 'versions test two', mood=['loud harbour'], prefer=['empty piers']),   # adds a field the first version lacks
            edit(page, 'versions test three', mood=['still harbour'])]
    try:
        after_edits = sha()
        open_versions(page)
        assert page.locator('.timeline li .ver-actions').count() >= 3
        assert 'Restore' in row(page, 'versions test one').inner_text() and 'Fork from here' in row(page, 'versions test one').inner_text()
        assert row(page, 'versions test three').locator('button', has_text='Restore').count() == 0   # the current version

        mtime = FILE.stat().st_mtime_ns
        row(page, 'versions test one').locator('button', has_text='View').click()
        page.wait_for_selector('.viewing')
        assert 'nothing changed yet' in page.inner_text('.viewing') and 'Looking at' in page.inner_text('.viewing')
        assert 'quiet harbour' in page.inner_text('.sp-recipe') and 'changed here' in page.inner_text('.sp-recipe')
        assert FILE.stat().st_mtime_ns == mtime and sha() == after_edits   # viewing changes nothing

        row(page, 'versions test one').locator('button', has_text='Restore').click()
        page.wait_for_selector('#toasts button:has-text("Undo")', timeout=10000)
        data = json.loads(FILE.read_text(encoding='utf-8'))
        assert data['mood'] == ['quiet harbour'] and 'prefer' not in data   # the field the version lacked is gone
        log = json.loads((BASE / 'style-edits.json').read_text(encoding='utf-8'))
        restore = [e for e in log if e['style'] == STYLE and e['how'] == 'restore'][-1]
        assert len(log) >= len(recs) + 1 and all(e['id'] != restore['id'] for e in recs)   # a new step: nothing rewritten
        page.wait_for_selector('.timeline li:has-text("Restored the")')

        page.click('#toasts button:has-text("Undo")')
        for _ in range(40):
            if sha() == after_edits:
                break
            page.wait_for_timeout(250)
        assert sha() == after_edits, 'Undo of a Restore must give the file back byte for byte'
        assert_no_bad_text(page, 'versions')
        watch.assert_clean('restore and undo')
    finally:
        undo_all(page, recs)
    assert json.loads(FILE.read_text(encoding='utf-8')) == original


def test_fork_from_a_past_version(page, watch):
    recs = [edit(page, 'fork version one', mood=['dusk harbour']), edit(page, 'fork version two', mood=['noon harbour'])]
    fork = None
    try:
        open_versions(page)
        row(page, 'fork version one').locator('button', has_text='Fork from here').click()
        page.wait_for_selector('dialog[open] #fk-name')
        assert 'as of' in page.inner_text('dialog[open] header')
        page.fill('#fk-name', 'Versions test fork')
        page.click('#fk-copy')
        page.wait_for_selector('#ns-mood')
        assert 'dusk harbour' in page.input_value('#ns-mood')   # that version's words, not the current ones
        page.click('button:has-text("Create fork")')
        page.wait_for_selector('#fk-first-run', timeout=15000)
        made = json.loads((COPY / 'taste' / 'styles' / 'versions-test-fork.json').read_text(encoding='utf-8'))
        assert made['mood'] == ['dusk harbour']
        hist = api(page, 'styles/history/versions-test-fork')
        fork = next(e for e in hist['events'] if e['kind'] == 'fork')
        assert fork['of_version'] and fork['of'] == 'Paper lanterns'
        page.keyboard.press('Escape')
        open_versions(page, 'versions-test-fork')
        assert 'Forked from Paper lanterns, ' in page.inner_text('.timeline')
        assert_no_bad_text(page, 'fork history')
        watch.assert_clean('fork from here')
    finally:
        if fork:
            post(page, 'style/undo', {'id': fork['id']})
        undo_all(page, recs)


def test_styles_without_versions_references_or_a_file_still_open(page, watch):
    from PIL import Image
    folder = BASE / 'references' / 'tin-harbour'
    folder.mkdir(parents=True, exist_ok=True)
    for i in (1, 2):
        Image.new('RGB', (40, 30), (60 * i, 90, 140)).save(folder / f'ref-{i}.jpg')
    try:
        for key, expect in (('old-test-style', 'No recorded versions'), ('quiet-meadow', 'No recorded versions'), ('tin-harbour', 'Started from')):
            go(page, f'/styles/{key}')
            page.wait_for_selector(f'#style-{key} .sp-main :text("Versions")')
            page.wait_for_function('(t) => document.querySelector(".style-page").innerText.includes(t)', arg=expect, timeout=8000)
            assert_no_bad_text(page, key)
        assert page.locator('.sp-started img').count() == 2
        page.wait_for_function('[...document.querySelectorAll(".sp-started img")].every(i => i.complete && i.naturalWidth > 0)', timeout=10000)
        go(page, '/styles/quiet-meadow')
        assert page.locator('.sp-started').count() == 0   # no references: nothing shown
        watch.assert_clean('styles without versions')
    finally:
        for p in folder.glob('ref-*.jpg'):
            p.unlink()
        folder.rmdir()


def test_the_style_page_does_not_overflow(page, watch):
    recs = [edit(page, 'width test one', mood=['wide harbour']), edit(page, 'width test two', mood=['narrow harbour'])]
    try:
        for width in (1920, 1280, 768, 390):
            page.set_viewport_size({'width': width, 'height': 900})
            open_versions(page)
            row(page, 'width test one').locator('button', has_text='View').click()
            page.wait_for_selector('.viewing')
            over = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
            assert over <= 0, f'{width}px: the page is {over}px too wide'
        watch.assert_clean('widths')
    finally:
        page.set_viewport_size({'width': 1280, 'height': 800})
        undo_all(page, recs)
