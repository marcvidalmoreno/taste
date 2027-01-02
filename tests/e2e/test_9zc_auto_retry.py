"""2 Jan 2027: what a run could not make is tried again by itself, by reason, then made on the laptop. The rules run on
scripts/app.py's own functions with a folder of their own (nothing is drawn); the tile and the messages in the page."""
import csv
import importlib.util
import json
import os
import time

import pytest

from conftest import B1, COPY, URL, api, assert_no_bad_text, go

BATCH = '2026-01-10-auto'
LOGS = {'output': 'ERROR: moderation_blocked moderation_stage": "output" safety_violations=[sexual]',
        'input': 'ERROR: moderation_blocked moderation_stage": "input"',
        'minors': 'ERROR: moderation_blocked moderation_stage": "output" safety_violations=[sexual/minors]',
        'timeout': 'TIMED OUT: codex exec ran over 900 s', 'unknown': 'exit code 1',
        'limit': "ERROR: You've hit your usage limit. Try again in 3 hours."}


@pytest.fixture
def m(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('app_auto_retry', COPY / 'scripts' / 'app.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod.rate, 'RUNS', tmp_path / 'runs.csv')
    mod.BASE, mod.QUEUE_FILE, mod.DRY_RUN = tmp_path, tmp_path / 'q.json', False
    mod.title_of = lambda b: ''
    (tmp_path / BATCH).mkdir()
    return mod


def ended(m, fails, spec=None, prompts=None, seeds=None, made=('s-9',), old=(), **cur):
    """A run that just ended: fails = {name: key of LOGS}. Returns what auto_retry answers."""
    folder, now = m.BASE / BATCH, time.time()
    if not (folder / 'run.json').is_file():
        (folder / 'run.json').write_text(json.dumps({'kind': 'batch', 'title': 'A lake', 'styles': ['s'], 'n': 9}), encoding='utf-8')
    for n in made:
        (folder / f'{n}.png').write_bytes(b'png')
    import codex_run
    new = not m.rate.RUNS.exists()
    with open(m.rate.RUNS, 'a', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, codex_run.HEADER, restval='')
        if new:
            w.writeheader()
        for n, why in fails.items():
            w.writerow({'date': '2026-01-10', 'time': '10:00', 'batch': BATCH, 'name': n, 'mode': 'test', 'style': 's', 'ok': 'no',
                        'prompt': (prompts or {}).get(n, 'A lake.'), 'seed': (seeds or {}).get(n, ''), 'route': 'codex'})
            (folder / f'{n}.codex.log').write_text(LOGS[why], encoding='utf-8')
    for n in old:   # not reached in this run: its log is from an earlier try
        os.utime(folder / f'{n}.codex.log', (now - 900, now - 900))
    spec = spec or {'kind': 'batch', 'batch': BATCH, 'route': 'codex', 'expected': [*fails, *made]}
    m.CUR.clear()
    m.CUR.update(spec, running=False, started=now - 60, **cur)
    return m.auto_retry(spec)


def pending(m):
    return json.loads((m.BASE / BATCH / 'run.json').read_text(encoding='utf-8')).get('auto_pending')


def test_each_reason_gets_its_own_next_step(m):
    names, ids = ended(m, {'s-1': 'output', 's-2': 'input', 's-3': 'timeout', 's-4': 'input'}, seeds={'s-4': 'seed.png'})
    assert sorted(names) == ['s-1', 's-2', 's-3', 's-4'] and ids == [q['id'] for q in m.QUEUE]
    by = {q['model']: q for q in m.QUEUE}
    assert [q['model'] for q in m.QUEUE][0] == 'codex' and set(by) == {'codex', 'zimage', 'klein'}
    assert by['codex']['expected'] == ['s-1', 's-3']
    assert by['codex']['auto_note'] == {'s-1': 'Trying again, 1 of 5', 's-3': 'Trying again, 1 of 2'}
    assert by['zimage']['expected'] == ['s-2'] and by['zimage']['route'] == 'local'
    assert by['klein']['expected'] == ['s-4'], 'Z-Image cannot start from an image'
    assert json.loads(m.QUEUE_FILE.read_text(encoding='utf-8'))[0]['auto_tries'] == {'s-1': 1, 's-3': 1}, 'a restart keeps the count'


@pytest.mark.parametrize('why, most', [('output', 5), ('timeout', 2), ('unknown', 2)])
def test_the_tries_end_and_the_laptop_takes_over(m, why, most):
    ended(m, {'s-1': why})
    for k in range(1, most + 1):
        q = m.QUEUE.pop()
        assert q['model'] == 'codex' and q['auto_tries'] == {'s-1': k}, (k, q)
        ended(m, {'s-1': why}, spec=q)
    q = m.QUEUE.pop()
    assert q['model'] == 'zimage' and not q.get('auto_tries')
    assert ended(m, {'s-1': 'unknown'}, spec=q) == ([], []) and not m.QUEUE, 'the laptop is the last stop'


def test_retry_with_chatgpt_goes_on_by_itself(m):
    """The button on Batches: the click is the first try; a prompt that may show a minor still stays with Marc."""
    spec = {'kind': 'retry', 'batch': BATCH, 'route': 'codex', 'expected': ['s-1', 's-2', 's-3'], 'auto_tries': {'s-1': 1, 's-2': 1, 's-3': 1}}
    names, _ = ended(m, {'s-1': 'output', 's-2': 'input', 's-3': 'output'}, spec=spec, prompts={'s-3': 'A boy on a beach.'})
    assert sorted(names) == ['s-1', 's-2'] and [q['model'] for q in m.QUEUE] == ['codex', 'zimage']
    assert m.QUEUE[0]['auto_tries'] == {'s-1': 2} and m.QUEUE[0]['auto_note'] == {'s-1': 'Trying again, 2 of 5'}


def test_never_by_itself_when_it_may_show_a_minor(m):
    prompts = {'s-2': 'A boy on a beach.', 's-3': 'Two teenagers dancing.', 's-4': 'A 15-year-old runner.', 's-5': 'Schoolgirls in the rain.'}
    assert ended(m, {'s-1': 'minors', 's-2': 'input', 's-3': 'output', 's-4': 'input', 's-5': 'input'}, prompts=prompts) == ([], [])
    assert not m.QUEUE


def test_what_stays_with_marc(m):
    retry = {'kind': 'retry', 'batch': BATCH, 'route': 'codex', 'expected': ['s-1']}
    assert ended(m, {'s-1': 'output'}, spec=retry) == ([], []), 'Retry once is once'
    assert ended(m, {'s-1': 'output'}, stopped=True) == ([], []), 'Stop is Stop'
    assert ended(m, {'s-1': 'output'}, error='x') == ([], [])
    assert ended(m, {'s-1': 'unknown', 's-2': 'unknown', 's-3': 'unknown'}, made=()) == ([], []), 'signed out or offline'
    assert not m.QUEUE


def test_a_usage_limit_waits_and_keeps_the_count(m):
    names, _ = ended(m, {'s-1': 'output', 's-2': 'input', 's-3': 'limit'})
    assert [q['model'] for q in m.QUEUE] == ['zimage'], 'the laptop needs no allowance'
    assert pending(m) == {'s-1': 0} and 's-3' not in names
    m.QUEUE.clear()
    (m.BASE / BATCH / 's-2.png').write_bytes(b'png')
    rest = {'kind': 'finish', 'batch': BATCH, 'route': 'codex', 'expected': ['s-3']}   # auto-resume, after the reset
    (m.BASE / BATCH / 's-3.png').write_bytes(b'png')
    ended(m, {}, spec=rest, old=['s-1'])
    assert m.QUEUE[0]['auto_tries'] == {'s-1': 1} and pending(m) is None


def test_a_try_the_limit_came_before_is_not_used_up(m):
    spec = {'kind': 'retry', 'batch': BATCH, 'route': 'codex', 'expected': ['s-1', 's-2'], 'auto_tries': {'s-1': 3, 's-2': 3}}
    ended(m, {'s-2': 'output', 's-1': 'limit'}, spec=spec, old=['s-2'])
    assert pending(m) == {'s-2': 2} and not m.QUEUE


def test_a_paused_run_tries_again_after_its_rest(m):
    spec = {'kind': 'batch', 'batch': BATCH, 'route': 'codex', 'expected': ['s-1', 's-2', 's-9']}
    ended(m, {'s-1': 'output'}, spec=spec, stopped=True, paused=True)
    assert not m.QUEUE and pending(m) == {'s-1': 0}


def test_the_runs_that_wait_go_first(m):
    """Every try goes to the end of the queue, the next try and the laptop too."""
    def order():
        return [q['id'] if q['batch'] == 'other' else q['model'] for q in m.QUEUE]
    m.QUEUE[:] = [{'id': '1', 'batch': 'other', 'now': True}, {'id': '2', 'batch': 'other'}]
    ended(m, {'s-1': 'output', 's-2': 'input'})
    assert order() == ['1', '2', 'codex', 'zimage']
    again = m.QUEUE.pop(2)
    m.QUEUE.append({'id': '3', 'batch': 'other'})   # added by Marc meanwhile
    ended(m, {'s-1': 'output'}, spec=again)
    assert order() == ['1', '2', 'zimage', '3', 'codex']


def fake_job(page, state):
    base = api(page, 'job')

    def job(route):
        route.fulfill(json={**base, 'dry_run': False, 'error': None, 'stopped': False, 'paused': False, 'yielded': False, 'from_chat': False,
                            'hold': None, 'batch': B1, 'exists': True, 'made': [], 'blocked': [], 'failed': [], 'current': None, 'log': [],
                            'started': 1, 'finished': None, 'recent': [], 'queue': [], **state})
    page.route('**/api/job', job)


def test_the_tile_says_which_try_it_is(page, watch):
    data = api(page, f'batch/{B1}')
    row = {'style': 'quiet-meadow', 'change': '', 'mode': 'test', 'prompt': 'A lake.', 'date': '2026-01-01', 'time': '10:00', 'seed': '',
           'route': 'codex', 'model': 'codex', 'reason': {'code': 'filter', 'stage': 'output', 'about': ''}}
    page.route(f'**/api/batch/{B1}*', lambda r: r.fulfill(json={**data, 'failed': [{**row, 'name': 'quiet-meadow-98'}, {**row, 'name': 'quiet-meadow-99'}]}))
    q = {'id': '2', 'kind': 'retry', 'title': 'A lake', 'batch': B1, 'n': 1, 'styles': ['quiet-meadow'], 'created': 1,
         'expected': ['quiet-meadow-99'], 'auto_note': {'quiet-meadow-99': 'Making it with Z-Image'}}
    fake_job(page, {'running': True, 'id': '1', 'kind': 'retry', 'title': 'Trying again', 'expected': ['quiet-meadow-98'],
                    'auto_note': {'quiet-meadow-98': 'Trying again, 2 of 5'}, 'queue': [q]})
    page.goto(f'{URL}/#/b/{B1}')   # not go(): it waits for every spinner to end, and this one is meant to turn
    page.wait_for_selector('.pending-tile:has-text("Trying again, 2 of 5")')
    tile = page.locator('.failed-tile[data-name="quiet-meadow-99"]')
    assert 'Queued: making it with Z-Image' in tile.inner_text() and tile.locator('button:has-text("Retry once")').count() == 0
    assert_no_bad_text(page, 'auto retry tile')
    watch.assert_clean('auto retry tile')


def test_only_the_last_try_speaks(page, watch):
    """The first run says the rest is being tried again; a try in between is silent; the last one reports."""
    state = {'running': False, 'id': '0', 'expected': [], 'kind': 'batch', 'title': 'A lake'}
    fake_job(page, state)
    page.route('**/api/run', lambda r: r.fulfill(json={**api(page, 'job'), 'queued_id': 'r1', 'position': 2, 'queue': [], 'recent': []}))
    go(page, '/')
    page.evaluate("import('/js/job.js').then((j) => j.enqueueRun({ kind: 'batch' }))")
    page.wait_for_timeout(300)
    run = {'kind': 'batch', 'title': 'A lake', 'batch': B1, 'expected': ['a', 'b'], 'made': ['a'], 'blocked': ['b'], 'log': [], 'exists': True}
    first = {**run, 'id': 'r1', 'retrying': ['b'], 'retry_ids': ['r2']}
    between = {**run, 'id': 'r2', 'title': 'Trying again: A lake', 'expected': ['b'], 'made': [], 'retrying': ['b'], 'retry_ids': ['r3'], 'auto_note': {'b': 'x'}}
    last = {**run, 'id': 'r3', 'title': 'Trying again: A lake', 'expected': ['b'], 'made': ['b'], 'blocked': [], 'retrying': [], 'retry_ids': [], 'auto_note': {'b': 'x'}}
    state['recent'] = [first]
    page.locator('.toast:has-text("1 of 2 made. The other one is tried again at the end of the queue.")').wait_for(timeout=15000)
    state['recent'] = [first, between]
    page.wait_for_timeout(11000)   # one poll at least
    assert page.locator('.toast:has-text("Trying again: A lake")').count() == 0
    state['recent'] = [first, between, last]
    page.locator('.toast:has-text("1 image ready: Trying again: A lake")').wait_for(timeout=15000)
    watch.assert_clean('last try')
