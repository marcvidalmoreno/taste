"""Record Marc's ratings for one batch: thumbs up / down, optional word why.

Usage (from the project root):
  .venv/Scripts/python -I scripts/rate.py <batch> 1=up 2=down:too-busy 3=down:dark
  .venv/Scripts/python -I scripts/rate.py status
Numbers are the contact-sheet numbers (1 = first generated image). Appends to generated/codex/ratings.csv
(git-ignored), with style, mode, change and prompt copied from runs.csv so the distil step has them.
`status` says how many ratings since the last distil; at 20 or more it says a distil is due.

The web app (scripts/app.py) writes through the same function, `append_ratings`, so ratings.csv has one
writer and one format whichever way Marc rates. An Up also makes the image an example of its style, a Down or a
take-back takes it out (scripts/examples.py, 22 Dec 2026).
"""
import csv, datetime, json, glob, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import examples  # noqa: E402
BASE = ROOT / 'generated' / 'codex'
RATINGS, RUNS, STATE = BASE / 'ratings.csv', BASE / 'runs.csv', BASE / 'distil-state.json'
WALL = BASE / 'wallpaper-ratings.csv'   # ratings of your own wallpapers (2 Jan 2027): same columns, its own distil counter
FILES = ((RATINGS, 'rows'), (WALL, 'wallpaper_rows'))   # each file, and its row counter in distil-state.json
HEADER = ['date', 'batch', 'number', 'name', 'style', 'mode', 'change', 'rating', 'why', 'prompt']
# Two marks since 18 Nov 2026. Stored as 'keep' / 'no' so older rows read the same; 'up' / 'down' are
# what Marc types. Older rows may also hold 'almost' (RATINGS_SEEN, for reading and counting only).
RATINGS_ALLOWED = ('keep', 'no')
RATINGS_SEEN = ('keep', 'no', 'almost')
# Since 21 Nov 2026 the web app saves each mark at once and a mark can change: the latest row for an image wins,
# and 'cleared' means the mark was taken back. Every reader goes through latest() / since_last().
ALIASES = {'up': 'keep', 'down': 'no', 'keep': 'keep', 'no': 'no', '+': 'keep', '-': 'no'}
DUE = 20


def latest(rows):
    """[(row number, row)]: the latest row per image, cleared marks dropped, in file order."""
    last = {}
    for i, r in enumerate(rows):
        last[(r['batch'], r['name'])] = (i, r)
    return sorted((x for x in last.values() if x[1]['rating'] != 'cleared'), key=lambda x: x[0])


def read_rows(path):
    if not path.exists():
        return []
    with open(path, encoding='utf-8') as fh:
        return list(csv.DictReader(fh))


def row_counts():
    """{'rows': n, 'wallpaper_rows': m}: what a distil marked now would have read."""
    return {key: len(read_rows(path)) for path, key in FILES}


def since_last():
    """Images whose latest mark came after the last distil (a re-mark counts once, with its new value), from both files."""
    done = json.load(open(STATE)) if STATE.exists() else {}
    return [r for path, key in FILES for i, r in latest(read_rows(path)) if i >= done.get(key, 0)]


