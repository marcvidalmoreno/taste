"""Local web app to view, mark and save ratings for the images made through Codex.

Usage (from the project root):
  .venv/Scripts/python -I scripts/app.py              # starts on http://127.0.0.1:8777 and opens the browser
  .venv/Scripts/python -I scripts/app.py --no-browser --port 8780
  .venv/Scripts/python -I scripts/app.py --dry-run    # try the variations button without spending allowance

How the pieces fit
  app/ (HTML, CSS, JS in the browser)  <-- JSON over HTTP -->  this file  <-- files -->  generated/codex/
  - The browser never touches files: it asks this server, which reads and writes generated/codex/
    (git-ignored, so no image, rating or draft can reach the public repo).
  - Standard library only, plus Pillow for thumbnails. No framework, no build step.
  - Listens on 127.0.0.1 only: nothing on the network can reach it.
  - Restarts itself (23 Nov 2026): the started process only supervises; the server runs as its child and starts
    again, same port, when scripts/*.py changed and nothing is running (see supervise, restart_when_idle).

Files this server reads or writes (all in generated/codex/)
  <batch>/*.png        images (read), seed.* is the seed of a variations batch
  runs.csv             one row per generated image (read): style, change, seed, prompt
  ratings.csv          saved ratings (read; appended through rate.append_ratings)
  app-drafts.json      marks not saved yet, so they survive closing the tab (written)
  .removing/<batch>/<id>/  images Remove took, held 60 s for Undo, then sent to the Windows Recycle Bin (written,
                       emptied at start; .removing-dry/ then .removed-dry/<batch>/ in a dry run, never the real Bin)
  kept.json            the examples of each style: [{batch, name, style, at}] (an Up adds its image, scripts/examples.py;
                       new batch runs of that style send up to 2 of them along with each image)
  examples-used.json   whose turn is next: the examples each style's runs used, longest ago first (.dry.json in a dry
                       run); examples-out.json: Up images the star took out
  .thumbs/             small JPEG copies for the grid (written, safe to delete)
  distil-state.json    where the last distil stopped (read only: --mark stays a command-line step)
  <batch>/run.json     what a run started here was, where it came from and how it was set (written)
  titles.json          {batch: {title, by: auto|marc}}: the short title of each batch (written; titles.dry.json in a dry run). The
                       local model writes 'auto' ones from what the batch shows; 'marc' ones are his and never overwritten
  sources.json         {batch: {batch, file}}: what a removed batch was made from, so images made from it still find
                       their scene (written; sources.dry.json in a dry run)
  app-queue.json       runs waiting (written; app-queue.dry.json with --dry-run, so a test never runs for real)
  app-paused.json      the queue is paused until Resume (written by Pause, deleted by Resume; .dry.json in a dry run)
  claude-notes.json    notes for Claude Code (written here, answered with scripts/notes.py)
  distil-run.json      the current distil round: Codex's proposal per style and what Marc decided (written)
  style-edits.json     style edits made here: before / after of each, for Undo (written; the style file itself is
                       taste/styles/<style>.json, rewritten in the repo's format, then build_taste.py)
  style-saves.json     style changes not yet in the private repo, and why if one is stuck (scripts/style_save.py;
                       style-saves.dry.json in the regression check)
  references/<style>/  reference images a style was started from in the page (written; other people's work,
                       so it stays here, git-ignored). references/.drafts/ holds them until "Create style"
  removed-styles/      a new style whose creation was undone (its file and references move here, never deleted)
  .progress.json       live progress of the running run (read; written by the run scripts)
  taste/styles/archived/  styles switched off on the Styles page (their file moves here; every script then skips them, 23 Nov 2026)
  .app-restart-<port>.json  the last runs and the port, handed from a server to the one that restarts it (deleted
                       on start)

Runs (21 Nov 2026): one queue, one image run at a time. New runs (batch.py), single images, remixes and retries
(run_list.py) and variations (variations.py) are queued from the page; a run started from chat holds the queue
until it ends. Codex also writes subjects and rewrites prompts (codex_text.py, read-only text jobs).

Marks are saved at once (21 Nov 2026): each Up / Down / take-back appends a row to ratings.csv, the latest row per
image wins (rate.latest). app-drafts.json is only read once, to save marks left from before.
"""
import argparse, csv, io, json, os, re, stat, sys, threading, time, webbrowser, zipfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, unquote, parse_qs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import rate  # noqa: E402  (shared paths and the one writer of ratings.csv)
import examples  # noqa: E402  (which images go along as examples of a style, and whose turn is next)
import cf_run  # noqa: E402  (the Cloudflare route: FLUX on the free daily allowance, docs/cloudflare-route.md)
import image_day  # noqa: E402  (Codex's daily image limit: images in this window, about how many fit)
import gallery_sync  # noqa: E402  (the public gallery: local export, then the live site when its switch is on)
import style_save  # noqa: E402  (each style change: a commit in taste/, joined with the online copy and pushed, in the background)
import midjourney  # noqa: E402  (a picture's prompt, rewritten for Midjourney)
import codex_models  # noqa: E402  (which Codex model each job uses, and what it costs)
import local_run  # noqa: E402  (the local route: open models in ComfyUI on this laptop, docs/local-route.md)
import wallpapers  # noqa: E402  (your own wallpaper folders: read only, small copies, closest style)

BASE = rate.BASE
APP_DIR = ROOT / 'app'
THUMBS = BASE / '.thumbs'
THUMB_SIZE = (640, 640)
DRAFTS = BASE / 'app-drafts.json'      # {batch: {name: {"rating": "keep", "why": "..."}}}
# Windows can map .js to text/plain in its registry; browsers then refuse ES modules. Be explicit.
TYPES = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
         '.js': 'text/javascript; charset=utf-8', '.json': 'application/json', '.svg': 'image/svg+xml',
         '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
         '.gif': 'image/gif', '.avif': 'image/avif', '.bmp': 'image/bmp', '.md': 'text/plain; charset=utf-8'}
LOCK = threading.Lock()  # one writer at a time for the small JSON files and thumbnails
SAVER = None              # style_save.Saver, made in main(); None in a dry run: nothing of taste/ is committed or sent


# ---------------------------------------------------------------- small file helpers

def read_json(path, default):
    # On Windows a read that meets os.replace in write_json can get PermissionError: retry briefly.
    for wait in (0.05, 0.1, 0.2, None):
        try:
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return default
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def swap_in(tmp, path):
    """os.replace with a few short retries: on Windows the swap fails while another program
    (Google Drive, antivirus, a reader) holds the file open for a moment."""
    for wait in (0.05, 0.1, 0.2, 0.4, 0.8, 1.5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(tmp, path)


def write_json(path, data):
    """Write to a temporary file, then swap it in: a crash never leaves half a file.
    The temporary name is per thread, so two writers never share one."""
    tmp = path.with_name(f'{path.stem}.{os.getpid()}.{threading.get_ident()}.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    swap_in(tmp, path)


_CSV_CACHE = {}               # path -> (stamp, rows, {parse: result}): runs.csv and ratings.csv are read once per change (15 Dec 2026)
_CSV_LOCK = threading.Lock()


def csv_cached(path, parse):
    """parse(rows) of a CSV file, kept until the file changes (size or mtime). runs.csv is ~7 MB: parsing it once per
    batch made the Batches page wait over a minute and held the browser's connections, so images queued behind it."""
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    stamp = (st.st_mtime_ns, st.st_size)
    with _CSV_LOCK:
        hit = _CSV_CACHE.get(path)
        if not hit or hit[0] != stamp:
            with open(path, encoding='utf-8') as f:
                hit = _CSV_CACHE[path] = (stamp, list(csv.DictReader(f)), {})   # rows, and what was made from them
        made = hit[2]
        if parse not in made:
            made[parse] = parse(hit[1])
        return made[parse]


def _ratings_by_image(rows):
    return {(r['batch'], r['name']): r for _, r in rate.latest(rows)}


def wall_ratings():
    """wallpaper-ratings.csv as {(source, path inside it): row}: the latest mark per image, cleared marks left out."""
    return dict(csv_cached(rate.WALL, _ratings_by_image) or {})


def saved_ratings():
    """ratings.csv as {(batch, name): row}: the latest mark per image, cleared marks left out. A fresh dict each call
    (callers may add to it); the rows are shared, read-only."""
    return dict(csv_cached(rate.RATINGS, _ratings_by_image) or {})


# ---------------------------------------------------------------- blind tests (26 Nov 2026)
# local_test.py blind copies model images into <date>-local-blind under shuffled names; the key is
# local-blind-key-<date>.json ({blind name: {model, image, batch}}). The original is hidden wherever a blind copy
# exists, so each picture shows once and the test stays blind. Once every image of a blind batch is rated,
# its tiles show the real model (revealed) and its marks count for that model on the Models page.

def blind_copies(saved=None):
    """(by_source {(src batch, src name): (blind batch, blind name)}, revealed {(blind batch, blind name): model})."""
    saved = saved_ratings() if saved is None else saved
    by_source, revealed = {}, {}
    listing = sorted(os.listdir(BASE)) if BASE.exists() else []   # one listing, not a glob per blind image (0.2 s)
    for f in [BASE / n for n in listing if re.fullmatch(r'local-blind-key-20\d\d-\d\d-\d\d\.json', n)]:
        blind = f'{f.stem[-10:]}-local-blind'
        key = read_json(f, {})
        if not is_batch(blind) or not isinstance(key, dict):
            continue
        for name, v in key.items():
            local = re.compile(r'20\d\d-\d\d-\d\d-local-' + re.escape(str(v.get('model'))))
            src = v.get('batch') or next((d for d in reversed(listing) if local.fullmatch(d)
                                          and d[:10] <= blind[:10] and (BASE / d / f"{v.get('image')}.png").exists()), None)
            if src:
                by_source[(src, v.get('image'))] = (blind, name)
        names = image_names(blind)
        if names and all((blind, n) in saved for n in names):
            revealed.update({(blind, n): key[n]['model'] for n in names if n in key})
    return by_source, revealed


# ---------------------------------------------------------------- kept examples (21 Nov 2026)

# An Up makes the image an example of its style (22 Dec 2026, one button for both): see scripts/examples.py.

KEPT, kept_list, pick_refs = examples.KEPT, examples.kept_list, examples.pick
SHARED_KEPT = {}              # share id -> {style: [paths]}: one New batch made with several models sends the same ones


def kept_set():
    return {(k['batch'], k['name']) for k in kept_list()}


def kept_paths(style):
    """The style's examples as files, in the order the next run takes them."""
    return examples.ordered(style, DRY_RUN)


def take_examples(spec):
    """The examples this run sends along, {style: [paths]}, and their turn noted. A new batch made with several models
    sends the same ones to each, so they compare like for like. A model on this laptop gets words only: no turn used."""
    share = spec.get('share')
    refs = SHARED_KEPT.get(share) if share else None
    if refs is not None:   # one may have been removed while the first model ran
        refs = {st: p for st, p in ((st, [x for x in v if Path(x).is_file()]) for st, v in refs.items()) if p}
    else:
        refs = {st: p for st, p in ((st, kept_paths(st)) for st in spec['styles']) if p}
        if share:
            SHARED_KEPT[share] = refs
    if spec.get('route') != 'local':
        for st, paths in refs.items():
            examples.mark_used(st, paths[:spec['n'] * examples.PER_IMAGE], DRY_RUN)
    return refs


# ---------------------------------------------------------------- published picks (23 Nov 2026)

PUBLISH = BASE / 'publish.json'   # [{batch, name, style, at}]: images Marc picks for the public taste-gallery site


def publish_list():
    return [k for k in read_json(PUBLISH, []) if isinstance(k, dict) and k.get('batch') and k.get('name')]


def publish_set():
    return {(k['batch'], k['name']) for k in publish_list()}


GALLERY_SYNC_DELAY = int(os.environ.get('TASTE_SYNC_DELAY') or 300)   # seconds after the last Publish toggle before the site is synced (scripts/gallery_sync.py)
GALLERY_BUSY_WAIT = 180    # how much longer it waits for runs to end: a long queue must not hold the site back
_gallery_timer = [None]


def gallery_on():
    """A dry run never syncs or deploys for real: only the regression check, with its own gallery folder, fake Vercel
    command and fake live address inside its copy."""
    return not DRY_RUN or (os.environ.get('TASTE_GALLERY_SYNC') == 'test' and all(
        os.environ.get(k) for k in ('TASTE_GALLERY', 'TASTE_VERCEL', 'TASTE_GALLERY_URL')))


def run_gallery_sync(reason):
    import subprocess
    subprocess.Popen([PY, '-I', str(ROOT / 'scripts' / 'gallery_sync.py'), reason], cwd=ROOT, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def schedule_gallery_sync(delay=None, waited=0):
    """Debounced: every Publish toggle restarts the clock; when it runs out and no run is going, sync the site.
    The change itself is kept on disk (gallery_sync's marker), so a restart before the clock runs out loses nothing."""
    def fire():
        busy = CUR.get('running') or QUEUE or (not DRY_RUN and (chat_run() or {}).get('running'))
        if busy and not DRY_RUN and waited < GALLERY_BUSY_WAIT:
            return schedule_gallery_sync(60, waited + 60)
        run_gallery_sync('after Publish in the app')
    if not gallery_on():
        return
    if _gallery_timer[0]:
        _gallery_timer[0].cancel()
    t = threading.Timer(GALLERY_SYNC_DELAY if delay is None else delay, fire)
    t.daemon = True
    _gallery_timer[0] = t
    t.start()


def resume_gallery_sync():
    """At start: a change that had not reached the site (timer lost in a restart, a run cut short, a failure)."""
    try:
        age = time.time() - gallery_sync.PENDING.stat().st_mtime
    except OSError:
        return
    schedule_gallery_sync(max(5, GALLERY_SYNC_DELAY - age))


def gallery_site():
    """What the Published view says about the live site."""
    on, st = gallery_sync.SWITCH.exists(), gallery_sync.state()
    t = _gallery_timer[0]
    if gallery_sync.running():
        now = 'updating'
    elif st.get('state') == 'failed':   # said until an update gets through, with Try again
        now = 'failed'
    elif (t and t.is_alive()) or gallery_sync.PENDING.exists():
        now = 'waiting'
    elif st.get('state') == 'live':
        now = 'live'
    else:   # "updating" left by a run that was killed, or never deployed yet
        now = 'none'
    return {'on': on, 'state': now, 'count': st.get('count'), 'at': st.get('at'), 'message': st.get('message', ''),
            'held': [h for h in st.get('held') or [] if tuple(h.split('/', 1)) in publish_set()]}


# ---------------------------------------------------------------- models (25 Nov 2026)
# Nine ways to make an image. key -> badge (tiles), full name ("How it was made"), route for codex_run.py, and what
# the Models page says it is good at. Rows of runs.csv with no route read as ChatGPT; local rows say which model in
# their session column ("local:<model>").

MODELS = {
    'codex': {'badge': 'GPT Image', 'name': 'GPT Image through Codex (ChatGPT plan)', 'route': 'codex',
              'good': 'Follows long prompts closely, best with people and fine detail. Uses your ChatGPT week.'},
    'cloudflare': {'badge': 'FLUX', 'name': 'FLUX.2 klein 4B on Cloudflare', 'route': 'cloudflare',
                   'good': 'Fast and free, about 95 images a day. Stays close to a style with its examples.'},
    'klein': {'badge': 'FLUX local', 'name': 'FLUX.2 klein 4B in ComfyUI, on this laptop', 'route': 'local',
              'good': 'The same FLUX on this laptop: no daily limit, no tokens. Edits a seed image.'},
    'zimage': {'badge': 'Z-Image', 'name': 'Z-Image Turbo 6B, on this laptop', 'route': 'local',
               'good': 'Rich, photographic detail. Works from words only, never from an image.'},
    'playground': {'badge': 'Playground', 'name': 'Playground v2.5, on this laptop', 'route': 'local',
                   'good': 'Painterly, colourful look. Starts from a seed image.'},
    # SDXL community fine-tunes (26 Nov 2026, from the 25 Nov test of 64 images each).
    'dreamshaper': {'badge': 'DreamShaper', 'name': 'DreamShaper XL Lightning, on this laptop', 'route': 'local',
                    'good': 'All-rounder: painted, poster and print styles land well; fast. Starts from a seed image.'},
    'juggernaut': {'badge': 'Juggernaut', 'name': 'Juggernaut XL Lightning, on this laptop', 'route': 'local',
                   'good': 'Photographic and calm, good with people; the fastest local model. Starts from a seed image.'},
    'zavychroma': {'badge': 'ZavyChroma', 'name': 'ZavyChroma XL v10, on this laptop', 'route': 'local',
                   'good': 'Rich, saturated colour, close to the subject; slower. Starts from a seed image.'},
    'animagine': {'badge': 'Animagine', 'name': 'Animagine XL 4.0, on this laptop', 'route': 'local',
                  'good': 'Anime look; often turns the subject into an abstract scene. Starts from a seed image.'},
    # The bigger, older FLUX as a 4-bit file (24 Dec 2026): slow, picked on purpose.
    'dev': {'badge': 'FLUX dev', 'name': 'FLUX.1 dev 12B (4-bit), on this laptop', 'route': 'local',
            'good': 'The bigger FLUX.1. The slowest, about 7 min per image, and it fills the laptop\'s memory. Starts from a seed image.'},
}
LOCAL_MODELS = [k for k, m in MODELS.items() if m['route'] == 'local']
MODEL_SETTINGS = BASE / 'app-models.json'    # {"local_only": bool}
STYLE_MODELS = BASE / 'style-models.json'    # {style: model}: the model New run and the others preselect


def model_of(row):
    """Which of MODELS made a runs.csv row ('local' for the hidden blind test)."""
    route = (row or {}).get('route') or 'codex'
    if route == 'own':   # a picture Marc added, in the log only for its style (set_style)
        return ''
    if route == 'local':
        m = (row.get('session') or '')[6:]
        return m if m in MODELS else 'local'
    return route if route in MODELS else 'codex'


def local_only():
    return bool(read_json(MODEL_SETTINGS, {}).get('local_only'))


def style_models():
    d = read_json(STYLE_MODELS, {})
    return {k: v for k, v in d.items() if v in MODELS} if isinstance(d, dict) else {}


def model_end(body):
    """New FLUX runs get folders ending in -flux (23 Nov 2026); local ones -flux-local or -<model> (-zimage, -playground, -dreamshaper ...)."""
    m = (body or {}).get('model') or (body or {}).get('route')
    return {'cloudflare': '-flux', 'klein': '-flux-local'}.get(m) or (f'-{m}' if m in LOCAL_MODELS else '')


# ---------------------------------------------------------------- batches and images

NOT_BATCHES = {'references', 'removed-styles'}   # storage folders inside generated/codex/, not runs (18 Dec 2026)


def is_batch(name):
    """A batch is a folder directly inside generated/codex/ (never '..', never a hidden folder, never a storage folder)."""
    return bool(name) and not name.startswith('.') and name not in NOT_BATCHES \
        and '/' not in name and '\\' not in name and (BASE / name).is_dir()


def scan_batch(batch):
    """One folder listing: ({image name: mtime} sorted by name, seed file or None). Same images as rate.batch_images.
    On Windows os.scandir carries each file's times, so a batch costs one call instead of two globs and a stat per
    image (the Batches list took ~2 s with 480 batches; 15 Dec 2026)."""
    pngs, seeds = {}, []
    try:
        with os.scandir(BASE / batch) as it:
            for e in it:
                n, low = e.name, e.name.lower()
                if n.startswith('.') or not e.is_file():
                    continue
                if n.startswith('seed.'):
                    if os.path.splitext(low)[1] in ('.png', '.jpg', '.jpeg', '.webp'):
                        seeds.append(n)
                elif low.endswith('.png'):
                    pngs[n[:-4]] = int(e.stat().st_mtime)
    except FileNotFoundError:
        pass
    return dict(sorted(pngs.items())), (min(seeds) if seeds else None)


def seed_file(batch):
    return scan_batch(batch)[1]


def image_names(batch):
    """rate.batch_images from one folder listing (no glob)."""
    return list(scan_batch(batch)[0])


def batch_runs(batch):
    """runs.csv rows of one batch, by image name (cached, read-only; rate.batch_runs parses the whole file)."""
    return all_runs().get(batch, {})


def all_runs():
    """runs.csv as {batch: {name: row}} (the last row per image wins, like rate.batch_runs)."""
    return csv_cached(rate.RUNS, _runs_by_batch) or {}


def runs_rows():
    """Every runs.csv row in file order (cached, read-only)."""
    return csv_cached(rate.RUNS, _rows) or []


def _rows(rows):
    return rows


def _runs_by_batch(rows):
    out = {}
    for r in rows:
        out.setdefault(r['batch'], {})[r['name']] = r
    return out


def batch_images(batch, shared=None):
    """Every image of a batch with what the app shows about it.
    status: 'rated' or 'new' (Ignore went away on 22 Dec 2026: Remove covers it).
    shared: (runs by batch, saved ratings, ...) read once by list_batches, so the home page does not
    parse runs.csv and ratings.csv once per batch (that took ~1.4 s with 120 batches; 21 Nov 2026)."""
    if shared:
        runs_by_batch, saved, kept, pub, (by_source, revealed) = shared
        runs = runs_by_batch.get(batch, {})
    else:
        runs = batch_runs(batch)
        if heal_unlogged(batch, runs, scan_batch(batch)[0]):
            runs = batch_runs(batch)
        saved, kept, pub = saved_ratings(), kept_set(), publish_set()
        by_source, revealed = blind_copies(saved)
    out = []
    mtimes = scan_batch(batch)[0]
    names = [n for n in mtimes if (batch, n) not in by_source]   # shown in the blind batch instead
    for i, name in enumerate(names, 1):
        run = runs.get(name, {})
        s = saved.get((batch, name))
        # One mark per image, saved at once (21 Nov 2026): "draft" is the mark the page shows and changes,
        # "saved" stays empty (nothing is read-only any more). Old drafts are saved on start (migrate_drafts).
        status = 'rated' if s else 'new'
        out.append({
            'name': name, 'file': f'{name}.png', 'number': i, 'status': status,
            'mtime': mtimes[name],
            'style': run.get('style', ''), 'mode': run.get('mode', ''), 'change': run.get('change', ''),
            'seed': run.get('seed', ''), 'prompt': run.get('prompt', ''), 'route': run.get('route') or 'codex',
            'model': revealed.get((batch, name)) or (model_of(run) if run else ''),
            'width': run.get('width', ''), 'height': run.get('height', ''),
            'date': run.get('date', ''), 'time': run.get('time', ''), 'seconds': run.get('seconds', ''),
            'draft': {'rating': s['rating'], 'why': s['why'], 'date': s['date']} if s else None,
            'saved': None, 'kept': (batch, name) in kept, 'published': (batch, name) in pub,
        })
    return out


def summary(batch, images):
    rec = run_record(batch)
    count = lambda st: sum(1 for im in images if im['status'] == st)  # noqa: E731
    return {'batch': batch, 'date': batch[:10], 'images': len(images),
            'to_rate': count('new') + count('draft'), 'drafts': count('draft'),
            'rated': count('rated'),
            'newest': max((im['mtime'] for im in images), default=int((BASE / batch).stat().st_mtime)),
            'preview': [im['file'] for im in images][:4],
            'seed': seed_file(batch), 'kind': kind_of_batch(batch, images, rec),
            'title': title_of(batch) or (rec or {}).get('title', ''),
            'title_by': (read_titles().get(batch) or {}).get('by', ''),
            'styles': sorted({im['style'] for im in images if im['style']}),
            'models': sorted({im['model'] for im in images if im['model']})}


def list_batches():
    """All batches, newest image first."""
    names = [p.name for p in BASE.iterdir() if is_batch(p.name)] if BASE.exists() else []
    saved = saved_ratings()
    shared = (all_runs(), saved, kept_set(), publish_set(), blind_copies(saved))
    out = [summary(b, batch_images(b, shared)) for b in names]
    return sorted(out, key=lambda s: s['newest'], reverse=True)


# Set style… (29 Dec 2026): a style for images that have none, picked in the large view.
_STYLED = {}                  # id -> {batch, names, style}: what Undo can take back (the last 20)


def set_style(batch, names, style):
    """Give these images of a batch the style, those that have none only: on their runs.csv rows (a picture of Marc's
    own gets one) and on their ratings, so past thumbs count for it. An image rated Up joins the style's examples, as
    an Up on a styled image does (put_mark). Returns {id, batch, names, style, kept}."""
    with LOCK:
        runs, have = batch_runs(batch), set(image_names(batch))
        names = [n for n in dict.fromkeys(names) if n in have and not runs.get(n, {}).get('style')]
        if not names:
            raise ApiError(409, 'these images already have a style')
        rate.restyle(rate.RATINGS, batch, names, '', style)
        try:
            rate.restyle(rate.RUNS, batch, names, '', style)
        except OSError:   # both files or neither
            rate.restyle(rate.RATINGS, batch, names, style, '')
            raise ApiError(503, 'the run log is being written to: try again in a moment')
        for n in names:
            if n not in runs:
                write_missing_row(batch, n, style, {'mode': 'picture'}, route='own')
        marks = saved_ratings()
        kept = [n for n in names if marks.get((batch, n), {}).get('rating') == 'keep']
        for n in kept:
            examples.set_example(batch, n, style, True)
        done = {'id': str(time.time_ns()), 'batch': batch, 'names': names, 'style': style}
        _STYLED[done['id']] = done
        while len(_STYLED) > 20:
            _STYLED.pop(next(iter(_STYLED)))
    return {**done, 'kept': kept}


def undo_set_style(sid):
    """Take a Set style… back: the same images have no style again and leave its examples."""
    with LOCK:
        d = _STYLED.get(sid)
        if not d:
            raise ApiError(404, 'too late to undo here: the app restarted since')
        for path in (rate.RATINGS, rate.RUNS):
            rate.restyle(path, d['batch'], d['names'], d['style'], '')
        for n in d['names']:
            examples.set_example(d['batch'], n, d['style'], False)
        del _STYLED[sid]
    return d


def thumbnail(batch, file):
    """Small JPEG for the grid, made once and kept in .thumbs/ until the image changes."""
    from PIL import Image
    src = BASE / batch / file
    dst = THUMBS / batch / (Path(file).stem + '.jpg')
    if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
        with LOCK:
            dst.parent.mkdir(parents=True, exist_ok=True)
            im = Image.open(src).convert('RGB')
            im.thumbnail(THUMB_SIZE)
            im.save(dst, quality=86)
    return dst


# ---------------------------------------------------------------- deleting folders
# Windows refuses to delete a folder flagged read-only, and the batch folders all are (found 23 Dec 2026: emptied
# batches stayed as blank pages). Every folder this app deletes goes through these two.

def remove_dir(folder):
    """Path.rmdir (empty folders only, raises OSError) that also takes a read-only folder."""
    try:
        os.rmdir(folder)
    except PermissionError:
        os.chmod(folder, stat.S_IWRITE)
        os.rmdir(folder)


def remove_tree(folder):
    """shutil.rmtree that also takes read-only folders and files; what can't go stays, without an error."""
    import shutil

    def again(fn, path, _exc):
        try:
            os.chmod(path, stat.S_IWRITE)
            fn(path)
        except (OSError, TypeError):
            pass
    shutil.rmtree(folder, onexc=again)


# ---------------------------------------------------------------- Remove (16 Dec 2026)
# Remove sends an image (and its other files, e.g. <name>.codex.log) to the Windows Recycle Bin.
# First the files move to .removing/<batch>/<id>/ and stay there REMOVE_HOLD seconds, so Undo is a move back;
# then they go to the Bin. A rating row in ratings.csv and the runs.csv row stay: the taste keeps the signal.
# In a dry run nothing reaches the real Bin: files wait in .removing-dry/ and end in .removed-dry/.

REMOVE_HOLD = 60              # seconds Undo works
_HELD = {}                    # id -> what was removed (to put it back)
_HELD_LOCK = threading.Lock()


def hold_root():
    return BASE / ('.removing-dry' if DRY_RUN else '.removing')


def just_removed(batch, name):
    """True while Remove holds this image for Undo. The large view may ask about an image just as it goes (31 Dec 2026):
    that gets {'gone': True}, not an error; a name that never existed still gets a 404."""
    folder = hold_root() / batch
    return bool(name) and is_batch(batch) and folder.is_dir() and any((d / f'{name}.png').is_file() for d in folder.iterdir())


def to_recycle_bin(paths):
    """Send files to the Windows Recycle Bin (SHFileOperationW with FOF_ALLOWUNDO; no dependency). Raises OSError when
    Windows says no. FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI: nothing is asked or shown."""
    import ctypes
    from ctypes import wintypes
    paths = [str(Path(p).resolve()) for p in paths]
    if not paths:
        return
    if os.name != 'nt':
        raise OSError('the Recycle Bin is only reachable on Windows')

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', ctypes.c_void_p),
                    ('pTo', ctypes.c_void_p), ('fFlags', ctypes.c_ushort), ('fAnyOperationsAborted', wintypes.BOOL),
                    ('hNameMappings', ctypes.c_void_p), ('lpszProgressTitle', wintypes.LPCWSTR)]
    joined = '\0'.join(paths) + '\0\0'                    # a list of names ends with two NULs
    buf = ctypes.create_unicode_buffer(joined, len(joined) + 1)
    op = SHFILEOPSTRUCTW()
    op.wFunc = 3                                           # FO_DELETE
    op.pFrom = ctypes.cast(buf, ctypes.c_void_p).value
    op.fFlags = 0x40 | 0x10 | 0x4 | 0x400                  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code or op.fAnyOperationsAborted:
        raise OSError(f'Windows could not move the files to the Recycle Bin (code {code})')
    gone = [p for p in paths if os.path.exists(p)]
    if gone:
        raise OSError(f'still on disk after the Recycle Bin call: {gone[0]}')


def send_away(paths, batch):
    """End of the hold: the Recycle Bin, or generated/codex/.removed-dry/<batch>/ in a dry run."""
    paths = [p for p in paths if Path(p).exists()]
    if not DRY_RUN:
        return to_recycle_bin(paths)
    dst = BASE / '.removed-dry' / batch
    dst.mkdir(parents=True, exist_ok=True)
    for p in paths:
        p = Path(p)
        target = dst / p.name
        k = 1
        while target.exists():
            k += 1
            target = dst / f'{p.stem}~{k}{p.suffix}'
        os.replace(p, target)


def finish_removal(rid):
    """The hold ran out (or the server is starting): files go to the Bin. Anything that fails stays in the hold folder
    and goes at the next start."""
    with _HELD_LOCK:
        held = _HELD.pop(rid, None)
    if not held:
        return
    try:
        send_away(held['paths'], held['batch'])
    except OSError as e:
        sys.stderr.write(f'remove: {e}\n')
        return
    shutil_rmtree(held['folder'])
    drop_emptied_batch(held['batch'])


def drop_emptied_batch(batch):
    """Remove took a batch's last image (21 Dec 2026): what is left (seed, run.json, .jobs.json) goes to the Bin too
    and the batch leaves Batches, as a run that fails before its first image does (no blank batch on Batches).
    Not while the batch is running or queued, nor while another of its removals can still be undone."""
    if not is_batch(batch):
        return
    chat = chat_run() or {}
    waiting = QUEUE + [q for q in read_json(QUEUE_FILE, []) if isinstance(q, dict)]   # at start QUEUE is not read yet
    busy = {s.get('batch') for s in waiting} | ({CUR.get('batch')} if CUR.get('running') else set()) \
        | ({chat.get('batch')} if chat.get('running') else set())
    with _HELD_LOCK:
        busy |= {h['batch'] for h in _HELD.values()}
    folder = BASE / batch
    source = lineage().get(batch)
    with LOCK:
        if batch in busy or scan_batch(batch)[0] or any(p.is_dir() for p in folder.iterdir()):
            return
        try:
            remember_source(batch, source)
            send_away([p for p in folder.iterdir() if p.is_file()], batch)
            for wait in (0, 0.2, 0.5, 1, 2):   # Windows can keep the emptied folder busy for a moment (indexer, Drive)
                time.sleep(wait)
                try:
                    remove_dir(folder)
                    break
                except OSError:
                    if wait == 2:
                        raise
        except OSError as e:
            sys.stderr.write(f'remove: {e}\n')
            return
        remove_tree(THUMBS / batch)


def shutil_rmtree(folder):
    """Delete a hold folder and, when it is the last one, its batch folder. Windows can keep a folder busy for a moment
    (indexer, Drive): try a few times; the next start sweeps what is left."""
    for wait in (0, 0.2, 0.5, 1):
        time.sleep(wait)
        remove_tree(folder)
        if not folder.exists():
            break
    try:
        remove_dir(folder.parent)  # the batch's folder, if nothing else waits in it
    except OSError:
        pass


def sweep_removing():
    """Server start: whatever a stopped server still held goes to the Bin at once (its Undo is gone with it)."""
    root = hold_root()
    if not root.is_dir():
        return
    for bdir in [p for p in root.iterdir() if p.is_dir()]:
        for folder in [p for p in bdir.iterdir() if p.is_dir()]:
            try:
                send_away([p for p in folder.iterdir() if p.is_file()], bdir.name)
            except OSError as e:
                sys.stderr.write(f'remove: {e}\n')
                continue
            shutil_rmtree(folder)
        drop_emptied_batch(bdir.name)


def files_of_image(batch, name):
    """The image and every file named after it (<name>.png, <name>.codex.log ...)."""
    return sorted(p for p in (BASE / batch).iterdir() if p.is_file() and (p.name == f'{name}.png' or p.name.startswith(f'{name}.')))


def remove_images(batch, names):
    """Move these images' files into the hold folder and out of the app's lists. Returns the hold id.
    Caller holds LOCK. Raises ApiError when a file is in use (nothing is left half moved)."""
    import secrets
    rid = secrets.token_hex(4)
    folder = hold_root() / batch / rid
    folder.mkdir(parents=True, exist_ok=True)
    moved, paths = [], []
    try:
        for n in names:
            for src in files_of_image(batch, n):
                dst = folder / src.name
                os.replace(src, dst)
                moved.append((src, dst))
                paths.append(dst)
    except OSError as e:
        for src, dst in reversed(moved):
            os.replace(dst, src)
        shutil_rmtree(folder)
        raise ApiError(409, f'Windows is still using a file of this image ({e.strerror or e}); try again in a moment')
    drafts, kept = read_json(DRAFTS, {}), kept_list()
    memo = {'drafts': {n: drafts.get(batch, {}).get(n) for n in names if n in drafts.get(batch, {})},
            'kept': [k for k in kept if k['batch'] == batch and k['name'] in names]}
    if memo['drafts']:
        for n in memo['drafts']:
            drafts[batch].pop(n)
        if not drafts[batch]:
            drafts.pop(batch)
        write_json(DRAFTS, drafts)
    if memo['kept']:
        write_json(KEPT, [k for k in kept if not (k['batch'] == batch and k['name'] in names)])
    for n in names:                                        # the thumbnail is only a cache
        (THUMBS / batch / f'{n}.jpg').unlink(missing_ok=True)
    held = {'batch': batch, 'names': list(names), 'moved': moved, 'paths': paths, 'folder': folder, 'memo': memo}
    with _HELD_LOCK:
        _HELD[rid] = held
    t = threading.Timer(REMOVE_HOLD, finish_removal, args=(rid,))
    t.daemon = True
    t.start()
    held['timer'] = t
    return rid


def undo_removal(rid):
    """Put a held removal back: files, and the draft / kept entries it had. Caller holds LOCK."""
    with _HELD_LOCK:
        held = _HELD.get(rid)
    if not held:
        raise ApiError(410, 'too late to undo: it is in the Recycle Bin now (open it there to get it back)')
    clash = [s.name for s, _ in held['moved'] if s.exists()]
    if clash:
        raise ApiError(409, f'cannot put it back: a file named {clash[0]} exists again')
    with _HELD_LOCK:
        _HELD.pop(rid, None)
    held['timer'].cancel()
    batch, memo = held['batch'], held['memo']
    for src, dst in held['moved']:
        os.replace(dst, src)
    shutil_rmtree(held['folder'])
    if memo['drafts']:
        drafts = read_json(DRAFTS, {})
        for n, d in memo['drafts'].items():
            drafts.setdefault(batch, {}).setdefault(n, d)
        write_json(DRAFTS, drafts)
    if memo['kept']:
        have = kept_set()
        write_json(KEPT, kept_list() + [k for k in memo['kept'] if (k['batch'], k['name']) not in have])
    return held


# ---------------------------------------------------------------- runs: one queue, one image run at a time

PY = sys.executable
CHANGES = ['palette', 'subject', 'composition', 'mood']   # the order scripts/variations.py makes them in
PALETTE_MAX = 12          # colours a style palette may hold: 5-7 usually, more when Marc asks for them (19 Dec 2026)
RATIO_CHOICES = ('mixed', 'wide', 'portrait', 'square', 'teams')
DRY_RUN = False           # --dry-run: every run and text job is a dry run (no Codex, no allowance)
QUEUE_FILE = BASE / 'app-queue.json'    # runs waiting: a restart of the app keeps them
PAUSE_FILE = BASE / 'app-paused.json'   # Pause (26 Nov 2026): a restart keeps the queue paused (.dry.json in a dry run)
NOTES = BASE / 'claude-notes.json'      # notes for Claude Code (scripts/notes.py reads and answers them)
UX_DIR = ROOT / 'generated' / 'ux'      # usage log for UX research (15 Dec 2026): events-<yyyy-mm>.jsonl, git-ignored
UX_LOCK = threading.Lock()
SPECS = BASE / '.app'                   # files of dry runs (subjects, jobs), deleted when the run ends
QUEUE = []                # specs waiting, first = next
CUR = {}                  # the run the app started last (running or finished); read by GET /api/job
PROC = {}                 # its process: {'p': Popen}
RUN_SPEC = {}             # the spec being run: {'spec': ...}, so Pause can queue what it has left
RECENT = []               # the last finished app runs, newest last: the page reports each one once, even when
                          # the next queued run starts at once
HOLD = {}                 # the queue is on hold: {'reason', 'since', 'auto'} (23 Nov 2026), see broken_scripts()
_QLOCK = threading.Lock()
SHARED_SUBJECTS = {}      # share id -> {style: [subjects]}: one New batch made with several models (post_runs)
PREP = {'id': None, 'done': threading.Event(), 'failed': set()}   # subject writer (28 Nov 2026), see subject_writer()
PREP['done'].set()
_PREP_WAKE = threading.Event()
_WAKE = threading.Event()
RESTART = 3                   # exit code: "start me again", for the supervisor (scripts/ changed, 23 Nov 2026)
BORN = [0.0]               # code_stamp() when this server started (set in main): a newer page may call a route it lacks
RESTARTING = threading.Event()  # set once a restart is decided: no new run or distil round starts after it
ACTIVE = [0]                  # requests being answered right now (a restart waits for them)
_ALOCK = threading.Lock()
_guess = None            # nearest.model, loaded on first use (a few seconds: sklearn + 1,000 thumbnails)
_GUESS_LOCK = threading.Lock()  # its own lock: loading it must not hold up marking
_lineage = {'key': None, 'map': {}}


def allowance():
    """Codex usage now (scripts/codex_run.py read: from Codex's own session log, never typed) plus the images made
    in this Codex week (since its weekly reset, Codex route only: FLUX on Cloudflare is free) and what one image
    costs of the week and of the five-hour window on the model in use (codex_models.per_image)."""
    import datetime, subprocess
    r = subprocess.run([PY, '-I', str(ROOT / 'scripts' / 'codex_run.py'), 'read'],
                       capture_output=True, text=True, encoding='utf-8', timeout=60)
    now = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip().startswith('{') else None
    resets = now and now.get('weekly_resets')
    start = (datetime.datetime.fromisoformat(resets) - datetime.timedelta(days=7)) if resets else         datetime.datetime.now() - datetime.timedelta(days=7)
    week = 0
    rows = runs_rows() if rate.RUNS.exists() else []
    for row in rows:
        if row['ok'] != 'yes' or (row.get('route') or 'codex') != 'codex':   # FLUX and local models are free
            continue
        try:
            week += datetime.datetime.fromisoformat(f"{row['date']}T{row['time'] or '00:00'}") >= start
        except ValueError:
            continue
    # What one image takes depends on the model: new images and remixes may use different ones (23 Dec 2026).
    cost = {role: codex_models.per_image(rows, codex_models.ROLES[role][0]) for role in ('plain', 'remix')}
    queued = sum(len(s['expected']) for s in QUEUE)
    return {'now': now, 'unknown_reason': None if now else (r.stderr or r.stdout).strip()[-300:],
            'week_images': week, 'week_start': start.isoformat(timespec='minutes') if resets else None,
            'week_per_image': cost['plain'][0], 'five_per_image': cost['plain'][1:],
            'remix_cost': {'week': cost['remix'][0], 'five': cost['remix'][1:]}, 'dry_run': DRY_RUN, 'queued_images': queued,
            'image_day': image_limit_now(),
            'cloudflare': cf_run.today(),   # FLUX's free day: connected, images today and left (an estimate)
            'local': {'speed': local_run.speed(), 'local_only': local_only()}}   # seconds per image per local model


def image_limit_now():
    """Codex's daily image limit for the meter and the warnings (28 Dec 2026): image_day.state, plus the ChatGPT images
    already on their way (queued, and the rest of the run going), which take their share first."""
    going = 0
    with _QLOCK:
        for s in QUEUE:
            going += len(s.get('expected') or []) if (s.get('route') or 'codex') == 'codex' else 0
        if CUR.get('running') and (CUR.get('route') or 'codex') == 'codex' and CUR.get('batch'):
            going += sum(not (BASE / CUR['batch'] / f'{n}.png').exists() for n in CUR.get('expected') or [])
    return {**image_day.state(runs_rows()), 'going': going}


def source_image(batch, file):
    """The image to vary: any PNG in a batch, the seed included."""
    if not is_batch(batch) or file.startswith('.') or '/' in file or '\\' in file \
            or not (BASE / batch / file).is_file() or Path(file).suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp'):
        raise ApiError(404, f'no image "{file}" in batch "{batch}"')
    return BASE / batch / file


def guess_styles(path):
    """Top-3 style guess, the same function variations.py uses without --style."""
    global _guess
    with _GUESS_LOCK:
        if _guess is None:
            from nearest import model
            _guess = model(str(ROOT))
    top, far, _ = _guess(str(path))
    # nearest.py still knows the styles switched off: leave them out
    return {'top': [{'style': s, 'distance': d} for s, d in top if (ROOT / 'taste' / 'styles' / f'{s}.json').is_file()], 'far': far}


def slugify(text, fallback='run'):
    return '-'.join(''.join(c if c.isalnum() else ' ' for c in text.lower()).split())[:32].strip('-') or fallback


def flux_end(body):
    """Folder ending for the model of a new run (see model_end)."""
    return model_end(body)


def free_slug(stem, end=''):
    """Folders are generated/codex/<today>-<slug>/; never reuse one (it would overwrite), nor one a queued
    run has already reserved. end: kept after the 24-character cut (-flux)."""
    import datetime
    base = slugify(stem, 'variations')[:24] + end
    day, slug, i = datetime.date.today().isoformat(), base, 2
    taken = {s['batch'] for s in QUEUE} | ({CUR['batch']} if CUR.get('running') else set())
    while (BASE / f'{day}-{slug}').exists() or f'{day}-{slug}' in taken:
        slug, i = f'{base}-{i}', i + 1
    return slug, f'{day}-{slug}'


def style_file(key):
    p = ROOT / 'taste' / 'styles' / f'{key}.json'
    if not key or '/' in key or '\\' in key or not p.exists():
        raise ApiError(400, f'unknown style "{key}"')
    return read_json(p, {})


LOCAL_TEXT = ('subjects', 'rewrite')   # the text jobs a local model can write (Local only, 25 Nov 2026)
CHATGPT_ONLY = 'uses ChatGPT tokens – turn off Local only'
# A local text job may first wait for ComfyUI's images (local_run.make_room): 10 min plus the writing. A browser drops a
# request after about 5 min, so a button's job waits 3 min at most and says why it gave up.
LOCAL_TIMEOUT, PAGE_WAIT = 1000, 180


def text_job(*args, wait=None):
    """scripts/codex_text.py (Codex writes subjects or a prompt; ~15 s). Raises ApiError with Codex's reason.
    Local only: subjects and rewrites go to the local Ollama model (--local); the rest is refused."""
    import subprocess
    extra = ['--dry-run'] if DRY_RUN else []
    if local_only():
        if args[0] not in LOCAL_TEXT:
            raise ApiError(409, CHATGPT_ONLY)
        extra.append('--local')
    cmd = [PY, '-I', str(ROOT / 'scripts' / 'codex_text.py'), *args] + extra
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       env={**os.environ, 'TASTE_COMFY_WAIT': str(wait)} if wait else None,
                       timeout=LOCAL_TIMEOUT if '--local' in extra else 320)
    if r.returncode or not r.stdout.strip().startswith('{'):
        raise ApiError(502, (r.stderr or r.stdout).strip().splitlines()[-1][:300] if (r.stderr or r.stdout).strip()
                       else ('The local model' if '--local' in extra else 'Codex') + ' gave no answer')
    return json.loads(r.stdout)


def clean(s, n=200):
    return ' '.join(str(s or '').split())[:n]


# -- run records: generated/codex/<batch>/run.json says what a run was, where it came from and how it was set

def run_record(batch):
    return read_json(BASE / batch / 'run.json', None) if is_batch(batch) else None


def lineage():
    """{child batch: {'batch', 'file'}}: where each variations / remix batch came from. run.json says it for
    runs started from the app; older variations batches are matched by their seed's bytes (same size first,
    then the same content), so the image a seed was copied from is found without hashing everything."""
    import hashlib
    names = sorted(p.name for p in BASE.iterdir() if is_batch(p.name)) if BASE.exists() else []
    key = tuple((n, int((BASE / n).stat().st_mtime)) for n in names)
    if _lineage['key'] == key:
        return _lineage['map']
    out, sizes = {}, {}
    for n in names:
        for p in (BASE / n).glob('*.png'):
            if not p.name.startswith('seed.'):
                sizes.setdefault(p.stat().st_size, []).append(p)
    digest = lambda p: hashlib.sha1(p.read_bytes()).hexdigest()  # noqa: E731
    for n in names:
        rec = read_json(BASE / n / 'run.json', None)
        if rec and rec.get('source'):
            out[n] = rec['source']
            continue
        seed = seed_file(n)
        if not seed:
            continue
        sp = BASE / n / seed
        cands = [p for p in sizes.get(sp.stat().st_size, []) if p.parent.name != n]
        if cands:
            d = digest(sp)
            hit = next((p for p in cands if digest(p) == d), None)
            if hit:
                out[n] = {'batch': hit.parent.name, 'file': hit.name}
    _lineage.update(key=key, map=out)
    return out


# Which image a removed batch was made from (2 Jan 2027). Its run.json goes to the Bin with the batch, and an image made
# from one of its images still needs the way back to the scene (before_repair, first_scene). lineage() keeps to the
# batches that are there, for the pages.

def sources_file():
    return BASE / ('sources.dry.json' if DRY_RUN else 'sources.json')


def remember_source(batch, source):
    """Keep a batch's source before its folder goes. Caller holds LOCK."""
    if source and source.get('batch'):
        d = read_json(sources_file(), {})
        write_json(sources_file(), {**d, batch: {'batch': source['batch'], 'file': source.get('file', '')}})


def source_of(batch):
    """{'batch', 'file'} a batch was made from, also when that batch was removed; None when not known."""
    return lineage().get(batch) or read_json(sources_file(), {}).get(batch)


# -- batch titles (21 Dec 2026): titles.json, never run.json (older folders have none, and a run.json would change
# kind_of_batch). Folder names never change: ratings, kept, publish and lineage key on them.

_TITLES = {'stamp': None, 'data': {}}
_TITLE_LOCK = threading.Lock()


def titles_file():
    return BASE / ('titles.dry.json' if DRY_RUN else 'titles.json')


def read_titles():
    """{batch: {'title', 'by'}}; read again only when the file changes (the Batches list asks once per batch)."""
    p = titles_file()
    try:
        st = p.stat()
    except OSError:
        return {}
    stamp = (str(p), st.st_mtime_ns, st.st_size)
    if _TITLES['stamp'] != stamp:
        d = read_json(p, {})
        _TITLES.update(stamp=stamp, data={k: v for k, v in d.items() if isinstance(v, dict) and clean(v.get('title'), 60)}
                       if isinstance(d, dict) else {})
    return _TITLES['data']


def title_of(batch):
    return clean((read_titles().get(batch) or {}).get('title'), 60)


def set_title(batch, title, by='auto'):
    """Save a batch title. An auto title never replaces any existing entry; Marc's edit replaces anything.
    An empty title takes the entry away (back to the automatic one). Returns what is saved now."""
    title = clean(title, 60)
    with _TITLE_LOCK:
        d = read_json(titles_file(), {})
        d = d if isinstance(d, dict) else {}
        cur = d.get(batch) if isinstance(d.get(batch), dict) else None
        if by != 'marc' and cur and clean(cur.get('title'), 60):
            return cur   # already named (by Marc, or earlier): the namer never overwrites
        if title:
            d[batch] = {'title': title, 'by': 'marc' if by == 'marc' else 'auto'}
        else:
            d.pop(batch, None)
        write_json(titles_file(), d)
        _TITLES['stamp'] = None
        return d.get(batch)


def shown_title(batch):
    """The title shown for a batch: titles.json, then run.json's, else '' (the page falls back to the folder name)."""
    return title_of(batch) or clean((run_record(batch) or {}).get('title'), 120)


NAMER_WAKE = threading.Event()
_NAME_FAILED = {}             # batch -> tries that failed this session (two, then it is left alone)
_NAME_EMPTY = set()           # batches with no picture: nothing to name yet
NAME_RECENT = []              # batches whose run just ended, named before the backfill
_NAME_BACKOFF = [0.0]         # no local model / Ollama down: try again after this time
NAME_BACKFILL_IN_DRY = bool(os.environ.get('TASTE_NAME_BACKFILL_DRY'))   # lets a dry-run copy exercise the backfill


def local_image_work():
    """A local image run is running or next in the queue: it needs the shared memory, so the namer waits."""
    return bool((CUR.get('running') and CUR.get('route') == 'local') or (QUEUE and QUEUE[0].get('route') == 'local'))


def machine_idle(quiet=120):
    """Nothing runs, nothing waits, and the last run ended at least `quiet` seconds ago."""
    if CUR.get('running') or QUEUE or (chat_run() or {}).get('running'):
        return False
    return time.time() - (CUR.get('finished') or 0) >= quiet


def auto_title(batch, depth=0):
    """Ask the local model for the batch's title and save it (never over an existing one). True when it has a title."""
    import subprocess
    if title_of(batch):
        return True
    if not is_batch(batch) or batch in _NAME_FAILED and _NAME_FAILED[batch] >= 2:
        return False
    parent = (lineage().get(batch) or {}).get('batch')
    parent_title = ''
    if parent and parent != batch and is_batch(parent):
        if not title_of(parent) and depth < 2 and image_names(parent):
            auto_title(parent, depth + 1)   # a remix is named from its parent's title: name that first
        parent_title = title_of(parent)
    cmd = [PY, '-I', str(ROOT / 'scripts' / 'codex_text.py'), 'name', '--batch', batch, '--local']
    if parent_title:
        cmd += ['--parent', parent_title]
    src = lineage().get(batch) or {}
    if src.get('batch') and src.get('file'):
        cmd += ['--source', f"{src['batch']}/{src['file']}"]
    taken = related_titles(batch)
    if taken:
        cmd += ['--avoid', '|'.join(taken)]
    if DRY_RUN:
        cmd.append('--dry-run')
    r, out = None, {}
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace',
                           timeout=LOCAL_TIMEOUT)
        out = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip().startswith('{') else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    got = clean(out.get('title'), 60)
    if not got and r is not None and 'ComfyUI' in r.stderr:   # ComfyUI busy or stuck: not this batch's fault
        _NAME_BACKOFF[0] = time.time() + 900
        return False
    if not got:
        _NAME_FAILED[batch] = _NAME_FAILED.get(batch, 0) + 1
        if r is not None and ('no local text model' in r.stderr or 'is not running' in r.stderr):
            _NAME_BACKOFF[0] = time.time() + 900   # no model to ask: try again in 15 minutes
        return False
    if not is_batch(batch):   # deleted while the model thought
        return False
    return bool(set_title(batch, distinct_title(batch, got), 'auto'))


