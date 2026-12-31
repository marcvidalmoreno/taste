"""Keep the public taste-gallery site in step: publish.py --sync, commit and push taste-gallery, then update the live site.

  .venv/Scripts/python -I scripts/gallery_sync.py                 # sync now (the app calls this ~5 min after the last Publish toggle)
  .venv/Scripts/python -I scripts/gallery_sync.py --switch on|off  # update the live site too, or only the local copy
  .venv/Scripts/python -I scripts/gallery_sync.py --hook <repo>   # from a post-commit hook: sync only after a major commit
  .venv/Scripts/python -I scripts/gallery_sync.py --install-hooks # (re)install the post-commit hooks in taste and taste/, and the
                                                                   # pre-commit coverage guard in taste (scripts/coverage_guard.py)
                                                                   # (they also start the regression check, scripts/e2e.py --hook)

Major commit: touches styles or taste.json in the private repo taste/, or the README (its changelog feeds the site)
in either repo. A commit that changes scripts/build_taste.py or scripts/pack.py also writes a note to
generated/kit-update-needed.md: the slimmed copies in taste-gallery/kit/ need the same change.

Does nothing while there are no picks (generated/codex/publish.json empty), so the sample site is never wiped.
Commits only docs/data and docs/img in taste-gallery (other sessions may be editing the page files) and pushes only
when an `origin` remote exists. Logs to generated/codex/gallery-sync.log.

Live site (30 Dec 2026): only while the switch is on (the file generated/codex/gallery-live.on; absent = off). After the
local export: taste-gallery/scripts/build_public.py builds public/, every image in it is checked against the picks,
`vercel deploy` sends it, and the live /data/images.json is read back: only matching ids count as "live". The result
goes to generated/codex/gallery-live.json, which the app's Published view shows. A pick that is not in the public copy (no
run record, or stopped by the gallery's filters) is not counted as live and is listed there as "held".

One run at a time, and no change is lost: every request first writes the marker .gallery-sync.pending; the run that
holds the lock goes on until the marker it served is the newest one. The lock is held by the operating system, not by the
lock file being there, so a run that is killed (a shutdown) blocks nothing. The marker stays after a failure or a killed
run, so the app picks it up again when it starts.
"""
import datetime, hashlib, json, msvcrt, os, shutil, subprocess, sys, time, urllib.request, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GALLERY = Path(os.environ.get('TASTE_GALLERY') or ROOT.parent / 'taste-gallery')   # env overrides: for tests
CODEX = ROOT / 'generated' / 'codex'
LOG = CODEX / 'gallery-sync.log'
LOCK = CODEX / '.gallery-sync.lock'
PENDING = CODEX / '.gallery-sync.pending'   # written by every request (the app writes it at each Publish)
SWITCH = CODEX / 'gallery-live.on'          # present = update the live site too
STATE = CODEX / 'gallery-live.json'         # {state: updating|live|failed, count, at, message, digest, held}
LIVE_URL = os.environ.get('TASTE_GALLERY_URL') or 'https://taste-gallery-mu.vercel.app'
PROJECT = 'taste-gallery'
DEPLOY_LIMIT = 800                          # seconds a Vercel deploy may take before it is given up
READ_BACK = int(os.environ.get('TASTE_READ_BACK') or 90)   # how long the live site may take to show the new list
PICKS = Path(os.environ.get('TASTE_PICKS') or ROOT / 'generated' / 'codex' / 'publish.json')
KIT_NOTE = ROOT / 'generated' / 'kit-update-needed.md'
PY = sys.executable
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# A git hook hands its own GIT_DIR and friends to everything it starts, which made `git -C <gallery>` work on the wrong
# repo (29 Dec 2026). Git is only ever told where to work with -C.
ENV = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}


class Failed(Exception):
    """An update that did not reach the site; the message is what Marc reads in the app."""