def append_wallpaper(source, rel, style, rating, why, prompt):
    """One row in wallpaper-ratings.csv. rating may be 'cleared'. batch = the source folder's name, name = the image's
    path inside it, number stays empty (the folders keep growing, so no position is stable)."""
    if rating not in (*RATINGS_ALLOWED, 'cleared'):
        raise ValueError(f'bad rating "{rating}"')
    new = not WALL.exists()
    WALL.parent.mkdir(parents=True, exist_ok=True)
    with open(WALL, 'a', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(HEADER)
        w.writerow([datetime.date.today().isoformat(), source, '', rel, style, 'wallpaper', '', rating,
                    ' '.join((why or '').split()), prompt])


def batch_images(batch):
    """Image names (no .png) of one batch in rating order: sorted, the seed left out.
    Position + 1 is the number on the contact sheet and in ratings.csv."""
    return sorted(os.path.basename(p)[:-4] for p in glob.glob(str(BASE / batch / '*.png'))
                  if not os.path.basename(p).startswith('seed.'))


def batch_runs(batch):
    """runs.csv rows of one batch, by image name."""
    if not RUNS.exists():
        return {}
    return {r['name']: r for r in csv.DictReader(open(RUNS, encoding='utf-8')) if r['batch'] == batch}


def append_ratings(batch, marks, allow_clear=False):
    """Append ratings to ratings.csv. marks: [(name, rating, why), ...]. Returns the rows written.
    Checks everything first, so a bad mark writes nothing. allow_clear: the web app may write 'cleared'."""
    names, runs = batch_images(batch), batch_runs(batch)
    rows = []
    for name, rating, why in marks:
        if rating not in RATINGS_ALLOWED and not (allow_clear and rating == 'cleared'):
            raise ValueError(f'bad rating "{rating}" for {name}: use up or down')
        if name not in names:
            raise ValueError(f'no image "{name}" in batch {batch}')
        run = runs.get(name, {})
        why = ' '.join((why or '').split())  # one line, single spaces
        rows.append([datetime.date.today().isoformat(), batch, str(names.index(name) + 1), name,
                     run.get('style', ''), run.get('mode', ''), run.get('change', ''), rating, why,
                     run.get('prompt', '')])
    new = not RATINGS.exists()
    before = {} if new else {r['name']: r['rating'] for r in csv.DictReader(open(RATINGS, encoding='utf-8')) if r['batch'] == batch}
    with open(RATINGS, 'a', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(HEADER)
        w.writerows(rows)
    for r in rows:   # the latest row per image wins, so what was there before this one is the mark it changes
        examples.follow_mark(batch, r[3], r[4], before.get(r[3], 'cleared'), r[7])
        before[r[3]] = r[7]
    return rows


def restyle(path, batch, names, old, new):
    """Change the style `old` to `new` on these images' rows of runs.csv or ratings.csv, in place (29 Dec 2026, Set style…).
    ratings.csv otherwise only grows; here the row keeps its date, why and place, so no thumb looks newer than it is and
    the distil count stays right. A run may append at any moment: the new file is written aside and swapped in only if
    nothing was added since it was read, else it starts over (Windows also refuses the swap while a writer has the file open)."""
    if not path.exists():
        return 0
    names = set(names)
    tmp = path.with_name(f'{path.stem}.{os.getpid()}.{time.time_ns()}.tmp')
    try:
        for wait in (0.05, 0.1, 0.2, 0.4, 0.8, 1.5, 3):
            seen = path.stat()
            with open(path, encoding='utf-8', newline='') as fh:
                rows = list(csv.reader(fh))
            b, n, s = (rows[0].index(k) for k in ('batch', 'name', 'style'))
            hit = [r for r in rows[1:] if len(r) > max(b, n, s) and r[b] == batch and r[n] in names and r[s] == old]
            if not hit:
                return 0
            for r in hit:
                r[s] = new
            with open(tmp, 'w', encoding='utf-8', newline='') as fh:
                csv.writer(fh).writerows(rows)
            now = path.stat()
            if (now.st_mtime_ns, now.st_size) == (seen.st_mtime_ns, seen.st_size):
                try:
                    os.replace(tmp, path)
                    return len(hit)
                except PermissionError:
                    pass
            time.sleep(wait)
        raise PermissionError(f'{path.name} is being written to: try again in a moment')
    finally:
        tmp.unlink(missing_ok=True)


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if sys.argv[1] == 'status':
        n = len(since_last())
        print(f'{n} ratings since the last distil' + ('  -> distil due (scripts/distil.py)' if n >= DUE else f' ({DUE - n} to go)'))
        return

    # Command line: turn "2=down:too-busy" into (name, rating, why), then use the shared writer.
    batch = sys.argv[1]
    names = batch_images(batch)
    marks = []
    for item in sys.argv[2:]:
        num, _, rest = item.partition('=')
        word, _, why = rest.partition(':')
        rating = ALIASES.get(word.lower())
        if rating is None or not num.isdigit() or not 1 <= int(num) <= len(names):
            sys.exit(f'bad rating "{item}": use N=up|down[:why], N from 1 to {len(names)}')
        marks.append((names[int(num) - 1], rating, why.replace('-', ' ')))
    rows = append_ratings(batch, marks)
    for r in rows:
        print(f'{r[2]} {r[3]}: {"up" if r[7] == "keep" else "down"}{" - " + r[8] if r[8] else ""}')
    n = len(since_last())
    print(f'{n} ratings since the last distil' + ('  -> distil due' if n >= DUE else ''))


if __name__ == '__main__':
    main()
