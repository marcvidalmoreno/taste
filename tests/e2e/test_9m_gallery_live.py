"""30 Dec 2026: what Marc publishes reaches the public site by itself (scripts/gallery_sync.py). Everything runs inside
the test copy: a made-up gallery folder, a fake Vercel command that records its calls, and a folder as the live site."""
import json, os, shutil, socket, subprocess, sys, time
from pathlib import Path

import pytest

from conftest import B1, B2, BASE, COPY, go

sys.path.insert(0, str(COPY / 'scripts'))
import publish  # noqa: E402

GALLERY, LIVE = COPY / 'gallery-site', COPY / 'live'
CALLS, FAIL, MEANWHILE = COPY / 'vercel-calls.txt', COPY / 'vercel-fail', COPY / 'vercel-meanwhile.json'
SWITCH, STATE = BASE / 'gallery-live.on', BASE / 'gallery-live.json'
PENDING, LOCK, PICKS = BASE / '.gallery-sync.pending', BASE / '.gallery-sync.lock', BASE / 'publish.json'
MARK = [SWITCH, STATE, PENDING, LOCK, CALLS, FAIL, MEANWHILE]
# The real gallery has its own filters (taste-gallery/scripts/build_public.py); here the public copy is the local one.
STUB = """import shutil
from pathlib import Path
root = Path(__file__).resolve().parent.parent
shutil.rmtree(root / 'public', ignore_errors=True)
shutil.copytree(root / 'docs', root / 'public')
"""
ONE = {'batch': B1, 'name': 'quiet-meadow-3', 'style': 'quiet-meadow', 'at': '2026-01-01 00:00'}
TWO = {'batch': B2, 'name': 'paper-lanterns-1', 'style': 'paper-lanterns', 'at': '2026-01-01 00:00'}
ids = lambda *picks: {publish.image_id(p['batch'], p['name']) for p in picks}


def git(*args):
    subprocess.run(['git', '-C', str(GALLERY), *args], check=True, capture_output=True)


@pytest.fixture
def site():
    before = PICKS.read_bytes() if PICKS.exists() else None
    for f in MARK:
        f.unlink(missing_ok=True)
    for folder in (GALLERY, LIVE):
        shutil.rmtree(folder, ignore_errors=True)
    (GALLERY / 'scripts').mkdir(parents=True)
    (GALLERY / 'scripts' / 'build_public.py').write_text(STUB, encoding='utf-8')
    git('init', '-q')
    git('config', 'user.name', 'Test')
    git('config', 'user.email', 'test@example.invalid')
    yield
    for f in MARK:
        f.unlink(missing_ok=True)
    PICKS.write_bytes(before) if before is not None else PICKS.unlink(missing_ok=True)


def picks(*rows):
    PICKS.write_text(json.dumps(list(rows)), encoding='utf-8')


