"""The examples of each style: the images Marc rated Up, sent along as references (22 Dec 2026).

One Up does both jobs since 22 Dec 2026: it rates the image and makes it an example of its style. Taking the Up back,
or changing it to Down, takes the image out again. The star on a style's page takes an image out (or puts it in) without
touching its rating. Ups given before that day joined only if Marc had pressed Keep.

Shuffled turns, like a deck of cards: mixed order, and none goes along again until every example of the style has had
its turn. Then the deck is mixed again, with the last run's ones at the bottom. Two from one batch are kept apart where
possible: they look alike, so the pair would say less. A new Up joins the round that is going. The order a run was given
is saved in its own folder (.kept-refs.json, .flux-refs.json), so a finish, retry or resume sends the same examples again.

Files, all in generated/codex/ (git-ignored):
  kept.json            [{batch, name, style, at}]: the examples, oldest first
  examples-used.json   {style: {turns: {"batch/name": n}, level, last}}: how often each went along, the lowest count
                       still in the round, and the last run's ones (.dry.json in a dry run)
  examples-out.json    ["batch/name", ...]: Up images Marc took out with the star, so FLUX's top-up skips them too
"""
import json, os, random, time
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


def _state(style, dry=False):
    """How often each example went along. A plain list is how the morning of 22 Dec 2026 noted it: one turn each."""
    s = _read(used_file(dry), {}).get(style) or {}
    if isinstance(s, list):
        s = {'turns': {k: 1 for k in s}, 'last': s[-2 * PER_IMAGE:]}
    return {'turns': dict(s.get('turns') or {}), 'level': s.get('level') or 0, 'last': list(s.get('last') or [])}


def _examples_of(style):
    return {f"{k['batch']}/{k['name']}" for k in kept_list() if k.get('style') == style}


def _count(state, mine, k):
    """The turns k had. An example that joins later starts at the round that is going, so it doesn't have to catch up.
    (mine: the style's examples; FLUX also turns through other Ups, which just count from 0.)"""
    return max(state['turns'].get(k, 0), state['level'] if k in mine else 0)


def _apart(keys, before=None):
    """The same keys, each time the first one that is from another batch than the one before it, if there is one."""
    left, out = list(keys), []
    while left:
        prev = (out[-1] if out else before or '').split('/')[0]
        out.append(left.pop(next((i for i, k in enumerate(left) if k.split('/')[0] != prev), 0)))
    return out


def in_turn(style, keys, dry=False):
    """These "batch/name" keys in shuffled turns (see the top): the fewest turns first, mixed, the last run's ones after
    the others. The mix only changes when a run takes its turn, so asking twice gives the same order."""
    state, mine = _state(style, dry), _examples_of(style)
    mixed = sorted(keys)
    random.Random(f"{style} {sum(state['turns'].values())} {state['last']}").shuffle(mixed)
    groups = {}
    for k in mixed:
        groups.setdefault((_count(state, mine, k), k in state['last']), []).append(k)
    out = []
    for g in sorted(groups):
        out += _apart(groups[g], out[-1] if out else None)
    return out


def ordered(style, dry=False):
    """The style's examples as files, in the order the next run takes them (see the top); missing files left out."""
    paths = {}
    for k in kept_list():
        p = BASE / k['batch'] / f"{k['name']}.png"
        if k.get('style') == style and p.is_file() and ',' not in str(p):
            paths[f"{k['batch']}/{k['name']}"] = str(p)
    return [paths[k] for k in in_turn(style, paths, dry)]


def mark_used(style, paths, dry=False):
    """These went along with a run: they wait until every other example of the style has had its turn."""
    if not paths:
        return
    data, state, mine = _read(used_file(dry), {}), _state(style, dry), _examples_of(style)
    new = list(dict.fromkeys(key_of(p) for p in paths))
    state['turns'].update({k: _count(state, mine, k) + 1 for k in new})
    here = [k for k in mine if (BASE / f'{k}.png').is_file()]
    state['level'] = min((_count(state, mine, k) for k in here), default=state['level'])
    data[style] = {**state, 'last': new}
    _write(used_file(dry), data)


def pick(paths, i, n=PER_IMAGE):
    """The examples for image number i (0, 1, ...) of a style: n of them, turning through the run's list."""
    return [paths[(i * n + k) % len(paths)] for k in range(min(n, len(paths)))]


def taken_out():
    return set(_read(OUT, []))
