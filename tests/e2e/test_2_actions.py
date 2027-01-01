"""The main things Marc does in the app: mark, remove, note, history, start runs, pause, close popups.
Every run is a dry run (the app in the copy is started with --dry-run)."""
import json, time

from conftest import B1, B2, B3, B4, BASE, URL, api, assert_no_bad_text, go, post, ratings_rows


def wait_until(fn, what, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.2)
    raise AssertionError(f'timed out waiting for: {what}')


def soft_api(page, path):
    """A read that may fail while the server swaps the file in (a known race, see README "Regression check")."""
    r = page.request.get(f'{URL}/api/{path}')
    return r.json() if r.ok else {}


def quiet(page):
    """Leave nothing queued or running so the next test starts clean."""
    for _ in range(3):
        job = api(page, 'job')
        for q in job.get('queue') or []:
            post(page, 'queue/cancel', {'id': q['id']})
        if job.get('running'):
            post(page, 'stop', {})
        if job.get('hold'):
            post(page, 'queue/resume', {})
        time.sleep(0.4)


def queued_titles(page):
    j = api(page, 'job')
    now = [j.get('title') or ''] if j.get('running') else []
    return now + [q.get('title') or '' for q in j.get('queue') or []] + [r.get('title') or '' for r in j.get('recent') or []]


def post_mark(page, batch, name, rating, why=''):
    r = page.request.put(f'{URL}/api/mark', data=json.dumps({'batch': batch, 'name': name, 'rating': rating, 'why': why}),
                         headers={'Content-Type': 'application/json', 'X-Taste-App': '1'})
    return r.status


def item(page, batch, name):
    return next(i for i in api(page, f'batch/{batch}')['items'] if i['name'] == name)


# ---------------------------------------------------------------- marks, remove, note, history

def test_mark_up_down_and_take_back(page, watch):
    go(page, f'/b/{B1}/quiet-meadow-3')
    page.wait_for_selector('dialog[open]')
    n0 = len(ratings_rows())
    page.keyboard.press('u')
    wait_until(lambda: len(ratings_rows()) == n0 + 1 and ratings_rows()[-1]['rating'] == 'keep', 'a "keep" row in ratings.csv')
    page.keyboard.press('u')   # the same thumb again takes it back
    wait_until(lambda: len(ratings_rows()) == n0 + 2 and ratings_rows()[-1]['rating'] == 'cleared', 'a "cleared" row')
    page.keyboard.press('d')
    wait_until(lambda: len(ratings_rows()) == n0 + 3 and ratings_rows()[-1]['rating'] == 'no', 'a "no" row')
    page.keyboard.press('d')
    wait_until(lambda: len(ratings_rows()) == n0 + 4 and ratings_rows()[-1]['rating'] == 'cleared', 'a second "cleared" row')
    assert ratings_rows()[-1]['name'] == 'quiet-meadow-3'
    watch.assert_clean('marks')


def test_mark_with_the_thumb_button(page, watch):
    go(page, f'/b/{B1}/quiet-meadow-4')
    page.wait_for_selector('dialog[open]')
    n0 = len(ratings_rows())
    page.click('dialog.viewer button.mark-btn.keep')
    wait_until(lambda: len(ratings_rows()) == n0 + 1, 'a row from the thumb button')
    page.click('dialog.viewer button.mark-btn.keep')   # take back
    wait_until(lambda: ratings_rows()[-1]['rating'] == 'cleared', 'taken back')
    watch.assert_clean('thumb button')


def _held(batch, name):
    """Where a removed image waits in the copy (a dry run: .removing-dry/<batch>/<id>/, never the real Recycle Bin)."""
    return list((BASE / '.removing-dry' / batch).glob(f'*/{name}.png'))


def _made_copy(batch, name, source='quiet-meadow-4'):
    import shutil
    shutil.copy(BASE / B1 / f'{source}.png', BASE / batch / f'{name}.png')
    return BASE / batch / f'{name}.png'


def test_remove_and_undo(page, watch):   # 16 Dec 2026: Remove sends an image to the Recycle Bin, Undo for 60 s
    name = 'quiet-meadow-97'
    mine = _made_copy(B1, name)
    try:
        go(page, f'/b/{B1}/{name}')
        page.wait_for_selector('dialog[open]')
        page.keyboard.press('u')
        wait_until(lambda: any(r['name'] == name and r['rating'] == 'keep' for r in ratings_rows()), 'a rating for the copy')
        rows = len([r for r in ratings_rows() if r['name'] == name])
        page.click('dialog.viewer .actions .more-btn')
        page.click('dialog.viewer .more-list button:has-text("Remove")')
        wait_until(lambda: _held(B1, name) and not mine.exists(), 'the file to move into the hold folder')
        assert all(i['name'] != name for i in api(page, f'batch/{B1}')['items'])
        assert all(not (x['batch'] == B1 and x['name'] == name) for x in api(page, 'gallery')['images'])
        assert len([r for r in ratings_rows() if r['name'] == name]) == rows, 'the rating row must stay'
        page.click('#toasts button:has-text("Undo")')
        wait_until(lambda: mine.exists() and not _held(B1, name), 'Undo to put the file back under the same name')
        assert any(i['name'] == name for i in api(page, f'batch/{B1}')['items'])
        page.reload()   # a fresh page on the restored image, as Marc would have it
        go(page, f'/b/{B1}/{name}', wait='dialog[open]')
        assert page.input_value('dialog.viewer .why') == ''   # the viewer is on this image (a new copy: no why)
        assert f'/{name}' in page.url.replace('%2F', '/') or name in page.url
        page.keyboard.press('Delete')   # the key does the same
        wait_until(lambda: _held(B1, name) and not mine.exists(), 'Delete to remove it')
        status, res = post(page, 'remove/undo', {'id': 'nope'})
        assert status == 410, status    # an id that is not held: too late, said plainly
        post(page, 'remove/undo', {'id': _held(B1, name)[0].parent.name})
        assert mine.exists()
    finally:
        for _ in range(20):
            try:
                mine.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.25)
    watch.assert_clean('remove')


