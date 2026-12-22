"""The examples of each style: the images Marc rated Up, sent along as references (22 Dec 2026).

One Up does both jobs since 22 Dec 2026: it rates the image and makes it an example of its style. Taking the Up back,
or changing it to Down, takes the image out again. The star on a Taste card takes an image out (or puts it in) without
touching its rating. Ups given before that day joined only if Marc had pressed Keep.

Fair turns: a run takes the examples no run has used yet, newest first, then the ones used longest ago. So a new Up goes
along in the next run, and the next run goes on where the style's last one stopped. The order a run was given is saved
in its own folder (.kept-refs.json, .flux-refs.json), so a finish, retry or resume sends the same examples again.

Files, all in generated/codex/ (git-ignored):
  kept.json            [{batch, name, style, at}]: the examples, oldest first
  examples-used.json   {style: ["batch/name", ...]}: used by a run, longest ago first (.dry.json in a dry run)
  examples-out.json    ["batch/name", ...]: Up images Marc took out with the star, so FLUX's top-up skips them too
"""
import json, os, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'generated' / 'codex'
KEPT, OUT = BASE / 'kept.json', BASE / 'examples-out.json'
PER_IMAGE = 2            # examples that go along with one new image


def used_file(dry=False):
    return BASE / ('examples-used.dry.json' if dry else 'examples-used.json')


def _read(path, default):
    for wait in (0.05, 0.1, 0.2, None):   # Windows: a read can meet the swap in _write
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            return data if isinstance(data, type(default)) else default
        except (FileNotFoundError, ValueError):
            return default
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _write(path, data):
    """Written aside, then swapped in: a crash never leaves half a file."""
    tmp = path.with_name(f'{path.stem}.{os.getpid()}.{time.time_ns()}.tmp')
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding='utf-8')
    for wait in (0.05, 0.1, 0.2, 0.4, 0.8, 1.5):   # Windows: Drive or antivirus can hold the file for a moment
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(wait)
    os.replace(tmp, path)


def key_of(path):
    p = Path(path)
    return f'{p.parent.name}/{p.stem}'


def kept_list():
    return [k for k in _read(KEPT, []) if isinstance(k, dict) and k.get('batch') and k.get('name')]


def set_example(batch, name, style, on):
    """Put one image in its style's examples, or take it out. Returns how many the style has now."""
    have, key = kept_list(), f'{batch}/{name}'
    inside = any((k['batch'], k['name']) == (batch, name) for k in have)
    if on and style and not inside:
        have.append({'batch': batch, 'name': name, 'style': style, 'at': time.strftime('%Y-%m-%d %H:%M')})
        _write(KEPT, have)
    elif not on and inside:
        have = [k for k in have if (k['batch'], k['name']) != (batch, name)]
        _write(KEPT, have)
    out = _read(OUT, [])
    if on and key in out:
        _write(OUT, [k for k in out if k != key])
    elif not on and inside and key not in out:
        _write(OUT, out + [key])
    return sum(1 for k in have if k.get('style') == style)


def follow_mark(batch, name, style, before, now):
    """A mark changed (rate.append_ratings): an Up joins the examples, a Down or a take-back leaves them. Only a change
    counts: a why typed later must not bring back an image the star took out."""
    if now != before:
        set_example(batch, name, style, now == 'keep')


def in_turn(style, keys, dry=False):
    """These "batch/name" keys (newest first) in fair turns: the unused ones as they come, then the longest ago first."""
    last = {k: i for i, k in enumerate(_read(used_file(dry), {}).get(style) or [])}
    return sorted(keys, key=lambda k: last.get(k, -1))   # stable: the unused ones stay newest first


def ordered(style, dry=False):
    """The style's examples as files, in the order the next run takes them (see "Fair turns"); missing files left out."""
    paths = {}
    for k in reversed(kept_list()):   # newest first
        p = BASE / k['batch'] / f"{k['name']}.png"
        if k.get('style') == style and p.is_file() and ',' not in str(p):
            paths[f"{k['batch']}/{k['name']}"] = str(p)
    return [paths[k] for k in in_turn(style, paths, dry)]


def mark_used(style, paths, dry=False):
    """These went along with a run: they wait until every other example of the style has had its turn."""
    if not paths:
        return
    data, new = _read(used_file(dry), {}), list(dict.fromkeys(key_of(p) for p in paths))
    data[style] = [k for k in data.get(style) or [] if k not in new] + new
    _write(used_file(dry), data)


def pick(paths, i, n=PER_IMAGE):
    """The examples for image number i (0, 1, ...) of a style: n of them, turning through the run's list."""
    return [paths[(i * n + k) % len(paths)] for k in range(min(n, len(paths)))]


def taken_out():
    return set(_read(OUT, []))
