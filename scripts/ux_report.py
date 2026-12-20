"""UX report from the app's usage log (15 Dec 2026).

The web app records how it is used (app/js/ux.js -> POST /api/ux -> generated/ux/events-<yyyy-mm>.jsonl). This script
turns that log into one page of evidence for UX research: what is worth a look first (friction, slow actions,
abandoned popups, back-and-forth, shortcuts not used), then the numbers behind it.

  .venv/Scripts/python -I scripts/ux_report.py              # all of the log -> generated/ux/report.html
  .venv/Scripts/python -I scripts/ux_report.py --days 14    # the last 14 days only
  .venv/Scripts/python -I scripts/ux_report.py --json       # the same numbers as JSON on stdout (for Claude)
  .venv/Scripts/python -I scripts/ux_report.py --dir <folder>   # another log folder (tests, a copy)

Read-only on the log; writes only report.html next to it. The page and the log stay on this laptop (git-ignored).
Thresholds are human ones: 1 s is where attention starts to drift (Nielsen), 10 s where it is lost.
"""
import argparse, html, json, statistics, sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / 'generated' / 'ux'

NAV_PAGES = ['batches', 'b', 'overview', 'gallery', 'styles', 'taste', 'models', 'guide', 'about', 'new', 'suggestions']
PAGE_NAMES = {'batches': 'Batches', 'b': 'A batch', 'overview': 'Overview', 'gallery': 'Gallery', 'styles': 'Styles',
              'taste': 'Taste', 'models': 'Models', 'guide': 'Guide', 'about': 'About', 'new': 'New run',
              'suggestions': 'Suggestions', 'distil': 'Suggestions'}
# Popups by the name Marc sees (ux.js logs the dialog's specific class).
DIALOG_NAMES = {'viewer': 'Large view', 'glarge': 'Gallery large view', 'log-dialog': 'Log', 'remix': 'Remix',
                'note-dialog': 'Note for Claude', 'style-edit': 'Change the style', 'new-style': 'New, fork or merge style',
                'preview-dialog': 'Preview'}
# Popups that are views to look through, not tasks: closing them with Esc is how they are meant to end.
VIEW_POPUPS = {'viewer', 'glarge', 'log-dialog'}
# Ending a popup this way means "left without doing what it is for".
LEFT = ('esc', 'outside', 'close', 'cancel', '×', 'not now', 'keep going')
# Buttons that also have a key (app/guide.html, "All keys"): label words -> key.
SHORTCUTS = {'remix': 'R', 'note for claude': 'C', 'change the style': 'E', 'keep as example': 'X', 'ignore': 'I',
             'publish': 'P', 'thumb up': 'U', 'thumb down': 'D', 'full screen': 'F'}
SLOW_MS, LOST_MS = 1000, 10000
MAX_GAP_MS = 5 * 60 * 1000          # a gap longer than this between two events is a break, not use
MAX_DWELL_MS = 30 * 60 * 1000       # a page left open longer than this counts as 30 min


def load(log_dir, days=None):
    events = []
    for f in sorted(Path(log_dir).glob('events-*.jsonl')):
        for line in f.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                e = json.loads(line)
                e['_t'] = datetime.fromisoformat(e['t'].replace('Z', '+00:00'))
                events.append(e)
            except (ValueError, KeyError, TypeError):
                continue      # a half-written or foreign line is skipped, never fatal
    events.sort(key=lambda e: e['_t'])
    if days:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        events = [e for e in events if e['_t'] >= since]
    return events


def med(xs):
    return round(statistics.median(xs)) if xs else 0


def p90(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * 0.9))] if xs else 0


def page_name(p):
    return PAGE_NAMES.get(p, p or '?')


def where_name(w):
    return f'popup {DIALOG_NAMES.get(w[7:], w[7:])}' if str(w).startswith('dialog:') else page_name(w)


