"""The calmer Remix window (1 Jan 2027, UX review F-009): how close, how many and what changes in front, the rest in four folded rows
that say their value while folded, one open at a time; three levels that differ in what the model gets; one flat list of ideas."""
import importlib.util
import re
import sys

import pytest

from conftest import B1, COPY, go, post
from test_2_actions import queued_titles, quiet, wait_until

DLG = 'dialog.remix[open]'
ROWS = ('move', 'shape', 'words', 'model')
ASK = {'batch': B1, 'file': 'quiet-meadow-4.png'}


def open_remix(page):
    go(page, f'/b/{B1}/quiet-meadow-4')
    page.wait_for_selector('dialog[open]')
    page.keyboard.press('r')
    page.wait_for_selector(f'{DLG} button.make')
    page.wait_for_function("() => !/Reading the allowance/.test(document.querySelector('.rx-cost').innerText)")


def row(page, key):
    return page.locator(f'{DLG} [data-focus="row-{key}"]')


def pressed(page, key):
    return page.get_attribute(f'{DLG} [data-focus="{key}"]', 'aria-pressed') == 'true'


def value(page, key):
    return page.inner_text(f'{DLG} [data-focus="row-{key}"] .rx-fold-value')


def changes(page):
    """The line under the three choices that says what changes now."""
    return page.inner_text(f'{DLG} #rx-change-now')


def folded(page, key):
    """Fold the open row and read its value."""
    row(page, key).click()
    return value(page, key)


def test_remix_opens_calm(page, watch):
    open_remix(page)
    assert 'Model' in row(page, 'model').inner_text() and 'Made with' not in page.inner_text(DLG), 'a choice, not a finished image'
    assert page.locator(f'{DLG} .rx-body button').count() == 3 + 7 + 2 + 4, 'three levels, seven counts, two changes, four folded rows'
    assert page.locator(f'{DLG} [data-focus^="close-"]').all_inner_texts() == ['Close', 'Loose', 'Wild']
    assert pressed(page, 'close-close') and pressed(page, 'n-4')
    assert page.inner_text(f'{DLG} button.make') == 'Make 4 images'
    assert 'Scene and framing, in turn' in changes(page)
    page.wait_for_function("() => document.querySelector('dialog.remix [data-focus=row-shape] .rx-fold-value').innerText === 'Wide, same as the original'")
    assert 'None' in row(page, 'move').inner_text() and 'None' in row(page, 'words').inner_text()
    for key in ROWS:   # one open at a time; the focus stays on the row, or goes to the text field in Words
        row(page, key).click()
        assert [k for k in ROWS if row(page, k).get_attribute('aria-expanded') == 'true'] == [key]
        assert page.locator(f'{DLG} .rx-fold-body').count() == 1
        assert page.evaluate('document.activeElement.id || document.activeElement.dataset.focus') == ('rx-extra' if key == 'words' else f'row-{key}')
        assert [k for k in ROWS if not value(page, k)] == [key], 'only the open row leaves its value out'
    row(page, 'model').click()
    assert page.locator(f'{DLG} .rx-fold-body').count() == 0
    watch.assert_clean('the calm Remix')


def test_each_level_has_a_tooltip(page, watch):
    """Rest on Close, Loose or Wild: what the model works from, before picking. A click closes it, though it redraws the button."""
    open_remix(page)
    for key, text in (('close', 'small change'), ('loose', 'fresh version'), ('wild', 'bold turn')):
        page.hover(f'{DLG} [data-focus="close-{key}"]')
        page.wait_for_function("(t) => document.querySelector('#tooltip.on .tip-text')?.textContent.includes(t)", arg=text)
    page.click(f'{DLG} [data-focus="close-wild"]')
    page.wait_for_timeout(900)
    assert pressed(page, 'close-wild') and not page.locator('#tooltip.on').count(), 'quiet after the click'
    watch.assert_clean('level tooltips')


