"""Wallpapers (2 Jan 2027): the images of the wallpaper folders in one grid, read only; a thumb goes to its own file,
never to ratings.csv, and counts on Overview and in the distil."""
import csv, hashlib, importlib.util, json, threading

from PIL import Image

from conftest import BASE, COPY, URL, api, assert_no_bad_text, go, hit, ratings_rows
from test_2_actions import wait_until

WALLS = COPY / 'wallpapers-src'


def wall_rows():
    f = BASE / 'wallpaper-ratings.csv'
    return list(csv.DictReader(open(f, encoding='utf-8'))) if f.exists() else []


def snapshot():
    """Every file of the source folders: name, size, time and content."""
    return {f.relative_to(WALLS).as_posix(): (f.stat().st_size, f.stat().st_mtime_ns, hashlib.sha256(f.read_bytes()).hexdigest())
            for f in sorted(WALLS.rglob('*')) if f.is_file()}


def since(page):
    return api(page, 'overview')['since_last']


def test_rate_a_wallpaper_and_take_it_back(page, watch):
    before, marks0, ratings0 = snapshot(), len(wall_rows()), (BASE / 'ratings.csv').read_bytes()
    go(page, '/wallpapers')
    wait_until(lambda: api(page, 'wallpapers')['building'] is None, 'the small copies')
    d = api(page, 'wallpapers')
    # every image of both folders, sub-folders too, and no other file
    assert {s['name']: s['count'] for s in d['sources']} == {'Test walls': 4, 'Test journey': 1}
    go(page, '/overview')
    go(page, '/wallpapers')
    assert page.locator('.jtile').count() == 5
    assert page.get_by_role('button', name='Test walls 4').count() == 1
    # new to taste first: the one in taste's inventory by path and the one that is the same picture come after
    assert [i['known'] for i in d['images']] == [False, False, False, True, True]

    n0 = since(page)
    first = page.locator('.jtile').first
    wid = first.get_attribute('data-id')
    first.click()
    page.wait_for_selector('dialog.wall-large[open]')
    page.wait_for_selector('.wall-style a.name-link')
    hit('PUT', f'{URL}/api/wallpaper/mark')
    page.keyboard.press('u')
    wait_until(lambda: len(wall_rows()) == marks0 + 1, 'one row in wallpaper-ratings.csv')
    row = wall_rows()[-1]
    assert (row['rating'], row['mode'], row['number']) == ('keep', 'wallpaper', '') and row['style'], row
    assert list(row) == list(ratings_rows()[0]), 'the columns of ratings.csv'
    assert (BASE / 'ratings.csv').read_bytes() == ratings0, 'ratings.csv must not change'
    wait_until(lambda: since(page) == n0 + 1, 'Overview counts it')
    card = api(page, 'distil/state')['since'][row['style']]
    assert [i for i in card['images'] if i.get('wall') == wid], card
    assert_no_bad_text(page, 'wallpapers large view')

    page.keyboard.press('u')   # the same thumb takes it back
    wait_until(lambda: wall_rows()[-1]['rating'] == 'cleared', 'a "cleared" row')
    wait_until(lambda: since(page) == n0, 'the count goes back')
    page.keyboard.press('Escape')
    page.wait_for_selector('dialog.wall-large', state='hidden')
    assert page.url.endswith('#/wallpapers')
    assert page.locator('.jtile').first.get_attribute('data-id') == wid, 'nothing moves while you rate'
    assert snapshot() == before, 'the source folders were changed'
    watch.assert_clean('wallpapers')


def test_a_small_copy_asked_for_by_many_at_once_is_made_once(tmp_path, monkeypatch):
    """The page asks for a small copy while the background pass makes the same one: everyone gets the picture, and
    nobody writes "could not be read" over it (Windows refuses to replace a file another thread is writing)."""
    monkeypatch.syspath_prepend(str(COPY / 'scripts'))
    spec = importlib.util.spec_from_file_location('wallpapers_at_once', COPY / 'scripts' / 'wallpapers.py')
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    walls = tmp_path / 'walls'
    walls.mkdir()
    for i in range(12):
        Image.new('RGB', (640, 360), (i * 20, 90, 140)).save(walls / f'{i}.jpg')
    w.SETTINGS, w.DIR, w.THUMBS, w.INDEX = tmp_path / 's.json', tmp_path / 'made', tmp_path / 'made' / 'thumbs', tmp_path / 'made' / 'index.json'
    w.SETTINGS.write_text(json.dumps({'sources': [str(walls)]}), encoding='utf-8')
    items, _ = w.scan()
    wrong, together = [], threading.Barrier(8)

    def ask(n):
        for it in items:
            together.wait()   # all eight want the same picture at the same moment
            try:
                if not (w.process(it)['ok'] if n % 2 else w.thumb(it['id'])):
                    wrong.append(f'{it["rel"]}: no small copy')
            except Exception as ex:
                wrong.append(f'{it["rel"]}: {type(ex).__name__}')
    threads = [threading.Thread(target=ask, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not wrong, wrong
    assert [w.entry(i['id'])['ok'] for i in items] == [True] * 12
    assert sorted(f.name for f in w.THUMBS.iterdir()) == sorted(f'{i["id"]}.jpg' for i in items), 'half-made files are left'


def test_a_why_is_saved_with_the_thumb_and_a_link_opens_the_picture(page, watch):
    go(page, '/wallpapers')
    wid = page.locator('.jtile').nth(1).get_attribute('data-id')
    go(page, f'/wallpapers/{wid}')
    page.wait_for_selector('dialog.wall-large[open]')
    page.get_by_role('textbox', name='Why').fill('soft morning light')
    page.locator('dialog.wall-large').get_by_role('button', name='Down').click()
    wait_until(lambda: wall_rows() and wall_rows()[-1]['why'] == 'soft morning light' and wall_rows()[-1]['rating'] == 'no', 'the row with its why')
    page.locator('dialog.wall-large').get_by_role('button', name='Down').click()
    wait_until(lambda: wall_rows()[-1]['rating'] == 'cleared', 'taken back')
    watch.assert_clean('wallpapers why')
