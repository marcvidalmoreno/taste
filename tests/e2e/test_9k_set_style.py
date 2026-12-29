"""Set style… (29 Dec 2026): an image with no style gets one from the heading of the large view, with its whole batch
by default; its past thumbs count for the style, an Up becomes an example, and Undo takes it all back."""
import csv, datetime, importlib.util, json, shutil

import pytest

from conftest import B1, BASE, COPY, api, go, post, ratings_rows
from test_2_actions import item, post_mark, wait_until

B = '2026-01-08-no-style'
RUNS, KEPT = BASE / 'runs.csv', BASE / 'kept.json'


def runs_of(batch):
    return {r['name']: r for r in csv.DictReader(open(RUNS, encoding='utf-8')) if r['batch'] == batch}


def kept_of(batch):
    return {(k['name'], k['style']) for k in json.loads(KEPT.read_text(encoding='utf-8')) if k['batch'] == batch} if KEPT.exists() else set()


def styles_of_marks(batch):
    return {r['name']: r['style'] for r in ratings_rows() if r['batch'] == batch}


@pytest.fixture
def unstyled(page):
    """Four images: p1 (Up), p2 (Down) and p3 with no style, p4 already in Tin harbour."""
    src = sorted((BASE / B1).glob('*.png'))[0]
    (BASE / B).mkdir()
    files = [RUNS, BASE / 'ratings.csv', KEPT, BASE / 'examples-out.json']
    before = {f: f.read_bytes() if f.exists() else None for f in files}
    head = next(csv.reader(open(RUNS, encoding='utf-8')))
    with open(RUNS, 'a', encoding='utf-8', newline='') as fh:
        for i in range(1, 5):
            shutil.copy(src, BASE / B / f'p{i}.png')
            row = {'date': '2026-01-08', 'time': f'10:0{i}', 'batch': B, 'name': f'p{i}', 'mode': 'remix', 'ok': 'yes', 'width': 320,
                   'height': 180, 'style': 'tin-harbour' if i == 4 else '', 'prompt': f'Fake prompt, "quoted", {i}', 'route': 'codex'}
            csv.writer(fh).writerow([row.get(k, '') for k in head])
    assert post_mark(page, B, 'p1', 'keep', 'calm') == 200 and post_mark(page, B, 'p2', 'no') == 200
    yield
    shutil.rmtree(BASE / B, ignore_errors=True)
    for f, data in before.items():
        f.write_bytes(data) if data is not None else f.unlink(missing_ok=True)


def pick(page, style):
    page.click('dialog.viewer[open] .panel-head .set-style')
    page.wait_for_selector('dialog.set-style-dialog[open]')
    page.click(f'dialog.set-style-dialog [data-style="{style}"]')
    page.wait_for_selector('dialog.set-style-dialog', state='detached')


@pytest.mark.parametrize('address', [f'/b/{B}/p1', f'/gallery/{B}/p1'])
def test_set_style_for_the_whole_batch_and_undo(page, watch, unstyled, address):
    runs0, marks0 = RUNS.read_bytes(), (BASE / 'ratings.csv').read_bytes()
    assert kept_of(B) == set(), 'an Up with no style is nobody\'s example'
    go(page, address, wait='dialog.viewer[open] .panel-head .set-style')
    page.click('dialog.viewer[open] .panel-head .set-style')
    page.wait_for_selector('dialog.set-style-dialog[open]')
    assert 'All 3 images with no style in this batch' in page.inner_text('dialog.set-style-dialog .whole-batch')
    assert page.is_checked('dialog.set-style-dialog .whole-batch input')
    assert page.locator('dialog.set-style-dialog [data-style="old-test-style"]').count() == 0, 'a switched-off style is offered'
    page.fill('dialog.set-style-dialog input[type=search]', 'quiet')
    assert page.locator('dialog.set-style-dialog .style-chip').count() == 1
    page.click('dialog.set-style-dialog [data-style="quiet-meadow"]')

    # The heading, Remix and "Change the style" follow without a reload.
    page.wait_for_selector('dialog.viewer[open] .panel-head h2 a:has-text("Quiet meadow")')
    assert 'example of Quiet meadow' in page.inner_text('dialog.viewer[open] .mark-box .status')
    page.click('dialog.viewer[open] .actions .more-btn')
    page.locator('.more-list:popover-open button', has_text='Change the style').wait_for()
    page.keyboard.press('Escape')
    page.wait_for_function("() => !document.querySelector('.more-list:popover-open')")
    page.keyboard.press('r')
    page.wait_for_selector('dialog.remix[open] button.make')
    assert 'Quiet meadow' in page.inner_text('dialog.remix[open] hgroup p') and not page.locator('#rx-style').count()
    page.keyboard.press('Escape')
    page.wait_for_selector('dialog.remix', state='detached')

    # Only the three with no style changed, and only that column; the thumbs moved along, the Up is an example.
    assert {n: r['style'] for n, r in runs_of(B).items()} == {'p1': 'quiet-meadow', 'p2': 'quiet-meadow', 'p3': 'quiet-meadow', 'p4': 'tin-harbour'}
    assert styles_of_marks(B) == {'p1': 'quiet-meadow', 'p2': 'quiet-meadow'}
    assert kept_of(B) == {('p1', 'quiet-meadow')}
    assert len(RUNS.read_bytes()) == len(runs0) + 3 * len('quiet-meadow'), 'something else in runs.csv changed'
    assert item(page, B, 'p1')['draft']['why'] == 'calm'

    page.click('.toast button:has-text("Undo")')
    page.wait_for_selector('dialog.viewer[open] .panel-head .set-style')
    assert RUNS.read_bytes() == runs0 and (BASE / 'ratings.csv').read_bytes() == marks0, 'Undo did not leave the files as they were'
    assert kept_of(B) == set()
    watch.assert_clean('set style')


