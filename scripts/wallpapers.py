"""The Wallpapers page (2 Jan 2027): the images in your own wallpaper folders, listed live, with small copies and a
closest style. The folders are only read: nothing in them is written, moved, renamed or deleted.

Settings (local, git-ignored): generated/codex/wallpaper-sources.json
  {"sources": ["<folder of images>", "<another folder>"]}
A source's folder name is its label, and the `batch` of its rows in wallpaper-ratings.csv; `name` is the image's path
inside it. Renaming a source folder therefore starts its ratings afresh.

Made here, in generated/wallpapers/ (safe to delete, it is made again):
  thumbs/<id>.jpg   480 px copies for the grid
  index.json        per image: size, shape, perceptual hash, colour-and-layout numbers
  styles.json       what each style looks like in those numbers, kept until a style is switched on or off
"""
import collections, csv, hashlib, json, os, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'generated' / 'codex'
SETTINGS = BASE / 'wallpaper-sources.json'
DIR = ROOT / 'generated' / 'wallpapers'
THUMBS, INDEX, STYLE_NUMBERS = DIR / 'thumbs', DIR / 'index.json', DIR / 'styles.json'
EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif', '.tif', '.tiff', '.bmp'}
SIDE = 480            # the longest side of a small copy
PER_STYLE = 40        # images of a style that describe what it looks like
DUP = 6               # perceptual-hash bits apart that still count as the same picture (scripts/ingest.py)

_LOCK = threading.Lock()
_MAKING = [threading.RLock() for _ in range(64)]   # one small copy is made, or read, by one thread at a time
_INDEX = None         # {id: entry}
_SCAN = {}            # {id: item} of the last scan
_BUILD = {'running': False, 'done': 0, 'total': 0}
_KNOWN = {'stamp': None, 'paths': set(), 'hashes': [], 'memo': {}}
_CENTROIDS = {'stamp': None, 'data': None}
_STYLE_LOCK = threading.Lock()


def sources():
    try:
        with open(SETTINGS, encoding='utf-8') as fh:
            return [Path(s) for s in json.load(fh)['sources']]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def image_id(source, rel):
    return hashlib.sha1(f'{source}/{rel}'.encode('utf-8')).hexdigest()[:20]


def scan():
    """Every image in the sources, read live: ([items], [{name, count, found}])."""
    items, counts = [], []
    for root in sources():
        n, stack = 0, [root]
        while stack:
            folder = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for e in entries:
                if e.is_dir():
                    stack.append(Path(e.path))
                elif os.path.splitext(e.name)[1].lower() in EXTS:
                    st = e.stat()
                    rel = Path(e.path).relative_to(root).as_posix()
                    items.append({'id': image_id(root.name, rel), 'source': root.name, 'rel': rel, 'path': Path(e.path),
                                  'size': st.st_size, 'mtime': int(st.st_mtime)})
                    n += 1
        counts.append({'name': root.name, 'count': n, 'found': root.is_dir()})
    _SCAN.clear()
    _SCAN.update({i['id']: i for i in items})
    return items, counts


def item(wid):
    if wid not in _SCAN:
        scan()
    return _SCAN.get(wid)


# ---------------------------------------------------------------- the small copy and what is measured on it

def _index():
    global _INDEX
    if _INDEX is None:
        try:
            with open(INDEX, encoding='utf-8') as fh:
                _INDEX = json.load(fh)
        except (OSError, ValueError):
            _INDEX = {}
    return _INDEX


def _save_index():
    with _LOCK:
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = INDEX.with_name(f'index.{os.getpid()}.tmp')
        tmp.write_text(json.dumps(_index()), encoding='utf-8')
        for _ in range(5):
            try:
                return os.replace(tmp, INDEX)
            except PermissionError:
                threading.Event().wait(0.2)


def _fresh(it):
    e = _index().get(it['id'])
    return e if e and e['stamp'] == [it['size'], it['mtime']] and (not e['ok'] or (THUMBS / f'{it["id"]}.jpg').exists()) else None


def _making(wid):
    """The lock of one image (shared by 1 in 64). Windows refuses to replace a file another thread has open, so the page
    and the background pass must not make the same small copy at once."""
    return _MAKING[int(wid[:8], 16) % len(_MAKING)]