def test_scene_and_framing_combine(page, watch):
    open_remix(page)
    assert page.locator(f'{DLG} .rx-front [data-focus^="axis-"]').all_inner_texts() == ['Scene', 'Framing'], 'in view, nothing to open'
    page.click(f'{DLG} [data-focus="axis-composition"]')
    assert 'What changes: Framing.' in changes(page) and not page.locator(f'{DLG} [data-focus^="combo-"]').count()
    page.click(f'{DLG} [data-focus="axis-subject"]')
    page.click(f'{DLG} [data-focus="combo-together"]')
    assert 'Scene and framing, together' in changes(page)
    page.click(f'{DLG} button.make')
    wait_until(lambda: any('scene, framing' in t for t in queued_titles(page)), 'the remix to be named in the words of the window')
    watch.assert_clean('scene and framing')
    quiet(page)


def test_shape_is_a_row_and_goes_with_the_remix(page, watch):
    """Shape (1 Jan 2027): folded it says what you get; a pick alone changes only the shape, and the request carries it."""
    open_remix(page)
    row(page, 'shape').click()
    page.wait_for_selector(f'{DLG} [data-focus="shape-same"]:has-text("(wide)")')
    assert page.locator(f'{DLG} .rx-fold-body .rx-chip').all_inner_texts() == ['Same as the original (wide)', 'Wide', 'Teams', 'Portrait', 'Square']
    assert pressed(page, 'shape-same')
    page.click(f'{DLG} [data-focus="shape-teams"]')
    assert '1920 × 1080' in page.inner_text(f'{DLG} .rx-fold-body')
    page.click(f'{DLG} [data-focus="shape-portrait"]')
    assert folded(page, 'shape') == 'Portrait' and 'Only the shape' in changes(page)
    with page.expect_request(lambda r: r.url.endswith('/api/remix')) as sent:
        page.click(f'{DLG} button.make')
    assert sent.value.post_data_json['shape'] == 'portrait'
    wait_until(lambda: any('Portrait shape' in t for t in queued_titles(page)), 'the remix to be named by its shape')
    watch.assert_clean('shape')
    quiet(page)


def test_same_as_the_original_says_which_shape(page, watch, monkeypatch):
    """You need not remember the original's shape (2 Jan 2027): the row, the button and the line under it name it, and it is the
    shape the server asks for. Sizes near the limits too, and a Teams image, which only its prompt tells from a wide one."""
    from PIL import Image
    from conftest import BASE
    app = script(monkeypatch, 'app')
    folder = BASE / '2026-01-08-shapes'
    folder.mkdir(exist_ok=True)
    sizes = {'wide': (1600, 900), 'photo': (1200, 900), 'square': (1000, 1000), 'nearly': (1200, 1000), 'portrait': (800, 1000), 'tall': (900, 1600)}
    try:
        for name, size in sizes.items():
            Image.new('RGB', size, 'teal').save(folder / f'{name}.png')
        go(page, f'/b/{B1}')
        for name, prompt in [*((n, '') for n in sizes), ('wide', app.RATIOS['teams'] + ' A room.')]:
            own = 'teams' if prompt else app.image_shape(folder / f'{name}.png')
            page.evaluate("async (s) => (await import('/js/remix.js')).openRemix(s)", {'batch': folder.name, 'file': f'{name}.png', 'label': name, 'prompt': prompt or 'A boat.'})
            page.wait_for_function("(t) => document.querySelector('dialog.remix[open] [data-focus=row-shape] .rx-fold-value')?.innerText === t",
                                   arg=f'{own.capitalize()}, same as the original')
            row(page, 'shape').click()
            said = page.inner_text(f'{DLG} .rx-fold-body')
            assert f"Same as the original ({'Teams' if own == 'teams' else own})" in said, said
            assert {'wide': '16:9', 'teams': '1920 × 1080', 'portrait': '4:5', 'square': '1:1'}[own] in said, said
            page.keyboard.press('Escape')
            page.wait_for_selector(DLG, state='detached')
    finally:
        import shutil
        shutil.rmtree(folder, ignore_errors=True)
    watch.assert_clean('the original shape by name')


