"""Fix the body (31 Dec 2026, from Marc's notes): on every image, liked ones too, the broken part is repaired and the
rest of the picture stays; Redo stays on thumbs-down images only."""
import argparse
import csv
import importlib.util
import json
import shutil

import pytest

from conftest import B1, BASE, COPY, go, post
from test_2_actions import queued_titles, quiet, wait_until

DLG = 'dialog.fix-dialog[open]'


def script(name):
    spec = importlib.util.spec_from_file_location(f'{name}_fix_test', COPY / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize('view, address', [('viewer', f'/b/{B1}/quiet-meadow-1'), ('glarge', f'/gallery/{B1}/quiet-meadow-1')])
def test_fix_the_body_on_a_liked_image(page, watch, view, address):
    go(page, address, wait='dialog[open]')   # thumbs up: no Redo, but the fix is there
    assert page.locator(f'dialog.{view} .actions button:has-text("Redo, fix the body")').count() == 0
    page.click(f'dialog.{view} .actions .more-btn')
    page.click(f'dialog.{view} .more-list button:has-text("Fix the body…")')
    page.wait_for_selector(DLG)
    assert page.input_value(f'{DLG} input') == ''
    assert page.is_disabled(f'{DLG} button.make'), 'nothing to fix yet'
    page.click(f'{DLG} button:has-text("extra arm or hand")')
    page.click(f'{DLG} button:has-text("extra arm or hand")')   # twice: said once
    page.click(f'{DLG} button:has-text("fingers wrong")')
    assert page.input_value(f'{DLG} input') == 'extra arm or hand, fingers wrong'
    before = sum('Fix the body of quiet-meadow-1' in t for t in queued_titles(page))
    page.keyboard.press('Enter')
    page.wait_for_selector(DLG, state='detached')
    wait_until(lambda: sum('Fix the body of quiet-meadow-1' in t for t in queued_titles(page)) > before, 'the fix to be queued')
    assert page.locator(f'dialog.{view}[open]').count() == 1, 'back on the picture'
    watch.assert_clean('fix the body')
    quiet(page)


@pytest.mark.parametrize('view, address', [('viewer', f'/b/{B1}/quiet-meadow-1'), ('glarge', f'/gallery/{B1}/quiet-meadow-1')])
def test_b_opens_fix_the_body(page, watch, view, address):
    go(page, address, wait='dialog[open]')
    why = page.locator(f'dialog.{view} .why')
    saved = why.count() == 0   # a saved rating has no text field
    if not saved:
        old = why.input_value()
        why.focus()
        page.keyboard.press('End')
        page.keyboard.press('b')
        assert why.input_value() == old + 'b' and page.locator(DLG).count() == 0, 'in a text field B is a letter'
        page.keyboard.press('Backspace')
        page.keyboard.press('Escape')   # leaves the field, not the view
    page.keyboard.press('b')
    page.wait_for_selector(DLG)
    assert page.input_value(f'{DLG} input') == '', 'the key itself is not typed into the field'
    page.keyboard.press('b')
    assert page.input_value(f'{DLG} input') == 'b' and page.locator(DLG).count() == 1, 'typing in the dialog opens no second one'
    page.keyboard.press('Escape')
    page.wait_for_selector(DLG, state='detached')
    assert page.locator(f'dialog.{view}[open]').count() == 1, 'back on the picture'
    watch.assert_clean('B opens fix the body')


def test_a_thumbs_down_why_is_already_filled_in(page, watch):
    go(page, f'/b/{B1}/quiet-meadow-2', wait='dialog[open]')   # saved thumbs down, why "too busy"
    page.click('dialog.viewer .actions .more-btn')
    page.click('dialog.viewer .more-list button:has-text("Fix the body…")')
    page.wait_for_selector(DLG)
    assert page.input_value(f'{DLG} input') == 'too busy'
    page.keyboard.press('Escape')
    page.wait_for_selector(DLG, state='detached')
    assert page.locator('dialog.viewer[open]').count() == 1, 'Esc closes the small dialog only'
    watch.assert_clean('fix the body, thumbs down')


def test_the_picture_goes_along_with_what_is_wrong(page):
    status, body = post(page, 'run', {'kind': 'fix', 'batch': B1, 'file': 'quiet-meadow-1.png', 'what': '  '})
    assert status == 400 and 'what is wrong' in str(body), body
    m = script('app')
    spec = m.spec_fix({'batch': B1, 'file': 'quiet-meadow-1.png', 'what': 'the right arm is cut.'})
    job = spec['jobs'][0]
    assert job['ref'].endswith('quiet-meadow-1.png') and 'What is wrong: the right arm is cut.' in job['prompt'], job
    assert 'Style notes' not in job['prompt'] and job['style'] == 'quiet-meadow' and spec['model'] == 'codex', spec
    assert m.spec_fix({'batch': B1, 'file': 'quiet-meadow-1.png', 'what': 'x', 'model': 'zimage'})['model'] == 'codex', \
        'Z-Image cannot take a picture'


def test_each_model_gets_the_repair_as_it_is(tmp_path, monkeypatch):
    """The remix wording ("a new image, not a copy", "the same pose") would work against a repair."""
    m = script('codex_run')
    a = argparse.Namespace(change='fix the body: third arm', prompt=m.BODY_FIX.format('third arm'), mode='remix', refs_kept=False,
                           name='fix-1', style='', ratio='wide', subject='', model='klein')
    assert m.is_body_fix(a) and 'not a copy' not in m.REF_FIX
    assert not m.is_body_fix(argparse.Namespace(change='remix: fix the body')), 'a remix stays a remix'
    sent = {}

    class Stop(Exception):
        pass

    def make(model, prompt, style, ratio, png, ref=None):
        sent.update(model=model, prompt=prompt, ref=ref)
        raise Stop
    import sys
    import types
    monkeypatch.setitem(sys.modules, 'local_run', types.SimpleNamespace(make=make))
    monkeypatch.setattr(m, 'is_child', lambda: True)
    with pytest.raises(Stop):
        m.gen_local(a, tmp_path, [tmp_path / 'seed.png'], tmp_path / 'seed.png')
    assert sent == {'model': 'klein', 'prompt': a.prompt, 'ref': tmp_path / 'seed.png'}

    def cf(prompt, ratio, refs, png):
        sent.update(prompt=prompt, ref=refs)
        raise Stop
    monkeypatch.setitem(sys.modules, 'cf_run', types.SimpleNamespace(make=cf))
    with pytest.raises(Stop):
        m.gen_cloudflare(a, tmp_path, [tmp_path / 'seed.png'], tmp_path / 'seed.png')
    assert sent['prompt'] == a.prompt and sent['ref'] == [tmp_path / 'seed.png']


def test_a_redo_or_loose_remix_of_a_repaired_image_starts_from_its_scene(page):
    first, fixed = BASE / '2026-01-07-body', BASE / '2026-01-08-body-fix'
    runs = BASE / 'runs.csv'
    before = runs.read_bytes()
    repair = 'Wide 16:9 desktop wallpaper. ' + script('codex_run').BODY_FIX.format('third arm')
    with open(runs, encoding='utf-8', newline='') as fh:
        header = next(csv.reader(fh))
    try:
        for folder, name, prompt in ((first, 'sailor', 'Wide 16:9 desktop wallpaper. Subject: A sailor on a pier.. Ink wash.'),
                                     (fixed, 'fix-1', repair)):
            folder.mkdir(exist_ok=True)
            shutil.copy(BASE / B1 / 'quiet-meadow-4.png', folder / f'{name}.png')
            with open(runs, 'a', encoding='utf-8', newline='') as fh:
                csv.DictWriter(fh, header, restval='').writerow(
                    {'date': '2026-01-07', 'time': '10:00', 'batch': folder.name, 'name': name, 'ok': 'yes', 'prompt': prompt})
        (fixed / 'run.json').write_text(json.dumps({'kind': 'remix', 'source': {'batch': first.name, 'file': 'sailor.png'}}),
                                        encoding='utf-8')
        status, plan = post(page, 'remix/plan', {'batch': fixed.name, 'file': 'fix-1.png', 'close': 'loose', 'extra': 'fog', 'n': 1})
        assert status == 200, plan
        prompt = plan['kinds'][0]['prompt']
        assert 'A sailor on a pier' in prompt and 'Repair the body' not in prompt, prompt
        redo = script('app').spec_redo({'batch': fixed.name, 'file': 'fix-1.png'})['jobs'][0]['prompt']
        assert 'A sailor on a pier' in redo and 'Repair the body' not in redo, redo
    finally:
        runs.write_bytes(before)
        for d in (first, fixed):
            shutil.rmtree(d, ignore_errors=True)


def test_a_repair_of_a_removed_repair_still_finds_its_scene(page):
    """2 Jan 2027: fixed twice, then the first fix removed. Its folder (and run.json) went to the Bin and the way back to
    the scene with it, so a Remix said the image had no prompt on record."""
    first, mid, last = BASE / '2026-01-11-body', BASE / '2026-01-12-body-fix', BASE / '2026-01-13-body-fix'
    runs, sources = BASE / 'runs.csv', BASE / 'sources.dry.json'
    before, had = runs.read_bytes(), sources.read_bytes() if sources.exists() else None
    repair = 'Wide 16:9 desktop wallpaper. ' + script('codex_run').BODY_FIX.format('third arm')
    with open(runs, encoding='utf-8', newline='') as fh:
        header = next(csv.reader(fh))
    try:
        for folder, name, prompt, source in (
                (first, 'sailor', 'Wide 16:9 desktop wallpaper. Subject: A sailor on a pier.. Ink wash.', None),
                (mid, 'fix-1', repair, {'batch': first.name, 'file': 'sailor.png'}),
                (last, 'fix-1', repair, {'batch': mid.name, 'file': 'fix-1.png'})):
            folder.mkdir(exist_ok=True)
            shutil.copy(BASE / B1 / 'quiet-meadow-4.png', folder / f'{name}.png')
            if source:
                (folder / 'run.json').write_text(json.dumps({'kind': 'remix', 'source': source}), encoding='utf-8')
            with open(runs, 'a', encoding='utf-8', newline='') as fh:
                csv.DictWriter(fh, header, restval='').writerow(
                    {'date': '2026-01-11', 'time': '10:00', 'batch': folder.name, 'name': name, 'ok': 'yes', 'prompt': prompt})
        m = script('app')
        m.DRY_RUN, m.REMOVE_HOLD = True, 0.05
        with m.LOCK:
            m.remove_images(mid.name, ['fix-1'])
        wait_until(lambda: not mid.exists(), 'the emptied batch to go')
        status, plan = post(page, 'remix/plan', {'batch': last.name, 'file': 'fix-1.png', 'close': 'loose', 'extra': 'fog', 'n': 1})
        assert status == 200, plan
        prompt = plan['kinds'][0]['prompt']
        assert 'A sailor on a pier' in prompt and 'Repair the body' not in prompt, prompt
    finally:
        runs.write_bytes(before)
        sources.write_bytes(had) if had is not None else sources.unlink(missing_ok=True)
        for d in (first, mid, last, BASE / '.removed-dry' / mid.name):
            shutil.rmtree(d, ignore_errors=True)
