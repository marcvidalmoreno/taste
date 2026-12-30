"""29 Dec 2026: every style change made in the app becomes one commit in the private style repo, is joined with the online
copy and pushed, by itself (scripts/style_save.py). Everything here runs on throwaway repos inside the test copy, with a
folder as the "online copy": the real taste/ and its remote are never involved."""
import json, shutil, subprocess, sys, threading, time

import pytest

from conftest import BASE, COPY, api, go, post

sys.path.insert(0, str(COPY / 'scripts'))
import style_save  # noqa: E402

STYLES = ('quiet-meadow', 'paper-lanterns', 'tin-harbour')


def git(repo, *args, ok=True):
    r = subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', '-C', str(repo), *args],
                       capture_output=True, text=True, encoding='utf-8')
    assert r.returncode == 0 or not ok, f'git {args}: {r.stderr}'
    return r.stdout.strip()


def new_repo(repo, online):
    """repo becomes a git repo with everything in it committed and an online copy (a bare folder)."""
    git(repo, 'init', '-q', '-b', 'main')
    git(repo, 'config', 'user.name', 'Test')
    git(repo, 'config', 'user.email', 'test@example.invalid')
    git(repo, 'config', 'core.autocrlf', 'true')
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', 'start')
    git(repo, 'init', '-q', '--bare', '-b', 'main', str(online))
    git(repo, 'remote', 'add', 'origin', online.as_posix())
    git(repo, 'push', '-q', 'origin', 'main')


def subjects(repo, ref='main', since='start'):
    lines = git(repo, 'log', '--first-parent', '--format=%s', ref).splitlines()
    return list(reversed(lines[:lines.index(since)]))


def files_of(repo, ref):
    return set(git(repo, 'diff-tree', '--no-commit-id', '--name-only', '--no-renames', '-r', ref).splitlines())


def taste_matches_styles(repo, ref='main'):
    """The committed taste.json holds exactly the committed, switched-on styles, with their words."""
    built = json.loads(git(repo, 'show', f'{ref}:taste.json'))['styles']
    keys = [p[7:-5] for p in git(repo, 'ls-tree', '--name-only', ref, 'styles/').splitlines() if p.endswith('.json')]
    assert sorted(built) == sorted(keys)
    for k in keys:
        assert json.loads(git(repo, 'show', f'{ref}:styles/{k}.json'))['description'] in built[k]['prompt']


# ---------------------------------------------------------------- through the app

@pytest.fixture
def app_repo():
    """The copy's taste/ as a repo with an online copy, for one test."""
    repo, online = COPY / 'taste', COPY / 'online.git'
    new_repo(repo, online)
    yield repo, online
    until_saved()
    for d in (repo / '.git', online):
        for _ in range(20):
            shutil.rmtree(d, onexc=lambda f, p, e: (__import__('os').chmod(p, 0o700), f(p)))
            if not d.exists():
                break
            time.sleep(.2)


def until_saved(seconds=30):
    f = BASE / 'style-saves.dry.json'
    for _ in range(seconds * 10):
        try:
            s = json.loads(f.read_text(encoding='utf-8'))
            if not s['queue'] and not s['unsent']:
                return
        except (OSError, ValueError):
            pass
        time.sleep(.1)
    raise AssertionError('not saved: ' + f.read_text(encoding='utf-8')[-600:])


@pytest.fixture
def did(page, app_repo):
    """did(path, body, message, *files): one action in the app gives exactly one new commit online, with the right words
    and only these files."""
    repo, online = app_repo
    sent = 0

    def act(path, body, message, *files):
        nonlocal sent
        status, rec = post(page, path, body)
        assert status == 200, rec
        until_saved()
        got = subjects(online)
        sent += 1
        assert len(got) == sent and got[-1] == f'App: {message}', got
        assert files_of(online, 'main') == {*files, 'taste.json'}
        taste_matches_styles(online)
        assert git(repo, 'status', '--porcelain') == ''
        return rec
    return act


def test_each_edit_undo_and_restore_is_one_commit_online(page, app_repo, did):
    _, online = app_repo
    f = 'styles/paper-lanterns.json'
    edit = {'style': 'paper-lanterns', 'change': 'secret words of mine', 'how': 'words'}
    one = did('style/apply', {**edit, 'changes': {'mood': ['backup harbour one']}}, 'paper-lanterns – changed', f)
    two = did('style/apply', {**edit, 'changes': {'mood': ['backup harbour two']}}, 'paper-lanterns – changed', f)
    back = did('style/restore', {'style': 'paper-lanterns', 'id': one['id']}, 'paper-lanterns – earlier version restored', f)
    for rec in (back, two, one):
        did('style/undo', {'id': rec['id']}, 'paper-lanterns – change undone', f)
    log = git(online, 'log', '--format=%B', 'main')
    assert 'secret' not in log and 'harbour one' not in log and 'Claude' not in log   # no style text, no words of Marc's
    assert not [e for e in api(page, 'styles/history/paper-lanterns')['events'] if e['title'].startswith('App: ')]   # Evolution stays the app's own log