def test_removals_share_one_message_that_leaves(page, watch):   # 23 Dec 2026: one each for 60 s covered the picture
    names = ['quiet-meadow-93', 'quiet-meadow-94', 'quiet-meadow-95']
    files = {n: _made_copy(B1, n) for n in names}
    message = '#toasts .toast:has-text("removed to the Recycle Bin")'
    try:
        go(page, f'/b/{B1}/{names[0]}')
        page.wait_for_selector('dialog[open]')
        for n in names:
            go(page, f'/b/{B1}/{n}', wait='dialog[open]')
            page.wait_for_function('n => decodeURIComponent(location.hash).endsWith(n)', arg=n)
            page.keyboard.press('Delete')
            wait_until(lambda: _held(B1, n) and not files[n].exists(), f'{n} to be removed')
        page.wait_for_selector(f'{message}:has-text("and 2 before it")')
        assert page.locator(message).count() == 1, 'three removals, one message'
        page.click('#toasts button:has-text("Undo last")')   # the latest comes back, the one before is offered
        wait_until(lambda: files[names[2]].exists(), 'Undo last to bring back the latest')
        page.wait_for_selector(f'{message}:has-text("and 1 before it")')
        page.click('#toasts button:has-text("Undo last")')
        wait_until(lambda: files[names[1]].exists(), 'Undo last to bring back the one before')
        assert not files[names[0]].exists()
        page.wait_for_selector(message)
        page.wait_for_selector(message, state='detached', timeout=13000)   # leaves by itself, long before 60 s
        post(page, 'remove/undo', {'id': _held(B1, names[0])[0].parent.name})
        assert files[names[0]].exists()
    finally:
        for f in files.values():
            for _ in range(20):
                try:
                    f.unlink(missing_ok=True)
                    break
                except PermissionError:
                    time.sleep(0.25)
    watch.assert_clean('removals share one message')


def test_remove_refuses_a_published_image(page, watch):
    import json
    name = 'quiet-meadow-96'
    mine = _made_copy(B1, name)
    pub = BASE / 'publish.json'
    before = pub.read_bytes() if pub.exists() else None
    pub.write_text(json.dumps([{'batch': B1, 'name': name, 'style': 'quiet-meadow', 'at': '2026-01-01 00:00'}]), encoding='utf-8')
    try:
        status, res = post(page, 'remove', {'batch': B1, 'name': name})
        assert status == 409 and 'public gallery' in res, (status, res)
        go(page, f'/b/{B1}/{name}')
        page.wait_for_selector('dialog[open]')
        page.click('dialog.viewer .actions .more-btn')
        page.click('dialog.viewer .more-list button:has-text("Remove")')
        page.wait_for_selector('#toasts:has-text("Take it out of the public gallery first")')
        assert mine.exists() and not _held(B1, name)
    finally:
        pub.write_bytes(before) if before is not None else pub.unlink(missing_ok=True)
        for _ in range(20):
            try:
                mine.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.25)
    watch.assert_clean('remove published')


def test_gallery_shows_a_mark_made_in_another_tab(page, watch):   # 27 Nov 2026: an old Gallery tab showed it unmarked
    go(page, f'/gallery/{B1}/quiet-meadow-4', wait='dialog[open]')
    up = 'dialog.glarge button.mark-btn.keep'
    assert page.get_attribute(up, 'aria-pressed') == 'false'
    body = {'batch': B1, 'name': 'quiet-meadow-4', 'why': ''}
    put = lambda rating: page.request.put(f'{URL}/api/mark', data=__import__('json').dumps({**body, 'rating': rating}),
                                          headers={'Content-Type': 'application/json', 'X-Taste-App': '1'})
    try:
        assert put('keep').ok   # what another tab or the batch page does
        page.wait_for_timeout(5200)   # the list on screen is now older than the 5 s the page waits before reading again
        page.evaluate("window.dispatchEvent(new Event('focus'))")   # Marc comes back to this window
        page.wait_for_selector(f'{up}[aria-pressed="true"]', timeout=10000)
    finally:
        put(None)
    watch.assert_clean('fresh marks')


def test_gallery_shows_new_images_when_entered_again(page, watch):   # 15 Dec 2026: it looked cached until Ctrl+F5
    import shutil
    go(page, '/gallery', wait='.jgrid .jtile')
    before = page.locator('.jtile').count()
    new = BASE / B1 / 'quiet-meadow-99.png'
    shutil.copy(BASE / B1 / 'quiet-meadow-4.png', new)   # what a run does: a new image lands in a batch
    try:
        page.wait_for_timeout(5200)   # older than the 5 s the page waits before reading again
        page.click('nav a[href="#/gallery"]')   # Gallery in the menu while on it: no address change, read it again
        page.wait_for_selector(f'.jtile[data-key="{B1}/quiet-meadow-99"]', timeout=10000)
        assert page.locator('.jtile').count() == before + 1
    finally:
        for _ in range(20):   # Windows: the server may still be making its thumbnail
            try:
                new.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.25)
    watch.assert_clean('new images in the gallery')


def test_large_views_show_model_and_style_on_the_picture(page, watch):   # 27 Nov 2026; the style 23 Dec 2026
    items = [i for i in api(page, f'batch/{B2}')['items'] if i.get('model')]
    im = next((i for i in items if i['model'] == 'codex'), items[0])   # ChatGPT's badge names the model (15 Dec 2026)
    corner = """() => { const b = document.querySelector('dialog[open] .corner'), i = document.querySelector('dialog[open] .canvas img');
      const r = b.getBoundingClientRect(), p = i.getBoundingClientRect(), s = Math.min(p.width / i.naturalWidth, p.height / i.naturalHeight);
      const left = p.left + (p.width - i.naturalWidth * s) / 2, bottom = p.top + (p.height + i.naturalHeight * s) / 2;
      return [[...b.children].map((x) => x.textContent), getComputedStyle(b).visibility, r.left >= left && r.left - left < 20 && r.bottom <= bottom && bottom - r.bottom < 20]; }"""
    for address in (f'/gallery/{B2}/{im["name"]}', f'/b/{B2}/{im["name"]}'):
        go(page, address, wait='dialog[open] .canvas img')
        page.wait_for_function("() => document.querySelector('dialog[open] .canvas img')?.naturalWidth > 0")
        page.wait_for_timeout(200)
        texts, vis, on_corner = page.evaluate(corner)
        style = page.inner_text('dialog.viewer[open] .panel-head h2').strip()
        assert len(texts) == 2 and texts[0] not in ('', 'undefined') and texts[1] == style and vis == 'visible' and on_corner, (address, texts, style, vis, on_corner)
        assert im['model'] != 'codex' or texts[0] == 'GPT Image', (address, texts)
    watch.assert_clean('model and style in the large views')