def analyse(events):
    by = defaultdict(list)
    for e in events:
        by[e.get('ev')].append(e)
    sessions = defaultdict(list)
    for e in events:
        sessions[e.get('sid', '?')].append(e)

    # Active time: gaps between events in a tab, breaks over 5 min left out.
    active_ms = 0
    for evs in sessions.values():
        for a, b in zip(evs, evs[1:]):
            gap = (b['_t'] - a['_t']).total_seconds() * 1000
            if gap <= MAX_GAP_MS:
                active_ms += gap

    # Pages: visits and time (a 'view' event carries the time spent on the page before it).
    visits, dwell = Counter(), defaultdict(list)
    for e in by['view']:
        visits[e.get('page')] += 1
        if e.get('from') is not None and e.get('ms_on_prev') is not None:
            dwell[e['from']].append(min(e['ms_on_prev'], MAX_DWELL_MS))
    for e in by['session']:
        visits[e.get('page')] += 1
    pages = sorted(({'page': p, 'name': page_name(p), 'visits': visits[p], 'total_ms': sum(dwell[p]),
                     'median_ms': med(dwell[p])} for p in set(visits) | set(dwell) if p), key=lambda r: -r['total_ms'])
    never = [page_name(p) for p in NAV_PAGES if p not in visits and p not in ('b', 'suggestions')]

    # Paths, and back-and-forth: A -> B -> A with under 10 s on B (looked for something, didn't find it there).
    paths, pogo = Counter(), Counter()
    for evs in sessions.values():
        views = [e for e in evs if e['ev'] == 'view' and e.get('from') != e.get('page')]
        for e in views:
            paths[(e.get('from'), e.get('page'))] += 1
        for a, b in zip(views, views[1:]):
            if a.get('from') == b.get('page') and (b.get('ms_on_prev') or 0) < 10000:
                pogo[(a.get('from'), a.get('page'))] += 1

    # Actions: clicks by label and place, how often by keyboard; shortcut keys.
    clicks = Counter((e.get('label', ''), e.get('where', '')) for e in by['click'])
    by_key = Counter((e.get('label', ''), e.get('where', '')) for e in by['click'] if e.get('key'))
    actions = [{'label': l, 'where': where_name(w), 'n': n, 'keyboard': by_key[(l, w)]} for (l, w), n in clicks.most_common(25)]
    keys = Counter(e.get('key') for e in by['key'])
    mouse_with_key = []
    for words, k in SHORTCUTS.items():
        n = sum(1 for e in by['click'] if words in e.get('label', '').lower() and not e.get('key'))
        if n:
            mouse_with_key.append({'action': words.capitalize(), 'key': k, 'mouse': n, 'key_presses': keys.get(k, 0)})

    # Popups: opens, time open, how they ended.
    pops = defaultdict(lambda: {'opens': 0, 'ms': [], 'ends': Counter()})
    for e in by['open']:
        pops[e.get('dialog')]['opens'] += 1
    for e in by['close']:
        d = pops[e.get('dialog')]
        d['ms'].append(e.get('ms_open') or 0)
        d['ends'][e.get('by') or 'outside'] += 1
    popups = []
    for name, d in sorted(pops.items(), key=lambda kv: -kv[1]['opens']):
        closed = sum(d['ends'].values())
        left = sum(n for b, n in d['ends'].items() if str(b).lower().startswith(LEFT) or str(b).lower() in LEFT)
        popups.append({'dialog': DIALOG_NAMES.get(name, name), 'opens': d['opens'], 'median_open_ms': med(d['ms']), 'closed': closed,
                       'left_without_action': left, 'left_share': round(left / closed, 2) if closed else 0,
                       'is_view': name in VIEW_POPUPS, 'ends': d['ends'].most_common(4)})

    # Speed and failures per request.
    reqs = defaultdict(list)
    fails = Counter()
    for e in by['request']:
        reqs[e.get('route')].append(e.get('ms') or 0)
        if (e.get('status') or 0) >= 400:
            fails[(e.get('route'), e.get('status'), e.get('error', ''))] += 1
    speed = sorted(({'route': r, 'n': len(ms), 'median_ms': med(ms), 'p90_ms': p90(ms),
                     'failed': sum(n for (rr, _, _), n in fails.items() if rr == r)} for r, ms in reqs.items()),
                   key=lambda r: -r['median_ms'])

    dead = Counter((e.get('label') or e.get('tag'), e.get('page')) for e in by['dead'])
    rage = Counter((e.get('label'), e.get('where')) for e in by['rage'])
    errors = Counter(e.get('msg') for e in by['error'])
    toasts = Counter(e.get('msg') for e in by['toast'] if e.get('tone') == 'error')
    searches = Counter((e.get('query') or '').lower() for e in by['search'] if e.get('query'))
    choices = Counter((e.get('field'), str(e.get('value'))) for e in by['choose'])
    widths = Counter(e.get('w') for e in by['session'])

    return {
        'period': [events[0]['t'], events[-1]['t']] if events else [],
        'events': len(events), 'sessions': len(sessions), 'active_min': round(active_ms / 60000),
        'widths': widths.most_common(5),
        'pages': pages, 'never_opened': never,
        'paths': [{'from': page_name(a), 'to': page_name(b), 'n': n} for (a, b), n in paths.most_common(12)],
        'back_and_forth': [{'from': page_name(a), 'to': page_name(b), 'n': n} for (a, b), n in pogo.most_common(8)],
        'actions': actions, 'keys': keys.most_common(20), 'mouse_with_key': mouse_with_key,
        'popups': popups, 'speed': speed,
        'failed_requests': [{'route': r, 'status': s, 'error': err, 'n': n} for (r, s, err), n in fails.most_common(10)],
        'dead_clicks': [{'on': l, 'page': page_name(p), 'n': n} for (l, p), n in dead.most_common(10)],
        'rage_clicks': [{'on': l, 'where': where_name(w), 'n': n} for (l, w), n in rage.most_common(10)],
        'errors': errors.most_common(10), 'error_messages': toasts.most_common(10),
        'searches': searches.most_common(15), 'choices': choices.most_common(15),
    }