def test_every_job_carries_its_shape(monkeypatch):
    """FLUX and the laptop models take a size, so each job names its shape: the picture's own, or the one picked."""
    from PIL import Image
    from conftest import BASE
    app = script(monkeypatch, 'app')
    src = app.source_image(B1, ASK['file'])
    def one(src, **more):
        return app.remix_plan({**ASK, 'n': 1, **more}, src)[0][0]
    for close in ('close', 'loose', 'wild'):
        for shape, line in app.RATIOS.items():
            job = one(src, close=close, shape=shape)
            assert job['ratio'] == shape and job['prompt'].startswith(line), job
            assert job['prompt'].count('16:9') + job['prompt'].count('4:5') + job['prompt'].count('1:1') == 1, 'one shape, not two'
    only = one(src, close='close', shape='square')
    assert only['name'] == '1-shape' and 'except for its shape' in only['prompt'] and 'Change' not in only['prompt']
    assert "the seed" not in app.seedless(only['prompt']), 'a later Loose remix leaves no word about a picture'
    edited = app.remix_plan({**ASK, 'n': 1, 'close': 'loose', 'shape': 'square', 'prompts': {'shape': 'Wide 16:9 desktop wallpaper. A boat.'}}, src)[0][0]
    assert edited['prompt'] == f'{app.RATIOS["square"]} A boat.'
    assert one(src, close='close')['ratio'] == 'wide'
    # A portrait stays a portrait on every model, and so does its redo or retry (they go by the prompt).
    folder = BASE / '2026-01-09-tall'
    folder.mkdir(exist_ok=True)
    Image.new('RGB', (160, 200), 'teal').save(folder / 'tall.png')
    try:
        tall = app.source_image(folder.name, 'tall.png')
        for close in ('close', 'loose', 'wild'):
            job = app.remix_plan({'n': 1, 'close': close, 'prompt': 'Wide 16:9 desktop wallpaper. Subject: a boat.'}, tall)[0][0]
            assert job['ratio'] == 'portrait' and job['prompt'].startswith('Portrait 4:5'), job
    finally:
        import shutil
        shutil.rmtree(folder, ignore_errors=True)
    assert [app.prompt_shape(x) for x in (*(f'{v} A boat.' for v in app.RATIOS.values()), 'Tall 9:16 phone wallpaper. A boat.', 'Square houses. A boat.')] \
        == [*app.RATIOS, 'portrait', '']


def test_ctrl_z_works_in_your_words(page, watch):
    """Typing redraws the window around the text field, never the field itself: a new one has nothing to undo (2 Jan 2027)."""
    open_remix(page)
    row(page, 'words').click()
    field = f'{DLG} #rx-extra'
    page.keyboard.type('a red boat')
    assert page.input_value(field) == 'a red boat'
    page.keyboard.press('Control+z')
    assert page.input_value(field) != 'a red boat', 'Ctrl + Z takes typing back'
    page.keyboard.press('Control+y')
    assert page.input_value(field) == 'a red boat', 'and Ctrl + Y brings it back'
    for _ in range(4):   # type in the middle: the cursor stays where it is
        page.keyboard.press('ArrowLeft')
    page.keyboard.type('sail')
    assert page.input_value(field) == 'a red sailboat'
    chip = page.locator(f'{DLG} .rx-idea').first
    idea = chip.inner_text()
    chip.click()
    assert page.input_value(field) == f'a red sailboat, {idea}' and pressed(page, f'idea-{idea}')
    assert page.evaluate('document.activeElement.dataset.focus') == f'idea-{idea}', 'the focus stays on the idea'
    page.focus(field)
    page.keyboard.press('Control+z')
    assert page.input_value(field) == 'a red sailboat' and not pressed(page, f'idea-{idea}'), 'an idea can be undone too'
    page.click(f'{DLG} [data-focus="n-2"]')   # a choice elsewhere in the window keeps the words and their undo
    page.focus(field)
    page.keyboard.press('Control+z')
    assert page.input_value(field) not in ('', 'a red sailboat')
    assert folded(page, 'words') == page.evaluate("() => document.querySelector('dialog.remix [data-focus=row-words] .rx-fold-value').innerText") != 'None'
    watch.assert_clean('undo in your words')