def related_titles(batch, most=12):
    """Titles the model must not repeat (22 Dec 2026): the batch it was made from and the other batches made from the
    same one (the same remix on another model, a second remix of the same picture)."""
    lin = lineage()
    parent = (lin.get(batch) or {}).get('batch')
    out = [title_of(parent)] if parent else []
    out += [title_of(b) for b, src in lin.items() if parent and b != batch and src.get('batch') == parent]
    return list(dict.fromkeys(t for t in out if t))[:most]


def distinct_title(batch, title):
    """No two batches share a title (22 Dec 2026): on a clash, add what tells this batch apart, in this order: the
    image model (when not GPT Image), the day it was made, then a number."""
    taken = {clean(v.get('title'), 60).lower() for b, v in read_titles().items() if b != batch}
    if title.lower() not in taken:
        return title
    model = (run_record(batch) or {}).get('model') or ''
    badge = (MODELS.get(model) or {}).get('badge', '') if model not in ('', 'codex') else ''
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', batch)
    day = f"{int(m.group(3))} {time.strftime('%b', time.strptime(m.group(2), '%m'))}" if m else ''
    tails = [t for t in (badge, day, f'{badge} {day}'.strip() if badge and day else '') if t]
    for tail in tails + [str(n) for n in range(2, 100)]:
        t = clean(f'{title} · {tail}', 60)
        if t.lower() not in taken:
            return t
    return title


def next_to_name():
    """The newest-finished batch waiting for a title, else the oldest batch with none (parents come first)."""
    have = read_titles()
    running = CUR.get('batch') if CUR.get('running') else None
    names = sorted(p.name for p in BASE.iterdir() if is_batch(p.name)) if BASE.exists() else []
    for n in names:
        if n in have or n == running or n in _NAME_EMPTY or _NAME_FAILED.get(n, 0) >= 2:
            continue
        if not image_names(n):
            _NAME_EMPTY.add(n)
            continue
        return n
    return None


def namer():
    """Background: titles for batches that have none, one at a time, with the local model only. A batch that just
    finished is named at once unless a local image run needs the memory; the backfill of old batches waits until
    nothing runs and nothing is queued (and the last run ended two minutes ago). Never Codex. Failing is silent: the folder-based name stays and it retries."""
    while True:
        NAMER_WAKE.wait(60)
        NAMER_WAKE.clear()
        try:
            while time.time() >= _NAME_BACKOFF[0] and not RESTARTING.is_set():
                if DRY_RUN and not NAME_BACKFILL_IN_DRY:
                    break
                if local_image_work():
                    break
                n = NAME_RECENT.pop(0) if NAME_RECENT else (next_to_name() if machine_idle(120 if not DRY_RUN else 5) else None)
                if not n:
                    _NAME_EMPTY.clear()   # a batch that was empty may have pictures now
                    break
                if not title_of(n) and is_batch(n) and not auto_title(n):
                    time.sleep(2)
                time.sleep(3)
        except Exception as e:  # noqa: BLE001  (a bad file must not end the thread)
            print(f'namer: {e}', flush=True)



def kind_of_batch(batch, images, rec):
    if rec and rec.get('kind'):
        return rec['kind']
    return 'variations' if seed_file(batch) else 'batch'   # older folders: no run.json to say more


def daily_image_limit(text):
    """True when a log shows Codex's 24-hour image limit, not the five-hour or weekly one (27 Dec 2026)."""
    return bool(re.search(r'image generation failed[^\n]*usage_limit_reached[^\n]*limit_window_minutes\W+1440\b', text))


def failure_reason(batch, name):
    """Why Codex made no image, read from its log (23 Nov 2026): {code: limit | filter | timeout | unknown, stage, about}.
    The filter says at which stage it refused: input (the prompt) or output (the finished image)."""
    import re
    p = BASE / batch / f'{name}.codex.log'
    t = p.read_text(encoding='utf-8', errors='replace') if p.is_file() else ''
    if 'usage limit' in t:
        return {'code': 'limit', 'daily': daily_image_limit(t)}
    if 'moderation_blocked' in t or 'safety system' in t:
        stage = re.search(r'moderation_stage\W+(\w+)', t)
        about = re.search(r'safety_violations=\[([^\]]*)\]', t)
        return {'code': 'filter', 'stage': stage.group(1) if stage else '', 'about': about.group(1) if about else ''}
    if 'TIMED OUT' in t:
        return {'code': 'timeout'}
    return {'code': 'unknown'}


def failed_images(batch, have):
    """runs.csv rows of this batch that made no image (blocked, timed out), latest try per name."""
    rows = all_runs().get(batch, {})
    return [{'name': n, 'style': r['style'], 'change': r['change'], 'mode': r['mode'], 'prompt': r['prompt'],
             'date': r['date'], 'time': r['time'], 'seed': r['seed'], 'reason': failure_reason(batch, n),
             'route': r.get('route') or 'codex', 'model': model_of(r)}
            for n, r in sorted(rows.items()) if r['ok'] != 'yes' and n not in have]


def all_blocked():
    """Images Codex's safety filter blocked that no other model has tried yet, per batch, oldest first (23 Nov 2026):
    the blocked line on Batches. at_prompt: how many it refused at the prompt, before drawing (22 Dec 2026). Skips the batch being made right now and retries already queued."""
    running = CUR.get('batch') if CUR.get('running') else (chat_run() or {}).get('batch') if (chat_run() or {}).get('running') else None
    queued = {(s['batch'], n) for s in QUEUE for n in s.get('expected', [])}
    out = []
    tried = {b for b, rows in all_runs().items() if any(r['ok'] != 'yes' for r in rows.values())}   # only these can have any
    for p in sorted(BASE.iterdir()) if BASE.exists() else []:
        if p.name not in tried or not is_batch(p.name) or p.name == running:
            continue
        hit = [f for f in failed_images(p.name, set(image_names(p.name)))
               if f['reason'].get('code') == 'filter' and f['route'] == 'codex' and (p.name, f['name']) not in queued]
        if hit:
            out.append({'batch': p.name, 'names': [f['name'] for f in hit],
                        'at_prompt': sum(f['reason'].get('stage') == 'input' for f in hit)})
    return out


def spec_blocked_flux(batch, names, model='cloudflare'):
    """One run per batch: its filter-blocked images again, same prompts and references, made by another model
    (FLUX by default; any of MODELS since 25 Nov 2026) or by ChatGPT again (22 Dec 2026)."""
    specs = [spec_retry({'batch': batch, 'name': n}) for n in names]
    jobs = [j for s in specs for j in s['jobs']]
    styles = sorted({st for s in specs for st in s['styles']})
    title = f'Retry blocked: {batch} ({len(jobs)})' if model == 'codex' else f'Blocked → {MODELS[model]["badge"]}: {batch} ({len(jobs)})'
    return {'kind': 'retry', 'title': title, 'batch': batch,
            'jobs': jobs, 'styles': styles, 'n': len(jobs), 'expected': [j['name'] for j in jobs],
            'route': MODELS[model]['route'], 'model': model}


def unmade_images(batch, have):
    """A batch run from the app with images missing (usage limit, Stop, or an image that failed): the ones its
    run.json planned that have no PNG, in run order, and why it stopped if Codex's log says (23 Nov 2026).
    why is 'tried' when the run reached every one of them: it did not stop, those images failed (1 Jan 2027)."""
    rec = run_record(batch) or {}
    if rec.get('kind') != 'batch' or not rec.get('styles') or not rec.get('n') or not (BASE / batch / 'subjects.json').is_file():
        return [], ''
    made = {n for n, r in all_runs().get(batch, {}).items() if r.get('ok') == 'yes'}   # made once, then removed: not "unmade"
    names = [f'{s}-{i + 1}' for s in rec['styles'] for i in range(int(rec['n'])) if f'{s}-{i + 1}' not in have | made]
    why = ''
    for n in reversed(names):
        log = BASE / batch / f'{n}.codex.log'
        if log.is_file():
            text = log.read_text(encoding='utf-8', errors='replace')
            if 'usage limit' in text:
                why = "Cloudflare's free images for today ran out" if 'Cloudflare' in text else \
                    "Codex's daily image limit is used up" if daily_image_limit(text) else 'Codex hit its usage limit'
            break
    if names and not why and all((BASE / batch / f'{n}.codex.log').is_file() for n in names):
        why = 'tried'
    return names, why


def blocked_names(batch, names):
    """Which of these images have no PNG because the safety filter refused them (1 Jan 2027): the end-of-run message."""
    return [n for n in names if not (BASE / batch / f'{n}.png').exists() and failure_reason(batch, n).get('code') == 'filter']


def planned_names(rec):
    """Every image a run from the app set out to make, by name, from its run.json."""
    kind, n = rec.get('kind'), int(rec.get('n') or 0)
    if kind == 'batch':
        return [f'{s}-{i + 1}' for s in rec.get('styles') or [] for i in range(n)]
    if kind == 'variations':
        return [f'{i}-{c}' for i, c in enumerate(rec.get('changes') or CHANGES[:n], 1)]
    if kind == 'remix':
        return rec.get('names') or [f'remix-{i}' for i in range(1, n + 1)]
    if kind == 'single' and rec.get('subject'):
        stem = '-'.join(slugify(rec['subject'], 'image').split('-')[:3])
        return [f'{stem}-{i}' for i in range(1, n + 1)]
    return []


def limit_stopped(batch, have=None):
    """A run that Codex's usage limit cut short (23 Nov 2026): the images it refused for the limit, plus the
    ones the run never reached (it stops at the limit). Images blocked by the filter are left out: they
    would only fail again. Names already queued are left out too. run.json's limit_hit keeps the evidence once
    a retry has overwritten the log."""
    rec = run_record(batch) or {}
    have = set(image_names(batch)) if have is None else have
    queued = {n for s in QUEUE if s['batch'] == batch for n in s.get('expected') or []}
    made = {n for n, r in all_runs().get(batch, {}).items() if r.get('ok') == 'yes'}   # made once, then removed: nothing to resume
    names = [n for n in planned_names(rec) if n not in have and n not in queued and n not in made]
    log = lambda n: BASE / batch / f'{n}.codex.log'  # noqa: E731
    hit = {n for n in names if log(n).is_file() and 'usage limit' in log(n).read_text(encoding='utf-8', errors='replace')}
    if not hit and not rec.get('limit_hit'):
        return []
    if rec['kind'] in ('remix', 'single') and not (BASE / batch / '.jobs.json').is_file():
        return []   # nothing to rebuild the prompts from
    return [n for n in names if n in hit or not log(n).is_file()]


def all_limit_stopped():
    """Every batch with images to resume, oldest run first. Skips the batch being made right now."""
    running = CUR.get('batch') if CUR.get('running') else (chat_run() or {}).get('batch') if (chat_run() or {}).get('running') else None
    out = []
    for p in BASE.iterdir() if BASE.exists() else []:
        if not is_batch(p.name) or p.name == running or not (p / 'run.json').is_file():
            continue
        names = limit_stopped(p.name)
        if names:
            rec = run_record(p.name)
            out.append({'batch': p.name, 'title': rec.get('title') or p.name, 'kind': rec.get('kind'),
                        'started': rec.get('started', ''), 'names': names, 'route': rec.get('route') or 'codex',
                        'daily': any(failure_reason(p.name, n).get('daily') for n in names)})
    return sorted(out, key=lambda b: (b['started'], b['batch']))


# Auto-resume (19 Dec 2026): a run Codex's usage limit cut short queues again by itself a little after the time
# Codex gave ("try again at 4:24 PM"), so nothing waits on a Resume all click. Once per limit: a resume Marc removes
# from the queue isn't queued again until a new limit stop. A stop older than 8 days is left to Resume all.
AUTO_MARGIN = 120            # seconds after the reset: Codex's clock and ours may differ a little
AUTO_DONE = {}               # dry run: batch -> reset key (a real run keeps it in run.json as auto_resumed)
_MONTHS = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')


def limit_reset_at(text, written):
    """When Codex said to try again, in epoch seconds, read from its message: 'try again at 4:24 PM' (that time on
    the day the message was written, or the next day if it had passed), with a date ('Dec 25th, 2026 2:03 AM',
    '2:03 AM on 25 Dec') or 'try again in 3 hours 5 minutes'. The image tool's error gives the time itself
    ("resets_at", 27 Dec 2026). None when the message gives no time."""
    import datetime as dt
    exact = re.findall(r'usage_limit_reached[^\n]*?resets_at\W+(\d{10})\b', text)
    if exact:
        return float(exact[-1])
    hits = re.findall(r'try again (at|in) ([^\n]+)', text, re.I)
    if not hits:
        return None
    how, rest = hits[-1][0].lower(), hits[-1][1][:80]
    if how == 'in':
        secs = sum(int(n) * {'d': 86400, 'h': 3600, 'm': 60, 's': 1}[u[0].lower()]
                   for n, u in re.findall(r'(\d+)\s*(day|hour|hr|minute|min|second|sec)', rest, re.I))
        return written + secs if secs else None
    t = re.search(r'(\d{1,2}):(\d{2})\s*([AP]\.?M\.?)?', rest, re.I)
    if not t:
        return None
    hour, minute = int(t.group(1)) % 12 if t.group(3) else int(t.group(1)), int(t.group(2))
    if t.group(3) and t.group(3)[0].lower() == 'p':
        hour += 12
    base = dt.datetime.fromtimestamp(written)
    md = (re.search(r'\b(' + '|'.join(_MONTHS) + r')[a-z]*\.?\s+(\d{1,2})', rest, re.I)
          or re.search(r'\b(\d{1,2})(?:st|nd|rd|th)?\s+(' + '|'.join(_MONTHS) + r')', rest, re.I))
    try:
        if md:
            mon, day = (md.group(1), md.group(2)) if not md.group(1).isdigit() else (md.group(2), md.group(1))
            year = re.search(r'\b(20\d\d)\b', rest)
            when = base.replace(year=int(year.group(1)) if year else base.year, month=_MONTHS.index(mon[:3].lower()) + 1,
                                day=int(day), hour=hour, minute=minute, second=0, microsecond=0)
            if not year and when.timestamp() < written - 60:
                when = when.replace(year=when.year + 1)
        else:
            when = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if when.timestamp() < written - 60:
                when += dt.timedelta(days=1)
    except ValueError:
        return None
    return when.timestamp()