def process(it):
    """Make the small copy of one image and measure it, once: who asks meanwhile waits for it. The source is opened for
    reading only."""
    with _making(it['id']):
        return _process(it)


def _process(it):
    entry = _fresh(it)
    if entry:
        return entry
    entry = {'stamp': [it['size'], it['mtime']], 'ok': False}
    try:
        from PIL import Image, ImageOps
        from features import features
        from ingest import phash
        import numpy as np
        Image.MAX_IMAGE_PIXELS = 300_000_000
        with Image.open(it['path']) as src:
            w, h = src.size
            if src.getexif().get(0x0112) in (5, 6, 7, 8):   # stored on its side
                w, h = h, w
            src.draft('RGB', (SIDE, SIDE))
            im = ImageOps.exif_transpose(src).convert('RGB')
        im.thumbnail((SIDE, SIDE))
        THUMBS.mkdir(parents=True, exist_ok=True)
        tmp = THUMBS / f'{it["id"]}.{os.getpid()}.{threading.get_ident()}.tmp'
        im.save(tmp, 'JPEG', quality=82)
        os.replace(tmp, THUMBS / f'{it["id"]}.jpg')
        small = im.copy()
        small.thumbnail((128, 128))
        four = small.quantize(4).convert('RGB').getcolors(128 * 128) or []
        entry.update(ok=True, w=w, h=h, phash=phash(small),
                     colours=['#%02x%02x%02x' % c for _, c in sorted(four, reverse=True)],
                     feats=[round(float(v), 5) for v in features(np.asarray(small.resize((64, 64))), w, h)])
    except Exception as ex:   # a broken file still shows, and counts
        entry['why'] = f'{type(ex).__name__}'
    with _LOCK:
        _index()[it['id']] = entry
    return entry


def thumb(wid):
    """One small copy (JPEG bytes), made now if the background pass has not reached it. None when it can't be."""
    f = THUMBS / f'{wid}.jpg'
    with _making(wid):
        if not f.exists():
            it = item(wid)
            if not it or not process(it)['ok']:
                return None
        return f.read_bytes()


def build_in_background(items):
    """Make what is missing, once, a few at a time."""
    with _LOCK:
        if _BUILD['running']:
            return
        _index()
    todo = [i for i in items if not _fresh(i)]
    if not todo:
        return
    with _LOCK:
        if _BUILD['running']:
            return
        _BUILD.update(running=True, done=len(items) - len(todo), total=len(items))

    def one(it):
        process(it)
        with _LOCK:
            _BUILD['done'] += 1
            save = _BUILD['done'] % 100 == 0
        if save:
            _save_index()

    def run():
        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(one, todo))
            _save_index()
        finally:
            _BUILD['running'] = False
    threading.Thread(target=run, daemon=True).start()


def building():
    return dict(_BUILD) if _BUILD['running'] else None


def entry(wid):
    return _index().get(wid) or {}


# ---------------------------------------------------------------- is it already in taste?

def known(it):
    """True when the image's path, or its picture (perceptual hash), is in taste's inventories."""
    inventories = [ROOT / 'taste' / 'data' / 'inventory.json',
                   *sorted((ROOT / 'taste' / 'data' / 'collections').glob('*/inventory.json'))]
    stamp = tuple((str(f), f.stat().st_mtime_ns) for f in inventories if f.exists())
    if stamp != _KNOWN['stamp']:
        paths, hashes = set(), []
        for f in inventories:
            if not f.exists():
                continue
            for r in json.loads(f.read_text(encoding='utf-8')):
                if f.parent.name == 'data':   # only the first inventory holds paths from the same root as the sources
                    paths.add(r['path'].replace('\\', '/').lower())
                if r.get('phash') and 'dup_of' not in r:
                    hashes.append(int(r['phash'], 16))
        _KNOWN.update(stamp=stamp, paths=paths, hashes=hashes, memo={})
    if f'{it["source"]}/{it["rel"]}'.lower() in _KNOWN['paths']:
        return True
    ph = entry(it['id']).get('phash')
    if not ph:
        return False
    if ph not in _KNOWN['memo']:
        n = int(ph, 16)
        _KNOWN['memo'][ph] = any((n ^ h).bit_count() <= DUP for h in _KNOWN['hashes'])
    return _KNOWN['memo'][ph]


