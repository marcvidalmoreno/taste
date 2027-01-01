"""1 Jan 2027: a run goes on past blocked and failed images and leaves them for later; only a used-up usage limit ends
it. The three run scripts are run for real in a copy of scripts/ whose codex_run.py only pretends (no Codex, no spend)."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from conftest import COPY, B1, api, go

BLOCKED = "Blocked by OpenAI's safety filter: it refused the finished image."
LIMIT = 'Codex limit reached: resets at 14:20. The remaining images wait; Resume then.'
FAKE = '''
if __name__ == '__main__':
    import os
    if 'gen' not in sys.argv:
        sys.exit(0)
    name = sys.argv[sys.argv.index('--name') + 1]
    why = json.loads(os.environ['FAKE_FAILS']).get(name)
    if why:
        print(why, file=sys.stderr)
        sys.exit(2)
    sys.exit(0)
'''


@pytest.fixture
def root(tmp_path):
    shutil.copytree(COPY / 'scripts', tmp_path / 'scripts', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(COPY / 'taste', tmp_path / 'taste', ignore=shutil.ignore_patterns('.git', 'data'))
    p = tmp_path / 'scripts' / 'codex_run.py'
    text = p.read_text(encoding='utf-8')
    p.write_text(text[:text.index("if __name__ == '__main__':")] + FAKE, encoding='utf-8')
    (tmp_path / 'generated' / 'codex' / 'x').mkdir(parents=True)
    return tmp_path


def run(root, script, args, fails):
    """Runs the script; returns the progress it left: what was tried, what failed, the log."""
    env = {**os.environ, 'FAKE_FAILS': json.dumps(fails)}
    env.pop('TASTE_PROGRESS', None)
    r = subprocess.run([sys.executable, '-I', str(root / 'scripts' / script), *args], cwd=root, env=env,
                       capture_output=True, text=True, encoding='utf-8')
    f = root / 'generated' / 'codex' / '.progress.json'
    assert f.is_file(), r.stdout + r.stderr
    d = json.loads(f.read_text(encoding='utf-8'))
    d['tried'] = [n for n in d['expected'] if any(f'  making {n}' in line for line in d['log'])]
    d['stopped'] = any('STOPPED' in line for line in d['log'])
    d['out'] = r.stdout
    return d


def cases(root):
    out = root / 'generated' / 'codex' / 'x'
    (out / 'jobs.json').write_text(json.dumps([{'name': f'r-{i}', 'prompt': 'p'} for i in range(1, 7)]), encoding='utf-8')
    (out / 'subjects.json').write_text(json.dumps({'quiet-meadow': ['a lake']}), encoding='utf-8')
    (root / 'seed.png').write_bytes((COPY / 'generated' / 'codex' / B1 / 'quiet-meadow-1.png').read_bytes())
    return [('run_list.py', ['--out', str(out), '--jobs', str(out / 'jobs.json')]),
            ('batch.py', ['--out', str(out), '--subjects', str(out / 'subjects.json'), '--n', '6']),
            ('variations.py', [str(root / 'seed.png'), '--style', 'quiet-meadow', '--n', '4', '--out', str(out)])]


def test_blocked_images_do_not_stop_a_run(root):
    for script, args in cases(root):
        names = run(root, script, args, {})['expected']
        bad = names[:-1]
        d = run(root, script, args, {n: BLOCKED if i % 2 else 'FAILED: no image. Codex exit code 1' for i, n in enumerate(bad)})
        assert d['tried'] == names, f'{script} tried {d["tried"]}'
        assert d['failed'] == bad and not d['stopped'], f'{script}: {d["log"]}'
        assert f'FAILED {bad[1]}: {BLOCKED}' in d['out'], f'{script} says why: {d["out"]}'


def test_a_used_up_limit_still_ends_a_run(root):
    for script, args in cases(root):
        names = run(root, script, args, {})['expected']
        for why in (LIMIT, 'FAILED: no image. Cloudflare: usage limit; see x.codex.log'):
            d = run(root, script, args, {names[1]: why})
            assert d['tried'] == names[:2] and d['stopped'], f'{script}: {d["log"]}'


def test_the_end_message_counts_the_blocked_ones(page, watch):
    """A run ends with images missing: made, blocked and failed are told apart, with the reason of the others."""
    state = {'running': True}
    names = [f'{B1}-{i}' for i in range(8)]
    base = api(page, 'job')

    def job(route):
        done = not state['running']
        route.fulfill(json={**base, 'dry_run': False, 'error': None, 'stopped': False, 'paused': False, 'yielded': False, 'running': not done, 'from_chat': True, 'kind': 'list', 'title': 'Remix of a lake', 'batch': B1,
                            'exists': True, 'expected': names, 'made': names[:5] if done else [], 'blocked': names[5:7] if done else [],
                            'failed': [], 'current': None, 'queue': [], 'recent': [], 'started': 1, 'finished': 2 if done else None,
                            'log': ['12:00:00  FAILED a: Codex exit code 1', f'12:00:01  FAILED b: {BLOCKED}']})
    page.route('**/api/job', job)
    go(page, '/')
    page.wait_for_function("() => document.title.startsWith('0/8')")   # the page has seen it running
    state['running'] = False
    toast = page.locator('text=5 of 8 made')
    toast.first.wait_for(timeout=15000)
    text = toast.first.inner_text()
    assert '2 blocked by the safety filter, 1 not made: Codex exit code 1.' in text and 'ready to retry' in text, text
    assert 'repo rules' not in text
    watch.assert_clean('end message')


def test_a_batch_that_tried_them_all_does_not_say_it_stopped(page, watch):
    from PIL import Image
    folder = COPY / 'generated' / 'codex' / '2026-01-09-tried-all'
    folder.mkdir(parents=True, exist_ok=True)
    try:
        (folder / 'run.json').write_text(json.dumps({'kind': 'batch', 'title': 'Tried all', 'styles': ['quiet-meadow'], 'n': 2,
                                                     'ratio': 'mixed', 'started': '2026-01-09 10:00', 'by': 'web app'}), encoding='utf-8')
        (folder / 'subjects.json').write_text(json.dumps({'quiet-meadow': ['a lake', 'a field']}), encoding='utf-8')
        Image.new('RGB', (64, 48), (90, 120, 90)).save(folder / 'quiet-meadow-1.png')
        (folder / 'quiet-meadow-2.codex.log').write_text('moderation_blocked', encoding='utf-8')
        go(page, '/b/2026-01-09-tried-all')
        bar = page.locator('.finish-bar')
        bar.wait_for()
        text = bar.inner_text()
        assert '1 of 2 images were not made.' in text and 'tried them all' in text and 'stopped' not in text, text
        assert bar.locator('button:has-text("Start again (1 image)")').count() == 1
        watch.assert_clean('tried all')
    finally:
        shutil.rmtree(folder, ignore_errors=True)