def batch_reset_at(batch, names):
    """When the limit that stopped {batch} resets, from the newest of its logs that hit it (an hour after that log if
    Codex gave no time; an hour after run.json's limit_hit once a retry overwrote the logs). None if over 8 days old."""
    import time
    logs = [p for p in (BASE / batch / f'{n}.codex.log' for n in names) if p.is_file()]
    hit = [p for p in logs if 'usage limit' in p.read_text(encoding='utf-8', errors='replace')]
    if hit:
        p = max(hit, key=lambda q: q.stat().st_mtime)
        written = p.stat().st_mtime
        at = limit_reset_at(p.read_text(encoding='utf-8', errors='replace'), written)
    else:
        try:
            written = time.mktime(time.strptime((run_record(batch) or {}).get('limit_hit', ''), '%Y-%m-%d %H:%M'))
        except ValueError:
            return None
        at = None
    if time.time() - written > 8 * 86400:
        return None
    return at if at is not None else written + 3600


def auto_resume_plan():
    """[(run from all_limit_stopped, when it queues again, its reset key)] for the runs that still will. _QLOCK held."""
    out = []
    for r in all_limit_stopped():
        at = batch_reset_at(r['batch'], r['names'])
        if at is None:
            continue
        key = str(int(at))
        done = AUTO_DONE.get(r['batch']) if DRY_RUN else (run_record(r['batch']) or {}).get('auto_resumed')
        if done != key:
            out.append((r, at + AUTO_MARGIN, key))
    return out


def auto_resume_tick():
    """Queue the runs whose limit has reset; lift a usage-limit hold on the queue once its time has come."""
    import time
    now = time.time()
    with _QLOCK:
        if HOLD.get('until') and now >= HOLD['until']:
            lift_hold()
            _WAKE.set()
        due = [(r, key) for r, at, key in auto_resume_plan() if now >= at]
    for r, key in due:
        try:
            with _QLOCK:
                spec = spec_resume({'batch': r['batch']})
        except ApiError:
            continue   # its state changed meanwhile (a run started, images arrived)
        spec['auto'] = True   # queued by itself (not shown differently yet; kept for the log)
        if DRY_RUN:
            AUTO_DONE[r['batch']] = key
        else:
            rec = run_record(r['batch'])
            rec['auto_resumed'] = key
            write_json(BASE / r['batch'] / 'run.json', rec)
        enqueue(spec)


def auto_resumer():
    import time
    while True:
        time.sleep(15)
        try:
            auto_resume_tick()
        except Exception as e:  # noqa: BLE001  (a bad file must not end the thread: try again next tick)
            print(f'auto-resume: {e}', flush=True)


# -- Trying again by itself (2 Jan 2027, Marc): what a run could not make is tried again when the run ends, by reason.
# A blocked finished image passes about every second time (52 of 112 in runs.csv), a refused prompt hardly ever
# (11 of 139), so that one goes straight to a model on this laptop. A usage limit is not about the image: auto-resume
# has it. Only for runs of the app; Retry once on a tile stays one try, Retry with ChatGPT on Batches goes on by itself.
AUTO_TRIES = {'output': 5, 'other': 2, 'input': 0}   # tries after the first one, before the laptop
# The filter's log does not say why it refused a prompt, so the words decide: anything that may show a minor is
# never tried again or handed to another model by itself (docs/local-route.md, Limits).
MAYBE_MINOR = re.compile(r"\b(child(ren|hood|like)?|kids?|bab(y|ies)|toddlers?|infants?|boys?|girls?|teen\w*|minors?|under-?age\w*"
                         r"|school-?(girl|boy|child)\w*|youths?|youthful|young\w*|sons?|daughters?|(\d|1[0-7])[- ]years?[- ]old)\b", re.I)


def auto_plan(failed, tries, seeded=()):
    """What happens next to each failed image: ({name: try number} with ChatGPT, {name: laptop model}).
    failed: rows of failed_images; tries: {name: tries made by itself so far}; seeded: names that start from an image."""
    again, laptop = {}, {}
    for f in failed:
        r, n = f['reason'], f['name']
        if f['route'] != 'codex' or r.get('code') == 'limit':
            continue
        if r.get('code') == 'filter' and ('minor' in r.get('about', '').lower() or MAYBE_MINOR.search(f.get('prompt') or '')):
            continue
        why = r.get('stage') if r.get('code') == 'filter' and r.get('stage') in AUTO_TRIES else 'other'
        if tries.get(n, 0) < AUTO_TRIES[why]:
            again[n] = (tries.get(n, 0) + 1, AUTO_TRIES[why])
        else:
            laptop[n] = 'klein' if n in seeded else 'zimage'   # Z-Image can't take an image; FLUX local edits it
    return again, laptop


def auto_retry(spec):
    """The run that just ended (CUR): queue what it could not make, at the end, so the runs that wait go first
    (2 Jan 2027, Marc). Returns (names, queue ids).
    Cut short by a usage limit or a pause, the names wait in run.json (auto_pending) for the run that makes the rest."""
    batch, started = spec.get('batch') or '', CUR.get('started') or 0
    if DRY_RUN or CUR.get('error') or (CUR.get('stopped') and not CUR.get('paused')) \
            or (spec.get('route') or 'codex') != 'codex' or (spec['kind'] == 'retry' and not spec.get('auto_tries')):
        return [], []
    rec = run_record(batch)
    if not rec:
        return [], []
    tries = {**(rec.get('auto_pending') or {}), **(spec.get('auto_tries') or {})}
    names = set(spec.get('expected') or []) | set(tries)
    have = set(image_names(batch))
    queued = {n for s in QUEUE if s['batch'] == batch for n in s.get('expected') or []}
    failed = [f for f in failed_images(batch, have) if f['name'] in names and f['name'] not in queued]

    def tried(n):
        log = BASE / batch / f'{n}.codex.log'
        return log.is_file() and log.stat().st_mtime >= started - 2
    new = [f for f in failed if tried(f['name'])]
    if len(new) > 2 and len(new) == len(spec.get('expected') or []) and all(f['reason'].get('code') == 'unknown' for f in new):
        return [], []   # every image failed without a reason (signed out, offline): not about the images
    for n in set(spec.get('expected') or []) & set(spec.get('auto_tries') or {}):
        if not tried(n):   # the limit or the pause came first: that try was not used
            tries[n] -= 1
    seeded = {f['name'] for f in failed if f['seed'] and not f['seed'].startswith('kept ')}
    again, laptop = auto_plan(failed, tries, seeded)
    wait = any(f['reason'].get('code') == 'limit' for f in new) or \
        (CUR.get('paused') and any(n not in have and not tried(n) for n in spec.get('expected') or []))
    pending = {n: k - 1 for n, (k, _) in again.items()} if wait else {}
    if pending != (rec.get('auto_pending') or {}):
        rec['auto_pending'] = pending
        if not pending:
            rec.pop('auto_pending')
        write_json(BASE / batch / 'run.json', rec)
    title, specs = title_of(batch) or rec.get('title') or batch, []
    if again and not wait:
        s = spec_blocked_flux(batch, list(again), 'codex')
        specs.append({**s, 'title': f'Trying again: {title} ({len(again)})', 'auto_tries': {n: k for n, (k, _) in again.items()},
                      'auto_note': {n: f'Trying again, {k} of {most}' for n, (k, most) in again.items()}})
    for m in dict.fromkeys(laptop.values()):
        ns = [n for n in laptop if laptop[n] == m]
        badge = MODELS[m]['badge']
        specs.append({**spec_blocked_flux(batch, ns, m), 'title': f'{title} ({len(ns)}) · {badge}',
                      'auto_note': {n: f'Making it with {badge}' for n in ns}})
    with _QLOCK:
        for i, s in enumerate(specs):
            s.update(id=f'{int(time.time() * 1000)}-{i}', created=time.time())
            QUEUE.append(s)
        if specs:
            save_queue()
    return list(again) + list(laptop), [s['id'] for s in specs]


# -- the queue

def save_queue():
    write_json(QUEUE_FILE, QUEUE)


def public(spec):
    keys = ('id', 'kind', 'title', 'batch', 'expected', 'created', 'source', 'styles', 'n', 'now', 'rest', 'total', 'auto_note')
    out = {k: spec.get(k) for k in keys}
    if spec.get('kind') == 'batch':   # the queue list says it: "writing subjects…" / "subjects ready"
        out['subjects_state'] = 'writing' if PREP['id'] == spec.get('id') else             'ready' if not subjects_missing(spec) else ''
    return out


def enqueue(spec, now=False):
    """Queue a run at the end, or with now=True first (Run now, 20 Dec 2026): see run_now()."""
    import time
    spec.update(id=f'{int(time.time() * 1000)}', created=time.time())
    with _QLOCK:
        if now:
            spec['now'] = True
            QUEUE.insert(0, spec)
        else:
            QUEUE.append(spec)
        save_queue()
        pos = 1 if now else len(QUEUE) + (1 if CUR.get('running') or (not DRY_RUN and (chat_run() or {}).get('running')) else 0)
    if now:
        make_way()
    _WAKE.set()
    _PREP_WAKE.set()
    return {**job_state(), 'queued_id': spec['id'], 'position': pos}


# -- Run now (20 Dec 2026): a run Marc wants to see right away goes to the top of the queue. The app's run that is
# going finishes the image it is on, steps aside (its rest goes back in the queue right after the new run) and goes on
# by itself afterwards: unlike Pause, the queue is not held. A run started from chat can't be paused: the new run
# simply starts next. A queue held by Pause lets a Run now run through and stays held after it.

def make_way():
    """The app's running run yields to the run(s) at the top of the queue. Call without _QLOCK."""
    if CUR.get('running') and not CUR.get('pausing'):
        try:
            pause_current(yields=True)
        except ApiError:
            pass                      # it ended meanwhile: the new run simply starts next


def run_now(qid):
    """Run now on a queued row: move it to the top, then make way for it."""
    with _QLOCK:
        i = next((k for k, s in enumerate(QUEUE) if s['id'] == qid), None)
        if i is None:
            raise ApiError(404, 'not in the queue any more (it may have started)')
        spec = QUEUE.pop(i)
        spec['now'] = True
        QUEUE.insert(0, spec)
        save_queue()
    make_way()
    _WAKE.set()


def start_again(batch, now=False):
    """Start again (20 Dec 2026), for a paused or unfinished batch, never a second run for it: what it has left is
    already queued → move it to the top and lift a Pause; else queue the images it never made (Finish, or Resume
    for a run Codex's usage limit cut short)."""
    with _QLOCK:
        if CUR.get('running') and CUR.get('batch') == batch and not CUR.get('pausing'):
            raise ApiError(409, 'this batch is being made right now')
        i = next((k for k, s in enumerate(QUEUE) if s['batch'] == batch), None)
        if i is not None:
            spec = QUEUE.pop(i)
            QUEUE.insert(0, spec)
            save_queue()
            if HOLD.get('paused'):
                lift_hold()
            released = True
        else:
            released = False
            if run_record(batch) and run_record(batch).get('kind') != 'batch' and limit_stopped(batch):
                spec = spec_resume({'batch': batch})
            else:
                spec = spec_finish({'batch': batch})
    if released:
        if now:
            make_way()
        _WAKE.set()
        return {**job_state(), 'released': True, 'queued_id': spec['id'], 'position': 1}
    return {**enqueue(with_model(spec, {}), now=now), 'released': False}


# -- subject writer (28 Nov 2026): a New batch's subjects (Codex or the local model, ~15 s a style) used to be written
# inside the run, so nothing was drawn meanwhile and the queue waited. This thread writes them for the queued batches
# while another run is drawing; the subjects go into the queued spec (and app-queue.json, so a restart keeps them),
# and launch() finds them there. It only works ahead while something draws: with nothing running the run starts at
# once and writes its own. Paused, on hold or restarting: it waits too, so nothing is spent on runs that may never go.

def subjects_missing(spec):
    """The first style of a queued New batch that still lacks subjects (none written ahead or shared), else None."""
    if spec.get('kind') != 'batch':
        return None
    for st in spec.get('styles') or []:
        have = [x for x in (spec.get('subjects') or {}).get(st, []) if str(x).strip()]
        shared = SHARED_SUBJECTS.get(spec.get('share') or '', {}).get(st, [])
        if len(have) < spec.get('n', 0) and len(shared) < spec.get('n', 0):
            return st
    return None


def _next_to_prep():
    """(spec, style) to write next, or (None, None). Call with _QLOCK held."""
    if RESTARTING.is_set() or HOLD or not (CUR.get('running') or (not DRY_RUN and (chat_run() or {}).get('running'))):
        return None, None
    local = local_only()
    for spec in QUEUE:
        if spec['id'] in PREP['failed'] or (local and spec.get('route') != 'local'):
            continue
        st = subjects_missing(spec)
        if st:
            return spec, st
    return None, None


def subject_writer():
    while True:
        _PREP_WAKE.wait(5)
        _PREP_WAKE.clear()
        with _QLOCK:
            spec, st = _next_to_prep()
            if not spec:
                continue
            PREP['id'] = spec['id']
            PREP['done'].clear()
            n = spec['n'] - len([x for x in (spec.get('subjects') or {}).get(st, []) if str(x).strip()])
            args = ('subjects', '--style', st, '--n', str(n), '--hint', (spec.get('hints') or {}).get(st, ''),
                    *(['--wild'] if spec.get('experimental') else []))
        try:
            got = text_job(*args)['subjects']
        except Exception:  # noqa: BLE001  (the run writes them itself, as before, and reports the reason)
            got = None
        with _QLOCK:
            if got is None:
                PREP['failed'].add(spec['id'])
            else:
                for other in [spec] + [q for q in QUEUE if spec.get('share') and q.get('share') == spec['share'] and q is not spec]:
                    have = [x for x in (other.setdefault('subjects', {})).get(st, []) if str(x).strip()]
                    if len(have) < other['n']:   # the same subjects for every model of one New batch
                        other['subjects'][st] = (have + got)[:other['n']]
                if any(q is spec for q in QUEUE):
                    save_queue()
            PREP['id'] = None
            PREP['done'].set()
        _PREP_WAKE.set()   # the next style or batch at once


def wait_for_subject_writer(spec, say):
    """A run that starts while the writer is on its subjects waits for it rather than paying for them twice."""
    if PREP['id'] != spec['id']:
        return
    CUR['phase'] = f'{"The local model" if local_only() else "Codex"} is writing subjects'
    say('subjects were being written ahead: waiting for them')
    while not PREP['done'].wait(1):
        if CUR.get('cancel'):
            raise RuntimeError('stopped before the first image')


def comfy_wait(say):
    """In a run, before the local model writes: wait for ComfyUI's images, saying so, with Stop still working."""
    def show():
        CUR['phase'] = 'Waiting for ComfyUI to finish an image'
        say(CUR['phase'])
    why = local_run.wait_idle(on_wait=show, stop=lambda: CUR.get('cancel'))
    if why or CUR.get('cancel'):
        raise RuntimeError(why or 'stopped before the first image')


# The queue holds instead of failing every run in turn (23 Nov 2026): a script that doesn't compile (a session
# mid-edit) made ten queued runs fail in a second each, one error toast per run. Two holds:
# - auto: some scripts/*.py doesn't compile. Checked before each run; lifts by itself once it compiles again.
# - after a run that made nothing and failed on a Python error (one that compiling can't catch): lifts when
#   Marc presses Continue (POST /api/queue/resume) or the app restarts (it does when scripts/ change).
_COMPILED = {}            # path -> (mtime, error or '')
SCRIPT_ERROR = re.compile(r'\b(SyntaxError|IndentationError|NameError|ImportError|ModuleNotFoundError|AttributeError|TypeError)\b')


def broken_scripts():
    """'name.py line N: message' for the first script in scripts/ that doesn't compile, else ''."""
    for p in sorted((ROOT / 'scripts').glob('*.py')):
        try:
            m = p.stat().st_mtime
        except OSError:
            continue
        if _COMPILED.get(p, (None,))[0] != m:
            try:
                compile(p.read_bytes(), str(p), 'exec')
                err = ''
            except SyntaxError as e:
                err = f'{p.name} line {e.lineno}: {e.msg}'
            except Exception as e:  # noqa: BLE001  (unreadable mid-write: try again next tick)
                err = f'{p.name}: {e}'
            _COMPILED[p] = (m, err)
        if _COMPILED[p][1]:
            return _COMPILED[p][1]
    return ''


def check_failed_run():
    """After a run ends (CUR): nothing made and its log shows a Python error -> hold the queue."""
    import time
    if CUR.get('stopped') or CUR.get('dry_run') or not CUR.get('batch'):
        return
    folder = BASE / CUR['batch']
    if any((folder / f'{n}.png').exists() for n in CUR.get('expected') or []):
        return
    hit = next((line for line in reversed(CUR.get('log') or []) if SCRIPT_ERROR.search(line)), '')
    if hit:
        HOLD.update(reason=hit.split('FAILED', 1)[-1].strip(' :')[-160:], since=time.time(), auto=False)


def failed_before_start(spec, error):
    """A run that failed before its first image (17 Dec 2026). Its folder, still empty, goes: no blank batch on
    Batches. If Codex's usage limit stopped it (writing subjects), the run goes back to the top of the queue and
    the queue waits (for Continue, or until the time Codex gave), so the runs after it don't each fail the same way."""
    import time
    folder = BASE / spec.get('batch', '')
    if not DRY_RUN and spec.get('batch') and folder.is_dir() and not any(folder.iterdir()):
        try:
            remove_dir(folder)
        except OSError:
            pass
    if 'usage limit' not in error.lower():
        return
    m = re.search(r'try again (at [^.]+|in [^.]+)', error, re.I)
    with _QLOCK:
        if not any(q is spec for q in QUEUE):
            QUEUE.insert(0, spec)
            save_queue()
        at = limit_reset_at(error, time.time())   # the queue goes on by itself then (19 Dec 2026)
        HOLD.update(reason='Codex hit its usage limit' + (f' (try again {m.group(1).strip()}; the queue goes on by itself then)' if m else ''),
                    since=time.time(), auto=False, **({'until': at + AUTO_MARGIN} if at else {}))


def worker():
    """Starts the next queued run when nothing is running (neither from the app nor from chat)."""
    import time
    while True:
        _WAKE.wait(3)
        _WAKE.clear()
        with _QLOCK:
            if not QUEUE and not CUR.get('pausing'):
                lift_hold()           # a hold is about the runs waiting: none left, none to hold
            # a dry run spends nothing and writes no progress file: it never waits for a real run
            if RESTARTING.is_set() or CUR.get('running') or not QUEUE or (not DRY_RUN and (chat_run() or {}).get('running')):
                continue
            broken = broken_scripts()
            if broken:
                if not HOLD:
                    HOLD.update(reason=broken, since=time.time(), auto=True)
                elif HOLD.get('auto'):
                    HOLD['reason'] = broken
                continue
            if HOLD.get('auto'):
                HOLD.clear()          # fixed: go on by itself
            through = HOLD.get('paused') and QUEUE[0].get('now')   # Run now goes through a Pause; the Pause stays
            if HOLD and not through:
                continue
            # Local only (25 Nov 2026): runs queued for ChatGPT or FLUX wait until it is off; local runs go past them.
            nxt = next((i for i, s in enumerate(QUEUE) if s.get('route') == 'local'), None) if local_only() else 0
            if nxt is None or (through and nxt != 0):
                continue
            spec = QUEUE.pop(nxt)
            save_queue()
            CUR.clear()
            CUR.update(spec, running=True, phase='Starting', started=time.time(), finished=None, returncode=None,
                       log=[], stopped=False, cancel=False, dry_run=DRY_RUN, error=None, pausing=False, paused=False,
                       yielding=False, yielded=False)
            RUN_SPEC['spec'] = spec
        _PREP_WAKE.set()   # something draws now: the subject writer can work ahead
        try:
            launch(spec)
        except Exception as e:  # report it on the page; the queue goes on
            CUR['log'].append(f'ERROR: {e}')
            CUR.update(running=False, finished=time.time(), returncode=-1, error=str(e), phase='')
            failed_before_start(spec, str(e))
        try:
            CUR['retrying'], CUR['retry_ids'] = auto_retry(spec)
        except Exception as e:  # noqa: BLE001  (its tiles keep Retry once: the queue must go on)
            print(f'auto-retry: {e}', flush=True)
        with _QLOCK:
            remember_finished()
            if QUEUE:
                check_failed_run()
        _WAKE.set()


def launch(spec):
    import shutil, subprocess, time
    if spec['kind'] == 'variations' and not DRY_RUN:   # variations.py names its folder by today's date
        end = model_end(spec)
        spec['slug'], spec['batch'] = free_slug(spec['slug'].removesuffix(end) if end else spec['slug'], end)
        CUR['batch'] = spec['batch']
    folder = SPECS / spec['id'] if DRY_RUN else BASE / spec['batch']
    folder.mkdir(parents=True, exist_ok=True)
    if spec['kind'] == 'remix' and spec.get('source') and not DRY_RUN:   # the original as seed.<ext>: Seed tile, Hold S
        original = BASE / spec['source']['batch'] / spec['source']['file']
        if original.is_file() and not seed_file(spec['batch']):
            shutil.copy2(original, folder / f'seed{original.suffix.lower()}')
    say = lambda line: CUR.__setitem__('log', CUR['log'] + [f'{time.strftime("%H:%M:%S")}  {line}'])  # noqa: E731
    if spec['kind'] == 'batch':
        wait_for_subject_writer(spec, say)
        subjects = {}
        for st in spec['styles']:
            have = [s for s in spec['subjects'].get(st, []) if s.strip()][:spec['n']]
            shared = SHARED_SUBJECTS.get(spec.get('share') or '', {}).get(st, [])
            if len(have) < spec['n'] and len(shared) >= spec['n']:   # another model of the same New batch wrote them
                have = shared[:spec['n']]
                say(f'same subjects as the other models of this batch: {style_file(st).get("name", st)}')
            if len(have) < spec['n']:
                if local_only() and not DRY_RUN:
                    comfy_wait(say)
                CUR['phase'] = f'{"The local model" if local_only() else "Codex"} is writing subjects for {style_file(st).get("name", st)}'
                say(CUR['phase'])
                have += text_job('subjects', '--style', st, '--n', str(spec['n'] - len(have)),
                                 '--hint', spec['hints'].get(st, ''), *(['--wild'] if spec.get('experimental') else []))['subjects']
            if CUR.get('cancel'):
                raise RuntimeError('stopped before the first image')
            subjects[st] = have
            for s in have:
                say(f'subject {st}: {s}')
        spec['subjects'] = CUR['subjects'] = subjects
        if spec.get('share'):
            SHARED_SUBJECTS[spec['share']] = subjects
        write_json(folder / 'subjects.json', subjects)
        if spec.get('use_kept'):
            spec['kept_refs'] = take_examples(spec)
            if spec['kept_refs']:
                write_json(folder / '.kept-refs.json', spec['kept_refs'])
                say('examples go along: ' + ', '.join(f'{st} ({len(v)})' for st, v in spec['kept_refs'].items()))
        cmd = [PY, '-I', str(ROOT / 'scripts' / 'batch.py'), '--out', str(folder), '--subjects', str(folder / 'subjects.json'),
               '--styles', ','.join(spec['styles']), '--n', str(spec['n']), '--wildcards', str(spec['wildcards']),
               '--ratio', spec['ratio']]
        if spec.get('kept_refs'):
            cmd += ['--kept-refs', str(folder / '.kept-refs.json')]
        if spec.get('experimental'):
            cmd.append('--experimental')
    elif spec['kind'] == 'finish':   # same subjects, seed (the folder name) and examples as the first run
        cmd = [PY, '-I', str(ROOT / 'scripts' / 'batch.py'), '--out', str(folder), '--subjects', str(folder / 'subjects.json'),
               '--styles', ','.join(spec['all_styles']), '--n', str(spec['n']), '--wildcards', str(spec['wildcards']),
               '--ratio', spec['ratio'], '--only', ','.join(spec['expected'])]
        if (folder / '.kept-refs.json').is_file():
            cmd += ['--kept-refs', str(folder / '.kept-refs.json')]
        if spec.get('experimental'):
            cmd.append('--experimental')
    elif spec['kind'] == 'resume' and not spec.get('jobs'):   # variations cut short: same seed, folder and numbers
        cmd = [PY, '-I', str(ROOT / 'scripts' / 'variations.py'), str(BASE / spec['batch'] / seed_file(spec['batch'])),
               '--style', spec['style'], '--changes', ','.join(spec['changes']), '--out', str(folder),
               '--only', ','.join(spec['expected'])]
        if spec.get('subject'):
            cmd += ['--subject', spec['subject']]
        if spec.get('note'):
            cmd += ['--note', spec['note']]
    elif spec['kind'] in ('remix', 'single', 'retry', 'resume'):
        if spec['kind'] == 'single' and spec.get('use_kept'):
            spec['kept_refs'] = take_examples(spec)
            paths = spec['kept_refs'].get(spec['styles'][0])
            if paths:
                for i, j in enumerate(spec['jobs']):
                    j['ref'], j['kept'] = pick_refs(paths, i), True
                say(f'examples go along ({len(paths)} in all)')
        for j in spec['jobs']:   # FLUX and the laptop models take a size, not words: the shape the prompt opens with
            if j.get('prompt'):
                j.setdefault('ratio', prompt_shape(j['prompt']) or 'wide')
        # a retry has its own file: Resume rebuilds the rest of the first run from .jobs.json (2 Jan 2027)
        jobs_file = folder / ('.retry-jobs.json' if spec['kind'] == 'retry' else '.jobs.json')
        write_json(jobs_file, spec['jobs'])
        cmd = [PY, '-I', str(ROOT / 'scripts' / 'run_list.py'), '--out', str(folder), '--jobs', str(jobs_file)]
    else:  # variations
        src = BASE / spec['source']['batch'] / spec['source']['file']
        cmd = [PY, '-I', str(ROOT / 'scripts' / 'variations.py'), str(src), '--style', spec['style'],
               '--changes', ','.join(spec['changes']), '--slug', spec['slug']]
        if spec.get('subject'):
            cmd += ['--subject', spec['subject']]
        if spec.get('note'):
            cmd += ['--note', spec['note']]
    if DRY_RUN:
        cmd.append('--dry-run')
    elif spec['kind'] in ('finish', 'retry', 'resume') and run_record(spec['batch']):
        # keep the first run's record ("How it was made"); a retry used to overwrite it (fixed 23 Nov 2026)
        if spec['kind'] == 'finish':
            rec = run_record(spec['batch'])
            rec.setdefault('finished_later', []).append(time.strftime('%Y-%m-%d %H:%M'))
            write_json(folder / 'run.json', rec)
    else:
        rec = {k: spec.get(k) for k in ('kind', 'title', 'source', 'styles', 'n', 'subjects', 'hints', 'ratio',
                                         'wildcards', 'experimental', 'style', 'changes', 'subject', 'palette', 'note', 'change', 'keep', 'kept_refs', 'route', 'model', 'extra', 'move', 'combine', 'close', 'shape', 'names')
               if spec.get(k) not in (None, '', [], {})}
        rec.update(started=time.strftime('%Y-%m-%d %H:%M'), by='web app')
        write_json(folder / 'run.json', rec)
        if spec.get('title_by') == 'marc' and spec.get('title') and not DRY_RUN:
            set_title(spec['batch'], spec['title'], 'marc')   # a name Marc typed in New run is his title
    if CUR.get('cancel'):
        raise RuntimeError('stopped before the first image')
    badge = MODELS.get(spec.get('model') or 'codex', {}).get('badge', '')
    CUR['phase'] = ('Making images' + (f' with {badge}' if spec.get('model') not in (None, 'codex') else '')) if not DRY_RUN else 'Dry run: printing the prompts'
    # the route reaches codex_run.py gen through batch.py / run_list.py / variations.py, which pass the environment on
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding='utf-8', errors='replace',
                            env={**os.environ, 'TASTE_ROUTE': spec.get('route') or 'codex',
                                 'TASTE_MODEL': spec.get('model') if spec.get('route') == 'local' else ''})
    PROC['p'] = proc
    for line in proc.stdout:
        CUR['log'] = (CUR['log'] + [line.rstrip()])[-200:]
    CUR.update(running=False, returncode=proc.wait(), finished=time.time(), phase='')
    PROC.clear()
    if spec.get('route') == 'local' and not DRY_RUN and not (QUEUE and QUEUE[0].get('route') == 'local'):
        threading.Thread(target=local_run.free, kwargs={'quiet': True}, daemon=True).start()   # give the memory back
    if not DRY_RUN and run_record(spec['batch']):   # remember the usage limit: a later retry overwrites the log
        logs = [folder / f'{n}.codex.log' for n in spec['expected']]
        if any(p.is_file() and 'usage limit' in p.read_text(encoding='utf-8', errors='replace') for p in logs):
            rec = run_record(spec['batch'])
            rec['limit_hit'] = time.strftime('%Y-%m-%d %H:%M')
            write_json(folder / 'run.json', rec)
    if DRY_RUN:
        remove_tree(folder)
    elif spec['kind'] in ('batch', 'finish'):
        subprocess.run([PY, '-I', str(ROOT / 'scripts' / 'sheet.py'), str(folder)], cwd=ROOT, capture_output=True)
    if not DRY_RUN and spec['kind'] != 'retry' and not title_of(spec['batch']) and spec['batch'] not in NAME_RECENT:
        NAME_RECENT.append(spec['batch'])   # its title is written in the background (the local model)
        NAMER_WAKE.set()


def remember_finished():
    """Keep a short record of the run that just ended (CUR), for GET /api/job."""
    folder = BASE / CUR['batch']
    rec = {**public(CUR), **{k: CUR.get(k) for k in ('started', 'finished', 'stopped', 'paused', 'yielded', 'dry_run', 'error', 'returncode')},
           'made': [] if CUR.get('dry_run') else [n for n in CUR['expected'] if (folder / f'{n}.png').exists()],
           'blocked': [] if CUR.get('dry_run') else blocked_names(CUR['batch'], CUR['expected']),
           'retrying': CUR.get('retrying') or [], 'retry_ids': CUR.get('retry_ids') or [],   # tried again by itself (auto_retry)
           'exists': is_batch(CUR['batch']), 'log': CUR['log'][-80:]}
    RECENT.append(rec)
    del RECENT[:-5]


def stop_current():
    """Stop the running run: the app's own, or one started from chat (its pid is in .progress.json).
    Ends the whole process tree, so the codex exec of the current image stops too."""
    import subprocess
    pid = None
    if CUR.get('running'):
        CUR['cancel'] = True
        CUR['stopped'] = True
        pid = PROC['p'].pid if PROC.get('p') else None
        if pid is None:
            return  # still writing subjects: launch() sees cancel before the first image
    else:
        run = chat_run()
        if not (run and run.get('running') and run.get('pid')):
            raise ApiError(409, 'nothing is running')
        pid = run['pid']
    subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True)
    # The killed run can't write its last line: do it for it, so the next queued run starts at once.
    import time
    with LOCK:
        d = read_json(BASE / '.progress.json', None)
        if isinstance(d, dict) and d.get('pid') == pid and d.get('finished') is None:
            d.update(finished=time.time(), current=None, log=(d.get('log') or []) + [f'{time.strftime("%H:%M:%S")}  STOPPED from the web app'])
            write_json(BASE / '.progress.json', d)


# -- Pause (26 Nov 2026): the image being made finishes, then the run stops and what it has left waits at the
# top of the queue, which holds until Resume (POST /api/queue/resume). "Pause now" (a second click) stops at once:
# the image being made is made again on Resume. Nothing made is lost, nothing is paid for twice.
_PLOCK = threading.Lock()


def lift_hold():
    if HOLD.get('paused'):   # only its own pause: a second server (a dry-run copy) shares the file
        PAUSE_FILE.unlink(missing_ok=True)
    HOLD.clear()


def hold_paused():
    import time
    HOLD.clear()
    HOLD.update(reason='Paused', since=time.time(), auto=False, paused=True)
    write_json(PAUSE_FILE, {'since': HOLD['since']})


def _pause_count():
    """Images the current run has finished (made or failed): one more = the image being made is done."""
    folder = BASE / (CUR.get('batch') or '')
    made = sum((folder / f'{n}.png').exists() for n in CUR.get('expected') or [])
    prog = chat_run() or {}
    return made + (len(prog.get('failed') or []) if prog.get('batch') == CUR.get('batch') else 0)


def pause_current(now=False, yields=False):
    """Pause the app's run. yields=True: Run now made way (the queue is not held; the rest goes on after)."""
    if not CUR.get('running'):
        raise ApiError(409, 'nothing the app started is running')
    run_id = CUR.get('id')
    with _QLOCK:
        first = not CUR.get('pausing')
        CUR['pausing'] = True
        if yields:
            CUR['yielding'] = True
        else:                     # a Pause by hand, even while making way: the queue holds after all
            CUR['yielding'] = False
            hold_paused()         # nothing else starts meanwhile
    if now or DRY_RUN:            # a dry run makes no files to wait for
        finish_pause(run_id, cut=True)
    elif first:
        threading.Thread(target=_pause_watch, args=(run_id, _pause_count()), daemon=True).start()


def _image_logged(since):
    """The image being made when Pause was pressed is written down too: Codex saves the PNG a few seconds before
    its runs.csv row (style, prompt), and a run stopped in between left a picture with "no style" and Keep greyed
    out (20 Dec 2026). The row is in once progress.py has no image in hand, or began the next one after `since`."""
    prog = chat_run() or {}
    if prog.get('batch') != CUR.get('batch') or not prog.get('running'):
        return True
    cur = prog.get('current')
    return not cur or (cur.get('since') or 0) > since


def _pause_watch(run_id, base):
    import time
    since = time.time()
    while CUR.get('id') == run_id and CUR.get('running') and not CUR.get('paused'):
        if _pause_count() > base and _image_logged(since):
            return finish_pause(run_id, cut=True)
        time.sleep(1)
    finish_pause(run_id, cut=False)   # it ended by itself: nothing to queue again