# ---------------------------------------------------------------- the closest style
# The same idea as scripts/nearest.py (colour and layout, distance to the average of a style's images), learnt from the
# images of the styles that are on now. A hint: by colour and layout alone it is often wrong.

def _style_images():
    """{style: [paths]} for the styles that are on: images rated Up first, then the rest, at most PER_STYLE."""
    on = {p.stem for p in (ROOT / 'taste' / 'styles').glob('*.json')}
    ups = set()
    ratings = BASE / 'ratings.csv'
    if ratings.exists():
        with open(ratings, encoding='utf-8') as fh:
            last = {(r['batch'], r['name']): r['rating'] for r in csv.DictReader(fh)}
        ups = {k for k, v in last.items() if v == 'keep'}
    out = collections.defaultdict(list)
    runs = BASE / 'runs.csv'
    if runs.exists():
        with open(runs, encoding='utf-8') as fh:
            rows = {(r['batch'], r['name']): r['style'] for r in csv.DictReader(fh) if r['style'] in on}
        for key, style in sorted(rows.items(), key=lambda kv: (kv[0] not in ups, kv[0])):
            if len(out[style]) >= PER_STYLE:
                continue
            batch, name = key
            f = BASE / '.thumbs' / batch / f'{name}.jpg'
            f = f if f.exists() else BASE / batch / f'{name}.png'
            if f.exists():
                out[style].append(f)
    return out


def centroids():
    """(mean, spread, {style: centre}) in the numbers of features.py; None when no style has an image yet.
    Worked out again only when a style is switched on or off, or on the first call."""
    with _STYLE_LOCK:
        return _centroids()


def _centroids():
    on = tuple(sorted(p.stem for p in (ROOT / 'taste' / 'styles').glob('*.json')))
    if _CENTROIDS['stamp'] == on:
        return _CENTROIDS['data']
    data = None
    try:
        import numpy as np
        from features import features, thumb64
        try:
            kept = json.loads(STYLE_NUMBERS.read_text(encoding='utf-8'))
            if kept['on'] == list(on):
                data = (np.array(kept['mean']), np.array(kept['spread']), {s: np.array(c) for s, c in kept['cent'].items()})
                _CENTROIDS.update(stamp=on, data=data)
                return data
        except (OSError, ValueError, KeyError):
            pass
        rows, labels = [], []
        for style, paths in _style_images().items():
            for p in paths:
                try:
                    a, w, h, _ = thumb64(p)
                except OSError:
                    continue
                rows.append(features(a, w, h))
                labels.append(style)
        if rows:
            x = np.array(rows)
            mean, spread = x.mean(0), x.std(0) + 0.05   # the floor keeps a number that barely varies from deciding
            x, labels = (x - mean) / spread, np.array(labels)
            data = (mean, spread, {s: x[labels == s].mean(0) for s in sorted(set(labels.tolist()))})
            DIR.mkdir(parents=True, exist_ok=True)
            STYLE_NUMBERS.write_text(json.dumps({'on': list(on), 'mean': mean.tolist(), 'spread': spread.tolist(),
                                                 'cent': {s: c.tolist() for s, c in data[2].items()}}), encoding='utf-8')
    except ImportError:
        pass
    _CENTROIDS.update(stamp=on, data=data)
    return data


def closest_style(wid):
    """The key of the style that is on and nearest in colour and layout, or ''."""
    feats, data = entry(wid).get('feats'), centroids()
    if not feats or not data:
        return ''
    import numpy as np
    mean, spread, cent = data
    x = (np.array(feats) - mean) / spread
    return min(cent, key=lambda s: float(np.linalg.norm(x - cent[s])))


def describe(wid):
    """The `prompt` column of a wallpaper's rating: what Codex reads at a distil, in place of a prompt. Words only:
    no picture leaves the laptop."""
    e = entry(wid)
    if not e.get('ok'):
        return "Not made from this style: one of the owner's own wallpapers."
    r = e['w'] / e['h']
    shape = 'wide' if r >= 1.3 else 'tall' if r <= 0.77 else 'about square'
    return (f"Not made from this style: one of the owner's own wallpapers, close to it in colour and layout (a guess). "
            f"{shape.capitalize()}, {e['w']}x{e['h']}; main colours {', '.join(e['colours'])}.")