def test_ideas_are_one_flat_list(page, watch):
    open_remix(page)
    row(page, 'words').click()
    ideas, more = page.locator(f'{DLG} .rx-idea'), page.locator(f'{DLG} [data-focus="more-ideas"]')
    some = ideas.all_inner_texts()
    assert len(set(some)) == 12 and more.inner_text() == 'See more (92)'
    more.click()
    every = ideas.all_inner_texts()
    assert len(set(every)) == 92 and set(some) <= set(every)
    assert not {'muted colours', 'one accent colour', 'pastel', 'black and white', 'more contrast'} & set(every), 'no colour ideas'
    assert not page.locator(f'{DLG} .rx-gh, {DLG} .rx-card').count(), 'no categories'
    comma = next(x for x in every if ',' in x and x not in some)   # an idea with a comma in it works like the others
    chip = page.locator(f'{DLG} [data-focus="idea-{comma}"]')
    page.fill(f'{DLG} #rx-extra', 'a red boat')
    chip.click()
    assert page.input_value(f'{DLG} #rx-extra') == f'a red boat, {comma}' and pressed(page, f'idea-{comma}')
    more.click()
    assert ideas.all_inner_texts() == [*some, comma], 'the same few as before, and the one picked stays in sight'
    chip.click()
    assert page.input_value(f'{DLG} #rx-extra') == 'a red boat' and ideas.all_inner_texts() == some
    assert folded(page, 'words') == 'a red boat'
    watch.assert_clean('ideas')


def test_words_open_ready_to_type_and_show_once(page, watch):
    """Opening Words puts the cursor in the field; what is typed shows there only, and in the row once it is folded."""
    open_remix(page)
    times = f"document.querySelector('{DLG}').innerText.split('a red boat').length - 1"   # innerText leaves the field itself out
    row(page, 'words').click()
    page.keyboard.type('a red boat', delay=20)
    assert page.input_value(f'{DLG} #rx-extra') == 'a red boat'
    assert page.evaluate(times) == 0, 'not repeated while typing'
    assert folded(page, 'words') == 'a red boat' and page.evaluate(times) == 1, 'folded: once, in the row'
    row(page, 'words').focus()
    page.keyboard.press('Enter')   # by keyboard too, and the typing goes on at the end
    page.keyboard.type(' at sea', delay=20)
    assert page.input_value(f'{DLG} #rx-extra') == 'a red boat at sea'
    watch.assert_clean('words')


def test_three_levels_send_different_things(page):
    def plan(**more):
        status, r = post(page, 'remix/plan', {**ASK, **more})
        assert status == 200, r
        return r
    close, loose, wild = (plan(close=c, n=4) for c in ('close', 'loose', 'wild'))
    assert close['ref'] and not loose['ref'] and not wild['ref']
    assert [k['key'] for k in close['kinds']] == [k['key'] for k in loose['kinds']] == ['subject', 'composition']
    assert all('The reference is a starting point' in k['prompt'] for k in close['kinds'])
    for k in loose['kinds'] + wild['kinds']:
        assert 'The reference' not in k['prompt'] and 'of the seed' not in k['prompt'], k['prompt']
    # Wild: a different bold turn per image, and nothing that tells the model to keep everything else.
    assert len(wild['kinds']) == 4 == len({k['prompt'] for k in wild['kinds']})
    for k in wild['kinds']:
        assert k['prompt'].count('One bold turn') == 1 and 'Keep everything else' not in k['prompt'] and 'Keep the original' not in k['prompt'], k['prompt']
    # Edited prompts land on the same images: the plan's order of turns comes back with them.
    again = plan(close='wild', n=4, turns=wild['turns'])
    assert [k['key'] for k in again['kinds']] == [k['key'] for k in wild['kinds']]
    both = plan(close='wild', n=2, changes=['subject'], extra='more fog')
    assert all('Change the subject to: ' in k['prompt'] and 'more fog' in k['prompt'] for k in both['kinds']), both
    # An older request still works: Balanced is Close now. Z-Image takes no picture, so nothing mentions a reference.
    assert plan(close='balanced', n=4, extra='fog')['kinds'] == plan(close='close', n=4, extra='fog')['kinds']
    z = plan(close='close', n=2, extra='fog', model='zimage')
    assert not z['ref'] and 'The reference' not in z['kinds'][0]['prompt']


