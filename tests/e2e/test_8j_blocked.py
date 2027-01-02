"""The blocked line on Batches (22 Dec 2026): it links to the batch at the blocked tile, and retries with ChatGPT as
well as with another model. Dry runs: nothing is made, nothing is spent."""
import csv
import json
import shutil
import time

from conftest import BASE, api, assert_no_bad_text, go, post
from test_2_actions import quiet, wait_until

RUNS = BASE / 'runs.csv'
LOG = 'ERROR: moderation_blocked: safety system refused. moderation_stage": "{stage}"'


def blocked_batch(name, stages):
    """A batch with one made image and one blocked image per stage ('input' = the prompt, 'output' = the picture)."""
    from PIL import Image
    folder = BASE / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'run.json').write_text(json.dumps({'kind': 'batch', 'title': name, 'styles': ['quiet-meadow'], 'n': len(stages) + 1,
                                                 'started': '2026-01-08 10:00', 'by': 'web app'}), encoding='utf-8')
    Image.new('RGB', (64, 48), (90, 120, 90)).save(folder / 'quiet-meadow-1.png')
    with open(RUNS, encoding='utf-8', newline='') as fh:
        header = next(csv.reader(fh))
    with open(RUNS, 'a', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, header, restval='')
        for i in range(1, len(stages) + 2):
            w.writerow({'date': '2026-01-08', 'time': f'10:0{i}', 'batch': name, 'name': f'quiet-meadow-{i}', 'mode': 'batch',
                        'style': 'quiet-meadow', 'ok': 'yes' if i == 1 else 'no', 'prompt': f'Fake prompt {i}.', 'route': 'codex'})
    for i, stage in enumerate(stages, 2):
        (folder / f'quiet-meadow-{i}.codex.log').write_text(LOG.format(stage=stage), encoding='utf-8')
    return folder


def hold_queue(page):
    """Dry runs end in seconds: pause the queue so what a click adds stays to be read."""
    status, body = post(page, 'run', {'kind': 'batch', 'styles': ['quiet-meadow'], 'n': 24, 'ratio': 'mixed', 'model': 'codex', 'name': 'hold-blocked'})
    assert status == 200, body
    wait_until(lambda: api(page, 'job').get('running'), 'a run to start')
    post(page, 'pause', {'now': True})
    wait_until(lambda: (api(page, 'job').get('hold') or {}).get('paused') and not api(page, 'job').get('running'), 'the queue to wait')


def test_blocked_line_links_to_the_tile_and_retries_with_chatgpt(page, watch):
    quiet(page)
    before = RUNS.read_bytes()
    z = '2026-01-08-blocked-one'
    folder = blocked_batch(z, ['output'])
    try:
        go(page, '/')
        bar = page.locator('.finish-bar:has-text("safety filter")')
        bar.wait_for()
        text = bar.inner_text()
        assert '1 image blocked' in text and 'finished image: a retry sometimes passes' in text, text
        assert_no_bad_text(page, 'blocked line')
        bar.locator('a:has-text("blocked one")').click()
        page.wait_for_selector('.failed-tile:focus')
        assert page.get_attribute('.failed-tile:focus', 'data-name') == 'quiet-meadow-2'
        assert page.locator('.failed-tile:focus').is_visible()
        hold_queue(page)
        go(page, '/')
        bar.locator('button:has-text("Retry with ChatGPT (1 image)")').click()
        spec = wait_until(lambda: next((q for q in api(page, 'job')['queue'] if q['batch'] == z), None), 'the retry in the queue')
        assert spec['kind'] == 'retry' and spec['expected'] == ['quiet-meadow-2'], spec
        assert spec['title'].startswith('Retry blocked'), 'ChatGPT again, not another model: ' + spec['title']
        saved = [q for p in RUNS.parent.glob('app-queue*.json') for q in json.loads(p.read_text(encoding='utf-8')) if q['batch'] == z]
        assert saved and saved[0]['auto_tries'] == {'quiet-meadow-2': 1}, 'it goes on by itself; the click is the first try'
        bar.wait_for(state='detached')   # queued: nothing left to retry
        watch.assert_clean('blocked line')
    finally:
        quiet(page)
        shutil.rmtree(folder, ignore_errors=True)
        RUNS.write_bytes(before)


def test_blocked_line_with_many_batches(page, watch):
    quiet(page)
    before = RUNS.read_bytes()
    folders = [blocked_batch(f'2026-01-08-blocked-{c}', ['input', 'input'] if c == 'a' else ['input']) for c in 'abcde']
    try:
        go(page, '/')
        bar = page.locator('.finish-bar:has-text("safety filter")')
        bar.wait_for()
        assert '6 images blocked' in bar.inner_text() and '(2)' in bar.inner_text()
        assert 'refused the prompts' in bar.inner_text()
        assert bar.locator('a[href*="/b/"]').count() == 3
        bar.locator('button:has-text("and 2 more")').click()
        page.wait_for_function("() => document.querySelectorAll('.finish-bar .blocked-in a').length === 5")
        assert bar.locator('button:has-text("Retry with ChatGPT (6 images)")').count() == 1
        watch.assert_clean('many blocked')
    finally:
        for f in folders:
            shutil.rmtree(f, ignore_errors=True)
        RUNS.write_bytes(before)
