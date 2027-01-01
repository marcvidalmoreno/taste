"""The calmer Remix window (1 Jan 2027, UX review F-009): how close and how many in front, the rest in four folded rows
that say their value, one open at a time; three levels that differ in what the model gets; one flat list of ideas."""
import importlib.util
import re
import sys

import pytest

from conftest import B1, COPY, go, post
from test_2_actions import queued_titles, quiet, wait_until

DLG = 'dialog.remix[open]'
ROWS = ('change', 'move', 'words', 'model')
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


def will(page):
    return page.inner_text(f'{DLG} .rx-will')


def test_remix_opens_calm(page, watch):
    open_remix(page)
    assert page.locator(f'{DLG} .rx-body button').count() == 3 + 7 + 4, 'three levels, seven counts, four folded rows'
    assert page.locator(f'{DLG} [data-focus^="close-"]').all_inner_texts() == ['Close', 'Loose', 'Wild']
    assert pressed(page, 'close-close') and pressed(page, 'n-4')
    assert will(page) == '4 images, close: a new scene and a new framing, in turn.'
    assert page.inner_text(f'{DLG} button.make') == 'Make 4 images'
    assert 'Scene and framing, in turn' in row(page, 'change').inner_text()
    assert 'None' in row(page, 'move').inner_text() and 'None' in row(page, 'words').inner_text()
    for key in ROWS:   # one open at a time, the focus stays on the row
        row(page, key).click()
        assert [k for k in ROWS if row(page, k).get_attribute('aria-expanded') == 'true'] == [key]
        assert page.locator(f'{DLG} .rx-fold-body').count() == 1
        assert page.evaluate('document.activeElement.dataset.focus') == f'row-{key}'
    row(page, 'model').click()
    assert page.locator(f'{DLG} .rx-fold-body').count() == 0
    watch.assert_clean('the calm Remix')


def test_scene_and_framing_combine(page, watch):
    open_remix(page)
    row(page, 'change').click()
    assert page.locator(f'{DLG} .rx-fold-body .rx-chip').all_inner_texts() == ['Scene', 'Framing']
    page.click(f'{DLG} [data-focus="axis-composition"]')
    assert will(page) == '4 images, close: a new framing.' and 'Framing' in row(page, 'change').inner_text()
    page.click(f'{DLG} [data-focus="axis-subject"]')
    assert will(page) == '4 images, close: a new scene and a new framing, in turn.'
    page.click(f'{DLG} [data-focus="combo-together"]')
    assert 'in every image' in will(page) and 'together' in row(page, 'change').inner_text()
    page.click(f'{DLG} button.make')
    wait_until(lambda: any('scene, framing' in t for t in queued_titles(page)), 'the remix to be named in the words of the window')
    watch.assert_clean('scene and framing')
    quiet(page)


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
    assert 'a red boat' in row(page, 'words').inner_text() and 'a red boat' in will(page)
    watch.assert_clean('ideas')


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
    page.click(f'{DLG} [data-focus="n-2"]')
    assert will(page) == '2 images, wild: one bold turn in each image.'
    assert 'One bold turn in each image' in row(page, 'change').inner_text()
    row(page, 'words').click()
    page.check(f'{DLG} #rx-own')
    assert 'you write the prompt' in row(page, 'words').inner_text()
    page.click(f'{DLG} button.make')
    page.wait_for_selector(f'{DLG} textarea[aria-label^="Prompt: "]')
    assert page.locator(f'{DLG} textarea[aria-label^="Prompt: "]').count() == 2
    foot = page.inner_text(f'{DLG} footer')
    assert 'false' not in foot and 'null' not in foot, foot
    page.click(f'{DLG} footer button:has-text("Back")')
    assert will(page) == '2 images, wild: one bold turn in each image.', 'Back shows the window as it was'
    page.keyboard.press('Control+Enter')
    page.wait_for_selector(f'{DLG} textarea[aria-label^="Prompt: "]')
    page.click(f'{DLG} button.make')
    wait_until(lambda: any('bold turns' in t for t in queued_titles(page)), 'the wild remix to be queued')
    watch.assert_clean('Wild, own prompts')
    quiet(page)


@pytest.mark.parametrize('width,height', [(1440, 900), (768, 1024), (390, 844)])
def test_remix_fits(page, watch, width, height):
    """No sideways scroll with any row open, Make always in view, 44 px controls on a phone."""
    page.set_viewport_size({'width': width, 'height': height})
    open_remix(page)
    for key in ROWS:
        row(page, key).click()
        if key == 'change':
            page.click(f'{DLG} [data-focus="axis-subject"]')
            page.click(f'{DLG} [data-focus="axis-composition"]')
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