def finish_pause(run_id, cut):
    import time
    with _PLOCK:
        if CUR.get('id') != run_id or CUR.get('paused') or not CUR.get('pausing'):
            return
        CUR['paused'] = True
        CUR['yielded'] = yielding = bool(CUR.get('yielding'))   # read now: with no hold, the next run may take CUR over
    import subprocess
    spec = RUN_SPEC.get('spec') or {}
    proc = PROC.get('p')
    killed = cut and bool(CUR.get('running'))
    failed = set()
    if killed:   # only the app's own run: never stop_current(), which falls back to a run from chat
        CUR['cancel'] = CUR['stopped'] = True
        if proc:
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True)
            with LOCK:   # as stop_current: the killed run can't write its last line, so Resume needn't wait 45 s
                d = read_json(BASE / '.progress.json', None)
                if isinstance(d, dict) and d.get('pid') == proc.pid and d.get('finished') is None:
                    d.update(finished=time.time(), current=None, log=(d.get('log') or []) + [f'{time.strftime("%H:%M:%S")}  PAUSED from the web app'])
                    write_json(BASE / '.progress.json', d)
        if not DRY_RUN:   # before the next run (no hold after Run now) rewrites the progress file
            prog = chat_run() or {}
            failed = set(prog.get('failed') or []) if prog.get('batch') == spec.get('batch') else set()
        for _ in range(300):          # until launch() has seen the process end (or the next run took CUR over)
            if not CUR.get('running') or CUR.get('id') != run_id:
                break
            time.sleep(0.1)
    rest = None
    started = bool(proc)
    if killed and spec.get('id') == run_id:   # a run that ended by itself has nothing to queue again
        folder = BASE / (spec.get('batch') or '')
        log_unlogged(spec)
        names = [n for n in spec.get('expected') or [] if not (folder / f'{n}.png').exists() and n not in failed]
        if names:
            rest = rest_of(spec, names, started)
    with _QLOCK:
        if rest:
            rest.update(id=f'{int(time.time() * 1000)}', created=time.time(), rest=True,
                        total=spec.get('total') or len(spec.get('expected') or []))
            rest.pop('now', None)
            at = 0                    # right after the runs Run now put on top (they go first, also through a Pause)
            while at < len(QUEUE) and QUEUE[at].get('now'):
                at += 1
            QUEUE.insert(at, rest)
            save_queue()
        if yielding:
            pass                      # Run now: the queue goes on, the rest after the new run
        elif QUEUE:
            hold_paused()
        else:
            lift_hold()               # nothing left anywhere: nothing to pause
        if CUR.get('id') == run_id:
            CUR['pausing'] = CUR['yielding'] = False
    _WAKE.set()


def log_unlogged(spec):
    """A run stopped between Codex saving a PNG and writing its runs.csv row (Pause now) leaves a picture with no
    style: write the row for it, style from the run's own spec, so it rates and keeps like the others (20 Dec 2026)."""
    batch = spec.get('batch') or ''
    if DRY_RUN or not batch or not rate.RUNS.exists():
        return
    folder, rows = BASE / batch, batch_runs(batch)
    jobs = {j.get('name'): j for j in spec.get('jobs') or []}
    styles = spec.get('all_styles') or spec.get('styles') or []
    for n in spec.get('expected') or []:
        if n in rows or not (folder / f'{n}.png').exists():
            continue
        job = jobs.get(n) or {}
        write_missing_row(batch, n, job.get('style') or style_from_name(n, styles), job, spec.get('route') or 'codex')


def style_from_name(name, styles):
    """A batch image is named <style>-<number>: the style it was made in, or '' if none of `styles` fits."""
    return next((st for st in sorted(styles, key=len, reverse=True)
                 if name.startswith(st + '-') and name[len(st) + 1:].isdigit()), '')


def write_missing_row(batch, n, style, job=None, route='codex'):
    """Append the runs.csv row a made picture lacks. The prompt and session come back from Codex's own session
    log when its .codex.log names it, so Remix and Similar work on the picture like on any other."""
    job, folder = job or {}, BASE / batch
    try:
        from PIL import Image
        w, h = Image.open(folder / f'{n}.png').size
    except Exception:
        w = h = ''
    import codex_run
    prompt, sid = job.get('prompt') or '', ''
    try:
        m = re.search(r'(?:generated_images\\+|session id: )([0-9a-f-]{36})', (folder / f'{n}.codex.log').read_text(encoding='utf-8', errors='replace'))
        sid = m.group(1) if m else ''
        log = next((codex_run.CODEX / 'sessions').rglob(f'rollout-*{sid}.jsonl'), None) if sid else None
        if log and not prompt:
            def texts(x):
                if isinstance(x, str):
                    yield x
                elif isinstance(x, (list, dict)):
                    for v in (x.values() if isinstance(x, dict) else x):
                        yield from texts(v)
            for line in open(log, encoding='utf-8'):
                if 'Image prompt: ' in line:
                    m = next((m for t in texts(json.loads(line)) for m in [re.search(r'Image prompt: (.*?)\nWhen it is done', t, re.S)] if m), None)
                    if m:
                        prompt = m.group(1).strip()
                        break
    except (OSError, ValueError):
        pass
    now = time.localtime(os.path.getmtime(folder / f'{n}.png'))   # when the picture was made, not now
    row = {'date': time.strftime('%Y-%m-%d', now), 'time': time.strftime('%H:%M', now), 'batch': batch, 'name': n,
           'mode': job.get('mode') or 'test', 'style': style, 'change': job.get('change') or '', 'seed': job.get('seed') or '', 'ok': 'yes',
           'width': w, 'height': h, 'session': sid, 'prompt': prompt, 'route': route}
    with open(rate.RUNS, 'a', encoding='utf-8', newline='') as fh:   # rate.RUNS: the e2e check's fake copy too
        csv.writer(fh).writerow([row.get(k, '') for k in codex_run.HEADER])


def heal_unlogged(batch, runs, mtimes):
    """A picture of a batch run from the app with no runs.csv row showed "no style" with Keep greyed out. Seen
    twice: a run paused mid-image (20 Dec 2026), and a hand edit of runs.csv that saved over a row just written
    (21 Dec 2026). Opening the batch writes the row back, style from run.json. Pictures under 16 minutes old are
    left alone: Codex may still be about to write the row itself (its own timeout is 15 minutes)."""
    rec = run_record(batch) or {}
    styles = rec.get('styles') or ([rec['style']] if rec.get('style') else [])
    if not styles or not rate.RUNS.exists():
        return False
    planned, old = set(planned_names(rec)), time.time() - 16 * 60
    wrote = False
    for n, mt in mtimes.items():
        if n in runs or n not in planned or mt > old:
            continue
        style = style_from_name(n, styles) or (styles[0] if len(styles) == 1 else '')
        if style:
            write_missing_row(batch, n, style, route=rec.get('route') or 'codex')
            wrote = True
    return wrote


def rest_of(spec, names, started):
    """The spec that makes {names}, the images a paused run had left, in the same folder and with the same prompts."""
    keep = {k: v for k, v in spec.items() if k not in ('id', 'created')}
    if DRY_RUN or not started:        # paused before the first image: the same run again
        return keep
    kind = spec['kind']
    if spec.get('jobs') is not None:  # remix, single, retry, resume: one job per image
        jobs = [j for j in spec['jobs'] if j['name'] in names]
        return {**keep, 'kind': 'retry' if kind == 'retry' else 'resume', 'jobs': jobs, 'n': len(jobs), 'expected': names}
    if kind in ('batch', 'finish'):
        if not (BASE / spec['batch'] / 'subjects.json').is_file():
            return None
        alls = spec.get('all_styles') or spec['styles']
        styles = [st for st in alls if any(n.startswith(st + '-') and n[len(st) + 1:].isdigit() for n in names)]
        return {**keep, 'kind': 'finish', 'all_styles': alls, 'styles': styles or alls, 'expected': names}
    if not seed_file(spec['batch']):  # variations: resume needs the seed copied into the folder
        return None
    return {**keep, 'kind': 'resume', 'n': len(names), 'expected': names}


def chat_run():
    """A run's live progress: scripts/progress.py writes generated/codex/.progress.json as it goes (batch.py,
    variations.py, run_list.py, a lone codex_run.py). No heartbeat for 45 s = the run was stopped."""
    import time
    try:
        d = read_json(BASE / '.progress.json', None)
    except OSError:  # being replaced right now: next poll
        return None
    if not isinstance(d, dict) or not d.get('batch') or not isinstance(d.get('expected'), list):
        return None
    alive = d.get('finished') is None and time.time() - d.get('updated', 0) < 45
    return {**d, 'running': alive, 'finished': d.get('finished') or (None if alive else d.get('updated')),
            'stopped': not alive and d.get('finished') is None, 'from_chat': True, 'dry_run': False}


def job_state():
    """What is running (or ran last), what is queued. The app's own run wins over the progress file unless
    a run from chat started after it."""
    with _QLOCK:
        cur = {k: v for k, v in CUR.items()}
        queue = [public(s) for s in QUEUE]
        hold = dict(HOLD) if HOLD and QUEUE else None
    return {**_job_state(cur, queue), 'hold': hold}


def _job_state(cur, queue):
    prog = chat_run()
    # a live run from chat, or one that started after the app's run ended, takes over once the app's run is done
    if cur and (cur['running'] or not (prog and (prog['running'] or prog['started'] > (cur['finished'] or 0)))):
        run = {**public(cur), **{k: cur.get(k) for k in ('running', 'phase', 'started', 'finished', 'returncode',
                                                         'stopped', 'pausing', 'paused', 'yielding', 'yielded', 'dry_run', 'error', 'log', 'subjects', 'now', 'rest', 'total')},
               'failed': [], 'current': None, 'from_chat': False}
        if prog and prog['batch'] == cur['batch'] and prog['started'] >= cur['started'] - 1:
            run.update(expected=prog['expected'], failed=prog['failed'], current=prog['current'],
                       log=[line for line in cur['log'] if 'subject' in line or 'Codex' in line] + prog['log'])
            if not cur['running'] and prog['running']:  # the process tree is gone; the file just hasn't caught up
                run['current'] = None
    elif prog:
        run = {**prog, 'title': prog.get('kind', 'run'), 'phase': 'Making images' if prog['running'] else ''}
    else:
        return {'running': False, 'queue': queue, 'recent': list(RECENT), 'suggest': suggestions()}
    folder = BASE / run['batch']
    made = [n for n in run['expected'] if (folder / f'{n}.png').exists()]
    blocked = [] if run['running'] or run.get('dry_run') else blocked_names(run['batch'], run['expected'])
    return {**run, 'exists': is_batch(run['batch']), 'made': made, 'blocked': blocked, 'queue': queue, 'recent': list(RECENT),
            'suggest': suggestions()}


# -- run specs: what each kind of run needs, checked before it joins the queue

KEEPABLE = ('subject', 'palette', 'composition', 'light', 'medium')


def spec_batch(body, preview=False):
    """{styles: [..], n: 1-24, subjects: {style: [..]}, hints: {style: '..'}, ratio, wildcards: 0|1, name}"""
    styles = list(dict.fromkeys(s for s in body.get('styles') or [] if isinstance(s, str)))
    if not styles:
        raise ApiError(400, 'pick at least one style')
    info = {s: style_file(s) for s in styles}
    n = int(body.get('n') or 4)
    if not 1 <= n <= 24:
        raise ApiError(400, 'images per style: 1 to 24')
    ratio = body.get('ratio') or 'mixed'
    if ratio not in RATIO_CHOICES:
        raise ApiError(400, 'ratio: mixed, wide, portrait, square or teams')
    experimental = bool(body.get('experimental'))
    wildcards = 1 if body.get('wildcards') and n > 1 and not experimental else 0
    subjects = {s: [clean(x) for x in (body.get('subjects') or {}).get(s, []) if clean(x)][:n] for s in styles}
    hints = {s: clean((body.get('hints') or {}).get(s), 200) for s in styles}
    placeholders = set()
    if preview:   # never call Codex for a preview: fill with the style's own example subjects
        for s in styles:
            pool = info[s].get('subjects') or ['a scene that suits the style']
            for i in range(len(subjects[s]), n):
                subjects[s].append(pool[i % len(pool)])
                placeholders.add(f'{s}-{i + 1}')
    names = [info[s].get('name', s) for s in styles]
    title = clean(body.get('name'), 60) or (', '.join(names[:3]) + (f' +{len(names) - 3}' if len(names) > 3 else ''))
    if experimental and not clean(body.get('name'), 60):
        title = 'Experimental: ' + title
    _, batch = free_slug(clean(body.get('name'), 60) or ('exp-' if experimental else '') + '-'.join(styles[:2]), flux_end(body))
    return {'kind': 'batch', 'title': title, 'batch': batch, 'styles': styles, 'n': n, 'ratio': ratio,
            'use_kept': bool(body.get('use_kept')), 'wildcards': wildcards, 'experimental': experimental, 'subjects': subjects, 'hints': hints, 'placeholders': placeholders,
            'title_by': 'marc' if clean(body.get('name'), 60) else '',
            'expected': [f'{s}-{i + 1}' for s in styles for i in range(n)]}


# -- Remix (merged with Variations, 25 Nov 2026): one dialog, one server path. The page sends what changes, how close
# the result stays and how many; the server turns that into per-image jobs for run_list.py with template prompts
# (scripts/variations.py's wording), so nothing is spent on a Codex text call before Make.

# The dialog offers two changes since 1 Jan 2027: Scene (subject) and Framing (composition); palette and light moved to
# Adjust, and are still understood here for older requests.
REMIX_AXES = ('palette', 'subject', 'light', 'composition')   # the order they are shared out in
REMIX_WORDS = {'subject': 'scene', 'composition': 'framing'}   # what the page calls them
REMIX_SPREAD = ['subject', 'composition']                     # nothing picked, no text: in turn
# Three levels that differ in what the model gets (1 Jan 2027). Close: the picture, changed where asked. Loose: no
# picture, the same prompt drawn again. Wild: no picture, and every image takes a bold turn of its own.
REMIX_CLOSE = ('close', 'loose', 'wild')
REMIX_COMPOSITIONS = ['a wider view with much more empty space around the subject',
                      'a closer view, the subject large and placed off-centre',
                      'a low horizon, most of the frame given to sky or ceiling',
                      'a high viewpoint looking down on the scene']   # the same four as scripts/variations.py
REMIX_LIGHT = 'the light: its direction, quality and time of day'
REMIX_BALANCED = 'The reference is a starting point, not a template: it may move away from it where the change asks.'
# A shape picked in Remix (1 Jan 2027), when the picture goes along. "Keep the seed" starts it: midjourney.py leaves those out.
REMIX_RESHAPE = "Keep the seed's scene whole in this new shape: carry it on at the edges, with nothing stretched and no borders."
REMIX_TURN = 'One bold turn in this image, taken all the way, with the scene and the style still recognisable: '   # midjourney.py and publish.py read it
REMIX_TURNS = {   # no full stop inside: the sentence ends where the turn ends
    'angle': 'an extreme viewpoint nobody expects, such as straight down from high above, from the ground looking up, or from inside the scene looking out',
    'scale': 'impossible scale, where one ordinary thing in the scene is enormous or tiny against everything else',
    'material': 'everything in the scene is built by hand from one other material, such as paper, clay, thread or glass',
    'surreal': 'one impossible thing happens in the scene, shown as if it were perfectly normal',
    'moment': 'the scene at a moment nobody expects, such as flooded, overgrown, frozen over or long abandoned',
    'pattern': 'the scene repeats and folds into a pattern that fills the whole frame',
}


# Moves (21 Dec 2026): reusable visual operations from the AI art atlas, a second dial next to the style. A move
# adds one sentence to every Remix image. Order: the three Marc liked first. The chip thumbnails are his own move
# images (generated/codex/*-moves/<key>-<style>.png, local only); without one the chip shows its name only.
REMIX_MOVES = {
    'inverted': ('Impossible physics', 'Bend physics: part of the world hangs upside down, floats or folds over itself '
                 '(a city hanging from the sky, floating islands), shown as if it were perfectly normal'),
    'ordered': ('Ordered view', 'Show it as an ordered view: an isometric cutaway or cross-section where every room or '
                'part is visible at once, neatly arranged'),
    'vintage': ('Fake photography', 'Make it look like a found photograph: a faded 1970s film slide with soft grain, '
                'shifted colours and worn edges, as if from an old archive'),
    # 31 Dec 2026, from the atlas's movements, all kept realistic: an idea such as "human in the loop" is turned into
    # something the picture can show.
    'latent': ('Latent-space motion', 'Show motion between two states: the main subject flows into something else across '
               'the frame, every in-between stage visible in one continuous movement, with realistic light and materials'),
    'photoreal': ('Photorealism', 'Make it photorealistic: a sharp modern photograph of a real place, with true materials, '
                  'natural light and small believable flaws, and nothing that looks drawn or rendered'),
    'medium': ('Model as medium', 'Let the model show how it sees: one ordinary thing is read as another (a crumpled cloth '
               'seen as a stormy sea), convincing at first glance and clearly both things at once, in realistic light'),
    'synth': ('Synthography', 'Make it a photograph of a moment that never happened: a candid documentary picture with lens '
              'blur, grain and honest light, and one quiet detail that no camera could have caught'),
    'neosurreal': ('Neo-surrealism', 'Make it a dream that looks real: one calm contradiction with its own logic (a sofa in '
                   'the jungle), shown precisely and realistically, and never explained'),
    'loop': ('Human in the loop', 'Show the human hand in the making: the scene is half finished on a real work table, with '
             'pencil lines, corrections and rejected versions left beside the chosen one, photographed as it lies'),
    'counter': ('The counter-current', 'Go against polish: keep one strict limit (two colours, one object or a single light), '
                'few things, plain honest materials, and handwork or a mended flaw left visible'),
    'liminal': ('Liminal', 'Make it liminal: an empty, quiet, slightly uncanny place meant for people, with nobody '
                'there, still light and an eerie nostalgia'),
    # One break only, small and unexplained: a second one, or a loud one, reads as chaos instead of a story.
    'dissonant': ('Dissonant figure', 'Add a dissonant figure: the whole scene shares one clear rhythm and one single '
                  'figure or object quietly breaks it (everyone runs and one person stands still, every window is dark '
                  'and one is lit), small in the frame, believable and left unexplained'),
}


def remix_moves():
    """The moves for the Remix dialog, with Marc's own example image of each when there is one. Free."""
    out = []
    for key, (name, sentence) in REMIX_MOVES.items():
        hits = sorted(BASE.glob(f'*-moves/{key}-*.png'))
        out.append({'key': key, 'name': name, 'sentence': sentence,
                    'thumb': {'batch': hits[-1].parent.name, 'file': hits[-1].name} if hits else None})
    return {'moves': out}


def remix_hex(colours):
    return [str(c).lower() for c in colours or [] if re.fullmatch(r'#[0-9a-fA-F]{6}', str(c))][:PALETTE_MAX]


def seedless(prompt):
    """A prompt from a seeded run, for a run that sends no image: without the sentences that point at the seed
    (23 Dec 2026). The change each one asked for stays."""
    p = re.sub(r'Keep the seed as it is, except for what is asked below\.\s*', '', prompt)
    p = re.sub(r'(?:Keep (?:everything else|the [a-z, ]+?) of the seed(?: as it is)?|Same kind of scene as the seed); change only ',
               'Change: ', p)
    p = p.replace(REMIX_RESHAPE, '').replace('Keep the seed as it is, except for its shape.', '')
    p = p.replace(', the same shape as the seed', '').replace(' (dawn if the seed is dark, dusk if it is bright)', '')
    return p.replace(REMIX_BALANCED, '').replace('  ', ' ').strip()


def first_scene(src):
    """The subject of the picture a chain of seeded remixes started from: the newest subject change, else the first
    prompt that describes a scene. '' if none is on record."""
    batch, name, seen = src.parent.name, src.stem, set()
    while (batch, name) not in seen:
        seen.add((batch, name))
        prompt = batch_runs(batch).get(name, {}).get('prompt') or ''
        m = re.search(r'the subject to: (.+?)\.(?:\s|$)', prompt) or re.search(r'Subject:\s*(.+?)\.+(?:\s|$)', prompt)
        if m:
            return m.group(1)
        up = source_of(batch)
        if not up:
            break
        batch, name = str(up.get('batch', '')), Path(str(up.get('file', ''))).stem
    return ''


def before_repair(prompt, src):
    """(prompt, image) to start from when no picture is sent: a repaired image's own prompt only says what to repair,
    so go back to the image it was made from (31 Dec 2026)."""
    seen = set()
    while BODY_FIX.split('{}')[0] in prompt and src not in seen:
        seen.add(src)
        up = source_of(src.parent.name)
        if not up:
            return '', src
        src = BASE / str(up.get('batch', '')) / str(up.get('file', ''))
        prompt = clean(batch_runs(src.parent.name).get(src.stem, {}).get('prompt'), 4000)
    return prompt, src


def with_scene(prompt, src):
    """seedless(), for a remix or redo that sends no image. A seeded run's prompt has no scene of its own (the
    picture carried it), so the scene it started from goes back in (23 Dec 2026)."""
    prompt, src = before_repair(prompt, src)
    out = seedless(prompt)
    if 'Subject:' in prompt or not re.search(r'of the seed|as the seed|Keep the seed', prompt):
        return out
    scene = first_scene(src)
    if not scene:
        return out
    at = re.match(r'(?:(?:Wide|Portrait|Square)[^.]*\.\s*)?', out).end()   # after the shape sentence
    return f'{out[:at]}Subject: {scene}. {out[at:]}'


def prompt_shape(prompt):
    """The shape a prompt opens with: wide, teams, portrait or square; '' when it names none."""
    m = SHAPE_LINE.match(prompt or '')
    return '' if not m else 'teams' if prompt.startswith(TEAMS) else {'Wide 16:9': 'wide', 'Square 1:1': 'square'}.get(m.group(1), 'portrait')


def with_shape(prompt, shape):
    """The prompt, opening with this shape in place of its own."""
    return f'{RATIOS[shape]} {SHAPE_LINE.sub("", prompt, count=1)}'.strip()


def remix_levels(body):
    """How close, as a list in the window's order: body.close is one level or several ('balanced', before 1 Jan 2027, is
    Close now)."""
    asked = body.get('close')
    asked = asked if isinstance(asked, list) else [asked]
    return [c for c in REMIX_CLOSE if c in asked] or ['close']


def remix_plan(body, src, model=None):
    """(jobs, kinds, meta) of a Remix, see remix_plan_one. Several levels (1 Jan 2027): n images of each, in one batch;
    the level is in the image names, the kinds' keys ('wild:scale') and meta['close'] (a list only then)."""
    levels = remix_levels(body)
    if len(levels) == 1:
        return remix_plan_one({**body, 'close': levels[0]}, src, model)
    jobs, kinds, meta = [], [], {}
    sent = {k: v for k, v in (body.get('prompts') or {}).items() if isinstance(k, str)}
    for c in levels:
        mine = {k[len(c) + 1:]: v for k, v in sent.items() if k.startswith(f'{c}:')}
        js, ks, m = remix_plan_one({**body, 'close': c, 'prompts': mine}, src, model)
        for j in js:
            jobs.append({**j, 'name': f'{len(jobs) + 1}-{c}-{j["name"].split("-", 1)[1]}'})
        kinds += [{**k, 'key': f'{c}:{k["key"]}'} for k in ks]
        meta = {**m, 'ref': m['ref'] or meta.get('ref', False), 'base': meta.get('base') or m['base'], 'turns': m['turns'] or meta.get('turns', [])}
    return jobs, kinds, {**meta, 'close': levels}


def remix_plan_one(body, src, model=None):
    """What a Remix makes at one level: (jobs, kinds, meta). jobs go to run_list.py as they are; kinds say which images share a
    prompt (key, title), so the page can write one prompt per kind. body: {changes, palette, combine, extra, close, n,
    prompts: {kind key: prompt}, prompt (the original's, when none is on record), turns (Wild: the bold turns in the
    order a plan gave them, so edited prompts land on the same images)}."""
    import random
    row = batch_runs(src.parent.name).get(src.stem, {})
    style = row.get('style') or ''
    if not style and re.fullmatch(r'[\w-]+', str(body.get('style') or '')) and (ROOT / 'taste' / 'styles' / f'{body["style"]}.json').is_file():
        style = body['style']
    info = style_file(style) if style else {}
    notes = (read_json(ROOT / 'taste' / 'taste.json', {}).get('styles', {}).get(style, {}) or {}).get('prompt', '') if style else ''
    changes = [a for a in REMIX_AXES if a in (body.get('changes') or [])]
    pal = remix_hex(body.get('palette'))
    extra = clean(body.get('extra'), 400)
    move = body.get('move') if body.get('move') in REMIX_MOVES else ''
    combine = 'together' if body.get('combine') == 'together' else 'separate'
    close = body['close']
    shape = body.get('shape') if body.get('shape') in RATIOS else ''   # '': the original's own
    n = int(body.get('n') or 3)
    if not 1 <= n <= 12:
        raise ApiError(400, 'how many: 1 to 12')
    only_shape = bool(shape) and not (changes or extra or move) and close != 'wild'   # the same picture in another shape
    if not changes and not extra and not move and not shape and close != 'wild':   # Wild with nothing picked: the turn is the change
        kinds = [[a] for a in REMIX_SPREAD]
    elif not changes:
        kinds = [[]]
    elif combine == 'together' and len(changes) > 1:
        kinds = [changes]
    else:
        kinds = [[a] for a in changes]
    # Does the original go along? Close sends it; Loose and Wild never do; Z-Image can't take an image.
    ref = '' if close in ('loose', 'wild') or model == 'zimage' else str(src)
    base = clean(row.get('prompt') or body.get('prompt'), 4000)
    if not ref:
        base = with_scene(base, src)
    if not ref and not base:
        raise ApiError(400, 'this image has no prompt on record: write one first')
    own = image_shape(src)
    if base and (shape or not ref):   # the picture's shape now, not the one an older prompt asked for
        base = with_shape(base, shape or own) if shape or prompt_shape(base) != own else base
    turns = []
    if close == 'wild':
        base = re.sub(re.escape(REMIX_TURN) + r'[^.]*\.\s*', '', base).strip()   # Wild of a Wild image: one turn, not two
        turns = [t for t in body.get('turns') or [] if t in REMIX_TURNS] or random.sample(list(REMIX_TURNS), len(REMIX_TURNS))
    it = 'the seed' if ref else 'the original prompt'
    subjects = list(info.get('subjects') or []) or ['a different subject that suits the same kind of scene (your choice)']
    random.shuffle(subjects)
    comps = random.sample(REMIX_COMPOSITIONS, len(REMIX_COMPOSITIONS))
    pals = [p for p in info.get('palettes') or [] if isinstance(p, list) and len(p) >= 3]
    count = {}

    def clause(a):
        i = count[a] = count.get(a, -1) + 1
        if a == 'palette':
            use = pal or (remix_hex(pals[i % len(pals)])[:5] if pals else [])
            return ('the colour palette to these colours, dark to light: ' + ', '.join(use)) if use \
                else f'the colour palette to a different one that suits {"the style notes" if notes else "the picture"}'
        if a == 'subject':
            return f'the subject to: {subjects[i % len(subjects)].rstrip(".")}'
        if a == 'light':
            return REMIX_LIGHT
        return f'the composition to {comps[i % len(comps)]}'

    asked = '; '.join(x.rstrip('.') for x in (REMIX_MOVES[move][1] if move else '', extra) if x)
    must = (f' In every image{", and above the style notes" if notes else ""}: {asked}.') if asked else ''
    tail = REMIX_BALANCED if ref else ''   # only when a reference goes along
    prompts = {k: clean(v, 4000) for k, v in (body.get('prompts') or {}).items() if isinstance(k, str) and clean(v, 4000)}
    jobs, kind_info = [], {}
    for i in range(n):
        axes = kinds[i % len(kinds)]
        turn = turns[i % len(turns)] if turns else ''
        key = '+'.join([*axes, turn] if turn else axes) or ('shape' if only_shape else move if move and not extra else 'text')
        cl = [clause(a) for a in axes]
        wish = '; '.join(x for x in (' and '.join(cl), asked, REMIX_TURNS[turn] if turn else '') if x) or (f'{shape} shape' if only_shape else 'a new take on it')
        if key in prompts:
            prompt = with_shape(prompts[key], shape) if shape else prompts[key]
        else:
            what = ((f'Change {" and ".join(cl)}. ' if cl else '') + f'{REMIX_TURN}{REMIX_TURNS[turn]}.') if turn \
                else f'Keep everything else of {it} as it is; change only {" and ".join(cl)}.' if cl \
                else f'Keep {it} as it is, except for its shape.' if only_shape \
                else f'Keep {it} as it is, except for what is asked below.'
            prompt = ((f'{base} ' if not ref else f'{RATIOS[shape]} {REMIX_RESHAPE} ' if shape else seed_shape(src)) + what + must
                      + (f' {tail}' if tail else '')
                      + (f' Style notes (follow them where the change leaves room): {notes}' if notes else ''))
        name = f'{i + 1}-{key.replace("+", "-")}'
        jobs.append({'name': name, 'prompt': prompt, 'style': style, 'mode': 'remix', 'change': f'remix: {wish}'[:400], 'ref': ref,
                     'ratio': shape or own})
        kind_info.setdefault(key, {'key': key, 'level': close, 'axes': axes, 'change': wish, 'prompt': prompt, 'images': 0})['images'] += 1
    meta = {'style': style, 'style_name': info.get('name', style), 'changes': changes, 'palette': pal, 'extra': extra,
            'move': move, 'combine': combine, 'close': close, 'shape': shape, 'ref': bool(ref), 'base': base, 'turns': turns}
    return jobs, list(kind_info.values()), meta


def image_shape(src):
    """The shape of an image, by its pixels: wide, portrait or square. A Teams image is known by its prompt."""
    if str(batch_runs(src.parent.name).get(src.stem, {}).get('prompt') or '').startswith(TEAMS):
        return 'teams'
    try:
        from PIL import Image
        with Image.open(src) as im:
            w, h = im.size
    except Exception:
        w, h = 16, 9
    r = w / h if h else 1.78
    return 'wide' if r >= 1.3 else 'portrait' if r <= 0.9 else 'square'


def seed_shape(src):
    """The ratio line for a remix that sends the seed: the seed's own shape, so a portrait stays a portrait
    (before 20 Dec 2026 every seeded remix asked for wide 16:9). A Teams image stays a Teams image."""
    return {'teams': RATIOS['teams'] + ' ', 'wide': 'Wide 16:9 desktop wallpaper. ', 'portrait': 'Portrait 4:5 image, the same shape as the seed. ',
            'square': 'Square 1:1 image, the same shape as the seed. '}[image_shape(src)]


def sent_picture(url):
    """The picture in a data URL, read by Pillow (RGB)."""
    import base64, io
    from PIL import Image
    head, _, data = str(url or '').partition(',')
    if not head.startswith('data:image/') or ';base64' not in head:
        raise ApiError(400, 'pictures only')
    try:
        return Image.open(io.BytesIO(base64.b64decode(data, validate=True))).convert('RGB')
    except Exception:
        raise ApiError(400, 'the picture could not be read')


def save_adjusted(body):
    """A finished picture changed with Adjust's sliders (31 Dec 2026): {batch, file, image: data URL, settings}. The page
    draws it at full size; here it becomes a new image in a batch of its own (lineage() reads one source per batch), with
    the original's style and prompt, no mark, and route 'own': no model made it and it costs nothing. The original is
    only read. Returns {batch, file, name}."""
    src = source_image(str(body.get('batch', '')), str(body.get('file', '')))
    im = sent_picture(body.get('image'))
    settings = body.get('settings')
    if not isinstance(settings, dict) or len(json.dumps(settings)) > 2000:
        raise ApiError(400, 'bad settings')
    row, name = batch_runs(src.parent.name).get(src.stem, {}), 'adjusted-1'
    with _QLOCK:
        _, batch = free_slug(src.stem, '-adjusted')
        folder = BASE / batch
        folder.mkdir(parents=True)
    try:
        write_json(folder / 'run.json', {'kind': 'adjust', 'title': f'Adjusted {src.stem}', 'source': {'batch': src.parent.name, 'file': src.name},
                                         'styles': [row['style']] if row.get('style') else [], 'n': 1, 'route': 'own', 'settings': settings,
                                         'started': time.strftime('%Y-%m-%d %H:%M'), 'by': 'web app'})
        im.save(folder / f'{name}.png')
        with LOCK:
            write_missing_row(batch, name, row.get('style', ''), {'mode': 'adjusted', 'prompt': row.get('prompt', ''), 'seed': src.name}, route='own')
    except OSError:
        remove_tree(folder)
        raise ApiError(503, 'the image could not be written: try again in a moment')
    _lineage['key'] = None   # its folder may have been seen before run.json was in it
    return {'batch': batch, 'file': f'{name}.png', 'name': name}


def save_picture(body):
    """A picture of Marc's own, so Remix can open on it (20 Dec 2026): {image: data URL} (choose, drop, paste) or
    {style, ref: 'ref-N.jpg'} (a picture a style started from). Saved again with Pillow (max 1600 px) as
    generated/codex/<today>-my-pictures/picture-N.png, a batch like any other. Returns {batch, file, style}."""
    import datetime, io
    from PIL import Image
    style = str(body.get('style') or '')
    if body.get('ref'):
        ref = str(body['ref'])
        if not re.fullmatch(r'[\w-]+', style) or not re.fullmatch(r'ref-\d+\.jpg', ref) or not (REFS / style / ref).is_file():
            raise ApiError(404, 'no such reference picture')
        im = Image.open(REFS / style / ref).convert('RGB')
    else:
        style = style if re.fullmatch(r'[\w-]+', style) and (ROOT / 'taste' / 'styles' / f'{style}.json').is_file() else ''
        im = sent_picture(body.get('image'))
    im.thumbnail((1600, 1600))
    batch = f'{datetime.date.today():%Y-%m-%d}-my-pictures'
    folder = BASE / batch
    folder.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    data = buf.getvalue()
    n = 1
    while (folder / f'picture-{n}.png').exists():
        if (folder / f'picture-{n}.png').read_bytes() == data:   # the same picture again today: reuse it
            return {'batch': batch, 'file': f'picture-{n}.png', 'style': style}
        n += 1
    (folder / f'picture-{n}.png').write_bytes(data)
    return {'batch': batch, 'file': f'picture-{n}.png', 'style': style}


