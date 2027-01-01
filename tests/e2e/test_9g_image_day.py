"""28 Dec 2026: Codex's daily image limit has a meter and a warning before a run that will not fit. The count and the
estimate are the app's own (scripts/image_day.py), learned from each stop; Codex never says how full it is."""
import csv
import json
import re
import shutil
import time
from contextlib import contextmanager
from datetime import datetime

from conftest import B1, BASE, api, assert_no_bad_text, go
from test_2_actions import quiet
from test_8j_blocked import RUNS
from test_9e_flux_dev import script

STOPS = BASE / 'image-limit-stops.json'
DAY = 86400


def at(day, hm):
    return datetime.fromisoformat(f'2026-{day}T{hm}').timestamp()


def row(when, route='codex', ok='yes'):
    t = datetime.fromtimestamp(when)
    return {'date': t.date().isoformat(), 'time': t.strftime('%H:%M'), 'batch': '2026-01-09-counted', 'name': 'x', 'ok': ok, 'route': route}


# ---------------------------------------------------------------- the count

def test_window_opens_with_the_first_image_after_the_last_one_ended():
    m = script('image_day')
    made = m.times([row(at('12-26', '22:30') - DAY), row(at('12-26', '23:52')), row(at('12-27', '10:00')),
                    row(at('12-27', '10:01'), route='local'), row(at('12-27', '10:02'), ok='no'), row(at('12-27', '10:03'), route='')])
    assert len(made) == 4, 'only images Codex made count; an empty route is Codex'
    assert m.window(made, [], at('12-27', '12:00')) == (3, at('12-27', '23:52'))
    assert m.window(made, [], at('12-28', '00:10')) == (0, None), 'after the reset nothing is open until the next image'
    # a reset Codex gave goes before the one worked out from the images
    assert m.window(made, [{'reset': at('12-28', '09:30')}], at('12-27', '12:00')) == (2, at('12-28', '09:30'))


def test_estimate_learns_from_the_stops_and_gives_up_when_they_disagree():
    m = script('image_day')
    stop = lambda n, day: {'reset': at(day, '12:00'), 'images': n, 'seen': 0}  # noqa: E731
    assert m.estimate([]) is None
    assert m.estimate([stop(480, '12-20')]) == 480
    assert m.estimate([stop(480, '12-20'), stop(440, '12-22')]) == 460
    assert m.estimate([stop(480, '12-20'), stop(200, '12-22')]) is None
    assert m.estimate([stop(480, '12-20'), stop(200, '12-22'), stop(210, '12-24')]) == 200, 'the newest two agree again'


