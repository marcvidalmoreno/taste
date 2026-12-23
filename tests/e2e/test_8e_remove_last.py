"""21 Dec 2026: Remove that takes a batch's last image takes the batch too once Undo has run out (its seed, run.json
and .jobs.json go to the Bin), so no "0 images · empty" row stays on Batches. A batch with images left, or one still
queued, stays. No browser: runs scripts/app.py's own functions in the copy, as a dry run (nothing reaches the Bin)."""
import importlib.util
import json
import os
import shutil
import stat
import time

from conftest import COPY, BASE


def app():
    spec = importlib.util.spec_from_file_location('app_under_test', COPY / 'scripts' / 'app.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.DRY_RUN, mod.REMOVE_HOLD = True, 0.05
    return mod


def batch_with(name, images):
    folder = BASE / name
    folder.mkdir(exist_ok=True)
    (folder / 'run.json').write_text(json.dumps({'kind': 'remix', 'title': 'Redo of remix-1: fix the body'}), encoding='utf-8')
    (folder / '.jobs.json').write_text('[]', encoding='utf-8')
    (folder / 'seed.png').write_bytes(b'seed')
    for n in images:
        (folder / f'{n}.png').write_bytes(b'png')
        (folder / f'{n}.codex.log').write_text('log', encoding='utf-8')
    return folder


def until(test, what):
    for _ in range(60):
        if test():
            return
        time.sleep(0.1)
    raise AssertionError(f'waited for {what}')


def test_last_image_removed_takes_the_batch():
    m, batch = app(), '2026-01-06-remix-1-redo'
    folder = batch_with(batch, ['redo-1'])
    try:
        with m.LOCK:
            m.remove_images(batch, ['redo-1'])
        until(lambda: not folder.exists(), 'the emptied batch to go')
        assert batch not in [b['batch'] for b in m.list_batches()]
        gone = sorted(p.name for p in (BASE / '.removed-dry' / batch).iterdir())
        assert {'seed.png', 'run.json', '.jobs.json', 'redo-1.png'} <= set(gone), gone   # in the Bin, not deleted
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        shutil.rmtree(BASE / '.removed-dry' / batch, ignore_errors=True)


def test_read_only_folders_go_too():
    """23 Dec 2026: Windows won't delete a folder flagged read-only (Marc's batch folders all are), so emptied batches
    stayed on Batches as blank pages. Now they go, and so does one an earlier version left behind (at the next start)."""
    m, batch, left = app(), '2026-01-09-read-only', '2026-01-10-left-behind'
    folder, stuck = batch_with(batch, ['redo-1']), BASE / left
    hold = BASE / '.removing-dry'
    (hold / left / 'abcd1234').mkdir(parents=True)
    stuck.mkdir()
    flagged = [folder, stuck, hold / left / 'abcd1234', hold / left]
    for d in flagged:
        os.chmod(d, stat.S_IREAD)
    try:
        with m.LOCK:
            m.remove_images(batch, ['redo-1'])
        until(lambda: not folder.exists(), 'the read-only batch to go')
        m.sweep_removing()
        assert not stuck.exists(), 'the start clears an empty batch left behind'
        assert not (hold / left).exists(), 'and its hold folder'
    finally:
        for d in flagged:
            if d.exists():
                os.chmod(d, stat.S_IWRITE)
        for d in (folder, stuck, hold / left, BASE / '.removed-dry' / batch):
            shutil.rmtree(d, ignore_errors=True)


def test_batch_with_images_left_or_queued_stays():
    m = app()
    kept, queued = '2026-01-07-two-left', '2026-01-08-queued'
    a, b = batch_with(kept, ['one', 'two']), batch_with(queued, ['only'])
    m.QUEUE.append({'id': 'q1', 'batch': queued})
    try:
        with m.LOCK:
            m.remove_images(kept, ['one'])
            m.remove_images(queued, ['only'])
        until(lambda: not (a / 'one.png').exists() and not m._HELD, 'both holds to end')
        time.sleep(0.3)
        assert (a / 'two.png').exists() and (a / 'seed.png').exists(), 'a batch with an image left stays whole'
        assert b.exists() and (b / 'seed.png').exists(), 'a queued batch keeps its folder and seed'
    finally:
        m.QUEUE.clear()
        for x in (kept, queued):
            shutil.rmtree(BASE / x, ignore_errors=True)
            shutil.rmtree(BASE / '.removed-dry' / x, ignore_errors=True)