def spec_remix(body):
    """Remix of one image: {batch, file, changes, palette, combine, extra, close, n: 1-12, prompts, prompt, model,
    shape: wide | teams | portrait | square ('' keeps the original's)}.
    close: one level or a list of them, n images of each.
    The older dialog's body (no 'close': {prompt, change, keep, ref, n: 1-4}) is still understood."""
    src = source_image(str(body.get('batch', '')), str(body.get('file', '')))
    if 'close' not in body:
        return spec_remix_old(body, src)
    jobs, kinds, meta = remix_plan(body, src, body.get('model'))
    _, batch = free_slug(f'{src.stem}-remix', flux_end(body))
    moved = REMIX_MOVES[meta['move']][0].lower() if meta['move'] else ''
    shaped = f'{meta["shape"].capitalize()} shape' if meta['shape'] else ''
    spoken = ', '.join([REMIX_WORDS.get(a, a) for a in meta['changes']] + ([moved] if moved else []) + ([shaped] if shaped else [])) \
        or ('' if meta['extra'] else ', '.join(meta['close']) if isinstance(meta['close'], list) else 'bold turns' if meta['close'] == 'wild' else 'scene, framing')
    summary = (spoken + (': ' if spoken and meta['extra'] else '') + meta['extra']).strip()
    return {'kind': 'remix', 'title': f'Remix of {src.stem}' + (f': {summary[:40]}' if summary else ''), 'batch': batch,
            'jobs': jobs, 'source': {'batch': src.parent.name, 'file': src.name}, 'change': summary,
            'changes': meta['changes'] or None, 'palette': meta['palette'] or None, 'extra': meta['extra'],
            'move': meta['move'] or None, 'shape': meta['shape'] or None,
            'combine': meta['combine'] if len(meta['changes']) > 1 else '', 'close': meta['close'],
            'styles': [meta['style']] if meta['style'] else [], 'n': len(jobs), 'names': [j['name'] for j in jobs],
            'expected': [j['name'] for j in jobs]}


def spec_remix_old(body, src):
    prompt = clean(body.get('prompt'), 4000)
    if not prompt:
        raise ApiError(400, 'the prompt is empty')
    change = clean(body.get('change'), 200)
    n = max(1, min(4, int(body.get('n') or 1)))
    style = batch_runs(src.parent.name).get(src.stem, {}).get('style', '')
    _, batch = free_slug(f'{src.stem}-remix', flux_end(body))
    jobs = [{'name': f'remix-{i}', 'prompt': prompt, 'style': style, 'mode': 'remix',
             'change': f'remix: {change}' if change else 'remix: prompt edited',
             'ref': str(src) if body.get('ref') else ''} for i in range(1, n + 1)]
    return {'kind': 'remix', 'title': f'Remix of {src.stem}' + (f': {change[:40]}' if change else ''), 'batch': batch,
            'jobs': jobs, 'source': {'batch': src.parent.name, 'file': src.name}, 'change': change,
            'keep': [k for k in body.get('keep') or [] if k in KEEPABLE], 'styles': [style] if style else [], 'n': n,
            'expected': [j['name'] for j in jobs]}


_PAL_CACHE = {}


def remix_palettes(batch, file, style=''):
    """Up to 5 palettes to offer in Remix: the style's alternatives (not its main one, the image already has it), then ones measured from images of that style marked 👍.
    Free: reads files (the measuring needs numpy and scikit-learn; without them only the style's palettes show)."""
    src = source_image(batch, file)
    style = style or batch_runs(batch).get(src.stem, {}).get('style', '')
    if not style or not re.fullmatch(r'[\w-]+', style) or not (ROOT / 'taste' / 'styles' / f'{style}.json').is_file():
        return {'style': '', 'palettes': []}
    info = style_file(style)
    out = []
    # The style's main palette is what the image already wears, so it is not offered (no change); it still
    # filters out liked images whose palette matches it.
    seen = [remix_hex(info.get('palette'))[:3]]

    def add(name, colours):
        c = remix_hex(colours)[:5]
        if len(c) >= 3 and c[:3] not in seen:
            seen.append(c[:3])
            out.append({'name': name, 'c': c})
    for p in info.get('palettes') or []:
        add(f'Style option {len(out) + 1}', p if isinstance(p, list) else [])
    runs = all_runs()
    liked = [(b, n) for (b, n), r in saved_ratings().items() if r['rating'] == 'keep' and runs.get(b, {}).get(n, {}).get('style') == style]
    for b, n in reversed(liked):
        if len(out) >= 5:
            break
        path = BASE / b / f'{n}.png'
        if not path.is_file():
            continue
        key = (str(path), int(path.stat().st_mtime))
        if key not in _PAL_CACHE:
            _PAL_CACHE[key] = measured_palette([path])
        add(f'Liked image {sum(x["name"].startswith("Liked") for x in out) + 1}', _PAL_CACHE[key])
    return {'style': style, 'palettes': out[:5]}


def spec_retry(body):
    """Try a failed image again, same prompt, same batch and name: {batch, name}."""
    batch, name = str(body.get('batch', '')), str(body.get('name', ''))
    if not is_batch(batch):
        raise ApiError(404, f'no batch "{batch}"')
    row = next((f for f in failed_images(batch, set(image_names(batch))) if f['name'] == name), None)
    if not row:
        raise ApiError(404, f'"{name}" did not fail in this batch (or it has an image now)')
    if any(s['batch'] == batch and name in s['expected'] for s in QUEUE):
        raise ApiError(409, 'this retry is already in the queue')
    ref = ''
    kept = row['seed'].startswith('kept ')
    if kept:   # it had kept examples: the same ones this batch was started with (run.json), if they still exist
        paths = [p for p in (run_record(batch) or {}).get('kept_refs', {}).get(row['style'], []) if Path(p).is_file()]
        ref = pick_refs(paths, int(name.rsplit('-', 1)[-1] or 1) - 1) if paths and name.rsplit('-', 1)[-1].isdigit() else ''
    elif row['seed']:   # it had a reference image: the batch's seed copy, else the source named in run.json
        if seed_file(batch):
            ref = str(BASE / batch / seed_file(batch))
        elif (run_record(batch) or {}).get('source'):
            src = run_record(batch)['source']
            if (BASE / src['batch'] / src['file']).is_file():
                ref = str(BASE / src['batch'] / src['file'])
    job = {'name': name, 'prompt': row['prompt'], 'style': row['style'], 'mode': row['mode'] or 'test',
           'change': row['change'], 'ref': ref, 'kept': bool(kept and ref)}
    return {'kind': 'retry', 'title': f'Retry {name}', 'batch': batch, 'jobs': [job],
            'styles': [row['style']] if row['style'] else [], 'n': 1, 'expected': [name]}


# Redo, fix the body (27 Nov 2026): in erotic line about half the turned-down images were turned down for the body
# (bent arms, merged legs). One click makes the image again: same prompt and model, a new random start, no
# reference (FLUX copied a flawed seed's anatomy), plus an anatomy line and Marc's own reason as the fix.
from codex_run import FLUX_ANATOMY as _ANATOMY, BODY_FIX, BODY_FIX_CHANGE, RATIOS, TEAMS  # noqa: E402
REDO_ANATOMY = _ANATOMY.strip()
SHAPE_LINE = re.compile(r'(Wide 16:9|Portrait 4:5|Tall 9:16|Square 1:1)[^.]*\.\s*')   # the sentence a prompt opens with


def spec_redo(body):
    """Make a turned-down image again with the body fixed: {batch, file, why}. why: the page's reason (it may not
    be saved yet), else the saved one. A new batch '<image>-redo', so the old image and its mark stay as they are."""
    src = source_image(str(body.get('batch', '')), str(body.get('file', '')))
    run = batch_runs(src.parent.name).get(src.stem) or {}
    prompt = (run.get('prompt') or '').strip()
    if not prompt:
        raise ApiError(404, f'no prompt saved for "{src.stem}", so it cannot be made again (use Remix)')
    why = clean(body.get('why'), 200) or (saved_ratings().get((src.parent.name, src.stem)) or {}).get('why', '')
    fix = f' Body fix (the last try got this wrong: {why.rstrip(".")}).' if why else ''
    scene = with_scene(prompt, src)
    if not scene:
        raise ApiError(404, f'the prompt "{src.stem}" started from is not on record, so it cannot be made again (use Remix)')
    prompt = scene + fix + ' ' + REDO_ANATOMY   # no reference goes along
    model = model_of(run) if model_of(run) in MODELS and model_of(run) != 'local' else None
    _, batch = free_slug(f'{src.stem}-redo', flux_end({**body, 'model': body.get('model') or model}))
    style = run.get('style', '')
    job = {'name': 'redo-1', 'prompt': prompt, 'style': style, 'mode': 'remix',
           'change': 'redo: fix the body' + (f': {why}' if why else ''), 'ref': ''}
    return {'kind': 'remix', 'title': f'Redo of {src.stem}: fix the body', 'batch': batch, 'jobs': [job],
            'source': {'batch': src.parent.name, 'file': src.name}, 'change': 'redo: fix the body',
            'styles': [style] if style else [], 'n': 1, 'expected': ['redo-1'],
            'model': model}


def spec_fix(body):
    """Fix the body (31 Dec 2026) of any image, liked ones too: {batch, file, what}. The image goes along and only the
    broken part is redrawn, where a Redo makes a new picture. A new batch '<image>-fix'; the old image stays as it is.
    No style notes in the prompt: they would restyle a picture that is otherwise right."""
    src = source_image(str(body.get('batch', '')), str(body.get('file', '')))
    what = clean(body.get('what'), 200).rstrip('.')
    if not what:
        raise ApiError(400, 'say what is wrong with the body first')
    # Only models that repair a picture: ChatGPT and the two FLUX. The others can't take one, or start over from it.
    model = body.get('model') if body.get('model') in ('codex', 'cloudflare', 'klein') else 'klein' if local_only() else 'codex'
    style = (batch_runs(src.parent.name).get(src.stem) or {}).get('style', '')
    _, batch = free_slug(f'{src.stem}-fix', flux_end({**body, 'model': model}))
    job = {'name': 'fix-1', 'prompt': seed_shape(src) + BODY_FIX.format(what), 'style': style, 'mode': 'remix',
           'change': f'{BODY_FIX_CHANGE}: {what}', 'ref': str(src)}
    return {'kind': 'remix', 'title': f'Fix the body of {src.stem}', 'batch': batch, 'jobs': [job],
            'source': {'batch': src.parent.name, 'file': src.name}, 'change': f'{BODY_FIX_CHANGE}: {what}',
            'styles': [style] if style else [], 'n': 1, 'expected': ['fix-1'], 'model': model}


def spec_finish(body):
    """Make the images a stopped batch never made, with its own subjects, seed and kept examples: {batch}."""
    batch = str(body.get('batch', ''))
    if not is_batch(batch):
        raise ApiError(404, f'no batch "{batch}"')
    names, _ = unmade_images(batch, set(image_names(batch)))
    if not names:
        raise ApiError(409, 'every image of this batch is made')
    if any(s['batch'] == batch for s in QUEUE) or (CUR.get('running') and CUR.get('batch') == batch):
        raise ApiError(409, 'a run for this batch is already running or queued')
    rec = run_record(batch)
    styles = [s for s in rec['styles'] if any(n.startswith(s + '-') and n[len(s) + 1:].isdigit() for n in names)]
    return {'kind': 'finish', 'title': f'Finish {rec.get("title") or batch}', 'batch': batch, 'styles': styles,
            'n': int(rec['n']), 'all_styles': rec['styles'], 'ratio': rec.get('ratio') or 'mixed',
            'wildcards': int(rec.get('wildcards') or 0), 'experimental': bool(rec.get('experimental')), 'expected': names}


def spec_resume(body):
    """Make what Codex's usage limit cut short in one run, in its own folder, as the first run set it: {batch}."""
    batch = str(body.get('batch', ''))
    if not is_batch(batch):
        raise ApiError(404, f'no batch "{batch}"')
    if CUR.get('running') and CUR.get('batch') == batch:
        raise ApiError(409, 'a run for this batch is running')
    names = limit_stopped(batch)
    if not names:
        raise ApiError(409, 'nothing in this batch waits to be made again')
    rec = run_record(batch)
    title = f'Resume {rec.get("title") or batch}'
    if rec['kind'] == 'batch':
        styles = [s for s in rec['styles'] if any(n.startswith(s + '-') and n[len(s) + 1:].isdigit() for n in names)]
        return {'kind': 'finish', 'title': title, 'batch': batch, 'styles': styles, 'n': int(rec['n']),
                'all_styles': rec['styles'], 'ratio': rec.get('ratio') or 'mixed',
                'wildcards': int(rec.get('wildcards') or 0), 'experimental': bool(rec.get('experimental')), 'expected': names}
    if rec['kind'] == 'variations':
        if not seed_file(batch):
            raise ApiError(409, 'this batch has no seed to vary')
        return {'kind': 'resume', 'title': title, 'batch': batch, 'style': rec.get('style', ''), 'styles': rec.get('styles') or [],
                'changes': rec.get('changes') or CHANGES[:int(rec.get('n') or 3)], 'subject': rec.get('subject', ''),
                'note': rec.get('note', ''), 'n': len(names), 'expected': names}
    # remix / single: every job of the run shares its prompt (or style, subject, ratio): copy one, rename it
    old_jobs = read_json(BASE / batch / '.jobs.json', [])
    template, by_name = old_jobs[0], {j['name']: j for j in old_jobs}
    jobs = []
    for nm in names:
        j = {**by_name.get(nm, template), 'name': nm}   # a Remix has its own prompt per image
        if j.get('kept'):
            paths = [p for p in (rec.get('kept_refs') or {}).get(j.get('style'), []) if Path(p).is_file()]
            j['ref'] = pick_refs(paths, int(nm.rsplit('-', 1)[-1]) - 1) if paths else ''
            j['kept'] = bool(j['ref'])
        jobs.append(j)
    return {'kind': 'resume', 'title': title, 'batch': batch, 'jobs': jobs, 'styles': rec.get('styles') or [],
            'n': len(jobs), 'expected': names}


def spec_variations(body):
    src = source_image(str(body.get('batch', '')), str(body.get('file', '')))
    style = str(body.get('style', ''))
    style_file(style)
    changes = [c for c in body.get('changes') or [] if c in CHANGES]
    if not changes:
        n = body.get('n', 3)
        if n not in (3, 4):
            raise ApiError(400, 'pick what changes')
        changes = CHANGES[:n]
    changes = [c for c in CHANGES if c in changes]   # the order variations.py makes them in
    stem = src.stem if src.stem != 'seed' else src.parent.name[11:] + '-seed'
    slug, batch = free_slug(stem, flux_end(body))
    return {'kind': 'variations', 'title': f'Variations of {src.stem}', 'batch': batch, 'slug': slug,
            'source': {'batch': src.parent.name, 'file': src.name}, 'style': style, 'styles': [style],
            'changes': changes, 'subject': clean(body.get('subject')), 'note': clean(body.get('note')),
            'n': len(changes), 'expected': [f'{i}-{c}' for i, c in enumerate(changes, 1)]}


# -- style edits from the page (21 Nov 2026): Marc writes what should change, Codex proposes (read-only), Marc
# approves in the page, this server applies it, rebuilds taste.json, and keeps the before / after for Undo.

STYLE_EDITS = BASE / 'style-edits.json'   # [{id, style, at, change, summary, before, after, source, undone}]
EDITABLE = ('description', 'light', 'composition', 'camera_or_medium', 'mood', 'texture_detail', 'prefer', 'avoid',
            'subjects')
PICTURE_ONLY = ('palette', 'palettes')   # a style edit may change the colours only when it came from pictures (20 Dec 2026)
VERSIONED = EDITABLE + PICTURE_ONLY      # what the edit log steps back through (so View / Restore get the colours right)
FIELD_NAMES = {'name': 'Name', 'palette': 'Palette', 'palettes': 'Palettes', 'description': 'Description', 'light': 'Light', 'composition': 'Composition', 'camera_or_medium': 'Medium',
               'mood': 'Mood', 'texture_detail': 'Detail', 'prefer': 'Lean towards', 'avoid': 'Avoid', 'subjects': 'Subjects'}


LINE_MAX = 600   # one line of a list (300 until 1 Jan 2027: a longer line of today was cut when another line of its list changed)


def check_changes(style, changes, pictures=False):
    """Only known fields, same type as now (a list stays a list of short phrases), something really different.
    pictures: the edit came from pictures, so the palette may change too; palettes[0] then follows it (never taken
    from the page)."""
    now = style_file(style)
    if not isinstance(changes, dict) or not changes:
        raise ApiError(400, 'nothing to change')
    out = {}
    for k, v in changes.items():
        if pictures and k in PICTURE_ONLY:
            if k == 'palettes':
                continue
            pal = [str(c).lower() for c in v if re.fullmatch(r'#[0-9a-fA-F]{6}', str(c))][:PALETTE_MAX] if isinstance(v, list) else []
            if len(pal) < 3:
                raise ApiError(400, 'the palette needs at least 3 colours')
            if pal != now.get('palette'):
                out['palette'] = pal
            continue
        if k not in EDITABLE:
            raise ApiError(400, f'"{k}" cannot be edited here')
        if isinstance(v, list):
            v = [clean(x, LINE_MAX) for x in v if clean(x, LINE_MAX)]
            if k in now and isinstance(now[k], str) and k != 'texture_detail':
                raise ApiError(400, f'"{k}" must stay one text')
        elif isinstance(v, str):
            v = clean(v, 1200)
            if k in now and isinstance(now[k], list):
                raise ApiError(400, f'"{k}" must stay a list')
        else:
            raise ApiError(400, f'"{k}": text or a list of texts')
        if k in ('description', 'light', 'composition', 'camera_or_medium', 'mood', 'texture_detail') and not v:
            raise ApiError(400, f'"{FIELD_NAMES[k]}" cannot be empty')
        if v != now.get(k):
            out[k] = v
    if not out:
        raise ApiError(400, 'that is how the style already reads')
    if 'palette' in out and isinstance(now.get('palettes'), list) and now['palettes']:
        out['palettes'] = [out['palette']] + now['palettes'][1:]
    return now, out


def backup_style(rec):
    """Note a style change for the private repo (29 Dec 2026): called inside LOCK, after the files and taste.json are
    written. The commit and the push happen in the background (scripts/style_save.py)."""
    if SAVER:
        SAVER.record(rec['style'], rec['how'], rec['undone'])


def write_style(style, data):
    """Same format as the files in the repo (2 spaces, ASCII escapes, Windows line ends), then rebuild taste.json."""
    import subprocess
    path = ROOT / 'taste' / 'styles' / f'{style}.json'
    tmp = path.with_suffix('.tmp')
    with open(tmp, 'w', encoding='utf-8', newline='\r\n') as fh:
        fh.write(json.dumps(data, indent=2))
    swap_in(tmp, path)
    r = subprocess.run([PY, '-I', str(ROOT / 'scripts' / 'build_taste.py'), str(ROOT)], cwd=ROOT,
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        raise ApiError(500, 'build_taste.py failed: ' + (r.stderr or r.stdout).strip()[-300:])


def blend_palette(current, measured, share=0.6):
    """The style's palette moved `share` of the way towards colours measured from pictures (20 Dec 2026): each current
    colour is paired with its nearest measured colour (each used once while there are enough, nearest pairs first)
    and mixed in RGB. The count and the order stay those of the current palette."""
    rgb = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]  # noqa: E731
    cur, pic = [rgb(c) for c in current], [rgb(c) for c in measured]
    dist = lambda a, b: sum((x - y) ** 2 for x, y in zip(a, b))  # noqa: E731
    pairs = sorted(((dist(c, p), i, j) for i, c in enumerate(cur) for j, p in enumerate(pic)))
    pick, used = {}, set()
    for _, i, j in pairs:
        if i not in pick and j not in used:
            pick[i] = j
            used.add(j)
    for i, c in enumerate(cur):   # more current colours than measured ones: the nearest one again
        if i not in pick:
            pick[i] = min(range(len(pic)), key=lambda j: dist(c, pic[j]))
    mix = lambda c, p: '#%02x%02x%02x' % tuple(round(a * (1 - share) + b * share) for a, b in zip(c, p))  # noqa: E731
    return [mix(c, pic[pick[i]]) for i, c in enumerate(cur)]


def move_fed(style, draft):
    """The draft's pictures join the style's references as the next ref-N.jpg numbers; returns their file names."""
    import re as _re
    folder = draft_folder(draft)
    dest = REFS / style
    dest.mkdir(parents=True, exist_ok=True)
    top = max([int(_re.sub(r'\D', '', p.name) or 0) for p in dest.glob('ref-*.jpg')] or [0])
    fed = []
    for p in sorted(folder.glob('ref-*.jpg'), key=lambda p: int(_re.sub(r'\D', '', p.name) or 0)):
        top += 1
        os.replace(p, dest / f'ref-{top}.jpg')
        fed.append(f'ref-{top}.jpg')
    try:
        remove_dir(folder)
    except OSError:
        pass
    return fed


def apply_style_edit(style, changes, change_text, summary, source, how, draft=None):
    import time
    with LOCK:
        pictures = how == 'pictures'
        if pictures:
            draft_folder(draft)   # the pictures must still be there
        now, changes = check_changes(style, changes, pictures)
        before = {k: now.get(k) for k in changes}
        write_style(style, {**now, **changes})
        fed = move_fed(style, draft) if pictures else None
        edits = read_json(STYLE_EDITS, [])
        rec = {'id': f'{int(time.time() * 1000)}', 'style': style, 'at': time.strftime('%Y-%m-%d %H:%M'),
               'change': clean(change_text, 400), 'summary': clean(summary, 200), 'how': how,
               'before': before, 'after': changes, 'source': source, 'undone': False, **({'fed': fed} if pictures else {})}
        edits.append(rec)
        write_json(STYLE_EDITS, edits)
        backup_style(rec)
    return rec


def check_name_free(style, name):
    for folder in (STYLES_DIR, ARCHIVED):
        for p in folder.glob('*.json'):
            if p.stem != style and str(read_json(p, {}).get('name', p.stem)).strip().casefold() == name.casefold():
                raise ApiError(409, f'a style called "{name}" exists already: choose another name')


def rename_style(style, name):
    """Only the shown name changes: the file's name (the style's key, in addresses, images, ratings and runs) stays.
    Logged like an edit (how: rename), so Undo works. "name" is not in EDITABLE, so no Codex proposal can set it."""
    import time
    with LOCK:
        if not (STYLES_DIR / f'{style}.json').is_file() and style in archived_keys():
            raise ApiError(409, 'the style is off: switch it on first')
        now = style_file(style)
        old, name = now.get('name', style), clean(name, 80)
        if not name:
            raise ApiError(400, 'give the style a name')
        if name == old:
            raise ApiError(400, 'that is its name already')
        check_name_free(style, name)
        write_style(style, {**now, 'name': name})
        edits = read_json(STYLE_EDITS, [])
        rec = {'id': f'{int(time.time() * 1000)}', 'style': style, 'at': time.strftime('%Y-%m-%d %H:%M'),
               'change': f'Renamed from {old} to {name}', 'summary': '', 'how': 'rename',
               'before': {'name': old}, 'after': {'name': name}, 'source': None, 'undone': False}
        edits.append(rec)
        write_json(STYLE_EDITS, edits)
        backup_style(rec)
    return rec


def undo_style_edit(eid):
    with LOCK:
        edits = read_json(STYLE_EDITS, [])
        rec = next((e for e in edits if e['id'] == eid), None)
        if not rec or rec['undone']:
            raise ApiError(404, 'no such edit, or it is undone already')
        if rec.get('how') in ('new', 'fork', 'merge'):
            undo_new_style(rec, edits)
            rec['undone'] = True
            write_json(STYLE_EDITS, edits)
            backup_style(rec)
            return rec
        now = style_file(rec['style'])
        moved = [k for k, v in rec['after'].items() if now.get(k) != v]
        if moved:
            raise ApiError(409, 'changed again since (' + ', '.join(FIELD_NAMES.get(k, k) for k in moved)
                           + '): undo the later edit first')
        if rec.get('how') == 'rename':   # another style may have taken the old name meanwhile
            check_name_free(rec['style'], rec['before']['name'])
        restored = {**now}
        for k, v in rec['before'].items():
            if v is None:
                restored.pop(k, None)   # the field did not exist before (e.g. a first "lean towards")
            else:
                restored[k] = v
        if rec.get('order'):   # a Restore that dropped a field: the file comes back with its keys where they were (18 Dec 2026)
            restored = {**{k: restored[k] for k in rec['order'] if k in restored}, **restored}
        write_style(rec['style'], restored)
        if rec.get('fed'):   # the pictures it added leave the references: moved aside, never deleted
            REMOVED.mkdir(parents=True, exist_ok=True)
            aside = REMOVED / f'{rec["style"]}-{rec["id"]}-fed'
            aside.mkdir(parents=True, exist_ok=True)
            for n in rec['fed']:
                src = REFS / rec['style'] / n
                if src.is_file():
                    os.replace(src, aside / n)
        rec['undone'] = True
        write_json(STYLE_EDITS, edits)
        backup_style(rec)
    return rec


# -- versions of a style (18 Dec 2026): rebuilt from the edit log, newest first. Start from the style file as it is now
# and step back through the log entries of the style (skipping undone ones and on / off switches), applying each
# entry's `before` (None = the field did not exist). Hand edits made outside the app are not versions.

def style_versions(current, edits):
    """[(entry, recipe after it, [fields it changed], recipe before it)] oldest first. recipe: the editable fields."""
    live = [e for e in edits if not e.get('undone') and e.get('how') not in ('archive', 'unarchive', 'rename')]
    state = {k: current[k] for k in VERSIONED if k in current}
    snaps, prevs = [], []
    for e in reversed(live):
        snaps.append(dict(state))
        for k, v in (e.get('before') or {}).items():
            if k in VERSIONED:
                if v is None:
                    state.pop(k, None)
                else:
                    state[k] = v
        prevs.append(dict(state))
    snaps.reverse()
    prevs.reverse()
    return [(e, snap, [k for k in VERSIONED if snap.get(k) != prev.get(k)], prev) for e, snap, prev in zip(live, snaps, prevs)]


def restore_style_version(style, eid):
    """Restore = a NEW logged step (how: restore): the fields that differ get the version's values; Undo works on it
    like on any edit. Nothing in the log is rewritten."""
    import time
    with LOCK:
        now = style_file(style)
        edits = [e for e in read_json(STYLE_EDITS, []) if e.get('style') == style]
        hit = next(((e, snap) for e, snap, _, _ in style_versions(now, edits) if e['id'] == str(eid)), None)
        if not hit:
            raise ApiError(404, 'no such version, or it was undone')
        e, snap = hit
        diff = [k for k in VERSIONED if snap.get(k) != now.get(k)]
        if not diff:
            raise ApiError(400, 'that is how the style already reads')
        before, after = {k: now.get(k) for k in diff}, {k: snap.get(k) for k in diff}
        data = {**now}
        for k in diff:
            if snap.get(k) is None:
                data.pop(k, None)
            else:
                data[k] = snap[k]
        write_style(style, data)
        edits_all = read_json(STYLE_EDITS, [])
        what = f'the {e["at"]} version'
        rec = {'id': f'{int(time.time() * 1000)}', 'style': style, 'at': time.strftime('%Y-%m-%d %H:%M'),
               'change': f'Restored {what}', 'summary': 'Changed back: ' + ', '.join(FIELD_NAMES[k] for k in diff),
               'how': 'restore', 'before': before, 'after': after, 'source': {'version': e['at'], 'of': e['id']},
               'order': list(now), 'undone': False}
        edits_all.append(rec)
        write_json(STYLE_EDITS, edits_all)
        backup_style(rec)
    return rec


# -- a new style from reference images (21 Nov 2026): Marc drops 1-8 images (4 until 17 Dec 2026), Codex looks at them and writes the
# words, the palette is measured from the pixels; Marc reads and edits the proposal in the page, "Create style"
# writes taste/styles/<key>.json. The images stay in generated/codex/references/ (git-ignored).

REFS = BASE / 'references'
REMOVED = BASE / 'removed-styles'
MAX_REFS = 8


def save_refs(images):
    """Data URLs from the page -> generated/codex/references/.drafts/<id>/ref-N.jpg. Each one is opened and saved
    again with Pillow (max 1280 px), so only real pictures land on disk."""
    import base64, io, time
    from PIL import Image
    if not isinstance(images, list) or not images:
        raise ApiError(400, 'add at least one image')
    if len(images) > MAX_REFS:
        raise ApiError(400, f'{MAX_REFS} images at most')
    decoded = []
    for i, url in enumerate(images, 1):
        head, _, data = str(url).partition(',')
        if not head.startswith('data:image/') or ';base64' not in head:
            raise ApiError(400, 'images only')
        try:
            im = Image.open(io.BytesIO(base64.b64decode(data, validate=True))).convert('RGB')
        except Exception:
            raise ApiError(400, f'image {i} could not be read')
        im.thumbnail((1280, 1280))
        decoded.append(im)
    for old in (REFS / '.drafts').glob('*') if (REFS / '.drafts').is_dir() else []:
        if old.is_dir() and time.time() - old.stat().st_mtime > 86400:   # proposals never created: copies made here
            remove_tree(old)
    draft = f'{int(time.time() * 1000)}'
    folder = REFS / '.drafts' / draft
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, im in enumerate(decoded, 1):
        path = folder / f'ref-{i}.jpg'
        im.save(path, 'JPEG', quality=88)
        paths.append(path)
    return draft, paths


def measured_palette(paths, n=7):
    """5 base colours + up to 2 accents from the pixels (scripts/features.py, the recipe the first styles used);
    up to n (max PALETTE_MAX) when Marc's notes ask for more colours (19 Dec 2026)."""
    try:
        import features
        return features.palette([features.thumb64(p)[0] for p in paths], n)
    except Exception:
        return []   # no numpy / scikit-learn: Codex's own palette stays


def draft_folder(draft):
    folder = REFS / '.drafts' / str(draft)
    if not str(draft).isdigit() or not folder.is_dir():
        raise ApiError(404, 'the reference images are gone: start again')
    return folder


def check_new_style(st):
    """A whole style as the page sends it after Marc's edits: the fields build_taste.py needs, typed right."""
    import re
    if not isinstance(st, dict):
        raise ApiError(400, 'no style')
    out = {'name': clean(st.get('name'), 80)}
    if not out['name']:
        raise ApiError(400, 'give the style a name')
    for k in ('description', 'camera_or_medium', 'texture_detail'):
        out[k] = clean(st.get(k), 1200)
    pal = [str(c).lower() for c in st.get('palette') or [] if re.fullmatch(r'#[0-9a-fA-F]{6}', str(c))][:PALETTE_MAX]
    if len(pal) < 3:
        raise ApiError(400, 'the palette needs at least 3 colours')
    out['palette'] = pal
    for k in ('light', 'composition', 'mood', 'avoid', 'prefer', 'subjects'):
        v = st.get(k) or []
        out[k] = [clean(x, 300) for x in (v if isinstance(v, list) else [v]) if clean(x, 300)][:8]
    for k in ('description', 'light', 'composition', 'camera_or_medium', 'mood', 'texture_detail', 'avoid'):
        if not out[k]:
            raise ApiError(400, f'"{FIELD_NAMES[k]}" cannot be empty')
    for k in ('prefer', 'subjects'):
        if not out[k]:
            del out[k]
    out['use'] = [u for u in st.get('use') or [] if u in ('desktop', 'teams', 'phone', 'post')] or ['desktop']
    return out


def create_style(draft, st, notes, summary):
    import time
    folder = draft_folder(draft)
    st = check_new_style(st)
    key = slugify(st['name'], '')
    if not key:
        raise ApiError(400, 'the name needs letters or numbers')
    with LOCK:
        if (ROOT / 'taste' / 'styles' / f'{key}.json').exists():
            raise ApiError(409, f'a style called "{st["name"]}" exists already: choose another name')
        order = ('name', 'description', 'palette', 'light', 'composition', 'camera_or_medium', 'mood',
                 'texture_detail', 'prefer', 'avoid', 'subjects', 'use')
        write_style(key, {k: st[k] for k in order if k in st})
        dest = REFS / key
        if dest.exists():   # should not happen (Undo moves them out): set the old ones aside
            REMOVED.mkdir(parents=True, exist_ok=True)
            os.replace(dest, REMOVED / f'{key}-refs-{draft}')
        os.replace(folder, dest)
        n = len(list(dest.glob('ref-*.jpg')))
        edits = read_json(STYLE_EDITS, [])
        rec = {'id': f'{int(time.time() * 1000)}', 'style': key, 'at': time.strftime('%Y-%m-%d %H:%M'),
               'change': clean(notes, 400) or f'New style from {n} reference image{"s" if n != 1 else ""}',
               'summary': clean(summary, 300), 'how': 'new', 'before': {}, 'after': st,
               'source': {'refs': dest.name}, 'undone': False}
        edits.append(rec)
        write_json(STYLE_EDITS, edits)
        backup_style(rec)
    return rec