def test_publish_puts_its_icon_on_the_picture(page, watch):   # 23 Dec 2026
    """P in both large views puts the dot beside model and style, and takes it off; the Gallery's tile follows, and no
    badge spills out of its tile at any size."""
    im = next(i for i in api(page, f'batch/{B2}')['items'] if i.get('model') and i.get('style') and not i['published'])
    dot = 'dialog.viewer[open] .img-badges .pub-badge'
    tile = f'.jtile[data-key="{B2}/{im["name"]}"]'
    for address in (f'/b/{B2}/{im["name"]}', f'/gallery/{B2}/{im["name"]}'):
        page.goto('about:blank')
        go(page, address, wait='dialog.viewer[open] .img-badges .style-badge')
        assert page.locator(dot).count() == 0, address
        page.keyboard.press('p')
        page.wait_for_selector(dot)
        if 'gallery' in address:
            assert page.locator(f'{tile} .pub-badge').count() == 1
        page.keyboard.press('p')
        page.wait_for_selector(dot, state='detached')
    go(page, '/gallery', wait='.jgrid .jtile .style-badge')
    spills = """() => [...document.querySelectorAll('.jtile')].filter((t) => { const r = t.getBoundingClientRect();
      return [...t.querySelectorAll('.img-badges > *')].some((b) => { const q = b.getBoundingClientRect(); return q.width && (q.left < r.left || q.right > r.right + 1 || q.top < r.top); }); }).length"""
    for size in ('s', 'm', 'l'):
        page.click(f'[data-size="{size}"]')
        page.wait_for_timeout(150)
        assert page.evaluate(spills) == 0, size
    page.click('[data-size="m"]')
    watch.assert_clean('published icon on the picture')


def test_large_views_show_a_long_change_under_the_style_name(page, watch):   # 22 Dec 2026
    """Beside a long style name the pill with the change shrank to two letters; it has its own line now, one line high."""
    fill = """() => { const h = document.querySelector('dialog[open] .panel-head'), n = h.querySelector('h2'), k = h.querySelector('.kind');
      n.textContent = 'A long style name, joined + Another long name';
      k.textContent = 'remix: the colour palette to these colours, dark to light: #19171c, #504b56, #788db0, #bc947b, #ded5c7';
      const a = n.getBoundingClientRect(), b = k.getBoundingClientRect(), p = h.getBoundingClientRect();
      return {below: b.top >= a.bottom - 1, wide: b.width > p.width * .8, inside: b.right <= p.right + 1, line: b.height < 30}; }"""
    name = api(page, f'batch/{B2}')['items'][0]['name']
    for address in (f'/gallery/{B2}/{name}', f'/b/{B2}/{name}'):
        page.goto('about:blank')   # a fresh load: the first view could still be closing when the second one was read
        go(page, address, wait='dialog.viewer[open] .panel-head .kind')
        got = page.evaluate(fill)
        assert all(got.values()), (address, got)
    watch.assert_clean('a long change in the large views')


def test_large_views_keep_the_header(page, watch):   # 17 Dec 2026
    """The header sits on top of both large views and survives a step; a header link leaves the view."""
    name = api(page, f'batch/{B2}')['items'][0]['name']
    on_top = "() => document.querySelector('dialog.viewer[open]')?.firstElementChild?.classList.contains('topbar')"
    for address, link, lands in ((f'/gallery/{B2}/{name}', 'styles', '#/styles'), (f'/b/{B2}/{name}', 'batches', '#/')):
        go(page, address, wait='dialog.viewer[open] .canvas img')
        assert page.evaluate(on_top), (address, 'header not in the large view')
        page.keyboard.press('ArrowRight')   # the Gallery's view rebuilds itself on every step
        page.wait_for_timeout(300)
        assert page.evaluate(on_top), (address, 'header lost after a step')
        page.click(f'dialog.viewer[open] .topbar a[data-nav="{link}"]')
        page.wait_for_function(f"() => location.hash === '{lands}' && !document.querySelector('dialog[open]')")
        assert page.evaluate("() => document.body.firstElementChild.classList.contains('topbar')"), (address, 'header not back on the page')
    watch.assert_clean('header in the large views')


def test_up_makes_an_example_and_taking_it_back_ends_it(page, watch):   # 22 Dec 2026: Up and Keep are one button
    """In both large views: U makes the image an example, D or the same U again takes it out; no Keep button, no X key."""
    name = 'paper-lanterns-1'
    is_kept = lambda: item(page, B2, name).get('kept')   # noqa: E731
    rating = lambda: next((r['rating'] for r in reversed(ratings_rows()) if (r['batch'], r['name']) == (B2, name)), 'cleared')   # noqa: E731
    if rating() != 'cleared':
        assert post_mark(page, B2, name, None) == 200
    for address in (f'/b/{B2}/{name}', f'/gallery/{B2}/{name}'):
        go(page, address, wait='dialog.viewer[open] .mark-btn')
        page.reload()   # the Gallery's list is kept while the page is open
        page.wait_for_selector('dialog.viewer[open] .mark-btn')
        assert 'keep as example' not in page.inner_text('dialog.viewer[open]').lower(), address
        page.keyboard.press('x')
        page.wait_for_timeout(300)
        assert not is_kept() and rating() == 'cleared', (address, 'X still does something')
        page.keyboard.press('u')
        wait_until(lambda: is_kept() and rating() == 'keep', f'{address}: Up to make it an example')
        assert 'now an example of' in page.inner_text('dialog.viewer[open] .status'), address
        page.keyboard.press('d')
        wait_until(lambda: not is_kept() and rating() == 'no', f'{address}: Down to take it out')
        assert 'example' not in page.inner_text('dialog.viewer[open] .status'), address
        page.keyboard.press('u')
        wait_until(is_kept, f'{address}: Up again')
        page.keyboard.press('u')
        wait_until(lambda: not is_kept() and rating() == 'cleared', f'{address}: taking the Up back to take it out')
    watch.assert_clean('one Up button')