HOOK = """#!/bin/sh
# Installed by scripts/gallery_sync.py --install-hooks: keeps the public taste-gallery site in step after major commits.
# Runs in the background so the commit returns at once; output goes to generated/codex/gallery-sync.log.
# The second line (26 Nov 2026) starts the regression check of the web app (scripts/e2e.py): it acts only on commits
# in this repo that touch app/, scripts/ or tests/, one run at a time; output goes to generated/e2e/.
ROOT="{root}"
nohup "$ROOT/.venv/Scripts/python.exe" -I "$ROOT/scripts/gallery_sync.py" --hook "$(git rev-parse --show-toplevel)" >/dev/null 2>&1 &
nohup "$ROOT/.venv/Scripts/python.exe" -I "$ROOT/scripts/e2e.py" --hook "$(git rev-parse --show-toplevel)" >/dev/null 2>&1 </dev/null &
exit 0
"""
PRE_HOOK = """#!/bin/sh
# Installed by scripts/gallery_sync.py --install-hooks (27 Nov 2026): the coverage guard (scripts/coverage_guard.py).
# Only for commits touching app/, scripts/ or tests/; takes a second. It stops a commit that adds a write action or a
# page the regression check does not test. Skip it once with `git commit --no-verify`.
ROOT="{root}"
git diff --cached --name-only | grep -qE '^(app|scripts|tests)/' || exit 0
exec "$ROOT/.venv/Scripts/python.exe" -I "$ROOT/scripts/coverage_guard.py" --staged
"""


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, 'a', encoding='utf-8') as fh:
        fh.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    try:
        print(msg)
    except (UnicodeError, OSError):   # a Windows console's code page, or no console at all
        pass


def run(cmd, cwd, timeout=600):
    return subprocess.run([str(c) for c in cmd], cwd=cwd, env=ENV, capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)


def git(repo, *args, check=True):
    r = run(['git', '-C', str(repo), *args], None)
    if check and r.returncode:
        raise RuntimeError(f'git {" ".join(args)}: {r.stderr.strip()}')
    return r.stdout.strip()


def changed_files(repo):
    return git(repo, 'diff-tree', '--no-commit-id', '--name-only', '-r', '--root', 'HEAD').splitlines()


def is_major(repo, files):
    private = Path(repo).resolve() == (ROOT / 'taste').resolve()
    if private and any(f.startswith('styles/') or f == 'taste.json' for f in files):
        return True
    return 'README.md' in files


def kit_note(files):
    hit = [f for f in files if f in ('scripts/build_taste.py', 'scripts/pack.py')]
    if hit:
        KIT_NOTE.parent.mkdir(parents=True, exist_ok=True)
        with open(KIT_NOTE, 'a', encoding='utf-8') as fh:
            fh.write(f"- {datetime.date.today()}: {', '.join(hit)} changed (commit {git(ROOT, 'rev-parse', '--short', 'HEAD')}); "
                     f"bring the same change to taste-gallery/kit/scripts/ if it applies.\n")
        log(f'kit note written: {", ".join(hit)}')


def picks():
    try:
        return json.loads(PICKS.read_text(encoding='utf-8')) or []
    except (OSError, ValueError):
        return []


def export(reason):
    """The local copy: publish.py --sync into taste-gallery/docs, committed there."""
    if not (GALLERY / '.git').exists():
        log(f'{reason}: {GALLERY} is not a git repo, stopped')
        raise Failed("The gallery folder is missing on this laptop.")
    r = run([PY, '-I', '-X', 'utf8', ROOT / 'scripts' / 'publish.py', '--sync', '--picks', PICKS, '--out', GALLERY / 'docs'], ROOT)
    if r.returncode:
        log(f'{reason}: publish.py failed (exit {r.returncode}), nothing committed:\n{(r.stdout + r.stderr)[-1500:]}')
        raise Failed('The privacy check stopped the pictures from being prepared.' if r.returncode == 2
                     else 'The pictures could not be prepared.')
    for line in r.stdout.splitlines():
        if 'caption left out' in line:
            log(f'{reason}: {line.strip()}')
    git(GALLERY, 'add', '-A', '--', 'docs/data', 'docs/img')
    staged = git(GALLERY, 'diff', '--cached', '--name-only', '--', 'docs/data', 'docs/img')
    if not staged:
        log(f'{reason}: site already up to date')
        return
    n = len(picks())
    git(GALLERY, 'commit', '-q', '-m', f'site: sync {n} published pictures and evolution data', '--', 'docs/data', 'docs/img')
    if 'origin' in git(GALLERY, 'remote').split():
        git(GALLERY, 'push', '-q', 'origin', 'HEAD')
        log(f'{reason}: committed and pushed ({len(staged.splitlines())} files)')
    else:
        log(f'{reason}: committed locally ({len(staged.splitlines())} files); no origin remote yet, not pushed')


def image_id(pick):   # as publish.py's image_id
    return hashlib.sha1(f"{pick['batch']}/{pick['name']}".encode('utf-8')).hexdigest()[:10]


def ids_of(images_json):
    return {i['id'] for i in images_json}


