"""Codex's daily image limit: how many images this 24-hour window has, and about how many fit (28 Dec 2026).

Codex reports this limit only once it is hit (codex_run.image_limit), never how full it is, so the app counts itself.
What runs.csv and the 27 Dec 2026 stop support: a fixed 24-hour window that opens with the first image after the last
one ended. The chain of such windows opens one at 26 Dec 23:52, the very window Codex's error gave (reset 27 Dec 23:52:30).
Assumed: only images made here through Codex count; images made in ChatGPT itself are not seen.

Each stop is kept in generated/codex/image-limit-stops.json (git-ignored): [{reset, images, seen}], one per window.
The cap is an estimate from the last two stops, never Codex's own number. When they are far apart there is none.
"""
import csv, datetime, json, os, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / 'generated' / 'codex' / 'runs.csv'
STOPS = ROOT / 'generated' / 'codex' / 'image-limit-stops.json'
DAY = 86400
FAR = 0.2      # two stops whose counts differ by more than this share give no estimate
LATE = 120     # seconds after a stop in which an image already being made can still arrive


def stops(path=None):
    try:
        got = json.loads((path or STOPS).read_text(encoding='utf-8'))
        return sorted((s for s in got if s['reset'] and s['images'] >= 0), key=lambda s: s['reset'])
    except (OSError, ValueError, KeyError, TypeError):
        return []


def times(rows):
    """When each Codex image was made (epoch s, to the minute), oldest first."""
    out = []
    for r in rows:
        if r.get('ok') != 'yes' or (r.get('route') or 'codex') != 'codex':
            continue
        try:
            out.append(datetime.datetime.fromisoformat(f"{r['date']}T{r['time']}").timestamp())
        except ValueError:
            continue
    return sorted(out)


def window(made, known, now):
    """(images, reset) of the window open now; (0, None) when none is: the next image opens one.
    A window Codex gave us (a stop's reset) goes before one worked out from the images."""
    floor = lambda t: t - t % 60  # noqa: E731  (runs.csv has no seconds)
    given = [(floor(s['reset']) - DAY, s['reset']) for s in known]
    start, reset, n = None, None, 0
    for t in [*made, None]:
        at = now if t is None else t
        hit = next(((a, r) for a, r in given if a <= at < floor(r)), None)
        if hit:
            if hit[0] != start:
                (start, reset), n = hit, 0
        elif start is None or at >= start + DAY:
            if t is None:
                return 0, None
            start, reset, n = t, t + DAY, 0
        n += t is not None
    return n, reset


def estimate(known):
    """About how many images fit in a window, to the nearest ten; None with no stop or two that are far apart."""
    last = [s['images'] for s in known if s['images']][-2:]
    if not last or max(last) - min(last) > FAR * max(last):
        return None
    return round(sum(last) / len(last) / 10) * 10


def state(rows, now=None, path=None):
    """For the app: {images, cap, left, reset, used_up}. cap and left are estimates, or None."""
    now = now or time.time()
    known, made = stops(path), times(rows)
    images, reset = window(made, known, now)
    stop = next((s for s in known if s['reset'] == reset), None)
    used_up = bool(stop) and not (made and made[-1] > stop['seen'] + LATE)   # an image since: the limit was lifted
    cap = estimate(known)
    if cap and images >= cap and not used_up:
        cap = None   # past the estimate and still going: it was wrong, so say only what was made
    return {'images': images, 'cap': cap, 'left': 0 if used_up else cap - images if cap else None,
            'reset': reset, 'used_up': used_up}


def record(reset, runs=None, path=None, now=None):
    """Keep a stop: how many images the window had when Codex refused one. Several images fail on the same stop
    (their resets differ by a second), so a window keeps one entry."""
    path, now = path or STOPS, now or time.time()
    with open(runs or RUNS, encoding='utf-8', newline='') as fh:
        made = times(csv.DictReader(fh))
    known = stops(path)
    same = next((s for s in known if abs(s['reset'] - reset) < 600), None)
    if same:
        reset = same['reset']
    end = reset - reset % 60
    n = sum(end - DAY <= t < end for t in made)
    known = [s for s in known if s is not same] + [{'reset': reset, 'images': n, 'seen': int(now)}]
    tmp = path.with_name(f'{path.name}.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(sorted(known, key=lambda s: s['reset']), indent=1), encoding='utf-8')
    os.replace(tmp, path)
    return n