def test_full_screen_shows_the_thumb_on_the_picture(page, watch):   # 23 Dec 2026
    """Full screen hides the panel, so U and D show their thumb on the picture's top-left corner, at 1 : 1 too; the
    normal large view leaves it to the panel."""
    name = 'paper-lanterns-1'
    badge = """() => { const v = document.querySelector('dialog.viewer[open]'), b = v.querySelector('.corner-mark'), m = b.querySelector('.mark');
      if (!m || !b.checkVisibility({visibilityProperty: true})) return '';
      const r = m.getBoundingClientRect(), i = v.querySelector('.canvas img'), p = i.getBoundingClientRect(), c = v.querySelector('.canvas').getBoundingClientRect();
      const s = Math.min(p.width / i.naturalWidth, p.height / i.naturalHeight);
      const left = Math.max(c.left, p.left + (p.width - i.naturalWidth * s) / 2), top = Math.max(c.top, p.top + (p.height - i.naturalHeight * s) / 2);
      return Math.abs(r.left - left - 10) < 2 && Math.abs(r.top - top - 10) < 2 ? m.textContent : 'off the corner'; }"""
    shows = lambda want, what: wait_until(lambda: page.evaluate(badge) == want, what)   # noqa: E731
    assert post_mark(page, B2, name, None) == 200
    for address in (f'/b/{B2}/{name}', f'/gallery/{B2}/{name}'):
        go(page, address, wait='dialog.viewer[open] .mark-btn')
        page.reload()   # the Gallery's list is kept while the page is open
        page.wait_for_selector('dialog.viewer[open] .mark-btn')
        page.wait_for_function("() => document.querySelector('dialog[open] .canvas img')?.naturalWidth > 0")
        page.keyboard.press('f')
        page.wait_for_function('() => !!document.fullscreenElement')
        shows('', f'{address}: no thumb before a mark')
        page.keyboard.press('d')
        shows('👎', f'{address}: Down on the picture')
        page.keyboard.press('u')
        shows('👍', f'{address}: Up on the picture')
        away, home = ('ArrowRight', 'ArrowLeft') if page.locator('dialog.viewer[open] .nav.next').is_enabled() else ('ArrowLeft', 'ArrowRight')
        page.keyboard.press(away)
        page.wait_for_function(f"() => !location.hash.includes('/{name}')")
        page.keyboard.press(home)
        shows('👍', f'{address}: still there after a step away and back')
        page.keyboard.press('f')
        page.wait_for_function('() => !document.fullscreenElement')
        shows('', f'{address}: only in full screen')
        page.keyboard.press('f')
        page.wait_for_function('() => !!document.fullscreenElement')
        page.keyboard.press('1')
        page.wait_for_selector('dialog[open] .canvas.actual')
        scrolled = page.evaluate("""() => { const c = document.querySelector('dialog[open] .canvas');   // the fake pictures are small: make this one scroll
          c.querySelector('img').style.width = '3000px'; c.scrollTo(400, 300); return c.scrollLeft > 0 && c.scrollTop > 0; }""")
        assert scrolled, (address, 'the picture does not scroll at 1 : 1')
        shows('👍', f'{address}: Up in the visible corner at 1 : 1')
        page.evaluate("() => { document.querySelector('dialog[open] .canvas img').style.width = ''; }")
        page.keyboard.press('1')
        page.keyboard.press('u')
        shows('', f'{address}: the same thumb again takes it off')
        page.keyboard.press('f')
        page.wait_for_function('() => !document.fullscreenElement')
        wait_until(lambda: not item(page, B2, name).get('draft'), 'the mark to be taken back')
    watch.assert_clean('the thumb in full screen')


def test_star_on_the_style_page_takes_an_example_out_and_leaves_the_up(page, watch):   # 22 Dec 2026
    name = 'paper-lanterns-1'
    assert post_mark(page, B2, name, 'keep') == 200
    try:
        assert item(page, B2, name)['kept']
        go(page, '/styles/paper-lanterns', wait='#style-paper-lanterns .star-btn[aria-pressed=true]')
        n = page.locator('#style-paper-lanterns .star-btn[aria-pressed=true]').count()
        page.locator(f'#style-paper-lanterns .ex-fig:has(img[src*="{name}."]) .star-btn[aria-pressed=true]').click()
        wait_until(lambda: not item(page, B2, name).get('kept'), 'the star to take it out')
        wait_until(lambda: page.locator('#style-paper-lanterns .star-btn[aria-pressed=true]').count() == n - 1, 'one star less')
        assert [r for r in ratings_rows() if r['name'] == name][-1]['rating'] == 'keep', 'the Up must stay'
        assert post_mark(page, B2, name, 'keep', 'a why typed later') == 200
        assert not item(page, B2, name).get('kept'), 'a why must not bring it back'
        watch.assert_clean('star on the style page')
    finally:
        post_mark(page, B2, name, None)


def test_leave_a_note(page, watch):
    go(page, f'/b/{B1}/quiet-meadow-4')
    page.wait_for_selector('dialog[open]')
    page.click('dialog.viewer .actions .more-btn')
    page.click('dialog.viewer .more-list button:has-text("Note for Claude")')
    page.fill('dialog.note-dialog textarea', 'e2e check: a note about this image')
    page.click('dialog.note-dialog button:has-text("Leave the note")')
    wait_until(lambda: any('e2e check' in n['text'] for n in soft_api(page, 'notes').get('notes', [])), 'the note to be saved')
    box = page.locator('dialog.viewer .note-box')
    wait_until(lambda: box.is_visible() and 'Waiting for Claude' in box.inner_text(), 'the note to show under the image')
    watch.assert_clean('note')


def test_note_and_answer_show_on_the_image(page, watch):   # 29 Dec 2026
    """Claude's answer shows under the image where the note was left, in both large views; an image without a note
    shows nothing there; the note dialog no longer tells Marc to say a phrase."""
    import json
    f = BASE / 'claude-notes.json'
    old = f.read_text(encoding='utf-8') if f.exists() else None
    try:
        f.write_text(json.dumps({'notes': [{'id': 'e2e-answered', 'created': '2026-12-29 10:00', 'status': 'done',
            'text': 'e2e: too pink', 'style': '', 'batch': B1, 'name': 'quiet-meadow-3',
            'answer': 'e2e: softened the palette', 'answered': '2026-12-29 11:00'}]}), encoding='utf-8')
        go(page, f'/b/{B1}/quiet-meadow-3')
        page.wait_for_selector('dialog.viewer .note-box:not([hidden])')
        assert 'e2e: softened the palette' in page.inner_text('dialog.viewer .note-box')
        go(page, f'/b/{B1}/quiet-meadow-4')
        page.wait_for_selector('dialog.viewer')
        wait_until(lambda: page.locator('dialog.viewer .note-box').count() == 1, 'the box to exist')
        assert not page.is_visible('dialog.viewer .note-box'), 'an image with no note shows nothing'
        page.click('dialog.viewer .actions .more-btn')
        page.click('dialog.viewer .more-list button:has-text("Note for Claude")')
        assert 'process my app notes' not in page.inner_text('dialog.note-dialog')
        watch.assert_clean('note answer')
    finally:
        if old is None:
            f.unlink(missing_ok=True)
        else:
            f.write_text(old, encoding='utf-8')


def test_character_counter_and_cut_paste(page, watch):
    """Limited text boxes show "n / max" past 60 %, amber from 90 %, and say when a paste did not fit (27 Nov 2026)."""
    open_note(page)
    box = 'dialog.note-dialog textarea'
    page.fill(box, 'a' * 100)
    assert not page.is_visible('dialog.note-dialog .char-count'), 'counter shows too early'
    page.fill(box, 'a' * 700)
    count = page.locator('dialog.note-dialog .char-count')
    wait_until(lambda: count.is_visible() and count.inner_text() == '700 / 1000', 'the counter at 700 / 1000')
    assert 'near' not in (count.get_attribute('class') or '')
    page.fill(box, 'a' * 950)
    wait_until(lambda: 'near' in (count.get_attribute('class') or ''), 'the counter to turn amber')
    page.fill(box, 'a' * 700)
    page.eval_on_selector(box, """el => { const dt = new DataTransfer(); dt.setData('text/plain', 'b'.repeat(400));
        el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true })); }""")
    wait_until(lambda: "100 didn't fit" in count.inner_text(), 'the cut-paste message')
    watch.assert_clean('character counter')