def vercel_command():
    """The Vercel CLI; TASTE_VERCEL replaces it (tests: a fake that records its calls)."""
    other = os.environ.get('TASTE_VERCEL')
    if other:
        return [PY, '-I', other] if other.endswith('.py') else [other]
    found = shutil.which('vercel') or Path(os.environ.get('APPDATA', '')) / 'npm' / 'vercel.cmd'
    if not Path(found).is_file():
        raise Failed('The Vercel tool is not installed on this laptop.')
    return [found]


def build_public():
    """public/ from docs/ through the gallery's own filters, then our check: nothing Marc did not publish."""
    r = run([PY, '-I', '-X', 'utf8', GALLERY / 'scripts' / 'build_public.py'], GALLERY)
    if r.returncode:
        log(f'build_public.py failed (exit {r.returncode}):\n{(r.stdout + r.stderr)[-1500:]}')
        raise Failed('The safety filter stopped the public copy.')
    data = GALLERY / 'public' / 'data'
    images = json.loads((data / 'images.json').read_text(encoding='utf-8'))
    examples = json.loads((data / 'evolution.json').read_text(encoding='utf-8')).get('examples') or []
    published = {image_id(k) for k in picks()}
    stray = (ids_of(images) | ids_of(examples)) - published
    if stray or not images:
        log(f'public copy refused: {len(images)} images, not published by Marc: {sorted(stray)[:10]}')
        raise Failed('The public copy did not match what you published, so nothing was sent.')
    return ids_of(images) | ids_of(examples)


def digest(folder):
    h = hashlib.sha1()
    for p in sorted(folder.rglob('*')):
        if p.is_file() and '.vercel' not in p.parts:
            h.update(p.relative_to(folder).as_posix().encode())
            h.update(p.read_bytes() if p.suffix != '.webp' else str(p.stat().st_size).encode())
    return h.hexdigest()


def live_ids():
    url = LIVE_URL.rstrip('/') + '/data/images.json'
    if url.startswith('http'):
        url += f'?t={int(time.time())}'   # not a cached copy
    with urllib.request.urlopen(url, timeout=30) as r:
        return ids_of(json.loads(r.read().decode('utf-8')))


def plain_reason(text):
    low = text.lower()
    if any(w in low for w in ('token', 'log in', 'login', 'not authorized', 'unauthorized', 'credentials')):
        return 'Vercel needs you to sign in again.'
    if any(w in low for w in ('enotfound', 'etimedout', 'econnreset', 'fetch failed', 'network')):
        return 'Vercel could not be reached. Check the internet connection.'
    if 'rate limit' in low or 'too many' in low or 'quota' in low:
        return "Vercel's daily limit is used up. Try again tomorrow."
    return 'Vercel did not accept the update.'


def deploy(reason):
    """Send public/ to Vercel and read the live site back."""
    want = build_public()
    mark = digest(GALLERY / 'public')
    held = [f"{k['batch']}/{k['name']}" for k in picks() if image_id(k) not in want]
    last = state()
    if last.get('state') == 'live' and last.get('digest') == mark:
        log(f'{reason}: live site already up to date ({last.get("count")} images)')
        if last.get('held') != held:
            set_state('live', held=held)
        return
    set_state('updating')
    try:
        r = run([*vercel_command(), 'deploy', 'public', '--prod', '--yes', '--project', PROJECT], GALLERY, timeout=DEPLOY_LIMIT)
    except subprocess.TimeoutExpired:
        log(f'{reason}: vercel deploy did not finish in {DEPLOY_LIMIT} s')
        raise Failed('Sending the pictures to Vercel took too long.')
    if r.returncode:
        log(f'{reason}: vercel deploy failed (exit {r.returncode}):\n{(r.stdout + r.stderr)[-1500:]}')
        raise Failed(plain_reason(r.stdout + r.stderr))
    end = time.time() + READ_BACK
    while True:
        try:
            have = live_ids()
        except (OSError, ValueError, KeyError) as e:
            have, why = None, str(e)
        if have == want:
            break
        if time.time() >= end:
            log(f'{reason}: deployed, but the live site does not match: ' +
                (why if have is None else f'{len(want - have)} missing, {len(have - want)} extra'))
            raise Failed('The update was sent, but the site does not show it yet.')
        time.sleep(3)
    set_state('live', count=len(want), digest=mark, held=held, at=f'{datetime.datetime.now():%Y-%m-%d %H:%M}')
    log(f'{reason}: live: {len(want)} images confirmed on {LIVE_URL}')