def findings(a):
    """What is worth a look first, each with its evidence and why it matters, most pressing first."""
    out = []
    for r in a['rage_clicks']:
        out.append((1, f'Repeated clicks on "{r["on"]}" ({r["where"]}), {r["n"]}×',
                    'Three clicks within a second means the first one seemed to do nothing: missing or late feedback.'))
    for r in a['failed_requests']:
        out.append((1, f'{r["route"]} failed {r["n"]}× (HTTP {r["status"]}{": " + r["error"] if r["error"] else ""})',
                    'A failed action costs trust and a retry; check whether the message said what to do next.'))
    for msg, n in a['error_messages']:
        if n >= 3:
            out.append((1, f'Error message shown {n}×: "{msg}"',
                        'The same error again and again is a pattern, not bad luck: find its cause.'))
    for msg, n in a['errors']:
        out.append((1, f'Page error {n}×: {msg}', 'Something broke in the page; it may have left a view half-drawn.'))
    for r in a['speed']:
        if r['median_ms'] >= SLOW_MS or r['p90_ms'] >= LOST_MS:
            out.append((2, f'{r["route"]}: typically {r["median_ms"] / 1000:.1f} s, slowest tenth {r["p90_ms"] / 1000:.1f} s ({r["n"]}×)',
                        'Past 1 s attention starts to drift, past 10 s it is gone: show progress or make it faster.'))
    for p in a['popups']:
        if not p['is_view'] and p['closed'] >= 3 and p['left_share'] >= 0.5:
            out.append((2, f'Popup "{p["dialog"]}" left without acting {p["left_without_action"]} of {p["closed"]} times',
                        'Opened then closed: opened by mistake, or it asks for too much before it helps (cognitive load).'))
    for d in a['dead_clicks']:
        if d['n'] >= 3:
            out.append((2, f'Clicks on "{d["on"]}" that do nothing ({d["page"]}), {d["n"]}×',
                        'It looks clickable and isn\'t: either make it act or make it look still (affordance).'))
    for r in a['back_and_forth']:
        if r['n'] >= 3:
            out.append((3, f'{r["from"]} → {r["to"]} → back within 10 s, {r["n"]}×',
                        'Going somewhere and straight back usually means what was looked for is not there; '
                        'maybe it belongs on the first page.'))
    for m in a['mouse_with_key']:
        if m['mouse'] >= 5 and m['key_presses'] < m['mouse']:
            out.append((3, f'"{m["action"]}" clicked {m["mouse"]}× with the mouse, key {m["key"]} pressed {m["key_presses"]}×',
                        'A shortcut exists but isn\'t used: maybe not discoverable, or the mouse is simply preferred here.'))
    if a['never_opened'] and a['sessions'] >= 5:
        out.append((3, 'Never opened in this period: ' + ', '.join(a['never_opened']),
                    'Every header link costs a little attention on every visit (Hick\'s law); a page never used may move.'))
    return [{'level': lvl, 'what': w, 'why': y} for lvl, w, y in sorted(out, key=lambda x: x[0])]


# ---------------------------------------------------------------- page