def test_flicking_the_large_view_asks_only_for_the_image_it_stops_on(page, watch):   # 19 Dec 2026
    """Next seemed dead while "More like this" and "How it got here" were measured for every image passed. Now both
    wait until the image stays a moment, so flicking through asks only for the last one; the picture's zoom click is
    an action in the usage log, not a dead click; and an unreachable server reads in plain words."""
    items = api(page, f'batch/{B2}')['items']
    assert len(items) >= 4, len(items)
    for address in (f'/gallery/{B2}/{items[0]["name"]}', f'/b/{B2}/{items[0]["name"]}'):
        go(page, address, wait='dialog.viewer[open] .canvas img')
        page.reload()   # the lists are kept while the page is open: start each view with none
        page.wait_for_selector('dialog.viewer[open] section.lineage:not([hidden])')
        asked = []
        def seen(r, asked=asked):
            if '/api/similar/' in r.url or '/api/history/' in r.url:
                asked.append(r.url)
        page.on('request', seen)
        for _ in range(3):
            page.keyboard.press('ArrowRight')
            page.wait_for_timeout(100)
        page.wait_for_selector('dialog.viewer[open] section.lineage:not([hidden])')
        page.wait_for_timeout(300)
        page.remove_listener('request', seen)
        names = {u.rsplit('/', 1)[-1] for u in asked}
        assert names <= {items[3]['name'], 'same'} and names, (address, sorted(names))
        assert page.get_attribute('dialog.viewer[open] .canvas', 'data-ux') == 'Zoom picture', address
    msg = page.evaluate("""async () => { const { api } = await import('/js/api.js'); const f = window.fetch;
      window.fetch = () => Promise.reject(new TypeError('Failed to fetch'));
      try { await api('job'); return 'no error'; } catch (e) { return e.message; } finally { window.fetch = f; } }""")
    assert 'Failed to fetch' not in msg and "isn't answering" in msg, msg
    watch.assert_clean('flicking the large view')


def test_how_it_got_here(page, watch):
    go(page, f'/b/{B3}/tin-harbour-1')
    page.wait_for_selector('dialog[open] section.lineage')
    text = page.inner_text('dialog[open] section.lineage')
    assert 'How it got here' in text and '1 step' in text, text
    assert_no_bad_text(page, 'history')
    for address in (f'/b/{B3}/tin-harbour-1', f'/gallery/{B3}/tin-harbour-1'):   # 23 Dec 2026: "More like this" comes after it
        go(page, address, wait='dialog[open] section.lineage:not([hidden])')
        order = page.eval_on_selector_all('dialog[open] .panel > section', "els => els.map((e) => e.className).filter((c) => c === 'lineage' || c === 'similar')")
        assert order == ['lineage', 'similar'], (address, order)
        page.wait_for_selector('dialog[open] .lineage-style:not([hidden]) .lineage-head strong')
        wide = page.evaluate("""() => { const p = document.querySelector('dialog[open] .panel');
          p.querySelector('.lineage-style .lineage-head strong').textContent = 'The style · ' + 'A long style name + '.repeat(6);
          return p.scrollWidth - p.clientWidth; }""")
        assert wide <= 0, (address, wide, 'a long style name widens the panel')
    watch.assert_clean('history')


def test_names_in_the_large_view_open_their_page(page, watch):   # 23 Dec 2026
    """Every style and batch name in the panel of both large views is a link; the rest of a "How it got here" row still
    opens that version; a style that is gone stays plain text."""
    me = item(page, B2, 'paper-lanterns-1')
    old = item(page, B1, 'quiet-meadow-1')
    step = lambda im, batch, **more: {**im, 'batch': batch, 'date': '2026-01-01', **more}   # noqa: E731
    steps = [step(old, B1, kind='batch'), step(old, B1, kind='batch', style='gone-style', missing=True, file='x.png', name='x'),
             step(me, B2, kind='remix', asked='warmer light')]
    names = {k: v['name'] for k, v in api(page, 'styles')['styles'].items()}
    story = {**api(page, f"styles/history/{me['style']}"), 'events': [{'at': '2026-01-01 08:00', 'kind': 'merge', 'id': 'a', 'title': '', 'detail': '',
             'undone': False, 'of': f"{names[old['style']]} + A style long gone"}]}
    page.route('**/api/history/**', lambda r: r.fulfill(json={'steps': steps}))
    page.route(f"**/api/styles/history/{me['style']}", lambda r: r.fulfill(json=story))
    taste, other = f"#/styles/{me['style']}", f"#/styles/{old['style']}"
    for address in (f'/b/{B2}/paper-lanterns-1', f'/gallery/{B2}/paper-lanterns-1'):
        def open_it(address=address):
            page.goto('about:blank')
            go(page, address, wait='dialog.viewer[open] .lineage-style:not([hidden]) .lineage-events')
            page.wait_for_selector('dialog.viewer[open] .lineage-list')
        for spot, lands in (('.panel-head h2 a', taste), ('.details dd a.name-link', taste), ('.lineage-style .lineage-head strong a', taste),
                            ('.lineage-events a', other), ('.lineage-how a', other), ('.lineage-list li:first-child .muted a', f'#/b/{B1}')):
            open_it()
            link = page.locator(f'dialog.viewer[open] {spot}').first
            assert link.get_attribute('href') == lands, (address, spot, link.get_attribute('href'))
            link.click()
            page.wait_for_function("(h) => location.hash === h && !document.querySelector('dialog[open]')", arg=lands)
        open_it()
        rows = page.locator('dialog.viewer[open] .lineage-list li')
        assert rows.nth(1).locator('a').count() == 0 and 'gone-style' in rows.nth(1).inner_text(), rows.nth(1).inner_text()
        assert 'A style long gone' in page.inner_text('dialog.viewer[open] .lineage-events') and page.locator('dialog.viewer[open] .lineage-events a').count() == 1
        assert_no_bad_text(page, 'names as links')
        rows.first.locator('img').click()   # the row itself, not a name in it
        page.wait_for_function("(n) => document.querySelector('dialog.glarge[open] .canvas img')?.src.includes(n)", arg=f'/{B1}/')
        open_it()
        rows.first.locator('.lineage-open').focus()   # and from the keyboard
        page.keyboard.press('Enter')
        page.wait_for_function("(n) => document.querySelector('dialog.glarge[open] .canvas img')?.src.includes(n)", arg=f'/{B1}/')
    page.unroute('**/api/history/**')
    # Marked: the line under the thumbs names the style too.
    assert post_mark(page, B2, 'paper-lanterns-1', 'no') == 200
    for address in (f'/b/{B2}/paper-lanterns-1', f'/gallery/{B2}/paper-lanterns-1'):
        page.goto('about:blank')
        go(page, address, wait='dialog.viewer[open] .status a')
        assert page.get_attribute('dialog.viewer[open] .status a', 'href') == taste, address
    assert post_mark(page, B2, 'paper-lanterns-1', None) == 200
    watch.assert_clean('names as links')