def test_a_wild_remix_of_a_wild_image_takes_one_turn(page):
    status, first = post(page, 'remix/plan', {**ASK, 'close': 'wild', 'n': 1})
    assert status == 200, first
    picture = {'batch': B1, 'file': 'quiet-meadow-4.png'}
    import shutil
    from conftest import BASE
    folder = BASE / '2026-01-09-wild'
    folder.mkdir(exist_ok=True)
    shutil.copy(BASE / B1 / picture['file'], folder / 'no-row.png')
    try:
        status, second = post(page, 'remix/plan', {'batch': folder.name, 'file': 'no-row.png', 'prompt': first['kinds'][0]['prompt'], 'close': 'wild', 'n': 1})
        assert status == 200 and second['kinds'][0]['prompt'].count('One bold turn') == 1, second
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test_wild_in_the_window_and_reviewed_prompts(page, watch):
    """Wild, Write the prompt myself: one box per bold turn, and Make queues them."""
    open_remix(page)
    page.click(f'{DLG} [data-focus="close-wild"]')
    page.click(f'{DLG} [data-focus="close-close"]')
    page.click(f'{DLG} [data-focus="n-2"]')
    assert 'One bold turn in each image' in changes(page)
    row(page, 'words').click()
    page.check(f'{DLG} #rx-own')
    assert folded(page, 'words') == 'you write the prompt'
    page.click(f'{DLG} button.make')
    page.wait_for_selector(f'{DLG} textarea[aria-label^="Prompt: "]')
    assert page.locator(f'{DLG} textarea[aria-label^="Prompt: "]').count() == 2
    foot = page.inner_text(f'{DLG} footer')
    assert 'false' not in foot and 'null' not in foot, foot
    page.click(f'{DLG} footer button:has-text("Back")')
    assert pressed(page, 'close-wild') and pressed(page, 'n-2') and value(page, 'words') == 'you write the prompt', 'Back shows the window as it was'
    page.keyboard.press('Control+Enter')
    page.wait_for_selector(f'{DLG} textarea[aria-label^="Prompt: "]')
    page.click(f'{DLG} button.make')
    wait_until(lambda: any('bold turns' in t for t in queued_titles(page)), 'the wild remix to be queued')
    watch.assert_clean('Wild, own prompts')
    quiet(page)


def test_several_levels_multiply_the_images(page, watch):
    """Close and Wild (1 Jan 2027): the count is made for each level, in one batch; no level picked makes nothing."""
    open_remix(page)
    make = page.locator(f'{DLG} button.make')
    page.click(f'{DLG} [data-focus="close-loose"]')
    assert make.inner_text() == 'Make 8 images'
    page.click(f'{DLG} [data-focus="close-loose"]')
    page.click(f'{DLG} [data-focus="close-wild"]')
    assert pressed(page, 'close-close') and pressed(page, 'close-wild') and not pressed(page, 'close-loose')
    assert 'How many images of each' in page.inner_text(f'{DLG} #rx-lbl-n')
    page.click(f'{DLG} [data-focus="n-2"]')
    assert make.inner_text() == 'Make 4 images'
    assert 'Scene and framing, in turn; a bold turn in Wild' in changes(page)
    page.click(f'{DLG} [data-focus="close-close"]')
    page.click(f'{DLG} [data-focus="close-wild"]')
    assert make.is_disabled() and 'Pick how close' in page.inner_text(f'{DLG} .rx-cost')
    page.click(f'{DLG} [data-focus="close-wild"]')
    page.click(f'{DLG} [data-focus="close-close"]')
    row(page, 'words').click()   # reviewed prompts: one box per kind, each with its level
    page.check(f'{DLG} #rx-own')
    make.click()
    page.wait_for_selector(f'{DLG} textarea[aria-label^="Prompt: wild:"]')
    heads = page.locator(f'{DLG} .prompt-head').all_inner_texts()
    assert sum(', close: Scene' in x for x in heads) == 1 == sum(', close: Framing' in x for x in heads), heads   # Wild has its bold turns
    assert len(heads) == 4 and sum(', close:' in x for x in heads) == 2 == sum(', wild:' in x for x in heads), heads
    assert make.inner_text() == 'Make 4 images'
    with page.expect_request(lambda r: r.url.endswith('/api/remix')) as sent:
        make.click()
    asked = sent.value.post_data_json
    assert asked['close'] == ['close', 'wild'] and asked['n'] == 2 and len(asked['prompts']) == 4, asked
    wait_until(lambda: any('close, wild' in t for t in queued_titles(page)), 'one remix with both levels to be queued')
    watch.assert_clean('several levels')
    quiet(page)


