"""State left behind by an earlier version or by something that was renamed, deleted or archived: the page must still draw."""
import csv
import json
import sys

from conftest import B1, BASE, COPY, api, assert_no_bad_text, go

GHOSTS = """
try {
sessionStorage.setItem('taste-newrun', JSON.stringify({mode: 'batch', styles: ['ghost-style', 'quiet-meadow'], n: 4,
  one: {style: 'ghost-style', subject: '', ratio: 'wide', n: 1, palOnly: false, palette: [], palFrom: 'ghost-style'}}));
localStorage.setItem('taste-model', 'ghost-model');
localStorage.setItem('taste-models-more', JSON.stringify(['gone-model', 'klein']));
localStorage.setItem('taste-gallery-size', 'huge');
sessionStorage.setItem('taste-batches', '{"kind":"gone","q":"zzz","todo":true}');
} catch (e) {}   // about:blank has no storage
"""


def test_new_run_draws_when_it_names_a_style_that_no_longer_exists(page, watch):   # commit f8394c4
    page.add_init_script(GHOSTS)
    for mode in ('batch', 'one'):
        go(page, f'/new?mode={mode}', wait='#view h1')
        page.wait_for_selector('#view h1:has-text("New run")')
        assert page.locator('button.style-chip, select[aria-label="Style"]').count() >= 1, mode
        assert 'ghost-style' not in page.inner_text('#view'), mode
        assert_no_bad_text(page, f'new run {mode}')
    watch.assert_clean('stale style')


def test_pages_draw_when_the_saved_model_no_longer_exists(page, watch):
    page.add_init_script(GHOSTS)
    for address in ('/models', '/new?mode=batch', '/', '/gallery'):
        page.goto('about:blank')
        go(page, address)
        assert_no_bad_text(page, address)
    watch.assert_clean('stale model')


def test_an_archived_style_still_works_as_the_example_for_a_new_style():   # commit cde4777
    sys.path.insert(0, str(COPY / 'scripts'))
    try:
        import codex_text
        assert codex_text.ROOT.resolve() == COPY.resolve(), 'the check must read the copy, not the real folders'
        assert codex_text.example_style('old-test-style')['name'] == 'Old test style'   # only in taste/styles/archived/
        assert codex_text.example_style('no-such-style')['name']   # falls back to any style
    finally:
        sys.path.remove(str(COPY / 'scripts'))


def test_an_empty_batch_list_draws_a_calm_page(page, watch):
    page.route('**/api/batches', lambda r: r.fulfill(json={'batches': []}))
    go(page, '/', wait='#view h1')
    page.wait_for_timeout(500)
    assert page.locator('#view h1').inner_text().strip() == 'Batches'
    assert_no_bad_text(page, 'empty list')
    watch.assert_clean('empty batch list')


def test_a_picture_whose_runs_csv_row_was_lost_gets_its_style_back(page):   # 21 Dec 2026
    """A hand edit of runs.csv saved over a row written seconds before: the picture showed "no style". Opening the
    batch writes the row back, style from the batch's run.json."""
    import os, shutil, time
    batch = '2026-01-09-quiet-meadow-lost-row'
    folder = BASE / batch
    folder.mkdir(exist_ok=True)
    shutil.copy2(BASE / B1 / 'quiet-meadow-1.png', folder / 'quiet-meadow-2.png')
    old = time.time() - 3600   # an hour ago: no run is still about to write it
    os.utime(folder / 'quiet-meadow-2.png', (old, old))
    (folder / 'run.json').write_text(json.dumps({'kind': 'batch', 'styles': ['quiet-meadow'], 'n': 2, 'route': 'codex'}),
                                     encoding='utf-8')
    images = {im['name']: im for im in api(page, f'batch/{batch}')['items']}
    assert images['quiet-meadow-2']['style'] == 'quiet-meadow'
    with open(BASE / 'runs.csv', encoding='utf-8') as fh:
        rows = [r for r in csv.DictReader(fh) if r['batch'] == batch]
    assert len(rows) == 1 and rows[0]['ok'] == 'yes'   # written once, not again on the next visit
    api(page, f'batch/{batch}')
    with open(BASE / 'runs.csv', encoding='utf-8') as fh:
        assert sum(r['batch'] == batch for r in csv.DictReader(fh)) == 1