# ---------------------------------------------------------------- popups

def open_note(page):
    go(page, f'/b/{B1}/quiet-meadow-4')
    page.wait_for_selector('dialog[open]')
    page.click('dialog.viewer .actions .more-btn')
    page.click('dialog.viewer .more-list button:has-text("Note for Claude")')
    page.wait_for_selector('dialog.note-dialog[open]')


def test_popup_closes_with_its_cross(page, watch):
    open_note(page)
    page.click('dialog.note-dialog .dlg-x')
    assert not page.locator('dialog.note-dialog[open]').count()


def test_popup_closes_with_esc(page, watch):
    open_note(page)
    page.keyboard.press('Escape')
    assert not page.locator('dialog.note-dialog[open]').count()


def test_popup_closes_with_a_click_outside(page, watch):
    open_note(page)
    page.mouse.click(5, 5)
    assert not page.locator('dialog.note-dialog[open]').count()


def test_popup_stays_open_when_text_was_typed(page, watch):
    open_note(page)
    page.fill('dialog.note-dialog textarea', 'half a thought')
    page.mouse.click(5, 5)
    assert page.locator('dialog.note-dialog[open]').count() == 1
    assert 'Kept open' in page.inner_text('#toasts')
    page.click('dialog.note-dialog .dlg-x')   # on purpose
    assert not page.locator('dialog.note-dialog[open]').count()
    watch.assert_clean('popups')


# ---------------------------------------------------------------- runs (all dry runs)

def test_new_run_batch_queues_a_dry_run(page, watch):
    go(page, '/new?mode=batch')
    page.click('button.style-chip:has-text("Quiet meadow")')
    page.click('button.start:not([disabled])')
    wait_until(lambda: any('Quiet meadow' in t for t in queued_titles(page)), 'the run to be queued')
    watch.assert_clean('new run (batch)')
    quiet(page)


def test_new_run_experimental_switch_is_above_the_styles(page, watch):
    # Marc missed it under a long list of style chips (15 Dec 2026): it must come first and be in view.
    page.set_viewport_size({'width': 1280, 'height': 665})
    go(page, '/new?mode=batch')
    switch = page.locator('label.nr-exp input[role="switch"]')
    assert switch.is_visible() and switch.bounding_box()['y'] < 665, 'Experimental switch not in view without scrolling'
    assert switch.bounding_box()['y'] < page.locator('.style-picker').bounding_box()['y'], 'Experimental switch is below the styles'
    switch.click()
    page.wait_for_selector('label.nr-exp.on')
    # One switch look everywhere (15 Dec 2026): on is the shared blue, the same as the style switches.
    track = page.evaluate("() => getComputedStyle(document.querySelector('label.nr-exp input[role=switch]')).backgroundColor")
    assert track == 'rgb(61, 127, 209)', f'Experimental switch on colour is {track}, not the shared blue'
    page.locator('label.nr-exp input[role="switch"]').click()
    page.wait_for_selector('label.nr-exp:not(.on)')
    watch.assert_clean('experimental switch')


def test_new_run_has_no_one_image_left(page, watch):
    # One image was removed (21 Dec 2026): a form saved with mode "one" still opens the batch form, and no link offers it.
    page.add_init_script("sessionStorage.setItem('taste-newrun', JSON.stringify({mode: 'one', one: {style: 'quiet-meadow', subject: 'x'}}));")
    go(page, '/new?mode=one')
    page.wait_for_selector('button.style-chip')
    assert page.locator('text=One image').count() == 0
    assert page.locator('select[aria-label="Style"]').count() == 0
    assert_no_bad_text(page, 'new run after one image')
    go(page, '/styles/quiet-meadow')
    page.wait_for_selector('.sp-actions a[href*="mode=batch"]')
    assert page.locator('a[href*="mode=one"]').count() == 0
    watch.assert_clean('no one image')


def test_new_run_with_two_models_queues_one_batch_each(page, watch):
    page.add_init_script("localStorage.setItem('taste-model', 'codex'); localStorage.setItem('taste-models-more', JSON.stringify(['klein']));")
    go(page, '/new?mode=batch')
    page.click('button.style-chip:has-text("Tin harbour")')
    assert 'Made with 2 models' in page.inner_text('#view'), page.inner_text('#view')[-600:]
    page.click('button.start:not([disabled])')
    wait_until(lambda: sum('Tin harbour' in t for t in queued_titles(page)) >= 2, 'one run per model')
    watch.assert_clean('two models')
    quiet(page)


def test_remix_queues_a_dry_run(page, watch):
    go(page, f'/b/{B1}/quiet-meadow-4')
    page.wait_for_selector('dialog[open]')
    page.keyboard.press('r')
    page.wait_for_selector('dialog:not(.viewer)[open] button.make')
    # A skipped button must leave nothing behind (it once printed "false" / "null" next to Make).
    foot = page.inner_text('dialog:not(.viewer)[open] footer')
    assert 'false' not in foot and 'null' not in foot, foot
    page.click('dialog:not(.viewer)[open] [data-focus="row-change"]')
    page.click('dialog:not(.viewer)[open] button.rx-chip:has-text("Scene")')
    page.click('dialog:not(.viewer)[open] button.make')
    wait_until(lambda: any(queued_titles(page)), 'the remix to be queued')
    watch.assert_clean('remix')
    quiet(page)


def test_redo_fix_the_body(page, watch):
    """Redo, fix the body (27 Nov 2026): only on a turned-down image; one click queues the same prompt again."""
    go(page, f'/b/{B1}/quiet-meadow-1')   # thumbs up: no Redo
    page.wait_for_selector('dialog[open]')
    assert page.locator('dialog.viewer .actions button:has-text("Redo, fix the body")').count() == 0
    go(page, f'/b/{B1}/quiet-meadow-2')   # saved thumbs down, why "too busy"
    page.wait_for_selector('dialog[open]')
    page.click('dialog.viewer .actions button:has-text("Redo, fix the body")')
    wait_until(lambda: any('Redo of quiet-meadow-2' in t for t in queued_titles(page)), 'the redo to be queued')
    watch.assert_clean('redo')
    quiet(page)
    # The Gallery large view has it too (21 Dec 2026: it was missing there).
    redo = 'dialog.glarge .actions button:has-text("Redo, fix the body")'
    go(page, f'/gallery/{B1}/quiet-meadow-1', wait='dialog[open]')
    assert page.locator(redo).count() == 0
    go(page, f'/gallery/{B1}/quiet-meadow-2', wait='dialog[open]')
    redos = lambda: sum('Redo of quiet-meadow-2' in t for t in queued_titles(page))
    before = redos()
    page.click(redo)
    wait_until(lambda: redos() > before, 'the Gallery redo to be queued')
    watch.assert_clean('gallery redo')
    quiet(page)