def test_a_stop_is_kept_once_per_window(tmp_path):
    m = script('image_day')
    runs, stops = tmp_path / 'runs.csv', tmp_path / 'stops.json'
    reset = at('12-27', '23:52') + 30
    rows = [row(at('12-26', '20:00'))] + [row(at('12-27', '10:00'))] * 5 + [row(at('12-27', '23:55'))]
    with open(runs, 'w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    now = at('12-27', '21:20')
    assert m.record(reset, runs, stops, now) == 5
    m.record(reset + 1, runs, stops, now + 60)   # the next image of the same run fails too, a second apart
    assert [(s['reset'], s['images']) for s in m.stops(stops)] == [(reset, 5)]
    full = m.state(rows[:-1], now + 120, stops)
    assert full['used_up'] and full['left'] == 0 and full['reset'] == reset, full
    after = m.state(rows, at('12-28', '00:10'), stops)
    assert not after['used_up'] and after['images'] == 1, after


def test_past_the_estimate_the_app_stops_claiming_one(tmp_path):
    m = script('image_day')
    stops = tmp_path / 'stops.json'
    stops.write_text(json.dumps([{'reset': at('12-20', '12:00'), 'images': 20, 'seen': 0}]), encoding='utf-8')
    now = at('12-27', '12:00')
    assert m.state([row(now - 3600)] * 15, now, stops)['left'] == 5
    over = m.state([row(now - 3600)] * 25, now, stops)
    assert (over['images'], over['cap'], over['left']) == (25, None, None), over


# ---------------------------------------------------------------- on the pages

@contextmanager
def counted(images, stops):
    """The copy's runs.csv with that many Codex images in the last day (an hour ago), and these stops; put back afterwards."""
    before = RUNS.read_bytes()
    with open(RUNS, encoding='utf-8', newline='') as fh:
        rows = csv.DictReader(fh)
        old = [r for r in rows if r['date'] < '2026-02']   # images other tests made today would count too
        header = rows.fieldnames
    with open(RUNS, 'w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, header, restval='', extrasaction='ignore')
        w.writeheader()
        w.writerows(old + [row(time.time() - 3600)] * images)
    STOPS.write_text(json.dumps(stops), encoding='utf-8')
    try:
        yield
    finally:
        RUNS.write_bytes(before)
        STOPS.unlink(missing_ok=True)


OLD_STOP = {'reset': int(time.time()) - 5 * DAY, 'images': 40, 'seen': 0}


def new_run(page):
    go(page, '/new?mode=batch')
    page.reload()   # the page shares one allowance reading for a minute: read it again
    page.click('button.style-chip:has-text("Quiet meadow")')
    page.click('.limits summary')   # the meters are behind a click (1 Jan 2027)
    page.wait_for_selector('.image-day')


def unfinished(name, n):
    folder = BASE / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'run.json').write_text(json.dumps({'kind': 'batch', 'title': name, 'styles': ['quiet-meadow'], 'n': n, 'ratio': 'mixed',
                                                 'started': time.strftime('%Y-%m-%d %H:%M'), 'by': 'web app'}), encoding='utf-8')
    (folder / 'subjects.json').write_text(json.dumps({'quiet-meadow': [f'a lake at dawn {i}' for i in range(n)]}), encoding='utf-8')
    return folder


def test_meter_and_warning_before_a_run_that_will_not_fit(page, watch):
    quiet(page)
    folder = unfinished('2026-01-09-too-many', 3)
    try:
        with counted(39, [OLD_STOP]):
            new_run(page)
            assert '39 of about 40' in page.inner_text('.image-day'), page.inner_text('.image-day')
            assert re.search(r'resets \d\d:\d\d', page.inner_text('.image-day'))
            assert page.evaluate("(() => { const c = document.querySelector('.cost'); return c.scrollWidth <= c.clientWidth; })()"), 'the meters fit the narrow panel'
            assert page.locator('.image-day .bar').last.bounding_box()['width'] > 15, 'the bar still shows'
            assert page.inner_text('[data-value="model"]') == 'GPT Image'
            note = page.inner_text('.cost p.image-note')
            assert re.fullmatch(r'\d+ images, about 1 left today\. The rest would wait until \d\d:\d\d( on .+)?\.', note), note
            assert page.locator('button.start').is_enabled(), 'it informs, it does not block'
            assert_no_bad_text(page, 'New run, daily limit')
            go(page, f'/b/{B1}/quiet-meadow-4')   # Remix
            page.wait_for_selector('dialog[open]')
            page.keyboard.press('r')
            page.wait_for_selector('.rx-cost .image-note:has-text("4 images, about 1 left today")')
            go(page, f'/b/{folder.name}')   # Start again
            page.wait_for_selector('.finish-bar .image-note:has-text("3 images, about 1 left today")')
            watch.assert_clean('daily limit warnings')
        with counted(5, [OLD_STOP]):   # room for all: the meter, and no warning
            new_run(page)
            assert '5 of about 40' in page.inner_text('.image-day')
            assert page.locator('.image-note:not(:empty)').count() == 0
        with counted(5, [OLD_STOP, {**OLD_STOP, 'reset': OLD_STOP['reset'] + 2 * DAY, 'images': 10}]):   # stops disagree
            new_run(page)
            text = page.inner_text('.image-day')
            assert 'Images today: 5, resets' in text and 'about' not in text, text
    finally:
        quiet(page)
        shutil.rmtree(folder, ignore_errors=True)


# Opens "See the limits" again and holds its turning arrow at 9 angles: how much wider than the panel does it get?
TURN = """() => {
  const d = document.querySelector('.limits'), sum = d.querySelector('summary'), cost = document.querySelector('.cost');
  const settle = () => { getComputedStyle(sum, '::after').transform; return document.getAnimations(); };
  d.open = false; settle().forEach((a) => a.finish());
  d.open = true;
  const turn = settle().filter((a) => a.effect.target === sum && a.transitionProperty === 'transform');
  const over = [];
  for (let i = 1; i < 10; i++) {
    turn.forEach((a) => { a.pause(); a.currentTime = a.effect.getTiming().duration * i / 10; });
    over.push(cost.scrollWidth - cost.clientWidth);
  }
  turn.forEach((a) => a.finish());
  return { turns: turn.length, over };
}"""


def test_the_turning_arrow_never_widens_the_panel(page, watch):
    """Its corner stuck out 1 px while it turned, so the panel could scroll sideways for a moment (1 Jan 2027)."""
    quiet(page)
    with counted(39, [OLD_STOP]):
        new_run(page)
        seen = page.evaluate(TURN)
        assert seen['turns'] == 1 and max(seen['over']) <= 0, seen
        watch.assert_clean('the arrow of See the limits')


def test_used_up_daily_limit_on_new_run_and_resume_all(page, watch):
    quiet(page)
    folder = unfinished('2026-01-09-limit-now', 2)
    reset = int(time.time()) + 5 * 3600
    (folder / 'quiet-meadow-1.codex.log').write_text(
        r'image generation failed: http 429 Too Many Requests: Some("{\"error\":{\"type\":\"usage_limit_reached\",'
        r'\"message\":\"The usage limit has been reached\",\"resets_at\":%d,\"limit_window_minutes\":1440}}")' % reset, encoding='utf-8')
    try:
        with counted(12, [{'reset': reset, 'images': 12, 'seen': int(time.time())}]):
            now = api(page, 'image-limit')
            assert now['used_up'] and now['images'] == 12 and now['reset'] == reset, now
            go(page, '/')
            page.reload()
            page.wait_for_selector('.finish-bar .image-note:has-text("daily image limit is used up. These 2 images would wait until")')
            new_run(page)
            assert 'used up' in page.inner_text('.image-day') and 'would wait until' in page.inner_text('.cost p.image-note')
            watch.assert_clean('daily limit used up')
    finally:
        quiet(page)
        shutil.rmtree(folder, ignore_errors=True)