def undo_new_style(rec, edits):
    """Undo of a creation: the style file moves to generated/codex/removed-styles/ (never deleted), taste.json is
    rebuilt. Only while no later edit of the style is still in place."""
    import subprocess
    later = [e for e in edits if e['style'] == rec['style'] and int(e['id']) > int(rec['id']) and not e['undone']]
    if later:
        raise ApiError(409, 'the style was changed since: undo those edits first')
    path = ROOT / 'taste' / 'styles' / f'{rec["style"]}.json'
    REMOVED.mkdir(parents=True, exist_ok=True)
    if path.exists():
        os.replace(path, REMOVED / f'{rec["style"]}-{rec["id"]}.json')
    refs = REFS / rec['style']
    if refs.is_dir():   # its references go along, so a later style of the same name starts clean
        os.replace(refs, REMOVED / f'{rec["style"]}-{rec["id"]}-refs')
    r = subprocess.run([PY, '-I', str(ROOT / 'scripts' / 'build_taste.py'), str(ROOT)], cwd=ROOT,
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        raise ApiError(500, 'build_taste.py failed: ' + (r.stderr or r.stdout).strip()[-300:])


def check_fork_style(parent, st):
    """A fork as the page sends it after Marc's edits: the parent's file shape (same keys, same types, palette ==
    palettes[0] when the parent has palettes), never check_new_style, which would drop palettes / use."""
    import re
    if not isinstance(st, dict):
        raise ApiError(400, 'no style')
    hexes = lambda v: [str(c).lower() for c in (v if isinstance(v, list) else []) if re.fullmatch(r'#[0-9a-fA-F]{6}', str(c))][:7]  # noqa: E731
    out = {}
    for k, v in parent.items():
        n = st.get(k)
        if k == 'name':
            out[k] = clean(n, 80)
            if not out[k]:
                raise ApiError(400, 'give the fork a name')
        elif k == 'palette':
            out[k] = hexes(n)
            if len(out[k]) < 3:
                raise ApiError(400, 'the palette needs at least 3 colours')
        elif k == 'palettes':
            out[k] = [p for p in (hexes(x) for x in (n if isinstance(n, list) else [])) if len(p) >= 3] or v
        elif k == 'use':
            out[k] = [u for u in (n if isinstance(n, list) else []) if u in ('desktop', 'teams', 'phone', 'post')] or v
        elif isinstance(v, list):
            out[k] = [clean(x, 300) for x in (n if isinstance(n, list) else [n]) if clean(x, 300)][:8]
            if not out[k] and v:
                raise ApiError(400, f'"{FIELD_NAMES.get(k, k)}" cannot be empty')
        elif isinstance(v, str):
            out[k] = clean(n, 1200)
            if not out[k] and v:
                raise ApiError(400, f'"{FIELD_NAMES.get(k, k)}" cannot be empty')
        else:
            out[k] = v
    if out.get('palettes') and out['palettes'][0] != out['palette']:
        out['palettes'] = [out['palette']] + out['palettes'][1:]
    return out


def fork_recipe(parent, recipe):
    """The words of a past version sent by the page: known fields only, the type the parent has."""
    if not recipe:
        return {}
    if not isinstance(recipe, dict):
        raise ApiError(400, 'recipe: fields and words')
    out = {}
    for k, v in recipe.items():
        if k not in EDITABLE:
            continue
        if isinstance(v, list):
            out[k] = [clean(x, 300) for x in v if clean(x, 300)]
        elif isinstance(v, str):
            out[k] = clean(v, 1200)
        elif v is None:
            out[k] = None   # the version did not have this field
    return out


def create_fork(parent_key, st, change, summary, version=''):
    """A new style from an existing one: the parent file's shape, the checked fields, no images or ratings.
    Lineage lives in the style-edits log (how: fork, source.from), not in the style file."""
    import time
    parent = style_file(parent_key)
    if version:   # "Fork from here": a field that version did not have is not asked for
        parent = {k: v for k, v in parent.items() if k not in EDITABLE or k in (st or {})}
    st = check_fork_style(parent, st)
    key = slugify(st['name'], '')
    if not key:
        raise ApiError(400, 'the name needs letters or numbers')
    with LOCK:
        if (ROOT / 'taste' / 'styles' / f'{key}.json').exists() or (ARCHIVED / f'{key}.json').exists():
            raise ApiError(409, f'a style called "{st["name"]}" exists already: choose another name')
        write_style(key, st)
        edits = read_json(STYLE_EDITS, [])
        rec = {'id': f'{int(time.time() * 1000)}', 'style': key, 'at': time.strftime('%Y-%m-%d %H:%M'),
               'change': clean(change, 400) or 'Copied as it is', 'summary': clean(summary, 300), 'how': 'fork',
               'before': {}, 'after': st, 'source': {'from': parent_key, 'from_name': parent.get('name', parent_key),
                          **({'version': version} if version else {})},
               'undone': False}
        edits.append(rec)
        write_json(STYLE_EDITS, edits)
        backup_style(rec)
    return rec


def merge_sources(keys):
    """The 2-4 switched-on styles a merge starts from, in the order Marc picked them: [(key, file)]."""
    if not isinstance(keys, list):
        raise ApiError(400, 'pick the styles to merge')
    keys = list(dict.fromkeys(str(k) for k in keys))
    if not 2 <= len(keys) <= 4:
        raise ApiError(400, 'a merge needs 2 to 4 different styles')
    for k in keys:
        if not (STYLES_DIR / f'{k}.json').is_file():
            raise ApiError(400, f'"{k}" is switched off or gone: only styles that are on can be merged')
    return [(k, style_file(k)) for k in keys]


def merge_base(parents):
    """Every field any source style has, in pick order; a shared field keeps the first style's value and type.
    palette is the first style's; palettes (from the first style that has them) start with it. Same as codex_text.py."""
    base = {}
    for p in parents:
        for k, v in p.items():
            base.setdefault(k, v)
    if base.get('palettes') and base.get('palette'):
        base['palettes'] = [base['palette']] + [x for x in base['palettes'] if x != base['palette']]
    return base


def create_merge(keys, st, note, summary):
    """A new style made from 2-4 existing ones: the union shape, the checked fields, no images or ratings. The sources
    stay untouched. Lineage lives in the style-edits log (how: merge, source.from = the keys)."""
    import time
    sources = merge_sources(keys)
    st = check_fork_style(merge_base([f for _, f in sources]), st)
    key = slugify(st['name'], '')
    if not key:
        raise ApiError(400, 'the name needs letters or numbers')
    with LOCK:
        if (ROOT / 'taste' / 'styles' / f'{key}.json').exists() or (ARCHIVED / f'{key}.json').exists():
            raise ApiError(409, f'a style called "{st["name"]}" exists already: choose another name')
        write_style(key, st)
        edits = read_json(STYLE_EDITS, [])
        rec = {'id': f'{int(time.time() * 1000)}', 'style': key, 'at': time.strftime('%Y-%m-%d %H:%M'),
               'change': clean(note, 400) or 'Merged ' + ' + '.join(f.get('name', k) for k, f in sources),
               'summary': clean(summary, 300), 'how': 'merge', 'before': {}, 'after': st,
               'source': {'from': [k for k, _ in sources], 'from_names': [f.get('name', k) for k, f in sources]},
               'undone': False}
        edits.append(rec)
        write_json(STYLE_EDITS, edits)
        backup_style(rec)
    return rec


def migrate_drafts():
    """Marks made before 21 Nov 2026 waited as drafts until "Save ratings". Marks are saved at once now: save the old
    ones on start (not rated already), keep a copy of the drafts file, then empty it."""
    drafts = read_json(DRAFTS, {})
    if not drafts:
        return
    saved, n = saved_ratings(), 0
    for batch, marks in drafts.items():
        if not is_batch(batch):
            continue
        names = image_names(batch)
        todo = [(name, d['rating'], d.get('why', '')) for name, d in sorted(marks.items())
                if d.get('rating') in rate.RATINGS_ALLOWED and name in names and (batch, name) not in saved]
        if todo:
            rate.append_ratings(batch, todo)
            n += len(todo)
    write_json(DRAFTS.with_name('app-drafts.before-autosave.json'), drafts)
    write_json(DRAFTS, {})
    print(f'saved {n} marks that were waiting as drafts (copy: app-drafts.before-autosave.json)')


# -- distil in the app (21 Nov 2026, "option 1"): Codex proposes per style from the ratings since the last distil,
# Marc reviews and applies style by style, then marks the distil done. Proposals live in distil-run.json, so they
# survive closing the page or restarting the app. Options 2 (scheduled Claude) and 3 (automatic) are parked.

DISTIL_RUN = BASE / 'distil-run.json'
DISTIL_MIN = 2          # ratings a style needs since the last distil before Codex is asked about it
_DLOCK = threading.Lock()
_AUTO = threading.Lock()  # one automatic start at a time (several thumbs can arrive together)
_DRUN = {}              # the current round, in memory once loaded: the worker threads and Marc's decisions share it


def current_run():
    if 'run' not in _DRUN:
        _DRUN['run'] = read_json(DISTIL_RUN, None)
    return _DRUN['run']


def distil_since():
    """{style: {'n', 'up', 'down', 'images': [{batch, name, rating, why}]}} for the ratings since the last distil."""
    out = {}
    for r in rate.since_last():
        if r['rating'] not in ('keep', 'no'):
            continue
        d = out.setdefault(r['style'] or '(no style)', {'n': 0, 'up': 0, 'down': 0, 'images': []})
        d['n'] += 1
        d['up' if r['rating'] == 'keep' else 'down'] += 1
        image = {'batch': r['batch'], 'name': r['name'], 'rating': r['rating'], 'why': r['why']}
        if r['mode'] == 'wallpaper':
            image['wall'] = wallpapers.image_id(r['batch'], r['name'])
        d['images'].append(image)
    return out


def distil_state():
    run = current_run()
    st = read_json(rate.STATE, {})
    since = distil_since()
    last = None if run else read_json(DISTIL_RUN.with_name(DISTIL_RUN.stem + '.last.json'), None)
    return {'run': run, 'last': last, 'since': since, 'total': sum(d['n'] for d in since.values()), 'due': rate.DUE,
            'marked': st.get('marked'), 'min': DISTIL_MIN, 'dry_run': DRY_RUN}


def _save_run(run):
    with _DLOCK:
        write_json(DISTIL_RUN, run)


def start_distil(styles):
    """Ask Codex about each style (3 at a time). Each style's card fills in as its answer arrives."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    if RESTARTING.is_set():
        raise ApiError(503, 'the app is restarting after an update: try again in a few seconds')
    since = distil_since()
    counts = rate.row_counts()
    run = {'started': time.strftime('%Y-%m-%d %H:%M'), 'running': True, 'finished': None, 'rows_at_start': counts['rows'],
           'wallpaper_rows_at_start': counts['wallpaper_rows'],
           'styles': {s: {'status': 'waiting', 'n': since[s]['n'], 'up': since[s]['up'], 'down': since[s]['down']} for s in styles}}
    _DRUN['run'] = run
    _save_run(run)
    SPECS.mkdir(parents=True, exist_ok=True)
    rows = [r for r in rate.since_last() if r['rating'] in ('keep', 'no')]

    def one(style):
        card = run['styles'][style]
        card['status'] = 'thinking'
        _save_run(run)
        try:
            f = SPECS / f'distil-{style}.json'
            write_json(f, [{k: r[k] for k in ('rating', 'why', 'change', 'prompt')} for r in rows if r['style'] == style])
            r = text_job('distil', '--style', style, '--ratings', str(f))
            f.unlink(missing_ok=True)
            now = style_file(style)
            card.update(status='ready' if r['changes'] else 'nothing', summary=r.get('summary', ''),
                        changes=r['changes'], before={k: now.get(k) for k in r['changes']}, seconds=r.get('seconds'))
        except Exception as e:  # one style failing never stops the others
            card.update(status='failed', error=str(e)[:300])
        _save_run(run)

    def all_of_them():
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(one, styles))
        run.update(running=False, finished=time.strftime('%Y-%m-%d %H:%M'))
        _save_run(run)
        close_if_decided(run)
    threading.Thread(target=all_of_them, daemon=True).start()
    return run


def close_if_decided(run):
    """A round closes on its own once nothing waits for Marc (21 Nov 2026, "tech out of sight"): no proposal left
    to apply or skip. The next round then starts after the ratings that existed when this one started. A round in
    which every style failed stays open, so its ratings are not lost."""
    import datetime
    if run.get('running') or any(c['status'] == 'ready' for c in run['styles'].values()):
        return False
    if run['styles'] and all(c['status'] == 'failed' for c in run['styles'].values()):
        return False
    if not DRY_RUN:
        rows = run.get('rows_at_start')
        if rows is None:   # a round from before 21 Nov 2026 05:40: everything rated so far
            rows = rate.row_counts()['rows']
        wall = run.get('wallpaper_rows_at_start', read_json(rate.STATE, {}).get('wallpaper_rows', 0))
        write_json(rate.STATE, {'rows': rows, 'wallpaper_rows': wall, 'marked': datetime.date.today().isoformat()})
    run['closed'] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    write_json(DISTIL_RUN.with_name(DISTIL_RUN.stem + '.last.json'), run)
    DISTIL_RUN.unlink(missing_ok=True)
    _DRUN['run'] = None
    return True


def maybe_auto_distil():
    """Codex checks the styles by itself when DUE ratings have piled up since the last round (never in dry run)."""
    if DRY_RUN or local_only() or RESTARTING.is_set() or current_run() or not _AUTO.acquire(blocking=False):
        return
    try:
        _auto_distil()
    finally:
        _AUTO.release()


def _auto_distil():
    if current_run():
        return
    since = distil_since()
    if sum(d['n'] for d in since.values()) < rate.DUE:
        return
    styles = [k for k, d in sorted(since.items(), key=lambda kv: -kv[1]['n'])
              if d['n'] >= DISTIL_MIN and (ROOT / 'taste' / 'styles' / f'{k}.json').exists()]
    if styles:
        start_distil(styles)


def suggestions():
    """For the header: how many style suggestions wait for Marc (nothing while Codex is still at work)."""
    run = current_run()
    return {'ready': sum(1 for c in run['styles'].values() if c['status'] == 'ready') if run else 0}


# -- archive and history of styles (23 Nov 2026). Archiving moves taste/styles/<key>.json to taste/styles/archived/:
# every script that globs taste/styles/*.json or reads taste.json then skips the style, with no change to it.

STYLES_DIR = ROOT / 'taste' / 'styles'
ARCHIVED = STYLES_DIR / 'archived'
_hist = {}     # {style: (cache key, answer)}: the history is read from files and git, so it is kept until one changes


def archived_keys():
    return sorted(p.stem for p in ARCHIVED.glob('*.json')) if ARCHIVED.is_dir() else []


def style_busy(key):
    """Why a style cannot be switched off right now (a run or a distil round is using it), or ''."""
    with _QLOCK:
        queued = any(key in (s.get('styles') or []) for s in QUEUE)
        running = bool(CUR.get('running')) and key in (CUR.get('styles') or [])
    if running or queued:
        return 'a run that uses it is ' + ('running' if running else 'waiting in the queue')
    run = current_run()
    # a proposal that is ready and waits for Marc does not lock it (23 Nov 2026): switching off sets it aside
    if run and run['styles'].get(key, {}).get('status') in ('waiting', 'thinking'):
        return 'Codex is working on suggestions for it'
    return ''


def rebuild_taste():
    import subprocess
    r = subprocess.run([PY, '-I', str(ROOT / 'scripts' / 'build_taste.py'), str(ROOT)], cwd=ROOT,
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        raise ApiError(500, 'build_taste.py failed: ' + (r.stderr or r.stdout).strip()[-300:])


def _shelve_proposal(key, off):
    """Off: a suggestion waiting for this style is set aside (skipped, why 'switched off'). On again: it comes back."""
    run = current_run()
    card = (run or {}).get('styles', {}).get(key)
    if not card:
        return
    if off and card.get('status') == 'ready':
        card.update(status='skipped', why='switched off')
    elif not off and card.get('status') == 'skipped' and card.get('why') == 'switched off':
        card['status'] = 'ready'
        card.pop('why', None)
    else:
        return
    _save_run(run)


def set_archived(key, off):
    """Switch a style off (move its file to archived/) or on again. Logged like the other style edits."""
    import time
    if not key or '/' in key or '\\' in key or key.startswith('.'):
        raise ApiError(400, f'unknown style "{key}"')
    live, shelf = STYLES_DIR / f'{key}.json', ARCHIVED / f'{key}.json'
    src, dst = (live, shelf) if off else (shelf, live)
    with LOCK:
        if not src.is_file():
            if dst.is_file():
                raise ApiError(409, f'"{key}" is already {"off" if off else "on"}')
            raise ApiError(404, f'unknown style "{key}"')
        if dst.exists():
            raise ApiError(409, f'a style called "{key}" exists already')
        if off and (why := style_busy(key)):
            raise ApiError(409, f'Cannot switch it off now: {why}')
        name = read_json(src, {}).get('name', key)
        ARCHIVED.mkdir(parents=True, exist_ok=True)
        os.replace(src, dst)
        try:
            rebuild_taste()
        except ApiError:
            os.replace(dst, src)   # leave things as they were
            raise
        _shelve_proposal(key, off)
        edits = read_json(STYLE_EDITS, [])
        rec = {'id': f'{int(time.time() * 1000)}', 'style': key, 'at': time.strftime('%Y-%m-%d %H:%M'),
               'change': f'Switched {name} {"off" if off else "on"}', 'summary': '', 'how': 'archive' if off else 'unarchive',
               'before': {}, 'after': {}, 'source': None, 'undone': False}
        edits.append(rec)
        write_json(STYLE_EDITS, edits)
        backup_style(rec)
    return rec


_created = {'key': None, 'dates': {}}


def git_added():
    """{style: 'YYYY-MM-DD HH:MM'}: the first commit that added each style file, in this repo or in taste/ (private).
    One git log per repo, read again only when one of them has a new commit."""
    import subprocess
    repos = ((ROOT, 'taste/styles'), (ROOT / 'taste', 'styles'))
    stamp = tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in (repo / '.git' / 'logs' / 'HEAD' for repo, _ in repos))
    if _created['key'] == stamp:
        return _created['dates']
    dates = {}
    for repo, folder in repos:
        if not (repo / '.git').exists():
            continue
        try:
            r = subprocess.run(['git', '-C', str(repo), 'log', '--no-renames', '--diff-filter=A', '--format=|%aI', '--name-only', '--', folder],
                               capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=10)
        except Exception:
            continue
        at = ''
        for line in r.stdout.splitlines() if r.returncode == 0 else []:
            if line.startswith('|'):
                at = line[1:17].replace('T', ' ')
            elif line.endswith('.json'):
                key = line.rsplit('/', 1)[-1][:-5]
                dates[key] = min(dates.get(key, at), at)
    _created.update(key=stamp, dates=dates)
    return dates


def style_created():
    """When each style was created, for "newest first": the app's own log (new, fork, merge, not undone), else git."""
    logged = {}
    for e in read_json(STYLE_EDITS, []):
        if e.get('how') in ('new', 'fork', 'merge') and not e.get('undone'):
            logged.setdefault(e['style'], e['at'])
    return {**git_added(), **logged}


def style_runs():
    """{style: [batch rows]}: per style and batch, the images made, their latest marks and when the batch began.
    A row: {batch, date, first ('YYYY-MM-DD HH:MM'), images, up, down, kept, imgs: [(at, mark)],
    files: [(at, order made, image name)]}."""
    marks = {k: v['rating'] for k, v in saved_ratings().items()}
    kept = kept_set()
    per = {}
    if rate.RUNS.exists():
        rows = {}
        for r in runs_rows():
            rows[(r['batch'], r['name'])] = r   # the last row per image wins
        for n, ((batch, name), r) in enumerate(rows.items()):
            if r['ok'] != 'yes' or not r['style'] or not (BASE / batch / f'{name}.png').is_file():
                continue
            at = f"{r['date']} {r['time'] or '00:00'}"
            b = per.setdefault(r['style'], {}).setdefault(batch, {'batch': batch, 'date': r['date'], 'first': at, 'images': 0,
                                                                  'up': 0, 'down': 0, 'kept': 0, 'imgs': [], 'files': []})
            m = marks.get((batch, name))
            b['first'] = min(b['first'], at)
            b['images'] += 1
            b['up'] += m == 'keep'
            b['down'] += m == 'no'
            b['kept'] += (batch, name) in kept
            b['imgs'].append((at, m))
            b['files'].append((at, n, name))
    return {k: sorted(v.values(), key=lambda b: (b['first'], b['batch'])) for k, v in per.items()}


def rate_of(up, down):
    return {'up': up, 'down': down, 'n': up + down, 'rate': round(up / (up + down), 3) if up + down else None}


def newest_images(batches, n=4):
    """The style's n images made last, whatever their mark, as the page's thumbnails need them."""
    made = sorted(((at, i, b['batch'], name) for b in batches for at, i, name in b['files']), reverse=True)[:n]
    return [{'batch': batch, 'file': f'{name}.png', 'mtime': int((BASE / batch / f'{name}.png').stat().st_mtime)}
            for _, _, batch, name in made]


def styles_overview():
    """One row per style (on and off) for the Styles page: its newest images, thumbs-up rate, kept, last run, sparkline."""
    runs = style_runs()
    out = []
    for key, on in [(k, True) for k in sorted(p.stem for p in STYLES_DIR.glob('*.json'))] + [(k, False) for k in archived_keys()]:
        s = read_json((STYLES_DIR if on else ARCHIVED) / f'{key}.json', {})
        bs = runs.get(key, [])
        up, down = sum(b['up'] for b in bs), sum(b['down'] for b in bs)
        marked = [b for b in bs if b['up'] + b['down']][-8:]
        out.append({'key': key, 'name': s.get('name', key), 'palette': s.get('palette', [])[:5], 'on': on,
                    'images': sum(b['images'] for b in bs), 'batches': len(bs), **rate_of(up, down),
                    'kept': sum(b['kept'] for b in bs), 'last': max((b['first'] for b in bs), default=''),
                    'spark': [rate_of(b['up'], b['down'])['rate'] for b in marked],
                    'thumbs': newest_images(bs), 'busy': style_busy(key) if on else ''})
    return {'styles': out}


def git_events(key):
    """Commits that added or changed the style file: the public repo (older history) and taste/ (the private repo)."""
    import subprocess
    out, private_root = [], None
    for repo, path in ((ROOT, f'taste/styles/{key}.json'), (ROOT / 'taste', f'styles/{key}.json')):
        try:
            r = subprocess.run(['git', '-C', str(repo), 'log', '--diff-filter=AM', '--format=%aI|%s', '--', path],
                               capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=10)
            lines = r.stdout.splitlines() if r.returncode == 0 else []
            if repo != ROOT and lines:
                root = subprocess.run(['git', '-C', str(repo), 'log', '--max-parents=0', '--format=%aI'],
                                      capture_output=True, text=True, timeout=10).stdout.split()
                private_root = root[0] if root else None
        except Exception:
            lines = []
        for line in lines:
            iso, _, subject = line.partition('|')
            if subject.startswith(style_save.MARK):   # made by the app itself: the edit log above says it better
                continue
            out.append({'at': iso[:16].replace('T', ' '), 'iso': iso, 'kind': 'commit', 'title': subject, 'private': repo != ROOT})
    # the move to the private repo only re-adds the file: when the public history says more, leave that commit out
    if any(not e['private'] for e in out) and private_root:
        out = [e for e in out if not (e['private'] and e['iso'] == private_root)]
    return out


def style_history(key):
    on = (STYLES_DIR / f'{key}.json').is_file()
    if not on and not (ARCHIVED / f'{key}.json').is_file():
        raise ApiError(404, f'unknown style "{key}"')
    path = (STYLES_DIR if on else ARCHIVED) / f'{key}.json'
    stamp = lambda p: p.stat().st_mtime_ns if p.exists() else 0  # noqa: E731
    cache_key = tuple(stamp(p) for p in (path, rate.RUNS, rate.RATINGS, STYLE_EDITS, KEPT, ROOT / '.git' / 'logs' / 'HEAD',
                                         ROOT / 'taste' / '.git' / 'logs' / 'HEAD')) \
        + (len([p for p in BASE.iterdir() if p.is_dir()]) if BASE.exists() else 0,)
    # never kept with the answer: a run can start, or a picture be added, without any of those files changing
    live = lambda ans: {**ans, 'refs': style_refs(key), 'busy': style_busy(key) if on else ''}  # noqa: E731
    hit = _hist.get(key)
    if hit and hit[0] == cache_key:
        return live(hit[1])
    batches = style_runs().get(key, [])
    edits = [e for e in read_json(STYLE_EDITS, []) if e.get('style') == key]
    kinds = {'new': 'created', 'fork': 'fork', 'merge': 'merge', 'codex': 'edit', 'words': 'edit', 'distil': 'distil', 'restore': 'restore', 'pictures': 'pictures', 'archive': 'off', 'unarchive': 'on', 'rename': 'rename'}
    cur = read_json(path, {})
    vers = {e['id']: (snap, ch, pv) for e, snap, ch, pv in style_versions(cur, edits)}
    newest = next((e['id'] for e, *_ in reversed(style_versions(cur, edits))), None)
    events = []
    for e in edits:
        events.append({'at': e['at'], 'kind': kinds.get(e.get('how'), 'edit'), 'title': e.get('change', ''),
                       'detail': e.get('summary', ''), 'undone': bool(e.get('undone')), 'id': e.get('id'),
                       **({'fed': [f'/ref/{key}/{n}' for n in e.get('fed') or [] if (REFS / key / n).is_file()], 'fed_n': len(e.get('fed') or [])}
                          if e.get('how') == 'pictures' else {}),
                       **({'of': (e.get('source') or {}).get('from_name') or (e.get('source') or {}).get('from', ''),
                           'of_version': (e.get('source') or {}).get('version', '')} if e.get('how') == 'fork' else
                          {'of': ' + '.join((e.get('source') or {}).get('from_names') or (e.get('source') or {}).get('from') or [])}
                          if e.get('how') == 'merge' else {}),
                       **({'version': {'recipe': vers[e['id']][0], 'changed': vers[e['id']][1], 'current': e['id'] == newest,
                                       'prev': {k: vers[e['id']][2].get(k) for k in vers[e['id']][1]}}} if e['id'] in vers else {})})
    for e in read_json(STYLE_EDITS, []):   # forks made from this style: "Forked into <Fork>"
        if e.get('how') == 'fork' and (e.get('source') or {}).get('from') == key:
            events.append({'at': e['at'], 'kind': 'fork-out', 'title': e.get('change', ''), 'detail': e.get('summary', ''),
                           'undone': bool(e.get('undone')), 'id': e.get('id'), 'of': (e.get('after') or {}).get('name', e['style'])})
    for e in read_json(STYLE_EDITS, []):   # merges made from this style: "Merged into <New style>"
        if e.get('how') == 'merge' and key in ((e.get('source') or {}).get('from') or []):
            events.append({'at': e['at'], 'kind': 'merge-out', 'title': e.get('change', ''), 'detail': e.get('summary', ''),
                           'undone': bool(e.get('undone')), 'id': e.get('id'), 'of': (e.get('after') or {}).get('name', e['style'])})
    commits = git_events(key)
    if not any(e['kind'] in ('created', 'fork', 'merge') and not e['undone'] for e in events) and commits:
        min(commits, key=lambda c: c['iso'])['kind'] = 'created'
    events += [{k: v for k, v in c.items() if k not in ('iso', 'private')} | {'undone': False} for c in commits]
    events.sort(key=lambda e: (e['at'], e.get('id') or ''))
    imgs = sorted((i for b in batches for i in b['imgs']), key=lambda i: i[0])   # by time only: marks can be None
    steps = [e for e in events if not e['undone'] and e['kind'] not in ('fork-out', 'merge-out', 'rename')]   # none of these changes the recipe
    cuts = [e['at'] for e in steps]

    def segment(lo, hi):   # images made from lo (included) to hi (excluded): the thumbs-up rate and n
        sel = [m for at, m in imgs if (lo is None or at >= lo) and (hi is None or at < hi)]
        return {**rate_of(sel.count('keep'), sel.count('no')), 'images': len(sel)}
    for i, e in enumerate(steps):
        e['before'] = segment(cuts[i - 1] if i else None, e['at'])
        e['after'] = segment(e['at'], cuts[i + 1] if i + 1 < len(cuts) else None)
    for e in events:
        if e['undone'] or e['kind'] in ('fork-out', 'merge-out', 'rename'):
            e['before'] = e['after'] = None
        e['index'] = sum(1 for b in batches if b['first'] < e['at'])   # it sits after this many batches
    rows = [{k: v for k, v in b.items() if k not in ('imgs', 'files')} | rate_of(b['up'], b['down']) for b in batches]
    up, down = sum(b['up'] for b in batches), sum(b['down'] for b in batches)
    ans = {'key': key, 'on': on, 'name': cur.get('name', key), 'palette': cur.get('palette', []),
           'recipe': {k: cur[k] for k in EDITABLE if k in cur}, 'events': events, 'batches': rows,
           'total': {'images': sum(b['images'] for b in batches), 'kept': sum(b['kept'] for b in batches), **rate_of(up, down)}}
    _hist[key] = (cache_key, ans)
    return live(ans)


def style_refs(key):
    """The reference images Marc made the style from (laptop only, git-ignored): /ref/<style>/ref-N.jpg, in order."""
    import re
    folder = REFS / key
    names = [p.name for p in folder.glob('ref-*.jpg')] if not key.startswith('.') and folder.is_dir() else []
    return [f'/ref/{key}/{n}' for n in sorted(names, key=lambda n: int(re.sub(r'\D', '', n) or 0))]


# ---------------------------------------------------------------- HTTP

class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def with_model(spec, body):
    """Sets the spec's model and route (25 Nov 2026). Made with: body.model (one of MODELS), or the older body.route;
    a finish, retry or resume keeps the model of the run it continues unless the page says otherwise; else ChatGPT.
    Local only: anything but the 3 local models is refused."""
    m = body.get('model') if body.get('model') in MODELS else body.get('route') if body.get('route') in ('codex', 'cloudflare') else None
    if not m and body.get('kind') in ('finish', 'retry', 'resume'):
        rec = run_record(spec.get('batch', '')) or {}
        m = rec.get('model') if rec.get('model') in MODELS else rec.get('route') if rec.get('route') in MODELS else None
    m = m or spec.get('model') or 'codex'
    if local_only() and m not in LOCAL_MODELS:
        raise ApiError(409, 'Local only is on: pick a model on this laptop (or turn Local only off on the Models page).')
    if m == 'cloudflare' and not cf_run.creds():
        raise ApiError(409, 'Connect Cloudflare first (New run, Model: FLUX).')
    spec.update(model=m, route=MODELS[m]['route'])
    badge = MODELS[m]['badge']
    if m != 'codex' and spec.get('title') and badge not in spec['title']:
        spec['title'] += f' · {badge}'
    return spec


class Handler(BaseHTTPRequestHandler):
    server_version = 'taste-app'

    # Routes: (method, first path part) -> method name. Kept as a table so the API reads at a glance.
    ROUTES = {
        ('GET', 'api/batches'): 'get_batches',
        ('GET', 'api/batch'): 'get_batch',
        ('GET', 'api/titles'): 'get_titles',
        ('POST', 'api/batch/title'): 'post_batch_title',
        ('GET', 'api/styles'): 'get_styles',
        ('GET', 'api/styles/overview'): 'get_styles_page',
        ('GET', 'api/styles/history'): 'get_style_history',
        ('POST', 'api/styles/switch'): 'post_style_switch',
        ('POST', 'api/style/rename'): 'post_style_rename',
        ('PUT', 'api/mark'): 'put_mark',
        ('POST', 'api/keep'): 'post_keep',
        ('POST', 'api/image/style'): 'post_image_style',
        ('POST', 'api/image/style/undo'): 'post_image_style_undo',
        ('GET', 'api/kept'): 'get_kept',
        ('POST', 'api/publish'): 'post_publish',
        ('GET', 'api/gallery-site'): 'get_gallery_site',
        ('POST', 'api/gallery-site/retry'): 'post_gallery_retry',
        ('GET', 'api/leaning'): 'get_leaning',
        ('POST', 'api/remove'): 'post_remove',
        ('POST', 'api/remove/undo'): 'post_remove_undo',
        ('POST', 'api/save'): 'post_save',
        ('GET', 'api/allowance'): 'get_allowance',
        ('POST', 'api/cloudflare/connect'): 'post_cloudflare_connect',
        ('POST', 'api/cloudflare/disconnect'): 'post_cloudflare_disconnect',
        ('GET', 'api/blocked'): 'get_blocked',
        ('POST', 'api/blocked/flux'): 'post_blocked_flux',
        ('POST', 'api/guess'): 'post_guess',
        ('POST', 'api/variations'): 'post_variations',
        ('POST', 'api/remix'): 'post_remix',
        ('POST', 'api/remix/plan'): 'post_remix_plan',
        ('POST', 'api/picture'): 'post_picture',
        ('POST', 'api/adjust'): 'post_adjust',
        ('GET', 'api/remix/palettes'): 'get_remix_palettes',
        ('GET', 'api/moves'): 'get_moves',
        ('POST', 'api/run'): 'post_run',
        ('GET', 'api/stopped'): 'get_stopped',
        ('GET', 'api/image-limit'): 'get_image_limit',
        ('POST', 'api/resume-all'): 'post_resume_all',
        ('POST', 'api/preview'): 'post_preview',
        ('POST', 'api/stop'): 'post_stop',
        ('POST', 'api/pause'): 'post_pause',
        ('POST', 'api/queue/cancel'): 'post_queue_cancel',
        ('POST', 'api/queue/resume'): 'post_queue_resume',
        ('POST', 'api/queue/move'): 'post_queue_move',
        ('POST', 'api/queue/now'): 'post_queue_now',
        ('POST', 'api/batch/start-again'): 'post_start_again',
        ('POST', 'api/text/subjects'): 'post_text_subjects',
        ('POST', 'api/text/rewrite'): 'post_text_rewrite',
        ('POST', 'api/reveal'): 'post_reveal',
        ('GET', 'api/notes'): 'get_notes',
        ('POST', 'api/notes/delete'): 'post_notes_delete',
        ('POST', 'api/notes'): 'post_notes',
        ('POST', 'api/ux'): 'post_ux',
        ('POST', 'api/style/propose'): 'post_style_propose',
        ('POST', 'api/style/apply'): 'post_style_apply',
        ('POST', 'api/style/undo'): 'post_style_undo',
        ('POST', 'api/style/restore'): 'post_style_restore',
        ('POST', 'api/style/new/propose'): 'post_style_new_propose',
        ('POST', 'api/style/new/create'): 'post_style_new_create',
        ('POST', 'api/style/fork/propose'): 'post_style_fork_propose',
        ('POST', 'api/style/fork/create'): 'post_style_fork_create',
        ('POST', 'api/style/merge/propose'): 'post_style_merge_propose',
        ('POST', 'api/style/merge/create'): 'post_style_merge_create',
        ('GET', 'api/style/edits'): 'get_style_edits',
        ('GET', 'api/distil/state'): 'get_distil_state',
        ('POST', 'api/distil/run'): 'post_distil_run',
        ('POST', 'api/distil/decide'): 'post_distil_decide',
        ('POST', 'api/distil/mark'): 'post_distil_mark',
        ('GET', 'api/job'): 'get_job',
        ('GET', 'api/overview'): 'get_overview',
        ('GET', 'api/wallpapers'): 'get_wallpapers',
        ('GET', 'api/wallpaper/style'): 'get_wallpaper_style',
        ('GET', 'api/wallpaper/progress'): 'get_wallpaper_progress',
        ('PUT', 'api/wallpaper/mark'): 'put_wallpaper_mark',
        ('GET', 'api/distil'): 'get_distil',
        ('GET', 'api/gallery'): 'get_gallery',
        ('GET', 'api/history'): 'get_history',
        ('GET', 'api/midjourney'): 'get_midjourney',
        ('GET', 'api/e2e'): 'get_e2e',
        ('GET', 'api/style-backup'): 'get_style_backup',
        ('GET', 'api/models'): 'get_models',
        ('GET', 'api/models/style'): 'get_models_style',
        ('POST', 'api/models/default'): 'post_models_default',
        ('POST', 'api/models/local-only'): 'post_models_local_only',
    }

    def log_message(self, fmt, *args):  # quiet: only errors reach the console
        if args and str(args[1])[:1] in '45':
            sys.stderr.write('%s %s\n' % (self.command, fmt % args))

    # -- plumbing

    def check_host(self):
        """Reject requests whose Host is not this machine (blocks DNS-rebinding tricks from web pages)."""
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0]
        if host not in ('127.0.0.1', 'localhost'):
            raise ApiError(403, 'local use only')

    def read_body(self, limit=100_000):
        """JSON body of a write. Writes need the page's own header: a page on another site can't add it
        without a CORS preflight, which this server never answers, so only the taste page can write."""
        if self.headers.get('X-Taste-App') != '1' or 'application/json' not in (self.headers.get('Content-Type') or ''):
            raise ApiError(403, 'writes only from the taste page')
        n = int(self.headers.get('Content-Length') or 0)
        if n > limit:
            raise ApiError(413, 'request too large')
        try:
            return json.loads(self.rfile.read(n) or b'{}')
        except json.JSONDecodeError:
            raise ApiError(400, 'bad JSON')

    def image_from(self, body):
        """(batch, name) from a request body, checked: the image must exist and not be saved yet."""
        batch, name = str(body.get('batch', '')), str(body.get('name', ''))
        if not is_batch(batch) or name not in image_names(batch):
            raise ApiError(404, f'no image "{name}" in batch "{batch}"')
        if (batch, name) in saved_ratings():
            raise ApiError(409, 'this image is rated: take the mark back first')
        return batch, name

    def send(self, status, body, ctype='application/json', cache=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', cache or 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, cache=None):
        self.send(200, path.read_bytes(), TYPES.get(path.suffix.lower(), 'application/octet-stream'), cache)

    def handle_any(self, method):
        with _ALOCK:
            ACTIVE[0] += 1
        try:
            self.answer(method)
        finally:
            with _ALOCK:
                ACTIVE[0] -= 1

    def answer(self, method):
        try:
            self.check_host()
            path = unquote(urlparse(self.path).path).strip('/')
            parts = path.split('/')
            # 1. API
            for (m, prefix), fn in sorted(self.ROUTES.items(), key=lambda kv: -len(kv[0][1])):   # longest path first
                if m == method and (path == prefix or path.startswith(prefix + '/')):
                    args = [p for p in path[len(prefix):].split('/') if p]
                    return self.send(200, getattr(self, fn)(*args))
            if method != 'GET':
                if path.startswith('api/') and code_stamp() > BORN[0]:   # the page is newer than this server (24 Nov 2026)
                    raise ApiError(409, 'the app was just updated and restarts by itself once the current run ends; try again then')
                raise ApiError(404, 'not found')
            # 2. Images and thumbnails: /img/<batch>/<file>, /thumb/<batch>/<file>
            if parts[0] in ('img', 'thumb') and len(parts) == 3:
                batch, file = parts[1], parts[2]
                if not is_batch(batch) or file.startswith('.') or not (BASE / batch / file).is_file() \
                        or Path(file).suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp'):
                    raise ApiError(404, 'no such image')
                # The URL carries ?v=<mtime>, so the browser may keep the file: a new image gets a new URL.
                src = thumbnail(batch, file) if parts[0] == 'thumb' else BASE / batch / file
                return self.send_file(src, cache='private, max-age=31536000, immutable')
            # 2w. Your wallpapers, by id (never by path): /wall/thumb/<id> the small copy, /wall/img/<id> the original
            if parts[0] == 'wall' and len(parts) == 3 and re.fullmatch(r'[0-9a-f]{20}', parts[2]):
                keep = 'private, max-age=31536000, immutable'   # the address carries ?v=<mtime>
                if parts[1] == 'thumb':
                    small = wallpapers.thumb(parts[2])
                    if small:
                        return self.send(200, small, 'image/jpeg', keep)
                it = wallpapers.item(parts[2]) if parts[1] == 'img' else None
                if not it or not it['path'].is_file():
                    raise ApiError(404, 'no such image')
                if it['path'].suffix.lower() in ('.tif', '.tiff'):   # browsers can't draw TIFF
                    from PIL import Image
                    buf = io.BytesIO()
                    with Image.open(it['path']) as im:
                        im.convert('RGB').save(buf, 'JPEG', quality=92)
                    return self.send(200, buf.getvalue(), 'image/jpeg', keep)
                return self.send_file(it['path'], cache=keep)
            # 2a. A batch as one zip: /zip/<batch>?files=a.png,b.png (no files: every image; 23 Nov 2026). PNGs are already
            #     compressed, so they are stored as they are: fast, same size.
            if parts[0] == 'zip' and len(parts) == 2:
                batch = parts[1]
                if not is_batch(batch):
                    raise ApiError(404, f'no batch "{batch}"')
                images = {f'{n}.png' for n in image_names(batch)}   # the batch's own images: no seed, no sheet
                asked = parse_qs(urlparse(self.path).query).get('files', [''])[0]
                files = sorted(images & set(asked.split(','))) if asked else sorted(images)
                if not files:
                    raise ApiError(404, 'no images to zip')
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, 'w', zipfile.ZIP_STORED) as z:
                    for f in files:
                        z.write(BASE / batch / f, f)
                self.send_response(200)
                body = buf.getvalue()
                self.send_header('Content-Type', 'application/zip')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Content-Disposition', f'attachment; filename="{batch}.zip"')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(body)
                return
            # 2b. Reference images of a style: /ref/<style>/ref-N.jpg
            if parts[0] == 'ref' and len(parts) == 3:
                folder, file = parts[1], parts[2]
                f = REFS / folder / file
                if folder.startswith('.') or not (file.startswith('ref-') and file.endswith('.jpg')) or not f.is_file():
                    raise ApiError(404, 'no such image')
                return self.send_file(f, cache='private, max-age=3600')
            # 3. The page itself: / -> app/index.html, anything else from app/
            target = (APP_DIR / (path or 'index.html')).resolve()
            if APP_DIR.resolve() not in target.parents or not target.is_file():
                raise ApiError(404, 'not found')
            return self.send_file(target)
        except ApiError as e:
            self.send(e.status, {'error': str(e)})
        except Exception as e:  # report, keep serving
            self.send(500, {'error': f'{type(e).__name__}: {e}'})

    def do_GET(self):
        self.handle_any('GET')

    def do_POST(self):
        self.handle_any('POST')

    def do_PUT(self):
        self.handle_any('PUT')

    # -- API handlers: return plain data, the plumbing turns it into JSON

    def get_batches(self):
        return {'batches': list_batches()}

    def get_titles(self):
        """Every batch title in titles.json: {batch: title}. The pages that only know a folder name use it."""
        return {'titles': {b: e['title'] for b, e in read_titles().items()}}

    def post_batch_title(self):
        """Marc's own title for a batch: {batch, title}. His edit is never overwritten by the namer. An empty title
        gives the batch back to the automatic one (the entry goes, and the namer names it again when idle)."""
        body = self.read_body()
        batch = str(body.get('batch', ''))
        if not is_batch(batch):
            raise ApiError(404, f'no batch "{batch}"')
        title = clean(body.get('title'), 60)
        saved = set_title(batch, title, 'marc')
        if not title:
            if not DRY_RUN and batch not in NAME_RECENT:
                NAME_RECENT.append(batch)
            NAMER_WAKE.set()
        return {'batch': batch, 'title': (saved or {}).get('title') or shown_title(batch), 'by': (saved or {}).get('by', ''),
                'reset': not title}

    def get_batch(self, batch=''):
        if not is_batch(batch):
            raise ApiError(404, f'no batch "{batch}"')
        images = batch_images(batch)
        lin = lineage()
        children = []
        for c, src in sorted(lin.items()):
            if src.get('batch') == batch:
                names = image_names(c)
                children.append({'batch': c, 'file': src['file'], 'kind': kind_of_batch(c, [], run_record(c)),
                                 'images': len(names), 'preview': names[0] + '.png' if names else None})
        unmade = unmade_images(batch, {im['name'] for im in images})
        return {**summary(batch, images), 'items': images, 'run': run_record(batch), 'parent': lin.get(batch),
                'children': children, 'failed': failed_images(batch, {im['name'] for im in images}),
                'unmade': unmade[0], 'unmade_why': unmade[1], 'planned': len(unmade[0]) + len(images),
                'resume': limit_stopped(batch, {im['name'] for im in images}) if run_record(batch) else [],
                'path': str(BASE / batch), 'rel_path': f'generated/codex/{batch}'}

    def put_mark(self):
        """Mark one image, saved at once: {batch, name, rating: keep (up) | no (down) | null (take back), why}.
        Appends a row to ratings.csv (the latest row per image wins). An Up also makes the image an example of its style,
        a Down or a take-back takes it out (rate.append_ratings). Says which parts of the style's prompt the mark moves
        (scripts/leaning.py) and whether the image is an example now, so the page can tell Marc what it did."""
        body = self.read_body()
        batch, name = str(body.get('batch', '')), str(body.get('name', ''))
        if not is_batch(batch) or name not in image_names(batch):
            raise ApiError(404, f'no image "{name}" in batch "{batch}"')
        rating, why = body.get('rating'), ' '.join(str(body.get('why') or '').split())[:300]
        if rating not in (None, *rate.RATINGS_ALLOWED):
            raise ApiError(400, 'rating must be keep (up), no (down) or null')
        with LOCK:
            now = saved_ratings().get((batch, name))
            if rating is None:
                if now:
                    rate.append_ratings(batch, [(name, 'cleared', '')], allow_clear=True)
            elif not now or now['rating'] != rating or now['why'] != why:
                rate.append_ratings(batch, [(name, rating, why)])
        threading.Thread(target=maybe_auto_distil, daemon=True).start()
        run = batch_runs(batch).get(name, {})
        from leaning import matched_axes
        return {'ok': True, 'style': run.get('style', ''), 'kept': (batch, name) in kept_set(), 'moves': matched_axes(run.get('style', ''), run.get('prompt', '')),
                'since_last': len(rate.since_last()), 'due': rate.DUE}

    def post_image_style(self):
        """Set style… in the large view: {batch, names, style}. Only images with no style change: see set_style."""
        body = self.read_body()
        batch, style, names = str(body.get('batch', '')), str(body.get('style', '')), body.get('names')
        if not is_batch(batch):
            raise ApiError(404, f'no batch "{batch}"')
        if not re.fullmatch(r'[\w-]+', style) or not (STYLES_DIR / f'{style}.json').is_file():
            raise ApiError(400, f'no style "{style}" is switched on')
        if not isinstance(names, list) or not set(map(str, names)) & set(image_names(batch)):
            raise ApiError(404, 'no such image in this batch')
        return set_style(batch, [str(n) for n in names], style)

    def post_image_style_undo(self):
        return {'ok': True, 'names': undo_set_style(str(self.read_body().get('id', '')))['names']}

    def post_keep(self):
        """The star on a style's page: put one image in its style's examples or take it out, its rating untouched:
        {batch, name, kept: true|false}. An Up does the first by itself (put_mark)."""
        body = self.read_body()
        batch, name = str(body.get('batch', '')), str(body.get('name', ''))
        if not is_batch(batch) or name not in image_names(batch):
            raise ApiError(404, f'no image "{name}" in batch "{batch}"')
        style = batch_runs(batch).get(name, {}).get('style', '')
        want = bool(body.get('kept'))
        if want and not style:
            raise ApiError(400, 'this image has no style to be an example of')
        with LOCK:
            count = examples.set_example(batch, name, style, want)
        return {'ok': True, 'kept': want, 'style': style, 'count': count}

    def post_publish(self):
        """Pick (or take back) one image for the public gallery site: {batch, name, published: true|false}.
        Only the file generated/codex/publish.json changes; scripts/publish.py reads it."""
        body = self.read_body()
        batch, name = str(body.get('batch', '')), str(body.get('name', ''))
        if not is_batch(batch) or name not in image_names(batch):
            raise ApiError(404, f'no image "{name}" in batch "{batch}"')
        style = batch_runs(batch).get(name, {}).get('style', '')
        want = bool(body.get('published'))
        with LOCK:
            rest = [k for k in publish_list() if (k['batch'], k['name']) != (batch, name)]
            if want:
                import time
                rest.append({'batch': batch, 'name': name, 'style': style, 'at': time.strftime('%Y-%m-%d %H:%M')})
            write_json(PUBLISH, rest)
        if gallery_on():
            gallery_sync.request()
        schedule_gallery_sync()
        return {'ok': True, 'published': want, 'count': len(rest), 'live': gallery_sync.SWITCH.exists()}

    def get_gallery_site(self):
        return gallery_site()

    def post_gallery_retry(self):
        """Try again after a failed update of the public site: now, not after the usual wait."""
        self.read_body()
        if not gallery_on():
            raise ApiError(409, 'A dry run does not update the site.')
        if _gallery_timer[0]:
            _gallery_timer[0].cancel()
        gallery_sync.request()
        run_gallery_sync('Try again in the app')
        return {'ok': True}

    def get_kept(self):
        """How many examples each style has (the New run page offers to send them along)."""
        counts = {}
        for k in kept_list():
            if k.get('style') and (BASE / k['batch'] / f"{k['name']}.png").is_file():
                counts[k['style']] = counts.get(k['style'], 0) + 1
        return {'counts': counts}

    def get_leaning(self, style=''):
        """What the ratings say per option of each style's prompt, and liked / disliked subjects."""
        from leaning import leaning, latest_marks
        taste = read_json(ROOT / 'taste' / 'taste.json', {}).get('styles', {})
        marks = latest_marks()
        keys = [style] if style else sorted(taste)
        return {'leaning': {k: leaning(k, taste, marks) for k in keys if k in taste}}

    def post_remove(self):
        """Send one image to the Recycle Bin: {batch, name}. Held 60 s for Undo (POST api/remove/undo {id}). A rating
        row stays. A published image is refused (the public site is Marc's)."""
        body = self.read_body()
        batch = str(body.get('batch', ''))
        if not is_batch(batch):
            raise ApiError(404, f'no batch "{batch}"')
        have = image_names(batch)
        with LOCK:
            name = str(body.get('name', ''))
            if name not in have:
                raise ApiError(404, f'no image "{name}" in batch "{batch}"')
            if (batch, name) in publish_set():
                raise ApiError(409, 'Take it out of the public gallery first')
            rid = remove_images(batch, [name])
        return {'ok': True, 'id': rid, 'count': 1, 'seconds': REMOVE_HOLD}

    def post_remove_undo(self):
        """Put back what POST api/remove took, while it is still held: {id}."""
        rid = str(self.read_body().get('id', ''))
        with LOCK:
            held = undo_removal(rid)
        return {'ok': True, 'count': len(held['names'])}

    def post_save(self):
        """Append the batch's drafts to ratings.csv then clear those drafts."""
        batch = str(self.read_body().get('batch', ''))
        if not is_batch(batch):
            raise ApiError(404, f'no batch "{batch}"')
        with LOCK:
            drafts = read_json(DRAFTS, {})
            mine = drafts.get(batch, {})
            saved, names = saved_ratings(), image_names(batch)
            marks = [(n, d['rating'], d.get('why', '')) for n, d in sorted(mine.items())
                     if d.get('rating') and n in names and (batch, n) not in saved]
            if not marks:
                raise ApiError(400, 'nothing to save: mark an image first')
            rows = rate.append_ratings(batch, marks)   # the one writer, shared with rate.py
            for n, _, _ in marks:
                mine.pop(n)
            if not mine:
                drafts.pop(batch, None)
            write_json(DRAFTS, drafts)
        return {'saved': len(rows), 'since_last': len(rate.since_last()), 'due': rate.DUE}

    def get_allowance(self):
        return allowance()

    def post_guess(self):
        body = self.read_body()
        return guess_styles(source_image(str(body.get('batch', '')), str(body.get('file', ''))))

    def post_variations(self):
        """Variations of one image: {batch, file, style, changes: [palette, subject, composition, mood] (or n: 3|4),
        subject, note, models: [..] or model}. One set (its own folder) per model, 25 Nov 2026. Queued."""
        body = {**self.read_body(), 'kind': 'variations'}
        models = [m for m in dict.fromkeys(body.get('models') or []) if m in MODELS]
        if len(models) <= 1:
            return self.post_run({**body, 'model': models[0] if models else body.get('model')})
        for m in models:   # check them all first, so a refusal queues nothing
            with_model({}, {'model': m})
        res, ids, now = None, [], bool(body.get('now'))
        for m in (models[::-1] if now else models):   # Run now puts each on top: backwards keeps their order
            with _QLOCK:
                spec = spec_variations({**body, 'model': m})
            res = enqueue(with_model(spec, {**body, 'model': m}), now=now)
            ids.append(res['queued_id'])
        return {**res, 'queued_ids': ids, 'runs': len(ids)}

    def post_remix(self):
        """Remix of one image (Remix and Variations merged, 25 Nov 2026): see spec_remix. {…, models: [..] or model}.
        One batch per model, each with the whole set. Queued."""
        body = {**self.read_body(), 'kind': 'remix'}
        body.setdefault('close', 'close')
        models = [m for m in dict.fromkeys(body.get('models') or []) if m in MODELS]
        if len(models) <= 1:
            return self.post_run({**body, 'model': models[0] if models else body.get('model')})
        for m in models:   # check them all first, so a refusal queues nothing
            with_model({}, {'model': m})
            with _QLOCK:
                spec_remix({**body, 'model': m})
        res, ids, now = None, [], bool(body.get('now'))
        for m in (models[::-1] if now else models):   # Run now puts each on top: backwards keeps their order
            with _QLOCK:
                spec = spec_remix({**body, 'model': m})
            res = enqueue(with_model(spec, {**body, 'model': m}), now=now)
            ids.append(res['queued_id'])
        return {**res, 'queued_ids': ids, 'runs': len(ids)}

    def post_picture(self):
        """Add a picture of yours (or a style's reference) as an image Remix can open on: see save_picture."""
        return save_picture(self.read_body(limit=25_000_000))

    def post_adjust(self):
        """Save what Adjust made as a new image: see save_adjusted."""
        return save_adjusted(self.read_body(limit=60_000_000))

    def post_remix_plan(self):
        """What a Remix would make, without making anything: the kinds of image (one prompt each), for the page's
        "Review the prompts". Same body as post_remix. Free."""
        body = self.read_body()
        src = source_image(str(body.get('batch', '')), str(body.get('file', '')))
        _, kinds, meta = remix_plan({**body, 'prompts': {}}, src, body.get('model'))
        return {'kinds': kinds, 'style': meta['style'], 'style_name': meta['style_name'], 'ref': meta['ref'], 'prompt': meta['base'], 'turns': meta['turns']}

    def get_moves(self):
        """The moves Remix offers (impossible physics, ordered view…), each with Marc's example image if any. Free."""
        return remix_moves()

    def get_remix_palettes(self, batch='', file='', style=''):
        """Palettes to offer when Remix changes the palette. Free."""
        return remix_palettes(batch, file, style)

    def post_run(self, body=None):
        """Queue one run. kind: batch | remix | redo | fix | retry | finish | resume | variations (see the spec_* helpers)."""
        body = body or self.read_body()
        models = [m for m in dict.fromkeys(body.get('models') or []) if m in MODELS]
        if body.get('kind') == 'batch' and len(models) > 1:
            return self.post_runs(body, models)
        make = {'batch': spec_batch, 'remix': spec_remix, 'retry': spec_retry,
                'finish': spec_finish, 'resume': spec_resume, 'variations': spec_variations, 'redo': spec_redo, 'fix': spec_fix}.get(body.get('kind'))
        if not make:
            raise ApiError(400, f'unknown kind "{body.get("kind")}"')
        with _QLOCK:
            spec = make(body)
        spec.pop('placeholders', None)
        return enqueue(with_model(spec, body), now=bool(body.get('now')))   # Made with: see with_model

    def post_runs(self, body, models):
        """New batch with several models (26 Nov 2026): the same settings, one queued run per model, each in its own
        folder. They share one set of written subjects (SHARED_SUBJECTS), so the models are compared like for like."""
        for m in models:   # check them all first, so a refusal queues nothing
            with_model({}, {**body, 'model': m})
        share = os.urandom(4).hex()
        res, ids, now = None, [], bool(body.get('now'))
        for m in (models[::-1] if now else models):   # Run now puts each on top: backwards keeps their order
            with _QLOCK:
                spec = spec_batch({**body, 'model': m})
            spec.pop('placeholders', None)
            res = enqueue(with_model({**spec, 'share': share}, {**body, 'model': m}), now=now)
            ids.append(res['queued_id'])
        return {**res, 'queued_ids': ids, 'runs': len(ids)}

    def post_cloudflare_connect(self):
        """Save the Cloudflare account ID and API token (Connect Cloudflare), after Cloudflare's free verify call.
        Kept in %USERPROFILE%\\.taste\\cloudflare.json, outside the repo; never logged or sent back."""
        body = self.read_body()
        account, token = str(body.get('account_id', '')).strip(), str(body.get('token', '')).strip()
        if not account or not token or len(account) > 64 or len(token) > 200 or not account.isalnum():
            raise ApiError(400, 'Paste the account ID (letters and numbers) and the API token.')
        ok, why = cf_run.verify(account, token)
        if not ok:
            raise ApiError(400, why)
        cf_run.save_creds(account, token)
        return {'connected': True}

    def get_blocked(self):
        """Images Codex's filter blocked that no other model has tried yet (the bar on Batches)."""
        with _QLOCK:
            runs = all_blocked()
        return {'runs': runs, 'images': sum(len(r['names']) for r in runs), 'connected': bool(cf_run.creds())}

    def post_blocked_flux(self):
        """Queue the blocked images again with {model} (FLUX if none is named; 'codex' is a retry with ChatGPT,
        22 Dec 2026), one run per batch: {} for all, or {batch, name} for one tile."""
        body = self.read_body()
        model = body.get('model') if body.get('model') in MODELS else 'cloudflare'
        with_model({}, {'model': model})   # Local only and Cloudflare checks
        with _QLOCK:
            runs = all_blocked()
        if body.get('batch'):
            runs = [{'batch': r['batch'], 'names': [n for n in r['names'] if not body.get('name') or n == body['name']]}
                    for r in runs if r['batch'] == body['batch']]
        queued, images, res = 0, 0, None
        for r in runs:
            if not r['names']:
                continue
            try:
                with _QLOCK:
                    spec = spec_blocked_flux(r['batch'], r['names'], model)
                if model == 'codex':   # goes on by itself like any run (auto_retry); this click is the first try (2 Jan 2027)
                    spec['auto_tries'] = {n: 1 for n in spec['expected']}
            except ApiError:
                continue   # its state changed meanwhile
            res = enqueue(spec)
            queued, images = queued + 1, images + len(spec['expected'])
        if not queued:
            raise ApiError(404, f'Nothing blocked is left to try with {MODELS[model]["badge"]}.')
        return {**res, 'runs': queued, 'images': images}

    def post_cloudflare_disconnect(self):
        self.read_body()
        cf_run.forget_creds()
        return {'connected': False}

    def get_image_limit(self):
        return image_limit_now()

    def get_stopped(self):
        """Runs Codex's usage limit cut short, with what each still has to make (for "Resume all")."""
        with _QLOCK:
            runs = all_limit_stopped()
            auto = {r['batch']: at for r, at, _ in auto_resume_plan()}
        for r in runs:
            r['auto_at'] = auto.get(r['batch'])   # when it queues again by itself (epoch s), or None
        times = [r['auto_at'] for r in runs if r['auto_at']]
        return {'runs': runs, 'images': sum(len(r['names']) for r in runs),
                'auto_at': max(times) if times and len(times) == len(runs) else None}

    def post_resume_all(self):
        """Queue one resume run per batch the usage limit cut short, oldest first. One click on the Batches page."""
        self.read_body()
        queued, res, images = [], None, 0
        with _QLOCK:
            runs = all_limit_stopped()
        for r in runs:
            try:
                with _QLOCK:
                    spec = spec_resume({'batch': r['batch']})
            except ApiError:
                continue   # its state changed meanwhile (a run started, images arrived)
            res = enqueue(spec)
            queued.append(res['queued_id'])
            images += len(spec['expected'])
        if not queued:
            raise ApiError(409, 'nothing waits to be made again')
        return {**res, 'queued_ids': queued, 'runs': len(queued), 'images': images}

    def post_preview(self):
        """The prompts a batch would use, without running Codex (batch.py --dry-run). Missing subjects are
        filled with the style's own examples, marked, so the preview never spends anything."""
        import subprocess, tempfile
        spec = spec_batch(self.read_body(), preview=True)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / 'subjects.json'
            write_json(f, spec['subjects'])
            extra = []
            kept = {st: kept_paths(st) for st in spec['styles']} if spec['use_kept'] else {}
            if any(kept.values()):
                write_json(Path(tmp) / 'kept.json', {st: v for st, v in kept.items() if v})
                extra = ['--kept-refs', str(Path(tmp) / 'kept.json')]
            r = subprocess.run([PY, '-I', str(ROOT / 'scripts' / 'batch.py'), '--out', str(Path(tmp) / 'out'),
                                '--subjects', str(f), '--styles', ','.join(spec['styles']), '--n', str(spec['n']),
                                '--wildcards', str(spec['wildcards']), '--ratio', spec['ratio'], '--dry-run', *extra,
                                *(['--experimental'] if spec['experimental'] else [])],
                               cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        out = []
        for line in r.stdout.splitlines():
            if line.startswith('{'):
                d = json.loads(line)
                d['placeholder'] = d['name'] in spec['placeholders']
                out.append(d)
        if not out:
            raise ApiError(500, (r.stderr or r.stdout).strip()[-300:] or 'no prompts')
        return {'prompts': out}

    def post_stop(self):
        self.read_body()
        stop_current()
        return job_state()

    def post_pause(self):
        """Pause the app's run after the image being made ({now: true}: at once); Resume = POST /api/queue/resume."""
        pause_current(bool(self.read_body().get('now')))
        return job_state()

    def post_queue_cancel(self):
        qid = str(self.read_body().get('id', ''))
        with _QLOCK:
            before = len(QUEUE)
            QUEUE[:] = [s for s in QUEUE if s['id'] != qid]
            if len(QUEUE) == before:
                raise ApiError(404, 'not in the queue any more (it may have started)')
            save_queue()
        return job_state()

    def post_queue_move(self):
        """Up / down in the queue (24 Nov 2026): swap a waiting run with its neighbour; delta -1 up, +1 down."""
        body = self.read_body()
        qid, delta = str(body.get('id', '')), int(body.get('delta', 0))
        if delta not in (-1, 1):
            raise ApiError(400, 'delta must be -1 or 1')
        with _QLOCK:
            i = next((k for k, s in enumerate(QUEUE) if s['id'] == qid), None)
            if i is None:
                raise ApiError(404, 'not in the queue any more (it may have started)')
            j = i + delta
            if 0 <= j < len(QUEUE):
                QUEUE[i], QUEUE[j] = QUEUE[j], QUEUE[i]
                QUEUE[i].pop('now', None)   # moved by hand: an ordinary queued run again
                QUEUE[j].pop('now', None)
                save_queue()
        return job_state()

    def post_queue_now(self):
        """Run now on a queued run (20 Dec 2026): {id}. It goes first; the run going makes way after its image."""
        run_now(str(self.read_body().get('id', '')))
        return job_state()

    def post_start_again(self):
        """Start again on a paused or unfinished batch (20 Dec 2026): {batch, now}. Never a second run for it."""
        body = self.read_body()
        return start_again(str(body.get('batch', '')), now=bool(body.get('now')))

    def post_queue_resume(self):
        """Continue: lift a hold on the queue (a script-error hold that still doesn't compile comes back)."""
        self.read_body()
        with _QLOCK:
            lift_hold()
        _WAKE.set()
        return job_state()

    def post_text_subjects(self):
        """Codex writes fresh subjects for one style: {style, n, hint}. About 15 s; spends a little allowance."""
        body = self.read_body()
        style_file(str(body.get('style', '')))
        n = max(1, min(12, int(body.get('n') or 4)))
        return text_job('subjects', '--style', body['style'], '--n', str(n), '--hint', clean(body.get('hint'), 200),
                        *(['--wild'] if body.get('experimental') else []), wait=PAGE_WAIT)

    def post_text_rewrite(self):
        """Codex rewrites an image prompt: {prompt, change, keep: [...]}. About 15 s.
        No prompt on record: {batch, file, style?, change, keep} and Codex writes one from the image (23 Nov 2026)."""
        body = self.read_body()
        prompt, change = clean(body.get('prompt'), 4000), clean(body.get('change'), 400)
        if not change:
            raise ApiError(400, 'say what should change')
        keep = ', '.join(k for k in body.get('keep') or [] if k in KEEPABLE)
        if prompt:
            return text_job('rewrite', '--prompt', prompt, '--change', change, '--keep', keep, wait=PAGE_WAIT)
        img = source_image(str(body.get('batch', '')), str(body.get('file', '')))
        style = str(body.get('style') or '')
        style = style if re.fullmatch(r'[\w-]+', style) and (ROOT / 'taste' / 'styles' / f'{style}.json').is_file() else ''
        return text_job('rewrite', '--image', str(img), '--change', change, '--keep', keep,
                        *(['--style', style] if style else []))

    def post_reveal(self):
        """Open a batch folder in Windows Explorer (this machine only)."""
        import subprocess
        batch = str(self.read_body().get('batch', ''))
        if not is_batch(batch):
            raise ApiError(404, f'no batch "{batch}"')
        subprocess.Popen(['explorer.exe', str(BASE / batch)])
        return {'ok': True}

    def get_notes(self):
        return {'notes': read_json(NOTES, {'notes': []})['notes']}

    def post_notes(self):
        """A note for Claude Code: {text, style?, batch?, name?}. Claude reads them with scripts/notes.py."""
        import time
        body = self.read_body()
        text = ' '.join(str(body.get('text') or '').split())[:1000]
        if not text:
            raise ApiError(400, 'write the note first')
        style, batch, name = str(body.get('style') or ''), str(body.get('batch') or ''), str(body.get('name') or '')
        if style:
            style_file(style)
        if batch and not is_batch(batch):
            raise ApiError(404, f'no batch "{batch}"')
        if name and name not in image_names(batch):
            raise ApiError(404, f'no image "{name}" in "{batch}"')
        note = {'id': f'{int(time.time() * 1000)}', 'created': time.strftime('%Y-%m-%d %H:%M'), 'text': text,
                'style': style, 'batch': batch, 'name': name, 'status': 'open', 'answer': '', 'answered': ''}
        with LOCK:
            d = read_json(NOTES, {'notes': []})
            d['notes'].append(note)
            write_json(NOTES, d)
        return note

    def post_ux(self):
        """Usage log for UX research (15 Dec 2026): app/js/ux.js sends {events: [...]} in small batches (views, clicks,
        keys, popups, messages, errors, request timings). One JSON line per event in generated/ux/events-<yyyy-mm>.jsonl,
        on this laptop only. Nothing reads it in the app; Claude studies it when Marc asks for a UX review."""
        body = self.read_body(limit=200_000)
        events = body.get('events')
        if not isinstance(events, list):
            raise ApiError(400, 'events must be a list')
        lines = []
        for ev in events[:300]:
            if not isinstance(ev, dict) or not isinstance(ev.get('ev'), str):
                continue
            line = json.dumps(ev, ensure_ascii=False, separators=(',', ':'))
            if len(line) <= 4000:
                lines.append(line)
        if lines:
            UX_DIR.mkdir(parents=True, exist_ok=True)
            with UX_LOCK, open(UX_DIR / f'events-{time.strftime("%Y-%m")}.jsonl', 'a', encoding='utf-8') as fh:
                fh.write('\n'.join(lines) + '\n')
        return {'ok': True, 'saved': len(lines)}

    def post_notes_delete(self):
        """Take back a note Claude hasn't answered yet."""
        nid = str(self.read_body().get('id', ''))
        with LOCK:
            d = read_json(NOTES, {'notes': []})
            keep = [n for n in d['notes'] if not (n['id'] == nid and n['status'] == 'open')]
            if len(keep) == len(d['notes']):
                raise ApiError(404, 'no open note with that id (answered notes stay)')
            d['notes'] = keep
            write_json(NOTES, d)
        return {'ok': True}

    def post_style_propose(self):
        """Codex proposes an edit to one style: {style, change?, images?}. Read-only, ~15 s (30-60 s with pictures);
        nothing is written. With pictures (1-8 data URLs, saved as a draft) it is a clear shift towards them: the words
        are optional, and the palette comes back moved ~60% towards the colours measured from them.
        mode: 'widen' (28 Dec 2026) only adds: `added` = {field: [new lines]}, nothing rewritten, palette untouched."""
        body = self.read_body(limit=24_000_000)   # up to 8 images of ~1-2 MB as data URLs
        style, change = str(body.get('style', '')), clean(body.get('change'), 400)
        now = style_file(style)
        images = body.get('images')
        if not images:
            if not change:
                raise ApiError(400, 'say what should change')
            r = text_job('style', '--style', style, '--change', change)
            return {**r, 'before': {k: now.get(k) for k in r['changes']}}
        draft, paths = save_refs(images)
        args = ['style', '--style', style, '--images', *map(str, paths)]
        if change:
            args += ['--change', change]
        if body.get('mode') == 'widen':
            r = text_job(*args, '--widen')
            return {**r, 'draft': draft, 'fed': len(paths), 'before': {k: now.get(k) for k in r['added']}}
        r = text_job(*args)
        cur = [c for c in now.get('palette') or [] if re.fullmatch(r'#[0-9a-fA-F]{6}', str(c))]
        measured = measured_palette(paths, max(5, len(cur)))
        if len(cur) >= 3 and len(measured) >= 3:
            blended = blend_palette(cur, measured)
            if blended != cur:
                r['changes'] = {**r['changes'], 'palette': blended}
        return {**r, 'draft': draft, 'fed': len(paths), 'before': {k: now.get(k) for k in r['changes']}}

    def post_style_apply(self):
        """Apply an edit Marc approved: {style, changes: {field: value}, change, summary, how: codex|words|pictures,
        source: {batch, name}, draft (pictures)}. Rebuilds taste.json; the next image in this style uses it.
        how: pictures may change the palette too, and the draft's pictures join the style's references."""
        body = self.read_body()
        src = body.get('source') or {}
        source = {'batch': str(src.get('batch', '')), 'name': str(src.get('name', ''))} if src.get('batch') else None
        how = body.get('how') if body.get('how') in ('codex', 'pictures') else 'words'
        rec = apply_style_edit(str(body.get('style', '')), body.get('changes'), body.get('change', ''),
                               body.get('summary', ''), source, how, str(body.get('draft', '')))
        return rec

    def post_style_rename(self):
        """{style, name}: the shown name of a style that is on; 409 when another style has it. Undo: style/undo."""
        body = self.read_body()
        return rename_style(str(body.get('style', '')), str(body.get('name', '')))

    def post_style_undo(self):
        return undo_style_edit(str(self.read_body().get('id', '')))

    def post_style_restore(self):
        """{style, id}: the style as it read after the log entry `id` (a version in its history). A new logged step
        (how: restore), so Undo works on it. Rebuilds taste.json; the next image uses it."""
        body = self.read_body()
        return restore_style_version(str(body.get('style', '')), str(body.get('id', '')))

    def post_style_new_propose(self):
        """{images: [data URL, ...], name, notes} -> Codex looks at the images and proposes a whole style
        (~30-60 s); the palette is measured from the pixels. Nothing in taste/ is written yet."""
        body = self.read_body(limit=24_000_000)   # up to 8 images of ~1-2 MB as data URLs
        draft, paths = save_refs(body.get('images'))
        name, notes = clean(body.get('name'), 80), clean(body.get('notes'), 400)
        args = ['new', '--images', *map(str, paths)]
        if name:
            args += ['--name', name]
        if notes:
            args += ['--notes', notes]
        r = text_job(*args)
        pal = measured_palette(paths, r.get('palette_size') or 7)
        if len(pal) >= 3:
            r['style']['palette'] = pal
        return {**r, 'draft': draft, 'measured': len(pal) >= 3}

    def post_style_new_create(self):
        """{draft, style: {...}, notes, summary}: Marc's Create. Writes taste/styles/<key>.json, rebuilds taste.json,
        moves the references to generated/codex/references/<key>/, logs it for Undo."""
        body = self.read_body()
        return create_style(str(body.get('draft', '')), body.get('style'), body.get('notes', ''),
                            body.get('summary', ''))

    def post_style_fork_propose(self):
        """{style, name, change, copy}: Codex writes a variant of one style (read-only, ~30 s), or copy: true returns
        the parent as it is, no Codex. Nothing is written."""
        body = self.read_body()
        parent = style_file(str(body.get('style', '')))
        recipe = fork_recipe(parent, body.get('recipe'))   # "Fork from here": the words of a past version
        parent = {k: v for k, v in {**parent, **recipe}.items() if v is not None}
        name, change = clean(body.get('name'), 80), clean(body.get('change'), 400)
        if body.get('copy'):
            return {'style': {**parent, 'name': name or f"{parent.get('name', '')} (fork)"}, 'summary': '', 'copy': True}
        if not change:
            raise ApiError(400, 'say what should be different, or copy it as it is')
        args = ['fork', '--style', str(body.get('style')), '--change', change]
        if recipe:
            args += ['--recipe', json.dumps(recipe, ensure_ascii=False)]
        if name:
            args += ['--name', name]
        return {**text_job(*args), 'parent': parent}

    def post_style_fork_create(self):
        """{from, style: {...}, change, summary}: Marc's Create. Writes taste/styles/<key>.json, rebuilds taste.json,
        logs it (how: fork) for Undo."""
        body = self.read_body()
        version = str(body.get('version') or '')
        if version and not re.fullmatch(r'\d{4}-\d\d-\d\d( \d\d:\d\d)?', version):
            raise ApiError(400, 'unknown version date')
        return create_fork(str(body.get('from', '')), body.get('style'), body.get('change', ''), body.get('summary', ''), version)

    def post_style_merge_propose(self):
        """{styles: [2-4 keys], name, note}: Codex blends the styles into one (read-only, ~30 s). Nothing is written.
        Answers the proposal plus `base` (the union shape) and `sources` (key, name, palette) for the page."""
        body = self.read_body()
        sources = merge_sources(body.get('styles'))
        name, note = clean(body.get('name'), 80), clean(body.get('note'), 400)
        args = ['merge', '--styles', ','.join(k for k, _ in sources)]
        if name:
            args += ['--name', name]
        if note:
            args += ['--note', note]
        return {**text_job(*args), 'sources': [{'key': k, 'name': f.get('name', k), 'palette': f.get('palette', [])} for k, f in sources]}

    def post_style_merge_create(self):
        """{from: [keys], style: {...}, note, summary}: Marc's Create. Writes taste/styles/<key>.json, rebuilds
        taste.json, logs it (how: merge) for Undo. The source styles are not touched."""
        body = self.read_body()
        return create_merge(body.get('from'), body.get('style'), body.get('note', ''), body.get('summary', ''))

    def get_style_edits(self, style=''):
        """Edits made from the page, newest first (one style, or all)."""
        edits = [e for e in read_json(STYLE_EDITS, []) if (not style or e['style'] == style) and e.get('how') not in ('archive', 'unarchive')]
        return {'edits': list(reversed(edits))[:30]}

    def get_distil_state(self):
        return distil_state()

    def post_distil_run(self):
        """Ask Codex for proposals: {styles: [...]} or every style with DISTIL_MIN+ ratings since the last distil."""
        body = self.read_body()
        if local_only():
            raise ApiError(409, CHATGPT_ONLY)
        run = current_run()
        if run and run.get('running'):
            raise ApiError(409, 'Codex is still working on the last request')
        since = distil_since()
        styles = [s for s in (body.get('styles') or sorted(since, key=lambda k: -since[k]['n']))
                  if s in since and since[s]['n'] >= DISTIL_MIN and (ROOT / 'taste' / 'styles' / f'{s}.json').exists()]
        if not styles:
            raise ApiError(400, f'no style has {DISTIL_MIN} or more ratings since the last distil')
        start_distil(styles)
        return distil_state()

    def post_distil_decide(self):
        """Apply (with the fields Marc kept) or skip one style's proposal: {style, action: apply|skip, changes}."""
        body = self.read_body()
        style, action = str(body.get('style', '')), body.get('action')
        run = current_run()
        card = (run or {}).get('styles', {}).get(style)
        if not card or card.get('status') not in ('ready', 'nothing', 'failed'):
            raise ApiError(409, 'no proposal waiting for this style')
        if action == 'apply':
            rec = apply_style_edit(style, body.get('changes'), f'distil {run["started"][:10]}', card.get('summary', ''),
                                   None, 'distil')
            card.update(status='applied', edit=rec['id'])
        elif action == 'skip':
            card['status'] = 'skipped'
        else:
            raise ApiError(400, 'action: apply or skip')
        _save_run(run)
        close_if_decided(run)
        return distil_state()

    def post_distil_mark(self):
        """Mark the distil done (distil.py --mark): the next one starts after the ratings so far. Marc's call."""
        import subprocess
        self.read_body()
        if DRY_RUN:
            raise ApiError(409, 'dry run: the distil is not marked (start the app without --dry-run to mark it)')
        if (current_run() or {}).get('running'):
            raise ApiError(409, 'Codex is still working: wait for the last proposals first')
        r = subprocess.run([PY, '-I', str(ROOT / 'scripts' / 'distil.py'), '--mark'], cwd=ROOT, capture_output=True,
                           text=True, encoding='utf-8', errors='replace', timeout=60)
        if r.returncode:
            raise ApiError(500, (r.stderr or r.stdout).strip()[-300:])
        run = current_run()
        if run and run.get('running'):
            raise ApiError(409, 'Codex is still working: wait for the last proposals first')
        if run:   # keep a copy of the last round, then start clean
            write_json(BASE / 'distil-run.last.json', run)
        DISTIL_RUN.unlink(missing_ok=True)
        _DRUN['run'] = None
        return distil_state()

    def get_job(self):
        return job_state()

    def get_overview(self):
        """Saved ratings per style (all, and since the last distil), the distil countdown, unsaved marks. Images made
        here (ratings.csv) and your own wallpapers (wallpaper-ratings.csv) count together."""
        import collections
        state = read_json(rate.STATE, {})
        per = collections.defaultdict(lambda: {'all': {'keep': 0, 'almost': 0, 'no': 0},
                                               'since': {'keep': 0, 'almost': 0, 'no': 0}})
        total = fresh = 0
        for path, key in rate.FILES:
            done = state.get(key, 0)
            for i, r in rate.latest(rate.read_rows(path)):   # latest mark per image: a changed mark counts once
                total += 1
                fresh += i >= done
                if r['rating'] in rate.RATINGS_SEEN:
                    per[r['style'] or '(no style)']['all'][r['rating']] += 1
                    if i >= done:
                        per[r['style'] or '(no style)']['since'][r['rating']] += 1
        return {'styles': per, 'total': total, 'since_last': fresh, 'due': rate.DUE,
                'marked': state.get('marked'), 'unsaved': {}}

    def get_wallpapers(self):
        """Every image of the wallpaper folders, listed now: new to taste and unrated first, then known and unrated, then
        rated; newest first inside each. Starts the small copies in the background."""
        items, counts = wallpapers.scan()
        wallpapers.build_in_background(items)
        threading.Thread(target=wallpapers.centroids, daemon=True).start()   # ready before the first rating
        marks = wall_ratings()
        out = []
        for it in items:
            e, mark, known = wallpapers.entry(it['id']), marks.get((it['source'], it['rel'])), wallpapers.known(it)
            out.append({'id': it['id'], 'source': it['source'], 'name': it['rel'], 'v': it['mtime'], 'w': e.get('w'),
                        'h': e.get('h'), 'known': known, 'rating': mark['rating'] if mark else None,
                        'why': mark['why'] if mark else '', 'style': mark['style'] if mark else ''})
        out.sort(key=lambda x: (2 if x['rating'] else 1 if x['known'] else 0, -x['v'], x['name']))
        return {'sources': counts, 'images': out, 'building': wallpapers.building(), 'set_up': bool(wallpapers.sources())}

    def get_wallpaper_style(self, wid=''):
        """The style a rating of this wallpaper would count for."""
        it = wallpapers.item(wid)
        if not it:
            raise ApiError(404, 'that image is no longer in the folder')
        wallpapers.process(it)
        mark = wall_ratings().get((it['source'], it['rel']))
        return {'style': mark['style'] if mark else wallpapers.closest_style(wid)}

    def get_wallpaper_progress(self):
        return {'building': wallpapers.building()}

    def put_wallpaper_mark(self):
        """{id, rating: keep (up) | no (down) | null (take back), why}: saved at once, a row in wallpaper-ratings.csv.
        The image itself is not touched, and nothing is added to ratings.csv."""
        body = self.read_body()
        it = wallpapers.item(str(body.get('id', '')))
        if not it:
            raise ApiError(404, 'that image is no longer in the folder')
        rating, why = body.get('rating'), ' '.join(str(body.get('why') or '').split())[:300]
        if rating not in (None, *rate.RATINGS_ALLOWED):
            raise ApiError(400, 'rating must be keep (up), no (down) or null')
        wallpapers.process(it)
        style = wallpapers.closest_style(it['id'])
        with LOCK:
            now = wall_ratings().get((it['source'], it['rel']))
            if now:
                style = now['style'] or style   # a changed mark stays with the style it counted for
            if rating is None:
                if now:
                    rate.append_wallpaper(it['source'], it['rel'], style, 'cleared', '', now['prompt'])
            elif not now or now['rating'] != rating or now['why'] != why:
                rate.append_wallpaper(it['source'], it['rel'], style, rating, why, wallpapers.describe(it['id']))
        threading.Thread(target=maybe_auto_distil, daemon=True).start()
        return {'ok': True, 'style': style, 'since_last': len(rate.since_last()), 'due': rate.DUE}

    def get_distil(self):
        """What distil.py prints now (the summary); the Distil page has the proposals and the mark."""
        import subprocess
        r = subprocess.run([PY, '-I', str(ROOT / 'scripts' / 'distil.py')], cwd=ROOT, capture_output=True,
                           text=True, encoding='utf-8', errors='replace', timeout=60)
        return {'output': (r.stdout + r.stderr).strip(), 'returncode': r.returncode}

    def get_styles(self):
        """The styles that are on, whole: name, palette, description, light, composition, medium, mood, detail,
        avoid, subjects and uses (the picker and labels use the first three, a style's page all of it).
        'archived' holds the ones switched off (23 Nov 2026), so labels still find their names."""
        out, off = {}, {}
        created = style_created()
        for folder, into in ((STYLES_DIR, out), (ARCHIVED, off)):
            for p in sorted(folder.glob('*.json')):
                s = read_json(p, {})
                into[p.stem] = {**s, 'name': s.get('name', p.stem), 'palette': s.get('palette', [])[:PALETTE_MAX],
                                'description': s.get('description', ''), 'created': created.get(p.stem, '')}
                refs = REFS / p.stem
                if refs.is_dir():   # started from reference images in the page
                    into[p.stem]['refs'] = sorted(f.name for f in refs.glob('ref-*.jpg'))
        return {'styles': out, 'archived': off}

    def get_styles_page(self):
        """The Styles page: one row per style, on and off. Free: reads files."""
        return styles_overview()

    def get_style_history(self, key=''):
        """One style's timeline, runs and thumbs-up rate before and after each event. Free: files and git log."""
        return style_history(key)

    def post_style_switch(self):
        """Switch a style off or on: {style, on: true|false}. Off moves its file to taste/styles/archived/."""
        body = self.read_body()
        return set_archived(str(body.get('style', '')), not body.get('on'))

    def get_gallery(self):
        """Every image of every batch, newest first. The Gallery and the style pages show
        these; the Gallery's large view can mark them too (PUT /api/mark, 21 Nov 2026). Seeds are left out
        (rate.batch_images skips them), so wallpapers by other people never show here."""
        return {'images': self.gallery_images()}

    def gallery_images(self):
        out = []
        names = [p.name for p in BASE.iterdir() if is_batch(p.name)] if BASE.exists() else []
        saved = saved_ratings()
        shared = (all_runs(), saved, kept_set(), publish_set(), blind_copies(saved))
        for b in names:
            for im in batch_images(b, shared):
                out.append(gallery_item(b, im))
        out.sort(key=lambda x: x['mtime'], reverse=True)
        return out

    # -- Models page (25 Nov 2026): compare the models, set a default per style, Local only

    def get_style_backup(self):
        """Whether style changes have been waiting too long to reach the private repo (scripts/style_save.py): the header
        chip shows only then. {stuck, why: save|online|conflict, names: [style names], since}."""
        s = SAVER.status() if SAVER else {'stuck': False}
        if not s['stuck']:
            return s
        name = lambda k: next((n for d in (STYLES_DIR, ARCHIVED) if (n := read_json(d / f'{k}.json', {}).get('name'))), k)  # noqa: E731
        return {'stuck': True, 'why': s['why'], 'since': s['since'], 'names': [name(k) for k in s['styles']]}

    def get_e2e(self):
        """The regression check's last result (26 Nov 2026): scripts/e2e.py --hook writes generated/e2e/last.json after
        a commit. The page shows a calm chip while it says 'fail'; nothing else here, the details are in that file."""
        last = read_json(ROOT / 'generated' / 'e2e' / 'last.json', {})
        bad = last.get('status') == 'fail'
        return {'failing': bad, 'sha': last.get('sha', '') if bad else '', 'tests': len(last.get('failing') or []) if bad else 0}

    def get_models(self):
        """One card per model: what it is good at, images made, median seconds per image, thumbs-up rate; plus Local
        only and the default model per style. Usage (ChatGPT week, FLUX today) comes from GET /api/allowance."""
        import statistics
        saved, local_speed = saved_ratings(), local_run.speed()
        by_source, revealed = blind_copies(saved)   # a revealed blind mark counts for its model
        per = {k: {'n': 0, 'secs': [], 'up': 0, 'down': 0, 'last': ''} for k in MODELS}
        for b, rows in all_runs().items():
            for n, r in rows.items():
                m = model_of(r)
                if r['ok'] != 'yes' or m not in per:
                    continue
                d = per[m]
                d['n'] += 1
                if str(r.get('seconds', '')).isdigit():
                    d['secs'].append(int(r['seconds']))
                copy = by_source.get((b, n))
                mark = (saved.get((b, n)) or (saved.get(copy) if copy in revealed else None) or {}).get('rating')
                d['up'] += mark == 'keep'
                d['down'] += mark == 'no'
                d['last'] = max(d['last'], f"{r['date']} {r['time']}".strip())
        cards = []
        for k, m in MODELS.items():
            d = per[k]
            med = local_speed.get(k, {}).get('median') if k in LOCAL_MODELS else \
                round(statistics.median(d['secs'])) if d['secs'] else None
            cards.append({'key': k, **m, 'local': k in LOCAL_MODELS, 'images': d['n'], 'median_seconds': med,
                          'last': d['last'], **rate_of(d['up'], d['down']),
                          'seed': local_run.MODELS[k]['seed'] if k in LOCAL_MODELS else 'edit'})
        return {'models': cards, 'local_only': local_only(), 'defaults': style_models()}

    def get_models_style(self, style=''):
        """One style across the models: each model's latest images of it (the 24 Nov test batches first, same
        prompt and seed on every local model, so they line up), its thumbs-up rate for the style, the default."""
        style_file(style)
        imgs = [x for x in self.gallery_images() if x['style'] == style]
        out = []
        for k, m in MODELS.items():
            mine = [x for x in imgs if x['model'] == k]
            test = sorted((x for x in mine if x['batch'].endswith('-local-' + k)), key=lambda x: x['name'])
            rest = [x for x in mine if x not in test]
            up = sum(1 for x in mine if x['rating'] == 'keep')
            down = sum(1 for x in mine if x['rating'] == 'no')
            out.append({'key': k, 'badge': m['badge'], 'name': m['name'], 'images': (test + rest)[:6],
                        'test': len(test), 'count': len(mine), **rate_of(up, down)})
        return {'style': style, 'default': style_models().get(style, ''), 'models': out}

    def post_models_default(self):
        """The model a style's runs preselect: {style, model} ('' clears it). Kept in style-models.json."""
        body = self.read_body()
        style, model = str(body.get('style', '')), str(body.get('model') or '')
        style_file(style)
        if model and model not in MODELS:
            raise ApiError(400, f'unknown model "{model}"')
        with LOCK:
            d = style_models()
            if model:
                d[style] = model
            else:
                d.pop(style, None)
            write_json(STYLE_MODELS, d)
        return {'defaults': d}

    def post_models_local_only(self):
        """Local only on or off: {on}. On: only the 3 local models run, text jobs go to the local model."""
        on = bool(self.read_body().get('on'))
        with LOCK:
            d = read_json(MODEL_SETTINGS, {})
            d['local_only'] = on
            write_json(MODEL_SETTINGS, d)
        return {'local_only': on}

    def get_history(self, batch='', name=''):
        """How an image got here (25 Nov 2026): the versions it came from, oldest first, ending with itself.
        Each step is in the Gallery's shape (so the page can open it there) plus 'kind' (how that version was
        made: batch, single, remix, variations…) and 'asked' (what Marc asked for: a remix's words, a variation's
        change). A reference image Marc gave (a seed with no earlier image found) is the first step, with
        'given': True. Walks lineage() up from the batch; a loop or a missing batch ends the walk."""
        if not is_batch(batch) or name not in image_names(batch):
            if just_removed(batch, name):
                return {'gone': True}
            raise ApiError(404, f'no image "{name}" in batch "{batch}"')
        lin, steps, seen, cur = lineage(), [history_step(batch, f'{name}.png')], {batch}, batch
        while True:
            ref = steps[0].get('seed') or ''   # runs.csv: the image it was made from; 'kept …' = examples, not a source
            if steps[0].get('given') or not ref or ref.startswith('kept '):
                break
            src = lin.get(cur)
            if not src:
                seed = seed_file(cur)
                if seed:
                    steps.insert(0, history_step(cur, seed))
                break
            sb, sf = src.get('batch', ''), src.get('file', '')
            if not is_batch(sb) or sb in seen:
                break
            seen.add(sb)
            if not sf.startswith('seed.'):   # made from a batch's seed: that seed is a copy of the batch's own source
                steps.insert(0, history_step(sb, sf))
            cur = sb
        return {'steps': steps}

    def get_midjourney(self, batch='', name=''):
        """The image's prompt for Midjourney, {short, long} (31 Dec 2026, scripts/midjourney.py). An image made from a
        picture may never say what it shows: then the scene comes from the image it started from."""
        im = next((x for x in batch_images(batch) if x['name'] == name), None) if is_batch(batch) else None
        if not im:
            raise ApiError(404, f'no image "{name}" in batch "{batch}"')
        prompt, src = before_repair(im['prompt'] or '', BASE / batch / im['file'])
        if not prompt:
            raise ApiError(400, 'this image has no prompt on record')
        scene = '' if 'Subject:' in prompt else first_scene(src)
        w, h = (int(im[k] or 0) for k in ('width', 'height'))   # text in runs.csv
        return {'short': midjourney.convert(prompt, w, h, scene, short=True), 'long': midjourney.convert(prompt, w, h, scene)}


def gallery_item(b, im):
    """One image in the Gallery's shape (Gallery, How it got here)."""
    s = im['draft']   # the current mark ("saved" is always empty since marks save at once)
    return {'batch': b, 'name': im['name'], 'file': im['file'], 'mtime': im['mtime'],
            'style': im['style'], 'mode': im['mode'], 'change': im['change'],
            'prompt': im['prompt'], 'width': im['width'], 'height': im['height'],
            'date': im['date'] or b[:10], 'number': im['number'], 'seed': im['seed'],
            'time': im['time'], 'seconds': im['seconds'], 'route': im['route'], 'model': im['model'],
            'rating': s['rating'] if s else None, 'why': s['why'] if s else '', 'kept': im['kept'],
            'published': im['published']}


def history_step(batch, file):
    """One step of get_history: the image in the Gallery's shape, how it was made and what was asked."""
    rec = run_record(batch) or {}
    if file.startswith('seed.'):
        return {'batch': batch, 'file': file, 'name': Path(file).stem, 'given': True, 'kind': 'seed', 'asked': '',
                'date': batch[:10], 'mtime': int((BASE / batch / file).stat().st_mtime)}
    stem = Path(file).stem
    im = next((x for x in batch_images(batch) if x['name'] == stem), None)
    if not im:   # the file is gone (deleted or moved): still a step, without a picture
        return {'batch': batch, 'file': file, 'name': stem, 'missing': True, 'kind': kind_of_batch(batch, [], rec),
                'asked': rec.get('change', ''), 'date': batch[:10]}
    kind = kind_of_batch(batch, [], rec)
    asked = rec.get('change', '') if kind == 'remix' else im['change'] if kind == 'variations' else \
        rec.get('subject', '') if kind == 'single' else ''
    return {**gallery_item(batch, im), 'kind': kind, 'asked': asked or ''}


def supervise():
    """The process that was started keeps the server running as a child, with the project .venv Python, and starts
    it again when it exits with RESTART: its code changed while nothing was running (23 Nov 2026). So the page
    never meets a server older than itself, and whoever started the app (a terminal, the preview) keeps one process
    on the same port. This loop never reloads itself: keep it small."""
    import subprocess
    venv = ROOT / '.venv' / 'Scripts' / 'python.exe'
    py = str(venv) if venv.exists() else sys.executable
    env = {**os.environ, 'TASTE_APP_PARENT': str(os.getpid())}
    args = sys.argv[1:]
    import time
    while True:
        try:
            code = subprocess.call([py, '-I', str(Path(__file__).resolve()), *args], env=env)
            if code not in (0, RESTART):
                # A crash, usually a half-finished edit in scripts/ (one session's edit in two steps, 23 Nov 2026):
                # wait for the next change, settled for 10 s, and try again instead of leaving the app down.
                print('The app stopped with an error (above). It starts again by itself once scripts/ change.',
                      flush=True)
                seen = code_stamp()
                while code_stamp() <= seen or time.time() - code_stamp() < 10:
                    time.sleep(2)
                code = RESTART
        except KeyboardInterrupt:
            return 0
        if code != RESTART:
            return code
        print('scripts/ changed: the app starts again', flush=True)
        if '--no-browser' not in args:
            args = [*args, '--no-browser']   # the page is open already


def exit_with_parent(ppid):
    """The supervisor was closed or killed: stop too, so no orphan keeps the port."""
    import time
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        h = k.OpenProcess(0x00100000, False, ppid)   # SYNCHRONIZE: enough to wait for it
        if not h:
            os._exit(0)                                # already gone
        k.WaitForSingleObject(h, 0xFFFFFFFF)
    else:
        while os.getppid() == ppid:
            time.sleep(2)
    os._exit(0)


def code_stamp():
    """Newest change to the server's own code: this file and the modules it imports."""
    return max((p.stat().st_mtime for p in (ROOT / 'scripts').glob('*.py')), default=0)


class AppServer(ThreadingHTTPServer):
    """The port is ours alone. Python's server asks for SO_REUSEADDR, which on Windows lets a second server listen on
    a port that is already taken, without any error: two apps then split the requests and "next free port" never
    happens (seen 23 Nov 2026). On Windows: exclusive use instead; elsewhere SO_REUSEADDR is harmless.
    request_queue_size (19 Dec 2026): Python's default lets only 5 connections wait to be accepted; a page opening asks
    for ~20 modules and thumbnails at once, and when the server is busy for a moment Windows refuses the rest
    (ERR_CONNECTION_REFUSED: a blank page or a missing thumbnail, the regression check's flaky failures)."""
    request_queue_size = 128
    if os.name == 'nt':
        allow_reuse_address = False

        def server_bind(self):
            import socket
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()


def restart_when_idle(httpd, state_file):
    """Code changed (Claude or Codex edited scripts/): once nothing is running, hand the last runs to the next
    server and stop with RESTART. A run, a queued run starting, a distil round or a request being answered
    holds the restart; the queue and the distil round are files, so they carry over by themselves."""
    import time
    born = BORN[0] = code_stamp()
    while True:
        time.sleep(5)
        now = code_stamp()
        if now <= born or time.time() - now < 10:   # unchanged, or still being edited
            continue
        with _QLOCK:
            if CUR.get('running') or (current_run() or {}).get('running') or _AUTO.locked() or _HELD:   # _HELD: Undo still works
                continue
            RESTARTING.set()
            state_file.write_text(json.dumps({'port': httpd.server_address[1], 'cur': CUR, 'recent': RECENT},
                                             ensure_ascii=False, default=str), encoding='utf-8')
        while ACTIVE[0]:                 # let open requests finish (a Codex text job can take minutes)
            time.sleep(0.2)
        httpd.shutdown()                 # main() then waits for any last request and exits with RESTART
        return


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--port', type=int, default=8777)
    ap.add_argument('--no-browser', action='store_true', help='do not open the browser')
    ap.add_argument('--dry-run', action='store_true',
                    help='every run and text job is a dry run: no Codex call, no allowance spent')
    a = ap.parse_args()
    parent = os.environ.get('TASTE_APP_PARENT')
    if not parent:
        sys.exit(supervise())
    threading.Thread(target=exit_with_parent, args=(int(parent),), daemon=True).start()
    global DRY_RUN
    DRY_RUN = a.dry_run
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    # After a restart: the same port as before, and the last runs, so the page reports them as if nothing happened.
    state_file = BASE / f'.app-restart-{a.port}.json'
    state = read_json(state_file, {}) if state_file.exists() else {}
    state_file.unlink(missing_ok=True)
    CUR.update(state.get('cur') or {})
    RECENT[:] = state.get('recent') or []
    import time
    httpd = None
    for _ in range(25 if state.get('port') else 0):   # the old server has just let go of it
        try:
            httpd = AppServer(('127.0.0.1', state['port']), Handler)
            port = state['port']
            break
        except OSError:
            time.sleep(0.2)
    for port in ([] if httpd else range(a.port, a.port + 10)):  # next free port if this one is taken
        try:
            httpd = AppServer(('127.0.0.1', port), Handler)
            break
        except OSError:
            continue
    if not httpd:
        sys.exit(f'no free port between {a.port} and {a.port + 9}')
    migrate_drafts()
    sweep_removing()
    global SAVER
    testing = os.environ.get('TASTE_STYLE_SAVE') == 'test'   # set by scripts/e2e.py: a throwaway repo inside the copy
    if not DRY_RUN or testing:
        SAVER = style_save.Saver(ROOT, BASE / ('style-saves.dry.json' if DRY_RUN else 'style-saves.json'), LOCK, test=DRY_RUN,
                                 log=lambda m: print(m, flush=True))
        SAVER.start()   # sends what an earlier run could not
    global QUEUE_FILE, DISTIL_RUN, PAUSE_FILE
    if DRY_RUN:   # its own queue and distil round: a dry-run item must never become real after a restart
        QUEUE_FILE = BASE / 'app-queue.dry.json'
        DISTIL_RUN = BASE / 'distil-run.dry.json'
        PAUSE_FILE = BASE / 'app-paused.dry.json'
    QUEUE[:] = [q for q in read_json(QUEUE_FILE, []) if isinstance(q, dict) and q.get('id')]
    if PAUSE_FILE.is_file() and QUEUE:   # paused before the restart: stays paused until Resume
        hold_paused()
    resume_gallery_sync()
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=subject_writer, daemon=True).start()
    threading.Thread(target=auto_resumer, daemon=True).start()
    threading.Thread(target=namer, daemon=True).start()
    threading.Thread(target=maybe_auto_distil, daemon=True).start()
    threading.Thread(target=restart_when_idle, args=(httpd, state_file), daemon=True).start()
    url = f'http://127.0.0.1:{port}/'
    print(f'taste app on {url}  (Ctrl+C to stop)' + ('  [dry run: runs spend nothing]' if DRY_RUN else ''),
          flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\nstopped')
        return
    while ACTIVE[0]:                     # a request that slipped in just before the stop
        time.sleep(0.2)
    if SAVER:
        SAVER.wait(15)                   # a style change being saved; what is left waits in style-saves.json
    httpd.server_close()
    sys.exit(RESTART)


if __name__ == '__main__':
    main()