CSS = """
:root { --bg:#fbfbfa; --fg:#1f2328; --muted:#646a73; --line:#e3e4e6; --bar:#4a7bd0; --track:#eef0f3; --warn:#b4541a; }
@media (prefers-color-scheme: dark) { :root { --bg:#16181b; --fg:#e6e7e9; --muted:#9aa0a8; --line:#2c3036; --bar:#7aa2ea; --track:#23272d; --warn:#e8935a; } }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width:960px; margin:0 auto; padding:32px 24px 64px; }
h1 { font-size:24px; margin:0 0 4px; } h2 { font-size:17px; margin:36px 0 8px; } h3 { font-size:15px; margin:20px 0 6px; }
.muted { color:var(--muted); } .small { font-size:13px; }
.tiles { display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin:20px 0; }
.tile { border:1px solid var(--line); border-radius:8px; padding:12px 14px; }
.tile b { display:block; font-size:22px; font-variant-numeric:tabular-nums; }
ol.find { padding-left:20px; } ol.find li { margin:0 0 10px; } ol.find .why { color:var(--muted); font-size:13px; display:block; }
.lvl1::marker { color:var(--warn); font-weight:700; }
table { border-collapse:collapse; width:100%; font-size:14px; }
th, td { text-align:left; padding:5px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
th { font-weight:600; color:var(--muted); font-size:13px; }
td.n, th.n { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
td.barcell { width:32%; }
.bar { height:8px; background:var(--track); border-radius:4px; }
.bar > span { display:block; height:8px; background:var(--bar); border-radius:4px; min-width:2px; }
.empty { color:var(--muted); font-style:italic; }
"""


def esc(x):
    return html.escape(str(x))


def secs(ms):
    return f'{ms / 1000:.1f} s' if ms < 60000 else f'{ms / 60000:.1f} min'


def table(head, rows, bar_col=None, num_cols=()):
    """Rows of cells; bar_col names the column whose number also draws a bar (one series, one hue: no legend)."""
    if not rows:
        return '<p class="empty">Nothing yet.</p>'
    top = max((r[bar_col] for r in rows), default=0) if bar_col is not None else 0
    out = ['<table><thead><tr>' + ''.join(f'<th class="n">{esc(h)}</th>' if i in num_cols else f'<th>{esc(h)}</th>' for i, h in enumerate(head))
           + ('<th></th>' if bar_col is not None else '') + '</tr></thead><tbody>']
    for r in rows:
        cells = ''.join(f'<td class="n">{esc(c)}</td>' if i in num_cols else f'<td>{esc(c)}</td>' for i, c in enumerate(r[:len(head)]))
        if bar_col is not None:
            w = round(100 * r[bar_col] / top) if top else 0
            cells += f'<td class="barcell"><div class="bar" title="{esc(head[0])}: {esc(r[0])}"><span style="width:{w}%"></span></div></td>'
        out.append(f'<tr>{cells}</tr>')
    return ''.join(out) + '</tbody></table>'