def sync(*args):
    r = subprocess.run([sys.executable, '-I', str(COPY / 'scripts' / 'gallery_sync.py'), *args], cwd=COPY,
                       capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
    assert r.returncode in (0, 1), r.stdout + r.stderr
    return r.returncode


def calls():
    return CALLS.read_text(encoding='utf-8').splitlines() if CALLS.exists() else []


def live():
    images = json.loads((LIVE / 'data' / 'images.json').read_text(encoding='utf-8'))
    evo = json.loads((LIVE / 'data' / 'evolution.json').read_text(encoding='utf-8'))
    assert not evo.get('examples'), 'only published images go public'
    return {i['id'] for i in images}


def state():
    return json.loads(STATE.read_text(encoding='utf-8'))


def test_switch_off_never_deploys(site):
    picks(ONE, TWO)
    assert sync() == 0
    assert (GALLERY / 'docs' / 'data' / 'images.json').exists(), 'the local copy is still made'
    assert calls() == [] and not STATE.exists() and not PENDING.exists()


def test_switch_on_deploys_the_published_images_only(site):
    picks(ONE, TWO)
    sync('--switch', 'on')
    assert sync() == 0
    assert calls() == ['deploy public --prod --yes --project taste-gallery']
    assert live() == ids(ONE, TWO)   # quiet-meadow-1 has a thumbs up and was never published
    assert (state()['state'], state()['count']) == ('live', 2)
    assert sync() == 0 and len(calls()) == 1, 'nothing changed: no second deployment'
    picks(TWO)   # take one back
    assert sync() == 0 and len(calls()) == 2
    assert live() == ids(TWO)


def test_a_publish_made_during_an_update_still_reaches_the_site(site):
    picks(ONE)
    MEANWHILE.write_text(json.dumps([ONE, TWO]), encoding='utf-8')
    sync('--switch', 'on')
    assert sync() == 0
    assert len(calls()) == 2 and live() == ids(ONE, TWO) and not PENDING.exists()


HOLD = ('import sys, time; sys.path.insert(0, sys.argv[1]); import gallery_sync; '
        'assert gallery_sync.take_lock(); print("held", flush=True); time.sleep(60)')


def holder():
    """Another run that holds the lock, as its own process."""
    p = subprocess.Popen([sys.executable, '-I', '-c', HOLD, str(COPY / 'scripts')], cwd=COPY, stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == 'held'
    return p


def test_a_second_sync_leaves_its_change_to_the_one_running_and_a_dead_one_blocks_nothing(site):
    picks(ONE)
    sync('--switch', 'on')
    other = holder()
    try:
        assert sync() == 0
        assert calls() == [] and PENDING.exists(), 'the marker stays for the running one'
    finally:
        other.kill()   # as a shutdown does: nothing gets to tidy up
        other.wait()
    assert LOCK.exists(), 'the lock file is left behind'
    assert sync() == 0
    assert live() == ids(ONE) and not PENDING.exists()


def test_a_change_made_just_before_a_restart_still_reaches_the_site(site, tmp_path):
    """The app's timer is lost in a restart; the marker on disk is not. A second copy, so two apps never share files."""
    picks(ONE)
    sync('--switch', 'on')
    PENDING.write_text('written-by-publish', encoding='utf-8')
    LOCK.write_text('', encoding='utf-8')   # left by an update that a shutdown cut short
    copy = tmp_path / 'c'
    shutil.copytree(COPY, copy, ignore=shutil.ignore_patterns('live', 'home', 'server.log', '*-queue*.json', '.app-restart-*'))
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    env = {**os.environ, 'TASTE_SYNC_DELAY': '1', 'TASTE_GALLERY': str(copy / 'gallery-site'),
           'TASTE_VERCEL': str(copy / 'tests' / 'fixtures' / 'fake_vercel.py'), 'TASTE_GALLERY_URL': (copy / 'live').as_uri(),
           'USERPROFILE': str(COPY / 'home'), 'HOME': str(COPY / 'home')}
    env.pop('TASTE_APP_PARENT', None)
    app = subprocess.Popen([sys.executable, '-I', str(copy / 'scripts' / 'app.py'), '--dry-run', '--no-browser', '--port', str(port)],
                           cwd=copy, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        done = copy / 'generated' / 'codex' / 'gallery-live.json'
        for _ in range(150):
            if done.exists() and json.loads(done.read_text(encoding='utf-8'))['state'] == 'live':
                break
            time.sleep(0.2)
        assert (copy / 'vercel-calls.txt').exists(), 'the restarted app never updated the site'
        assert json.loads(done.read_text(encoding='utf-8'))['count'] == 1
    finally:
        subprocess.run(['taskkill', '/PID', str(app.pid), '/T', '/F'], capture_output=True)


def test_a_failed_update_shows_in_published_with_try_again(site, page, watch):
    picks(ONE)
    sync('--switch', 'on')
    FAIL.write_text('', encoding='utf-8')
    assert sync() == 1
    go(page, '/gallery?pub=1', wait='.site-status:not([hidden])')
    assert 'did not update' in page.inner_text('.site-status')
    assert 'sign in again' in page.inner_text('.site-status')
    FAIL.unlink()
    page.click('.site-status button:has-text("Try again")')
    page.wait_for_selector('.site-status:has-text("Live: 1 image, updated today")', timeout=30000)
    assert live() == ids(ONE)
    watch.assert_clean('failed update and try again')


def test_publish_says_when_it_goes_live(site, page, watch):
    picks()
    sync('--switch', 'on')
    go(page, f'/gallery/{B1}/quiet-meadow-3', wait='dialog[open]')
    page.keyboard.press('p')
    page.wait_for_selector('#toasts:has-text("The site updates in about 5 minutes")')
    assert PENDING.exists(), 'kept on disk, so a restart cannot lose it'
    page.keyboard.press('p')
    page.wait_for_selector('#toasts:has-text("Taken back from the public gallery. The site updates")')
    watch.assert_clean('publish with live updates on')


def test_a_pick_that_cannot_go_up_is_said_not_counted(site, page, watch):
    lost = {'batch': B1, 'name': 'no-record', 'style': '', 'at': '2026-01-01 00:00'}
    picks(ONE, lost)
    sync('--switch', 'on')
    assert sync() == 0
    assert live() == ids(ONE) and (state()['state'], state()['count'], state()['held']) == ('live', 1, [f'{B1}/no-record'])
    go(page, '/gallery?pub=1', wait='.site-status:not([hidden])')
    assert "1 published image can't go on the site: no-record." in page.inner_text('.site-status')
    assert '..' not in page.inner_text('.site-status')
    watch.assert_clean('a held pick')


def test_a_caption_that_quotes_a_style_is_left_out(site):
    styles = {'s': {'description': 'soft shapes and plenty of empty space'}}
    images = [{'id': 'a', 'subject': 'A hill with soft shapes and plenty of empty space'}, {'id': 'b', 'subject': 'A hill'}]
    assert publish.drop_style_captions(images, styles) == ['a']
    assert [i['subject'] for i in images] == ['', 'A hill']
