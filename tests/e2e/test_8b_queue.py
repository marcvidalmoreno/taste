"""The queue manager on the Batches page (20 Dec 2026): Run now, the big Pause / Resume / Run button, one row per
run, and Start again on a paused or unfinished batch. All dry runs: nothing is made, nothing is spent."""
import json
import shutil
import time

from conftest import BASE, api, go, post
from test_2_actions import quiet, wait_until


def batch(name, n=4, **extra):
    return {'kind': 'batch', 'styles': ['quiet-meadow'], 'n': n, 'ratio': 'mixed', 'model': 'codex', 'name': name, **extra}


def queue_has(page, b):
    j = api(page, 'job')
    return sum(q['batch'] == b for q in j['queue']) + (1 if j.get('running') and j.get('batch') == b else 0)


def test_run_now_goes_first_and_the_run_it_passed_goes_on(page, watch):
    """B with Run now while big run A goes: B, then the rest of A (same folder), then the earlier queue; the queue is
    not held at any point, and A goes on by itself."""
    quiet(page)
    for attempt in range(3):
        status, a = post(page, 'run', batch('big-a', n=24))
        assert status == 200, a
        for name in ('early-x', 'early-y'):
            status, body = post(page, 'run', batch(name, n=2))
            assert status == 200, body
        wait_until(lambda: api(page, 'job').get('running') and api(page, 'job').get('id') == a['queued_id'], 'big run A to start')
        status, b = post(page, 'run', batch('now-b', n=1, now=True))
        assert status == 200, b
        assert b['position'] == 1
        j = api(page, 'job')
        if any(q.get('rest') and q['title'] == 'big-a' for q in j['queue']) or j.get('yielded'):
            break
        quiet(page)   # A ended by itself before B came: try again
    else:
        raise AssertionError('big run A always ended before Run now reached it')

    def all_done():
        j = api(page, 'job')
        assert not j.get('hold'), f'the queue was held: {j.get("hold")}'
        return not j.get('running') and not j['queue']
    wait_until(all_done, 'every run to end with the queue never held', timeout=90)
    recent = api(page, 'job')['recent'][-5:]
    assert [r['title'] for r in recent] == ['big-a', 'now-b', 'big-a', 'early-x', 'early-y'], [r['title'] for r in recent]
    assert recent[0]['yielded'] and not recent[2].get('yielded')
    assert recent[0]['batch'] == recent[2]['batch'], 'the rest of A goes in A\'s own folder, next to what A made'
    watch.assert_clean('run now')
    quiet(page)


def test_queue_rows_big_button_and_run_now_row(page, watch):
    """One row per run; the big button pauses and resumes by keyboard; Run now on a queued row goes through a
    Pause and the Pause stays."""
    quiet(page)
    for i in range(4):
        status, body = post(page, 'run', batch(f'row-{i}', n=24 if i == 0 else 2))
        assert status == 200, body
    go(page, '/')
    wait_until(lambda: api(page, 'job').get('running') and len(api(page, 'job')['queue']) >= 2, 'a run going with others waiting')
    page.wait_for_selector('.now-next .qrow.is-live .dot.live')
    # 20 Dec 2026: the run strip under the menu stays away on the Batches list ("Now and next" shows the run)
    page.wait_for_selector('#job-chip', state='hidden')
    page.focus('.now-next button.big:text-is("Pause")')
    page.keyboard.press('Enter')
    wait_until(lambda: (api(page, 'job').get('hold') or {}).get('paused') and not api(page, 'job').get('running'), 'the queue to wait (paused)', timeout=60)
    page.wait_for_selector('.now-next button.big:text-is("Resume")')
    page.wait_for_selector('.now-next .qrow.is-paused button:text-is("Start")')
    # Elsewhere the strip shows under the menu, the whole menu (New run too) stays on screen
    go(page, '/gallery')
    page.wait_for_selector('#job-chip .chip-main:text-is("Resume")')
    assert page.evaluate("() => { const r = document.querySelector('.topbar .nav-new').getBoundingClientRect(); return r.right <= innerWidth && r.width > 0; }")
    assert page.evaluate("() => document.querySelector('.topbar nav').getBoundingClientRect().bottom <= document.querySelector('#job-chip').getBoundingClientRect().top")
    go(page, '/')
    # Every row has the same four control slots
    assert page.eval_on_selector_all('.now-next .qrow .ctl', 'els => els.every((e) => e.children.length === 4)')
    last = api(page, 'job')['queue'][-1]
    page.click(f'.now-next .qrow[data-id="{last["id"]}"] button:text-is("Run now")')
    wait_until(lambda: any(r['id'] == last['id'] for r in api(page, 'job').get('recent') or []), 'the Run now row to run through the Pause', timeout=60)
    wait_until(lambda: not api(page, 'job').get('running'), 'it to end')
    assert (api(page, 'job').get('hold') or {}).get('paused'), 'the Pause stays after a Run now'
    page.focus('.now-next button.big:text-is("Resume")')
    page.keyboard.press(' ')
    wait_until(lambda: not api(page, 'job').get('hold'), 'Resume (Space) to lift the hold')
    watch.assert_clean('queue rows')
    quiet(page)