def test_set_style_for_one_image(page, watch, unstyled):
    go(page, f'/b/{B}/p3', wait='dialog.viewer[open] .panel-head .set-style')
    page.click('dialog.viewer[open] .panel-head .set-style')
    page.uncheck('dialog.set-style-dialog .whole-batch input')
    page.click('dialog.set-style-dialog [data-style="paper-lanterns"]')
    page.wait_for_selector('dialog.viewer[open] .panel-head h2 a:has-text("Paper lanterns")')
    assert {n: r['style'] for n, r in runs_of(B).items()} == {'p1': '', 'p2': '', 'p3': 'paper-lanterns', 'p4': 'tin-harbour'}
    status, _ = post(page, 'image/style', {'batch': B, 'names': ['p3', 'p4'], 'style': 'quiet-meadow'})
    assert status == 409, 'an existing style was overwritten'
    for body, want in (({'batch': B, 'names': ['p1'], 'style': 'old-test-style'}, 400), ({'batch': B, 'names': ['p1'], 'style': '../taste'}, 400),
                       ({'batch': B, 'names': ['nope'], 'style': 'quiet-meadow'}, 404), ({'batch': 'nope', 'names': ['p1'], 'style': 'quiet-meadow'}, 404)):
        assert post(page, 'image/style', body)[0] == want, body
    assert post(page, 'image/style/undo', {'id': 'nope'})[0] == 404
    watch.assert_clean('set style for one image')


def test_set_style_on_a_picture_of_yours(page, watch):
    """An added picture has no row in the run log: it gets one that no model and no limit counts."""
    batch = f'{datetime.date.today():%Y-%m-%d}-my-pictures'
    (BASE / batch).mkdir(exist_ok=True)
    f = BASE / batch / 'picture-99.png'
    shutil.copy(sorted((BASE / B1).glob('*.png'))[1], f)
    runs0 = RUNS.read_bytes()
    try:
        made = lambda: {m['key']: m['images'] for m in api(page, 'models')['models']}   # noqa: E731
        before, today = made(), api(page, 'image-limit').get('images')
        go(page, f'/b/{batch}/picture-99', wait='dialog.viewer[open] .panel-head .set-style')
        pick(page, 'tin-harbour')
        page.wait_for_selector('dialog.viewer[open] .panel-head h2 a:has-text("Tin harbour")')
        wait_until(lambda: runs_of(batch).get('picture-99', {}).get('style') == 'tin-harbour', 'a row with the style')
        assert item(page, batch, 'picture-99')['model'] == '', 'shown as made by a model'
        assert made() == before and api(page, 'image-limit').get('images') == today
        watch.assert_clean('set style on a picture of yours')
    finally:
        f.unlink(missing_ok=True)
        RUNS.write_bytes(runs0)


def test_a_row_written_meanwhile_is_not_lost(tmp_path):
    """A run appends to runs.csv while the style is written: the swap starts over instead of saving over the new row."""
    spec = importlib.util.spec_from_file_location('rate_under_test', COPY / 'scripts' / 'rate.py')
    rate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rate)
    f = tmp_path / 'runs.csv'
    f.write_bytes(b'batch,name,style\r\nb,one,\r\n')
    real, late = rate.csv.writer, [b'b,two,\r\n']

    class Csv:   # the other writer gets in between the read and the swap, once
        reader = staticmethod(csv.reader)

        @staticmethod
        def writer(fh):
            if late:
                with open(f, 'ab') as other:
                    other.write(late.pop())
            return real(fh)
    rate.csv = Csv
    assert rate.restyle(f, 'b', ['one'], '', 'new') == 1
    assert f.read_bytes() == b'batch,name,style\r\nb,one,new\r\nb,two,\r\n'
    assert [p.name for p in tmp_path.iterdir()] == ['runs.csv']