def test_several_levels_in_the_plan(monkeypatch):
    app = script(monkeypatch, 'app')
    src = app.source_image(B1, ASK['file'])
    jobs, kinds, meta = app.remix_plan({**ASK, 'close': ['wild', 'close'], 'n': 3}, src)
    assert [j['name'].split('-')[1] for j in jobs] == ['close'] * 3 + ['wild'] * 3 and len({j['name'] for j in jobs}) == 6
    assert all(j['ref'] for j in jobs[:3]) and not any(j['ref'] for j in jobs[3:]), 'only Close sends the picture'
    assert meta['close'] == ['close', 'wild'] and sum(k['images'] for k in kinds) == 6
    # An edited prompt lands on its own level's image only.
    key = next(k['key'] for k in kinds if k['level'] == 'wild')
    again, _, _ = app.remix_plan({**ASK, 'close': ['close', 'wild'], 'n': 3, 'turns': meta['turns'], 'prompts': {key: 'my own words'}}, src)
    assert [j['name'] for j in again if j['prompt'] == 'my own words'] == [next(j['name'] for j in jobs if j['name'].endswith(f"wild-{key.split(':')[1]}"))]
    spec = app.spec_remix({**ASK, 'close': ['close', 'wild'], 'n': 12})
    assert spec['n'] == 24 == len(spec['expected'])
    one, _, m = app.remix_plan({**ASK, 'close': ['loose'], 'n': 2}, src)
    assert m['close'] == 'loose' and one[0]['name'] == '1-subject', 'one level works as it always did'


@pytest.mark.parametrize('width,height', [(1440, 900), (768, 1024), (390, 844)])
def test_remix_fits(page, watch, width, height):
    """No sideways scroll with any row open, Make always in view, 44 px controls on a phone."""
    page.set_viewport_size({'width': width, 'height': height})
    open_remix(page)
    tops = page.locator(f'{DLG} .rx-front .rx-row').evaluate_all('(rows) => rows.map((e) => Math.round(e.getBoundingClientRect().top))')
    assert len(tops) == 3 and len(set(tops)) == (3 if width == 390 else 1), (tops, 'one line, stacked on a phone')
    page.click(f'{DLG} [data-focus="axis-subject"]')   # both picked: the extra choice shows too
    page.click(f'{DLG} [data-focus="axis-composition"]')
    for key in ROWS:
        row(page, key).click()
        for sel in (DLG, f'{DLG} article', f'{DLG} .rx-body'):
            assert page.evaluate("(s) => { const e = document.querySelector(s); return e.scrollWidth - e.clientWidth; }", sel) <= 0, (key, sel)
        box = page.locator(f'{DLG} button.make').bounding_box()
        assert box['y'] + box['height'] <= height, (key, 'Make is in view')
        if width == 390:
            small = page.evaluate("""(s) => [...document.querySelectorAll(s + ' button, ' + s + ' label.nr-check')].map((e) => [e.textContent, e.getBoundingClientRect().height])
              .filter(([, h]) => h < 43.9)""", DLG)
            assert not small, (key, small)
    watch.assert_clean(f'Remix at {width}')


def script(monkeypatch, name):
    monkeypatch.syspath_prepend(str(COPY / 'scripts'))
    monkeypatch.setattr('sys.argv', [f'{name}.py'])
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(f'{name}_calm_remix', COPY / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_a_wild_prompt_reads_well_elsewhere(page, monkeypatch):
    """Copy for Midjourney says the turn without talking to the model; the gallery finds the new scene."""
    status, r = post(page, 'remix/plan', {**ASK, 'close': 'wild', 'n': 1, 'changes': ['subject'], 'turns': ['scale']})
    assert status == 200, r
    prompt = r['kinds'][0]['prompt']
    scene = re.search(r'Change the subject to: (.+?)\.', prompt).group(1)
    out = script(monkeypatch, 'midjourney').convert(prompt, 1672, 941)
    assert out.lower().startswith(scene.lower()[:30]) and 'Impossible scale' in out, out
    assert 'One bold turn' not in out and 'recognisable' not in out and 'Change the subject' not in out, out
    assert script(monkeypatch, 'publish').subject_of(prompt, {}) == scene