def test_each_new_style_and_switch_is_one_commit_online(app_repo, did):
    repo, _ = app_repo
    parent = json.loads((repo / 'styles' / 'paper-lanterns.json').read_text(encoding='utf-8'))
    fork = did('style/fork/create', {'from': 'paper-lanterns', 'style': {**parent, 'name': 'Backup fork'}}, 'backup-fork – new fork', 'styles/backup-fork.json')
    merge = did('style/merge/create', {'from': ['paper-lanterns', 'tin-harbour'], 'style': {**parent, 'name': 'Backup merge'}}, 'backup-merge – new merged style', 'styles/backup-merge.json')
    did('style/undo', {'id': merge['id']}, 'backup-merge – creation undone', 'styles/backup-merge.json')
    did('style/undo', {'id': fork['id']}, 'backup-fork – creation undone', 'styles/backup-fork.json')

    draft = BASE / 'references' / '.drafts' / '1767000000000'
    draft.mkdir(parents=True)
    shutil.copy(next((BASE / '2026-01-01-quiet-meadow').glob('*.png')), draft / 'ref-1.jpg')
    new = did('style/new/create', {'draft': draft.name, 'style': {**parent, 'name': 'Backup new', 'use': ['desktop']}}, 'backup-new – new style', 'styles/backup-new.json')
    did('style/undo', {'id': new['id']}, 'backup-new – creation undone', 'styles/backup-new.json')

    shelf = 'styles/archived/tin-harbour.json'
    did('styles/switch', {'style': 'tin-harbour', 'on': False}, 'tin-harbour – switched off', 'styles/tin-harbour.json', shelf)
    did('styles/switch', {'style': 'tin-harbour', 'on': True}, 'tin-harbour – switched on', 'styles/tin-harbour.json', shelf)


def test_the_header_speaks_only_when_a_backup_is_stuck_and_in_plain_words(page, app_repo, watch):
    repo, online = app_repo
    go(page, '/styles')
    assert page.locator('#backup-chip').is_hidden()
    other = COPY / 'other-laptop'
    git(COPY, 'clone', '-q', str(online), str(other))
    f = other / 'styles' / 'paper-lanterns.json'
    change_file(f, mood=['their mood'])
    git(other, 'commit', '-qam', 'theirs')
    git(other, 'push', '-q', 'origin', 'main')
    status, rec = post(page, 'style/apply', {'style': 'paper-lanterns', 'changes': {'mood': ['my mood']}, 'change': 'x', 'how': 'words'})
    assert status == 200
    try:
        for _ in range(150):
            if api(page, 'style-backup')['stuck']:
                break
            time.sleep(.1)
        go(page, '/styles')
        page.reload()
        chip = page.locator('#backup-chip a')
        chip.wait_for(state='visible', timeout=8000)
        said = chip.inner_text() + ' ' + chip.get_attribute('title')
        assert 'Paper lanterns' in said and 'nothing is lost' in said
        assert not [w for w in ('git', 'commit', 'push', 'merge', 'repo', 'conflict') if w in said.lower()], said
        assert json.loads((repo / 'styles' / 'paper-lanterns.json').read_text(encoding='utf-8'))['mood'] == ['my mood']
        assert git(repo, 'status', '--porcelain') == ''
    finally:   # the other side gives way; the next change (this Undo) goes through and the chip leaves
        git(other, 'revert', '--no-edit', 'HEAD')
        git(other, 'push', '-q', 'origin', 'main')
        post(page, 'style/undo', {'id': rec['id']})
        until_saved()
        shutil.rmtree(other, ignore_errors=True)
    page.reload()
    page.wait_for_selector('#view > *')
    page.wait_for_timeout(500)
    assert page.locator('#backup-chip').is_hidden()
    watch.assert_clean('style backup')


# ---------------------------------------------------------------- the saver on its own, on a repo per test