def test_subjects_written_ahead_while_a_run_draws(page, watch):
    """Subject writer (28 Nov 2026): a queued New batch gets its subjects while another run is drawing."""
    go(page, '/')   # before the runs start: on a busy laptop the page took longer to load than all of them (23 Dec 2026)
    for i in range(3):   # the first is long (24 images): three short dry runs could all end before Pause on a busy laptop (21 Dec 2026)
        status, body = post(page, 'run', {'kind': 'batch', 'styles': ['quiet-meadow'], 'n': 4 if i else 24, 'ratio': 'mixed', 'model': 'codex', 'name': f'ahead-{i}'})
        assert status == 200, body
    def ready():
        j = api(page, 'job')
        return j.get('running') and any(q.get('subjects_state') == 'ready' for q in j['queue'])
    wait_until(ready, 'a queued batch with its subjects ready while a run draws', timeout=40)
    # Pause at once so the queue holds still: dry runs finish in seconds (the Pause button has its own test, below).
    post(page, 'pause', {})
    wait_until(lambda: (api(page, 'job').get('hold') or {}).get('paused'), 'the queue to wait (paused)', timeout=60)
    page.click('.now-next button[data-key="nn-log"]')
    page.wait_for_selector('dialog[open] .queue li:has-text("subjects ready")', timeout=10000)
    watch.assert_clean('subjects ahead')
    quiet(page)


def test_usage_limit_while_writing_subjects_holds_the_queue(page, watch):
    """17 Dec 2026: Codex at its limit while writing subjects left 8 empty batches and a garbled message.
    Now the run goes back to the top of the queue, the queue waits with a readable reason, the rest stay queued."""
    quiet(page)
    for name, hint in (('limit-a', 'e2e usage limit'), ('limit-b', '')):
        status, body = post(page, 'run', {'kind': 'batch', 'styles': ['quiet-meadow'], 'n': 2, 'ratio': 'mixed', 'model': 'codex',
                                          'name': name, 'hints': {'quiet-meadow': hint}})
        assert status == 200, body
    hold = wait_until(lambda: (api(page, 'job').get('hold') or {}).get('reason', '').startswith('Codex hit its usage limit')
                      and api(page, 'job')['hold'], 'the queue to wait for the usage limit', timeout=60)
    assert '�' not in hold['reason'] and 'try again at 9:45 PM' in hold['reason'], hold['reason']
    recent = api(page, 'job').get('recent') or []
    assert all('�' not in (r.get('error') or '') for r in recent)
    assert all('Upgrade to Pro' not in (r.get('error') or '') and 'http' not in (r.get('error') or '') for r in recent), recent   # 19 Dec 2026: plain words
    assert [q['title'] for q in api(page, 'job')['queue']] == ['limit-a', 'limit-b']
    go(page, '/')
    page.click('.now-next button[data-key="nn-log"]')
    page.wait_for_selector('dialog[open] .queue p:has-text("Codex hit its usage limit")')
    watch.assert_clean('usage limit hold')
    quiet(page)


def test_pause_resume_and_stop(page, watch):
    for i in range(5):
        status, body = post(page, 'run', {'kind': 'batch', 'styles': ['quiet-meadow'], 'n': 4, 'ratio': 'mixed', 'model': 'codex', 'name': f'pause-{i}'})
        assert status == 200, body
    go(page, '/')
    wait_until(lambda: api(page, 'job').get('running') and len(api(page, 'job')['queue']) >= 1, 'a run going with others waiting')
    page.click('.now-next button[data-key="nn-log"]')   # the Log popup holds Pause, Stop and the queue
    page.click('dialog[open] button:text-is("Pause")')
    wait_until(lambda: (api(page, 'job').get('hold') or {}).get('paused'), 'the queue to wait (paused)', timeout=60)
    assert len(api(page, 'job')['queue']) >= 1
    page.click('dialog[open] button:text-is("Resume")')
    wait_until(lambda: not api(page, 'job').get('hold'), 'Resume to lift the hold')
    wait_until(lambda: api(page, 'job').get('running'), 'the queue to go on')
    page.click('dialog[open] button:text-is("Stop")')   # confirm() is accepted by the watch fixture
    wait_until(lambda: not api(page, 'job').get('running') or api(page, 'job').get('stopped'), 'Stop to end the run')
    watch.assert_clean('pause')
    quiet(page)


