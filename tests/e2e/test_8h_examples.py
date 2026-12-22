"""22 Dec 2026: the examples of a style take fair turns, and new runs lean by the share of Ups (scripts/examples.py,
scripts/leaning.py). No pictures are made: the functions run in the copy, the one run is a dry run."""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

from conftest import BASE, COPY, go, post
from test_2_actions import quiet, wait_until

B, STYLE = '2026-01-09-turns', 'tin-harbour'


def load(name):
    if str(COPY / 'scripts') not in sys.path:
        sys.path.insert(0, str(COPY / 'scripts'))
    spec = importlib.util.spec_from_file_location(f'{name}_under_test', COPY / 'scripts' / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def ex():
    """scripts/examples.py with 7 examples of one style, t1 the oldest; the files it writes are put back after."""
    m = load('examples')
    files = [m.KEPT, m.OUT, m.used_file(), m.used_file(True)]
    before = {f: f.read_bytes() if f.exists() else None for f in files}
    for f in files:
        f.unlink(missing_ok=True)
    (BASE / B).mkdir(exist_ok=True)
    for i in range(1, 10):
        (BASE / B / f't{i}.png').write_bytes(b'png')
    for i in range(1, 8):
        m.set_example(B, f't{i}', STYLE, True)
    yield m
    shutil.rmtree(BASE / B, ignore_errors=True)
    for f, data in before.items():
        f.write_bytes(data) if data is not None else f.unlink(missing_ok=True)


names = lambda paths: [Path(p).stem for p in paths]   # noqa: E731


def test_runs_go_on_where_the_last_one_stopped(ex):
    def run(n):
        order = ex.ordered(STYLE)
        ex.mark_used(STYLE, order[:n * 2])
        return [names(ex.pick(order, i)) for i in range(n)]
    assert run(2) == [['t7', 't6'], ['t5', 't4']], 'newest first'
    assert run(1) == [['t3', 't2']], 'goes on where the last run stopped'
    ex.set_example(B, 't8', STYLE, True)
    assert run(1) == [['t8', 't1']], 'a new Up goes along in the next run, then the one still waiting'
    assert run(1) == [['t7', 't6']], 'all had a turn: the longest ago first'
    ex.set_example(B, 't5', STYLE, False)
    assert names(ex.ordered(STYLE))[:2] == ['t4', 't3'], 'one taken out is skipped'


def test_every_example_gets_the_same_number_of_turns(ex):
    seen = {f't{i}': 0 for i in range(1, 8)}
    for _ in range(7):   # 7 runs of 2 images, 2 examples each: 28 places for 7 examples
        order = ex.ordered(STYLE)
        for i in range(2):
            for p in ex.pick(order, i):
                seen[Path(p).stem] += 1
        ex.mark_used(STYLE, order[:4])
    assert set(seen.values()) == {4}, seen


def test_models_of_one_new_run_get_the_same_examples_and_a_laptop_model_uses_no_turn(ex):
    m = load('app')
    m.DRY_RUN = True
    spec = {'styles': [STYLE], 'n': 2, 'share': 'one-new-run'}
    first = names(m.take_examples({**spec, 'route': 'local'})[STYLE])
    assert not ex.used_file(True).exists(), 'words only: no turn used'
    assert names(m.take_examples({**spec, 'route': 'codex'})[STYLE]) == first
    assert names(m.take_examples({**spec, 'route': 'cloudflare'})[STYLE]) == first
    assert names(m.take_examples({'styles': [STYLE], 'n': 2, 'route': 'codex'})[STYLE])[:2] == ['t3', 't2'], 'the next run goes on'


def test_flux_keeps_one_set_per_run_and_goes_on_in_the_next(ex):
    m = load('codex_run')
    a, b = BASE / '2026-01-10-flux-a', BASE / '2026-01-10-flux-b'
    try:
        one = [names(m.flux_examples(STYLE, f'x-{i}', a)) for i in (1, 2)]
        assert one == [['t7', 't6', 't5'], ['t4', 't3', 't2']], one
        assert names(m.flux_examples(STYLE, 'x-1', a)) == one[0], 'a retry sends the same ones'
        assert names(m.flux_examples(STYLE, 'x-1', b))[0] == 't1', 'the next run goes on'
        ex.set_example(B, 't1', STYLE, False)
        assert f'{B}/t1' in ex.taken_out()
    finally:
        for f in (a, b):
            shutil.rmtree(f, ignore_errors=True)


def test_a_run_notes_whose_turn_it_was(page, watch, ex):
    quiet(page)
    f = ex.used_file(True)
    subjects = {STYLE: ['a boat', 'a crane']}
    status, body = post(page, 'run', {'kind': 'batch', 'styles': [STYLE], 'n': 2, 'ratio': 'mixed', 'model': 'codex',
                                      'name': 'turns-run', 'use_kept': True, 'subjects': subjects})
    assert status == 200, body
    wait_until(f.exists, 'the run to note which examples it took')
    assert [k.split('/')[1] for k in json.loads(f.read_text(encoding='utf-8'))[STYLE]] == ['t7', 't6', 't5', 't4']
    assert not ex.used_file().exists(), 'a dry run leaves the real turns alone'
    quiet(page)
    watch.assert_clean('examples in a run')


def test_weights_follow_the_share_of_ups():
    w = load('leaning').weights_of
    assert w([(0, 0), (0, 0)]) == [1, 1], 'no ratings: even'
    many, few = w([(60, 0), (6, 0)])
    assert max(many, few) < 1.05, 'nothing but Ups: rated more often is not better'
    good, bad = w([(18, 2), (12, 8)])
    assert good > 1 > bad and good / bad > 1.5, (good, bad)
    one = w([(1, 1), (20, 2)])[0]
    ten = w([(10, 10), (20, 2)])[0]
    assert ten < one < 1, 'the same share weighs more with more ratings behind it'
    assert w([(19, 3), (12, 8)])[0] < good, 'one more Down lowers it'
    assert all(0.25 <= x <= 4 for x in w([(0, 40), (400, 0), (3, 1)]))


def test_taste_card_shows_all_examples_on_request(page, watch):
    """The star is the only way to take one out, so every example must be within reach, not only the first 8."""
    def many(route):
        d = route.fetch().json()
        im = next(x for x in d['images'] if x['style'] == STYLE)
        d['images'] = [x for x in d['images'] if x['style'] != STYLE] + [{**im, 'rating': 'keep', 'kept': True} for _ in range(11)]
        route.fulfill(json=d)
    page.route('**/api/gallery', many)
    card = f'#style-{STYLE}'
    go(page, f'/taste/{STYLE}', wait=f'{card} .ex-all')
    assert page.locator(f'{card} .ex-fig').count() == 8
    page.click(f'{card} .ex-all')
    page.wait_for_selector(f'{card} .ex-all[aria-expanded=true]')
    assert page.locator(f'{card} .ex-fig').count() == 11
    page.keyboard.press('Enter')   # the button keeps the focus, so the same key folds it again
    page.wait_for_selector(f'{card} .ex-all[aria-expanded=false]')
    assert page.locator(f'{card} .ex-fig').count() == 8
    watch.assert_clean('show all examples')
