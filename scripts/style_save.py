"""Keeps the private style repo (taste/) up to date by itself: every style change made in the web app becomes one
commit, is joined with what is new online, and is pushed (Marc, 29 Dec 2026).

Used by scripts/app.py. How it works:
- record() is called right after a change is written, while the app holds its file lock. It notes what the change left
  in styles/<key>.json and styles/archived/<key>.json (generated/codex/style-saves.json) and returns: Apply never waits.
- One background thread turns the notes into commits, in order, one per change. It builds each commit apart from the
  working folder (a temporary index), from the last commit plus that one style, with a taste.json built from exactly
  that. So another session's staged or unsaved work never rides along, and two quick changes stay two commits.
- Then it fetches, merges in memory (git merge-tree) and pushes, never with force. taste.json never conflicts: it is
  rebuilt from the merged styles. A real conflict, no network or files in use: nothing is touched, the commits stay, and
  it tries again at the next change, at app start and every RETRY seconds.
- status() feeds the chip in the header; it speaks only when something stays stuck.
Commit messages start with MARK and name the style and the kind of change, never style text. The app's own log
(style-edits.json) stays the source for Evolution and Undo, which leave these commits out.
"""
import io, json, os, subprocess, sys, tarfile, tempfile, threading, time
from pathlib import Path

MARK = 'App: '
BRANCH = 'main'
RETRY = 600
PATIENCE = {'save': 600, 'online': 2 * 3600, 'conflict': 0}   # seconds a problem may last before the page says so
WORDS = {'new': 'new style', 'fork': 'new fork', 'merge': 'new merged style', 'restore': 'earlier version restored',
         'archive': 'switched off', 'unarchive': 'switched on', 'distil': 'changed from ratings', 'pictures': 'changed from pictures', 'rename': 'renamed'}
IN_PROGRESS = ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply')


class Problem(Exception):
    """why: save (no commit yet), online (not sent yet) or conflict (both sides changed the same thing)."""
    def __init__(self, why, detail='', styles=()):
        super().__init__(f'{why}: {detail}')
        self.why, self.styles = why, list(styles)


def words_for(how, undone=False):
    if undone:
        return 'creation undone' if how in ('new', 'fork', 'merge') else 'change undone'
    return WORDS.get(how, 'changed')