def render(a, found, days):
    period = ' to '.join(p[:10] for p in a['period']) if a['period'] else 'no events yet'
    span = f'last {days} days' if days else 'all of the log'
    parts = [f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
             f'<title>taste – UX report</title><style>{CSS}</style></head><body><main>',
             f'<h1>How the taste app is used</h1><p class="muted">{esc(span)} · {esc(period)} · made {datetime.now():%d %b %Y %H:%M} '
             f'by <code>scripts/ux_report.py</code> from <code>generated/ux/</code></p>',
             '<div class="tiles">'
             f'<div class="tile"><b>{a["sessions"]}</b><span class="muted small">sessions (tabs)</span></div>'
             f'<div class="tile"><b>{a["active_min"]} min</b><span class="muted small">active use</span></div>'
             f'<div class="tile"><b>{sum(r["n"] for r in a["actions"])}</b><span class="muted small">clicks on actions</span></div>'
             f'<div class="tile"><b>{len(found)}</b><span class="muted small">things worth a look</span></div></div>']

    parts.append('<h2>Worth a look first</h2>')
    if found:
        parts.append('<ol class="find">' + ''.join(
            f'<li class="lvl{f["level"]}">{esc(f["what"])}<span class="why">{esc(f["why"])}</span></li>' for f in found) + '</ol>')
    else:
        parts.append('<p class="empty">Nothing stands out yet. More use gives more evidence: a week of normal use is a fair first look.</p>')

    parts.append('<h2>Where the time goes</h2>')
    parts.append(table(['Page', 'Visits', 'Time', 'Typical visit'],
                       [(p['name'], p['visits'], secs(p['total_ms']), secs(p['median_ms']), p['total_ms']) for p in a['pages']],
                       bar_col=4, num_cols=(1, 2, 3)))
    if a['never_opened']:
        parts.append(f'<p class="muted small">Never opened: {esc(", ".join(a["never_opened"]))}.</p>')

    parts.append('<h3>Most common moves</h3>')
    parts.append(table(['From', 'To', 'Times'], [(p['from'], p['to'], p['n'], p['n']) for p in a['paths']], bar_col=3, num_cols=(2,)))
    if a['back_and_forth']:
        parts.append('<h3>There and straight back (under 10 s)</h3>')
        parts.append(table(['From', 'Peeked at', 'Times'], [(p['from'], p['to'], p['n']) for p in a['back_and_forth']], num_cols=(2,)))

    parts.append('<h2>What gets done</h2>')
    parts.append(table(['Action', 'Where', 'Times', 'By keyboard'],
                       [(r['label'], r['where'], r['n'], r['keyboard'], r['n']) for r in a['actions']], bar_col=4, num_cols=(2, 3)))
    parts.append('<h3>Keys</h3>')
    parts.append(table(['Key', 'Presses'], [(k, n, n) for k, n in a['keys']], bar_col=2, num_cols=(1,)))
    if a['mouse_with_key']:
        parts.append('<h3>Actions that have a key</h3>')
        parts.append(table(['Action', 'Key', 'By mouse', 'Key presses'],
                           [(m['action'], m['key'], m['mouse'], m['key_presses']) for m in a['mouse_with_key']], num_cols=(2, 3)))

    parts.append('<h2>Popups</h2><p class="muted small">"Left" means closed with Esc, ×, Cancel or a click outside, without '
                 'its main button. The large view and the Log are for looking, so leaving them is normal.</p>')
    parts.append(table(['Popup', 'Opened', 'Typical time open', 'Left without acting', 'Most common endings'],
                       [(p['dialog'] + (' (view)' if p['is_view'] else ''), p['opens'], secs(p['median_open_ms']),
                         f'{p["left_without_action"]} of {p["closed"]}', ', '.join(f'{b} {n}×' for b, n in p['ends']))
                        for p in a['popups']], num_cols=(1, 2, 3)))

    parts.append('<h2>Speed</h2><p class="muted small">Under 0.1 s feels instant, under 1 s keeps the flow, past 10 s '
                 'attention is lost. Reads are listed only when slower than 1 s.</p>')
    parts.append(table(['Request', 'Times', 'Typical', 'Slowest tenth', 'Failed'],
                       [(r['route'], r['n'], secs(r['median_ms']), secs(r['p90_ms']), r['failed'], r['median_ms']) for r in a['speed']],
                       bar_col=5, num_cols=(1, 2, 3, 4)))

    parts.append('<h2>Friction</h2>')
    parts.append('<h3>Clicks that did nothing</h3>' + table(['On', 'Page', 'Times'], [(d['on'], d['page'], d['n']) for d in a['dead_clicks']], num_cols=(2,)))
    parts.append('<h3>Repeated clicks</h3>' + table(['On', 'Where', 'Times'], [(d['on'], d['where'], d['n']) for d in a['rage_clicks']], num_cols=(2,)))
    parts.append('<h3>Error messages shown</h3>' + table(['Message', 'Times'], list(a['error_messages']), num_cols=(1,)))
    parts.append('<h3>Page errors</h3>' + table(['Error', 'Times'], list(a['errors']), num_cols=(1,)))

    parts.append('<h2>Searches and choices</h2>')
    parts.append('<h3>Searched for</h3>' + table(['Query', 'Times'], list(a['searches']), num_cols=(1,)))
    parts.append('<h3>Choices made</h3>' + table(['Field', 'Value', 'Times'], [(f, v, n) for (f, v), n in a['choices']], num_cols=(2,)))
    parts.append(f'<p class="muted small">Window widths seen: {esc(", ".join(f"{w} px ({n})" for w, n in a["widths"]) or "none")}. '
                 f'{a["events"]} events in total.</p></main></body></html>')
    return ''.join(parts)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--days', type=int, help='only the last N days')
    ap.add_argument('--dir', type=Path, default=LOG_DIR, help='the log folder (default generated/ux)')
    ap.add_argument('--json', action='store_true', help='print the numbers and findings as JSON instead of a summary')
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')   # the Windows console is cp1252: → and × would crash it
    events = load(args.dir, args.days)
    a = analyse(events)
    found = findings(a)
    out = args.dir / 'report.html'
    if events or args.dir.exists():
        args.dir.mkdir(parents=True, exist_ok=True)
        out.write_text(render(a, found, args.days), encoding='utf-8')
    if args.json:
        json.dump({'summary': a, 'findings': found, 'report': str(out)}, sys.stdout, ensure_ascii=False, indent=1, default=str)
        print()
        return
    if not events:
        print(f'No usage logged yet in {args.dir}. The app writes it as it is used; try again after some use.')
        return
    print(f'{a["sessions"]} sessions, {a["active_min"]} min of use, {a["events"]} events ({" to ".join(p[:10] for p in a["period"])}).')
    print(f'{len(found)} worth a look' + (':' if found else '.'))
    for f in found[:8]:
        print(f'  - {f["what"]}')
    print(f'Report: {out}')


if __name__ == '__main__':
    main()