class Bench:
    """A project folder with styles, an online copy and a second laptop. change() is what the app does on Apply."""
    def __init__(self, tmp, ready=None):
        self.root, self.repo, self.online, self.other = tmp / 'p', tmp / 'p' / 'taste', tmp / 'p' / 'online.git', tmp / 'other'
        if ready:   # a copy of the one made for the first test: much faster than building it again
            shutil.copytree(ready, tmp, dirs_exist_ok=True)
            for repo in (self.repo, self.other):
                git(repo, 'config', 'remote.origin.url', self.online.as_posix())
            self.saver = self.fresh()
            return
        shutil.copytree(COPY / 'scripts', self.root / 'scripts', ignore=shutil.ignore_patterns('__pycache__'))
        (self.repo / 'styles' / 'archived').mkdir(parents=True)
        for k in STYLES:
            shutil.copy(COPY / 'taste' / 'styles' / f'{k}.json', self.repo / 'styles')
        (self.repo / 'README.md').write_text('notes\n', encoding='utf-8')
        self.build()
        new_repo(self.repo, self.online)
        git(tmp, 'clone', '-q', str(self.online), str(self.other))
        self.saver = self.fresh()

    def fresh(self):
        return style_save.Saver(self.root, self.root / 'saves.json', threading.Lock(), test=True, log=lambda m: None)

    def build(self, root=None):
        subprocess.run([sys.executable, '-I', str(self.root / 'scripts' / 'build_taste.py'), str(root or self.root)], check=True, capture_output=True)

    def change(self, key, **fields):
        change_file(self.repo / 'styles' / f'{key}.json', **fields)
        self.build()
        self.saver.record(key, 'words')

    def elsewhere(self, key, **fields):
        """The other laptop changes a style and pushes, taste.json included."""
        git(self.other, 'pull', '-q')
        change_file(self.other / 'styles' / f'{key}.json', **fields)
        box = self.other.parent / 'box'
        shutil.rmtree(box, ignore_errors=True)
        shutil.copytree(self.other / 'styles', box / 'taste' / 'styles')
        self.build(box)
        shutil.copy(box / 'taste' / 'taste.json', self.other / 'taste.json')
        git(self.other, 'commit', '-qam', f'other {key}')
        git(self.other, 'push', '-q', 'origin', 'main')

    def mood(self, key, ref=None):
        text = git(self.repo if ref != 'online' else self.online, 'show', f'main:styles/{key}.json') if ref else (self.repo / 'styles' / f'{key}.json').read_text(encoding='utf-8')
        return json.loads(text)['mood']

    def clean(self):
        assert git(self.repo, 'status', '--porcelain') == ''
        assert not (self.repo / '.git' / 'MERGE_HEAD').exists() and not git(self.repo, 'ls-files', '-u')


def change_file(path, **fields):
    data = json.loads(path.read_text(encoding='utf-8'))
    path.write_text(json.dumps({**data, **fields}, indent=2), encoding='utf-8')


@pytest.fixture(scope='module')
def ready(tmp_path_factory):
    folder = tmp_path_factory.mktemp('bench')
    Bench(folder)
    return folder


@pytest.fixture
def bench(tmp_path, ready):
    return Bench(tmp_path, ready)


def test_two_quick_changes_stay_two_commits(bench):
    bench.change('quiet-meadow', mood=['first'])
    bench.change('quiet-meadow', mood=['second'])   # before the first was saved
    bench.change('tin-harbour', mood=['third'])
    assert bench.saver.run_once()
    assert subjects(bench.online) == ['App: quiet-meadow – changed'] * 2 + ['App: tin-harbour – changed']
    assert json.loads(git(bench.online, 'show', 'main~2:styles/quiet-meadow.json'))['mood'] == ['first']
    for ref in ('main', 'main~1', 'main~2'):
        taste_matches_styles(bench.online, ref)
    assert files_of(bench.online, 'main~2') == {'styles/quiet-meadow.json', 'taste.json'}
    bench.clean()


def test_online_copy_ahead_is_joined(bench):
    bench.elsewhere('tin-harbour', mood=['theirs'], description='Their new words for the harbour')
    bench.change('quiet-meadow', mood=['mine'], description='My new words for the meadow')
    assert bench.saver.run_once()
    assert bench.mood('tin-harbour') == bench.mood('tin-harbour', 'online') == ['theirs']
    assert bench.mood('quiet-meadow') == bench.mood('quiet-meadow', 'online') == ['mine']
    taste_matches_styles(bench.online)
    bench.clean()