def test_usage_log_records_actions(page, watch):
    """Usage log for UX research (15 Dec 2026): pages, clicks, keys and popups land in generated/ux/events-*.jsonl."""
    import json
    from conftest import COPY
    go(page, f'/b/{B1}/quiet-meadow-4')
    page.wait_for_selector('dialog.viewer[open]')
    page.keyboard.press('c')                                   # Note for Claude, by key
    page.wait_for_selector('dialog.note-dialog[open]')
    page.keyboard.press('Escape')                              # closed without leaving a note
    page.wait_for_selector('dialog.note-dialog', state='hidden')
    page.keyboard.press('Escape')                              # leave the large view
    page.click('header a[data-nav="gallery"]')

    def events():
        out = []
        for f in (COPY / 'generated' / 'ux').glob('events-*.jsonl'):
            out += [json.loads(line) for line in f.read_text(encoding='utf-8').splitlines() if line.strip()]
        return out

    def seen():
        ev = events()
        has = lambda kind, **kv: any(e['ev'] == kind and all(e.get(k) == v for k, v in kv.items()) for e in ev)
        return (has('session') and has('key', key='C') and has('open', dialog='note-dialog')
                and has('close', dialog='note-dialog', by='Esc') and has('click', label='Gallery', key=False)
                and has('view', page='gallery', **{'from': 'b'}))
    wait_until(seen, 'the usage log to record the session, key C, the note popup opened and closed by Esc, and the Gallery click', timeout=20)
    assert all('sid' in e and 't' in e for e in events())
    watch.assert_clean('usage log')
    # The report (scripts/ux_report.py) reads that log and writes its page next to it.
    import subprocess, sys
    log = COPY / 'generated' / 'ux'
    r = subprocess.run([sys.executable, '-I', str(COPY / 'scripts' / 'ux_report.py'), '--dir', str(log), '--json'],
                       capture_output=True, text=True, encoding='utf-8', timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    report = json.loads(r.stdout)
    assert report['summary']['sessions'] >= 1 and isinstance(report['findings'], list)
    assert 'How the taste app is used' in (log / 'report.html').read_text(encoding='utf-8')


# ---------------------------------------------------------------- new style from images

def test_new_style_takes_up_to_8_images(page, watch, tmp_path):
    """Up to 8 references (4 until 17 Dec 2026): the 9th is refused in the page and by the server."""
    from PIL import Image
    files = []
    for i in range(9):
        p = tmp_path / f'ref-{i}.png'
        Image.new('RGB', (64, 48), (30 * i, 90, 200 - 20 * i)).save(p)
        files.append(str(p))
    go(page, '/styles')
    page.click('button:has-text("New style from images")')
    page.wait_for_selector('dialog[open] .drop-zone')
    assert '1 to 8' in page.inner_text('dialog[open] .drop-zone')
    page.set_input_files('dialog[open] .drop-zone input[type=file]', files)
    wait_until(lambda: page.locator('dialog[open] .ref-tile').count() == 8, '8 reference tiles')
    assert page.locator('dialog[open] .drop-add').count() == 0   # full: no "+ Add another"
    assert '8 images at most' in page.inner_text('body')
    status, text = post(page, 'style/new/propose', {'images': ['data:image/png;base64,iVBORw0KGgo='] * 9})
    assert status == 400 and '8 images at most' in str(text)
    page.keyboard.press('Escape')
    watch.assert_clean('new style, 8 images')


def test_new_style_palette_grows_when_the_notes_ask(page, watch):
    """More colours (19 Dec 2026): a note asking for more colours than usual gets a palette of up to 12 measured
    colours; without it the palette stays at 7 at most (the dry run stands in for Codex reading the note)."""
    import base64, colorsys, io
    from PIL import Image
    imgs = []
    for i in range(4):
        im = Image.new('RGB', (64, 64))
        for x in range(64):
            for y in range(64):
                r, g, b = colorsys.hsv_to_rgb(((x // 8) * 8 + y // 16 + i * 3) / 70 % 1, 0.4 + (y % 16) / 30, 0.5 + (x % 8) / 16)
                im.putpixel((x, y), (int(r * 255), int(g * 255), int(b * 255)))
        buf = io.BytesIO()
        im.save(buf, 'PNG')
        imgs.append('data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode())
    go(page, '/styles')
    status, plain = post(page, 'style/new/propose', {'images': imgs, 'notes': 'the dusk light'})
    assert status == 200 and plain['measured'], plain
    assert 3 <= len(plain['style']['palette']) <= 7
    status, more = post(page, 'style/new/propose', {'images': imgs, 'notes': 'I need more colours than usual in the palette'})
    assert status == 200 and more['measured'], more
    assert 8 <= len(more['style']['palette']) <= 12, more['style']['palette']
    watch.assert_clean('new style, more colours')


def test_daily_image_limit_says_so(page, watch):
    """27 Dec 2026: Codex's daily image limit is named on Batches and on the batch, and the run starts again at the
    reset time in the error (it was guessed as an hour later)."""
    import json
    import shutil
    reset = int(time.time()) + 5 * 3600
    folder = BASE / '2026-01-07-limit-images'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'run.json').write_text(json.dumps({'kind': 'batch', 'title': folder.name, 'styles': ['quiet-meadow'], 'n': 2,
                                                 'ratio': 'mixed', 'started': time.strftime('%Y-%m-%d %H:%M'), 'by': 'web app'}), encoding='utf-8')
    (folder / 'subjects.json').write_text(json.dumps({'quiet-meadow': ['a lake at dawn', 'a field of rye']}), encoding='utf-8')
    (folder / 'quiet-meadow-1.codex.log').write_text(
        r'image generation failed: http 429 Too Many Requests: Some("{\"error\":{\"type\":\"usage_limit_reached\",'
        r'\"message\":\"The usage limit has been reached\",\"resets_at\":%d,\"limit_window_minutes\":1440}}")' % reset, encoding='utf-8')
    try:
        go(page, '/')
        page.wait_for_selector('.finish-bar:has-text("daily image limit")')
        run = next(r for r in api(page, 'stopped')['runs'] if r['batch'] == folder.name)
        assert abs(run['auto_at'] - reset) <= 180, (run['auto_at'], reset)
        go(page, f'/batch/{folder.name}')
        page.wait_for_selector('.finish-bar:has-text("daily image limit")')
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    watch.assert_clean('daily image limit')


def test_auto_resume_after_limit(page, watch):
    """Auto-resume (19 Dec 2026): a run Codex's usage limit cut short says on Batches when it starts again, and
    queues again by itself once the time Codex gave has passed (no Resume all click)."""
    import json
    import os
    import shutil

    def stopped_run(name, written, reset):
        folder = BASE / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'run.json').write_text(json.dumps({'kind': 'batch', 'title': name, 'styles': ['quiet-meadow'], 'n': 2,
                                                     'ratio': 'mixed', 'started': time.strftime('%Y-%m-%d %H:%M', time.localtime(written)),
                                                     'by': 'web app'}), encoding='utf-8')
        (folder / 'subjects.json').write_text(json.dumps({'quiet-meadow': ['a lake at dawn', 'a field of rye']}), encoding='utf-8')
        log = folder / 'quiet-meadow-1.codex.log'
        log.write_text("ERROR: You've hit your usage limit. Upgrade to Pro or try again at "
                       + time.strftime('%I:%M %p', time.localtime(reset)) + '.\n', encoding='utf-8')
        os.utime(log, (written, written))
        return folder

    now = time.time()
    later = stopped_run('2026-01-05-limit-later', now, now + 3 * 3600)   # resets in 3 hours: waits, and says so
    try:
        go(page, '/')
        page.wait_for_selector('.finish-bar:has-text("again by itself at")')
        assert api(page, 'stopped')['runs'][0]['auto_at'] > now + 3 * 3600
        assert not any(q['batch'] == later.name for q in api(page, 'job')['queue'])
        due = stopped_run('2026-01-06-limit-passed', now - 2 * 3600, now - 3600)   # reset an hour ago: goes by itself
        try:
            wait_until(lambda: any(q['batch'] == due.name for q in api(page, 'job')['queue'])
                       or api(page, 'job').get('batch') == due.name, 'the stopped run to queue again by itself', timeout=60)
            time.sleep(16)   # one more tick of the auto-resumer: queued once, not again
            j = api(page, 'job')
            assert sum(q['batch'] == due.name for q in j['queue']) <= 1
            assert not any(q['batch'] == later.name for q in j['queue'])
        finally:
            quiet(page)
            shutil.rmtree(due, ignore_errors=True)
    finally:
        shutil.rmtree(later, ignore_errors=True)
    watch.assert_clean('auto-resume')