def test_start_again_releases_a_paused_rest(page, watch):
    """Start again on a paused batch whose rest waits in the queue: the queue goes on, no second run."""
    quiet(page)
    status, a = post(page, 'run', batch('again-a', n=24))
    assert status == 200, a
    post(page, 'run', batch('again-later', n=2))
    wait_until(lambda: api(page, 'job').get('id') == a['queued_id'] and api(page, 'job').get('running'), 'run A to start')
    b = api(page, 'job')['batch']
    status, body = post(page, 'pause', {'now': True})
    assert status == 200, body
    wait_until(lambda: (api(page, 'job').get('hold') or {}).get('paused') and queue_has(page, b) == 1, 'A paused, its rest queued')
    status, res = post(page, 'batch/start-again', {'batch': b})
    assert status == 200, res
    assert res['released'] and not res.get('hold')
    assert queue_has(page, b) <= 1
    watch.assert_clean('start again paused')
    quiet(page)


def test_start_again_queues_only_the_missing_images(page, watch):
    """Start again on a batch that stopped early: only the image it never made, in its own folder; asked twice,
    still one run for it."""
    from PIL import Image
    quiet(page)
    z = '2026-01-07-stopped-early'
    folder = BASE / z
    folder.mkdir(parents=True, exist_ok=True)
    try:
        (folder / 'run.json').write_text(json.dumps({'kind': 'batch', 'title': 'Stopped early', 'styles': ['quiet-meadow'], 'n': 2,
                                                     'ratio': 'mixed', 'started': time.strftime('%Y-%m-%d %H:%M'), 'by': 'web app'}), encoding='utf-8')
        (folder / 'subjects.json').write_text(json.dumps({'quiet-meadow': ['a lake at dawn', 'a field of rye']}), encoding='utf-8')
        Image.new('RGB', (64, 48), (90, 120, 90)).save(folder / 'quiet-meadow-1.png')
        # Hold the queue still (dry runs end in seconds): a paused run first.
        status, a = post(page, 'run', batch('hold-still', n=24))
        assert status == 200, a
        wait_until(lambda: api(page, 'job').get('running'), 'a run to start')
        post(page, 'pause', {'now': True})
        wait_until(lambda: (api(page, 'job').get('hold') or {}).get('paused') and not api(page, 'job').get('running'), 'the queue to wait')
        go(page, f'/b/{z}')
        page.click('.finish-bar button:has-text("Start again (1 image)")')
        wait_until(lambda: queue_has(page, z) == 1, 'one run queued for the batch')
        spec = next(q for q in api(page, 'job')['queue'] if q['batch'] == z)
        assert spec['kind'] == 'finish' and spec['expected'] == ['quiet-meadow-2'], spec
        status, res = post(page, 'batch/start-again', {'batch': z})   # again: releases it, never a second run
        assert status == 200, res
        assert res['released']
        assert queue_has(page, z) <= 1
        watch.assert_clean('start again unfinished')
    finally:
        quiet(page)
        shutil.rmtree(folder, ignore_errors=True)