def state():
    try:
        return json.loads(STATE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def set_state(name, **more):
    """Keeps the last good count and time beside a newer "updating" or "failed", so the app can still say them."""
    kept = {k: v for k, v in state().items() if k in ('count', 'at', 'digest', 'held')}
    write_atomic(STATE, json.dumps({**kept, 'state': name, **more}, indent=1))


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'{path.name}.{os.getpid()}.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def update(reason):
    """One pass: local copy, then the live site when the switch is on. True when it got there."""
    if not picks():
        log(f'{reason}: no picks yet, site left as it is')
        return True
    try:
        export(reason)
        if SWITCH.exists():
            deploy(reason)
        return True
    except Exception as e:   # a hook must never fail loudly; say it in the log and in the app
        if not isinstance(e, Failed):
            log(f'{reason}: error: {e}')
        if SWITCH.exists():
            set_state('failed', message=str(e) if isinstance(e, Failed) else 'Something went wrong while updating the site.')
        return False


def request():
    """Ask for an update: a new marker. Also called by the app at every Publish and take-back."""
    write_atomic(PENDING, uuid.uuid4().hex)


def wanted():
    try:
        return PENDING.read_text(encoding='utf-8')
    except OSError:
        return ''


_held = None   # the open lock file while this process has the lock


def take_lock(tries=5):
    """A lock on the file's first byte: Windows drops it when the process ends, however it ends.
    A few tries, because running() holds it for an instant to look."""
    global _held
    CODEX.mkdir(parents=True, exist_ok=True)
    for attempt in range(tries):
        if attempt:
            time.sleep(0.2)
        fh = open(LOCK, 'ab')
        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            fh.close()
            continue
        _held = fh
        return True
    return False


def release_lock():
    global _held
    _held.seek(0)
    msvcrt.locking(_held.fileno(), msvcrt.LK_UNLCK, 1)
    _held.close()
    _held = None


def running():
    """Is a sync going on? Asked by the app, which never holds the lock itself."""
    if not LOCK.exists() or not take_lock(tries=1):
        return LOCK.exists()
    release_lock()
    return False


def sync(reason):
    """Serve the marker until the newest one is served. 0: done or another run will do it; 1: the update failed."""
    request()
    ok, served = True, None
    while wanted() not in ('', served):   # also a marker written just as the lock was let go
        if not take_lock():
            log(f'{reason}: another sync is running; it will take this change too')
            return 0
        try:
            while wanted() not in ('', served):
                served = wanted()
                ok = update(reason)
                if ok and wanted() == served:
                    PENDING.unlink(missing_ok=True)
        finally:
            release_lock()
    return 0 if ok else 1


def install_hooks():
    for repo in (ROOT, ROOT / 'taste'):
        hooks = Path(git(repo, 'rev-parse', '--git-path', 'hooks'))
        hooks = hooks if hooks.is_absolute() else repo / hooks
        target = hooks / 'post-commit'
        if target.exists() and 'gallery_sync.py' not in target.read_text(encoding='utf-8', errors='replace'):
            print(f'{target} exists and is not ours; left alone')
            continue
        target.write_text(HOOK.format(root=ROOT.as_posix()), encoding='utf-8', newline='\n')
        os.chmod(target, 0o755)
        print('installed', target)
    target = Path(git(ROOT, 'rev-parse', '--git-path', 'hooks'))
    target = (target if target.is_absolute() else ROOT / target) / 'pre-commit'
    if target.exists() and 'coverage_guard.py' not in target.read_text(encoding='utf-8', errors='replace'):
        print(f'{target} exists and is not ours; left alone')
        return
    target.write_text(PRE_HOOK.format(root=ROOT.as_posix()), encoding='utf-8', newline='\n')
    os.chmod(target, 0o755)
    print('installed', target)


def main():
    if '--install-hooks' in sys.argv:
        install_hooks()
        return 0
    if '--switch' in sys.argv:
        on = sys.argv[sys.argv.index('--switch') + 1] == 'on'
        if on:
            write_atomic(SWITCH, f'on since {datetime.datetime.now():%Y-%m-%d %H:%M}\n')
        else:
            SWITCH.unlink(missing_ok=True)
        log(f'live updates switched {"on" if on else "off"}')
        return 0
    try:
        if '--hook' in sys.argv:
            repo = Path(sys.argv[sys.argv.index('--hook') + 1])
            files = changed_files(repo)
            if repo.resolve() == ROOT.resolve():
                kit_note(files)
            if not is_major(repo, files):
                return 0
            return sync(f'after commit {git(repo, "rev-parse", "--short", "HEAD")} in {repo.name}')
        return sync('manual' if len(sys.argv) == 1 else ' '.join(sys.argv[1:]))
    except Exception as e:   # a hook must never fail loudly; say it in the log
        log(f'error: {e}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