class Saver:
    def __init__(self, root, state_file, files_lock, test=False, log=print):
        """root: the project folder (holds taste/ and scripts/build_taste.py). files_lock: the app's lock for the style
        files. test: only ever push to a folder inside root (dry runs and tests can't reach the real remote)."""
        self.root, self.repo, self.state_file = Path(root).resolve(), Path(root).resolve() / 'taste', Path(state_file)
        self.files_lock, self.test, self.log = files_lock, test, log
        self._state_lock, self._work, self._wake = threading.Lock(), threading.Lock(), threading.Event()
        self._idle = threading.Event()
        self._idle.set()
        try:
            self.state = json.loads(self.state_file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.state = {}
        self.state = {'queue': [], 'unsent': False, 'failing': None, **self.state}

    # -- called by the app

    def record(self, key, how, undone=False):
        """Note one change. Never raises: a style change must not fail because its backup can't be noted."""
        try:
            if not (self.repo / '.git').exists():
                return
            files = {}
            for path in (f'styles/{key}.json', f'styles/archived/{key}.json'):
                f = self.repo / path
                files[path] = f.read_text(encoding='utf-8') if f.is_file() else None
            with self._state_lock:
                self.state['queue'].append({'id': time.time_ns(), 'style': key, 'what': words_for(how, undone), 'files': files})
                self._write()
            self._idle.clear()
            self._wake.set()
        except Exception as e:
            self.log(f'style backup: could not note a change ({type(e).__name__}: {e})')

    def start(self):
        if self.state['queue'] or self.state['unsent']:
            self._idle.clear()
            self._wake.set()
        threading.Thread(target=self._loop, daemon=True).start()

    def wait(self, seconds):
        """Before the app stops: let a save in progress finish."""
        return self._idle.wait(seconds)

    def status(self):
        with self._state_lock:
            f = self.state['failing']
        if not f or time.time() - f['since'] < PATIENCE[f['why']]:
            return {'stuck': False}
        return {'stuck': True, 'why': f['why'], 'styles': f['styles'], 'since': time.strftime('%Y-%m-%d %H:%M', time.localtime(f['since']))}

    # -- the background thread

    def _loop(self):
        while True:
            waiting = self.state['queue'] or self.state['unsent']
            self._wake.wait(RETRY if waiting else None)
            self._wake.clear()
            self.run_once()
            if not self._wake.is_set():
                self._idle.set()

    def run_once(self):
        """Commit what waits, then send it. True when nothing is left to do."""
        with self._work:
            try:
                self._commit_all()
                if self.state['unsent']:
                    self._send()
                self._set(unsent=False, failing=None)
                return True
            except Problem as e:
                self._failed(e)
            except Exception as e:   # anything unexpected waits and tries again too
                self._failed(Problem('save' if self.state['queue'] else 'online', f'{type(e).__name__}: {e}'))
            return False

    def _failed(self, e):
        old = self.state['failing']
        since = old['since'] if old and old['why'] == e.why else time.time()
        if not old or old['why'] != e.why:
            self.log(f'style backup waits ({str(e)[:300]})')
        self._set(failing={'why': e.why, 'styles': e.styles, 'since': since})

    def _set(self, **kw):
        with self._state_lock:
            if any(self.state[k] != v for k, v in kw.items()):
                self.state.update(kw)
                self._write()

    def _write(self):
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_name(self.state_file.name + f'.{os.getpid()}.tmp')
        tmp.write_text(json.dumps(self.state, indent=1, ensure_ascii=False), encoding='utf-8')
        for wait in (0.05, 0.2, 0.5, None):   # Google Drive or antivirus may hold the file for a moment
            try:
                os.replace(tmp, self.state_file)
                return
            except PermissionError:
                if wait is None:
                    raise
                time.sleep(wait)

    # -- git, always on taste/.git by name: a missing repo can never fall through to the public one around it

    def _run(self, *args, data=None, index=None, timeout=60):
        """(exit code, stdout bytes, stderr text). Never asks for a password, never opens a window."""
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        env.update(GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='never', LC_ALL='C', **({'GIT_INDEX_FILE': str(index)} if index else {}))
        cmd = ['git', f'--git-dir={self.repo / ".git"}', f'--work-tree={self.repo}', '-c', 'core.quotepath=off',
               '-c', 'http.lowSpeedLimit=100', '-c', 'http.lowSpeedTime=30', *args]
        p = subprocess.Popen(cmd, cwd=self.repo, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            out, err = p.communicate(data or b'', timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == 'nt':   # its helpers too, or the pipes stay open
                subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], capture_output=True)
            p.kill()
            p.communicate()
            return 124, b'', f'git {args[0]} took longer than {timeout} s'
        return p.returncode, out, err.decode('utf-8', 'replace').strip()

    def _git(self, *args, why='save', **kw):
        code, out, err = self._run(*args, **kw)
        if code:
            raise Problem(why, f'git {args[0]}: {err[-200:]}')
        return out.decode('utf-8', 'replace').strip()

    def _ready(self, why):
        """Not while a session is in the middle of something in taste/."""
        if (self.repo / '.git' / 'HEAD').read_text(encoding='utf-8').strip() != f'ref: refs/heads/{BRANCH}':
            raise Problem(why, f'taste/ is not on {BRANCH}')
        if any((self.repo / '.git' / n).exists() for n in IN_PROGRESS) or self._git('ls-files', '-u', why=why):
            raise Problem(why, 'a merge or rebase is open in taste/')

    def _entries(self, text):
        """{path: 'mode sha'} from ls-tree or ls-files -s lines (mode [type] sha [stage] TAB path)."""
        out = {}
        for line in text.splitlines():
            meta, _, path = line.partition('\t')
            parts = meta.split()
            out[path] = f'{parts[0]} {parts[2] if parts[1] in ("blob", "tree", "commit") else parts[1]}'
        return out

    def _tree(self, base, entries):
        """The tree of `base` with {path: 'mode sha' | None (gone)} applied, made in a temporary index."""
        with tempfile.TemporaryDirectory(prefix='taste-save-') as tmp:
            idx = Path(tmp) / 'index'
            self._git('read-tree', base, index=idx)
            self._put(entries, index=idx)
            return self._git('write-tree', index=idx)

    def _put(self, entries, index=None):
        lines = ''.join(f'{v}\t{p}\n' if v else f'0 {"0" * 40}\t{p}\n' for p, v in entries.items())
        self._git('update-index', '--add', '--index-info', data=lines.encode('utf-8'), index=index)

    def _with_taste(self, tree):
        """The same tree with taste.json rebuilt from its own styles: (tree, its taste.json entry)."""
        with tempfile.TemporaryDirectory(prefix='taste-save-') as tmp:
            code, tar, err = self._run('archive', '--format=tar', tree, 'styles')
            if code:
                raise Problem('save', f'git archive: {err[-200:]}')
            with tarfile.open(fileobj=io.BytesIO(tar)) as t:
                t.extractall(Path(tmp) / 'taste', filter='data')
            r = self._build(tmp)
            if r.returncode:
                raise Problem('save', 'build_taste.py: ' + (r.stderr or r.stdout).strip()[-200:])
            sha = self._git('hash-object', '-w', '--stdin', '--path=taste.json', data=(Path(tmp) / 'taste' / 'taste.json').read_bytes())
        entry = f'100644 {sha}'
        return self._tree(tree, {'taste.json': entry}), entry

    def _build(self, root):
        return subprocess.run([sys.executable, '-I', str(self.root / 'scripts' / 'build_taste.py'), str(root)], capture_output=True,
                              text=True, encoding='utf-8', errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def _commit_tree(self, tree, message, *parents):
        return self._git('commit-tree', tree, *[x for p in parents for x in ('-p', p)], '-F', '-', data=(message + '\n').encode('utf-8'))

    # -- step 1: one commit per change

    def _commit_all(self):
        made = False
        while self.state['queue']:
            self._ready('save')
            item = self.state['queue'][0]
            done = self._commit(item)
            with self._state_lock:
                self.state['queue'] = [q for q in self.state['queue'] if q['id'] != item['id']]
                self.state['unsent'] = self.state['unsent'] or done
                self._write()
            made = made or done
        if made:   # as after any commit in taste/: the hook keeps the gallery site in step
            self._run('hook', 'run', '--ignore-missing', 'post-commit')

    def _commit(self, item):
        """One change as one commit on top of HEAD. The working folder is not read; the shared index only moves along for
        this change's own files, and only where nobody staged something else. False: HEAD has this change already."""
        new_files = {}
        for path, text in item['files'].items():
            new_files[path] = text and '100644 ' + self._git('hash-object', '-w', '--stdin', f'--path={path}', data=text.encode('utf-8'))
        paths, ours = [*new_files, 'taste.json'], []
        for _ in range(5):
            old = self._git('rev-parse', 'HEAD')
            was = self._entries(self._git('ls-tree', old, '--', *paths))
            if all(was.get(p) == v for p, v in new_files.items()):
                return False
            tree, taste = self._with_taste(self._tree(old, {p: v for p, v in new_files.items() if v or p in was}))
            now = {**new_files, 'taste.json': taste}
            new = self._commit_tree(tree, f'{MARK}{item["style"]} – {item["what"]}', old)
            staged = self._entries(self._git('ls-files', '-s', '--', *paths))
            ours += [was, now]
            move = {p: v for p, v in now.items() if staged.get(p) != v and any(staged.get(p) == o.get(p) for o in ours)}
            if move:
                self._put(move)
            if self._run('update-ref', '-m', 'commit: app style change', 'HEAD', new, old)[0] == 0:
                return True
        raise Problem('save', 'taste/ kept changing')   # another session committed five times in a row

    # -- step 2: join with what is new online, and send

    def _send(self):
        url = self._run('config', '--get', 'remote.origin.url')[1].decode('utf-8', 'replace').strip()
        if not url:
            return   # no online copy: the commits are the backup
        if self.test and not ((self.repo / url).exists() and (self.repo / url).resolve().is_relative_to(self.root)):
            raise Problem('online', 'a dry run or test only sends to a folder of its own')
        there = f'refs/remotes/origin/{BRANCH}'
        for _ in range(5):
            self._ready('online')
            self._git('fetch', '-q', 'origin', f'+refs/heads/{BRANCH}:{there}', why='online', timeout=120)
            head, online = self._git('rev-parse', 'HEAD', there).split()
            if head == online:
                return
            if self._run('merge-base', '--is-ancestor', online, head)[0]:
                joined = online if self._run('merge-base', '--is-ancestor', head, online)[0] == 0 else self._merge(head, online)
                if not self._advance(head, joined):
                    continue
                head = joined
                if head == online:
                    return
            code, _, err = self._run('push', '-q', 'origin', f'{head}:refs/heads/{BRANCH}', timeout=120)
            if code == 0:
                return
            if 'rejected' not in err:
                raise Problem('online', f'git push: {err[-200:]}')
        raise Problem('online', 'the online copy kept changing')

    def _merge(self, head, online):
        """A merge commit of both, made without touching any file. Raises on a real conflict."""
        code, out, err = self._run('merge-tree', '--write-tree', '--name-only', '--no-messages', head, online)
        lines = out.decode('utf-8', 'replace').split()
        if code not in (0, 1) or not lines:
            raise Problem('online', f'git merge-tree: {err[-200:]}')
        clash = [p for p in lines[1:] if p != 'taste.json']
        if clash:
            raise Problem('conflict', ', '.join(clash), sorted({Path(p).stem for p in clash if p.startswith('styles/')}))
        try:
            tree, _ = self._with_taste(lines[0])
        except Problem as e:   # each side fine alone, unreadable together
            raise Problem('conflict', str(e))
        return self._commit_tree(tree, f'{MARK}joined with the online copy', head, online)

    def _advance(self, old, new):
        """Move taste/ from old to new: only files the online copy changed, and only if nobody has unsaved or staged work
        in them (git refuses, nothing moves). taste.json is rebuilt from the styles in the folder. False: look again."""
        with self.files_lock:
            keep = self._entries(self._git('ls-tree', old, '--', 'taste.json'))
            after = self._entries(self._git('ls-tree', new, '--', 'taste.json'))
            mid = self._tree(new, {'taste.json': keep.get('taste.json')} if keep or after else {})
            self._run('update-index', '-q', '--refresh')
            code, _, err = self._run('read-tree', '-m', '-u', old, mid)
            if code:
                raise Problem('online', f'files in use: {err[-200:]}')
            if self._run('update-ref', '-m', 'merge: online copy', 'HEAD', new, old)[0]:
                self._run('read-tree', '-m', '-u', mid, old)
                return False
            if keep != after and self._entries(self._git('ls-files', '-s', '--', 'taste.json')) == keep:
                self._put({'taste.json': after.get('taste.json')})
            r = self._build(self.root)
            if r.returncode:
                self.log('style backup: taste.json could not be rebuilt: ' + (r.stderr or r.stdout).strip()[-200:])
            return True