def test_conflict_keeps_my_change_and_leaves_no_half_merge(bench):
    bench.elsewhere('quiet-meadow', mood=['theirs'])
    bench.change('quiet-meadow', mood=['mine'])
    assert not bench.saver.run_once()
    assert bench.saver.status()['why'] == 'conflict' and bench.saver.status()['styles'] == ['quiet-meadow']
    assert bench.mood('quiet-meadow') == bench.mood('quiet-meadow', 'here') == ['mine'] and bench.mood('quiet-meadow', 'online') == ['theirs']
    bench.clean()
    bench.change('tin-harbour', mood=['later'])   # the next change is still committed here
    assert not bench.saver.run_once()
    assert subjects(bench.repo) == ['App: quiet-meadow – changed', 'App: tin-harbour – changed']
    bench.clean()


def test_offline_then_back_online(bench):
    away = bench.online.with_name('away.git')
    bench.online.rename(away)
    git(bench.repo, 'config', 'remote.origin.url', bench.online.as_posix())
    bench.change('quiet-meadow', mood=['offline'])
    bench.saver.test = False   # the folder is gone, so nothing can be reached; this lets the real "no network" path run
    assert not bench.saver.run_once()
    assert subjects(bench.repo) == ['App: quiet-meadow – changed'] and bench.mood('quiet-meadow') == ['offline']
    assert not bench.saver.status()['stuck']   # quiet at first ...
    bench.saver.state['failing']['since'] -= 3 * 3600
    assert bench.saver.status()['why'] == 'online'   # ... it speaks when it lasts
    bench.clean()
    away.rename(bench.online)
    later = bench.fresh()   # as after the app starts again
    later.start()
    assert later.wait(30)
    assert bench.mood('quiet-meadow', 'online') == ['offline'] and not later.status()['stuck']


def test_unsaved_and_staged_work_of_another_session_is_left_alone(bench):
    (bench.repo / 'README.md').write_text('staged words\n', encoding='utf-8')
    change_file(bench.repo / 'styles' / 'tin-harbour.json', mood=['staged by hand'])
    git(bench.repo, 'add', 'README.md', 'styles/tin-harbour.json')
    change_file(bench.repo / 'styles' / 'paper-lanterns.json', mood=['unsaved by hand'])
    (bench.repo / 'styles' / 'half-done.json').write_text((bench.repo / 'styles' / 'tin-harbour.json').read_text(encoding='utf-8'), encoding='utf-8')
    before = git(bench.repo, 'diff', '--cached')
    bench.change('quiet-meadow', mood=['mine'])
    assert bench.saver.run_once()
    assert files_of(bench.online, 'main') == {'styles/quiet-meadow.json', 'taste.json'}
    assert 'by hand' not in git(bench.online, 'show', 'main:taste.json')
    taste_matches_styles(bench.online)
    assert git(bench.repo, 'diff', '--cached') == before
    # and with the online copy ahead on another file: joined, the hand work still there
    bench.elsewhere('quiet-meadow', subjects=['their subject'])
    bench.change('quiet-meadow', light=['my light'])
    assert bench.saver.run_once()
    assert git(bench.repo, 'diff', '--cached') == before and bench.mood('paper-lanterns') == ['unsaved by hand']
    assert 'unsaved by hand' in (bench.repo / 'taste.json').read_text(encoding='utf-8')   # the app still uses it
    # the online copy changes a file with unsaved work in it: wait, touch nothing
    bench.elsewhere('paper-lanterns', mood=['theirs'])
    bench.change('quiet-meadow', light=['my light two'])
    assert not bench.saver.run_once()
    assert bench.mood('paper-lanterns') == ['unsaved by hand'] and git(bench.repo, 'diff', '--cached') == before


def test_a_session_in_the_middle_of_a_merge_is_waited_for(bench):
    (bench.repo / '.git' / 'MERGE_HEAD').write_text(git(bench.repo, 'rev-parse', 'HEAD') + '\n')
    bench.change('quiet-meadow', mood=['mine'])
    assert not bench.saver.run_once() and subjects(bench.repo) == []
    (bench.repo / '.git' / 'MERGE_HEAD').unlink()
    assert bench.saver.run_once() and subjects(bench.online) == ['App: quiet-meadow – changed']


def test_a_dry_run_never_sends_outside_its_folder_and_no_repo_means_nothing_happens(bench):
    start = git(bench.other, 'rev-parse', 'HEAD')
    git(bench.repo, 'config', 'remote.origin.url', bench.other.as_posix())   # a real folder, but outside the project
    bench.change('quiet-meadow', mood=['mine'])
    assert not bench.saver.run_once()
    assert git(bench.other, 'rev-parse', 'main') == git(bench.online, 'rev-parse', 'main') == start
    for d in (bench.root / 'saves.json',):
        d.unlink()
    alone = bench.fresh()
    (bench.repo / '.git').rename(bench.root / 'moved.git')
    alone.record('quiet-meadow', 'words')
    assert alone.state['queue'] == []
