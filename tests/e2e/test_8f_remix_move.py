"""Moves in Remix (21 Dec 2026): a folded "Move" row with picture cards (impossible physics, ordered view…).
One move at a time; its sentence goes into every image, the row and the footer say which one is picked, "How close"
stays as it was (1 Jan 2027: there is one level with the picture), and the queued remix names the move. A move image in a *-moves batch is its card's
picture; without one the card shows its name only."""
import csv
import json
import shutil

from conftest import B1, BASE, api, go, post
from test_2_actions import queued_titles, quiet, wait_until

DLG = 'dialog:not(.viewer)[open]'
ROW = f'{DLG} [data-focus="row-move"]'


def settled(page):
    """The allowance has answered: its answer redraws the window, which would swap a card while it is measured."""
    page.wait_for_function("() => !/Reading the allowance/.test(document.querySelector('.rx-cost').innerText)")


def test_remix_with_a_move(page, watch):
    moves = api(page, 'moves')['moves']
    assert [m['key'] for m in moves][:3] == ['inverted', 'ordered', 'vintage'], 'the three liked moves come first'

    # The plan puts the move's sentence into the prompt; with nothing else picked it is one kind, named after the move.
    status, plan = post(page, 'remix/plan', {'batch': B1, 'file': 'quiet-meadow-4.png', 'close': 'balanced', 'move': 'ordered', 'n': 2})
    assert status == 200, plan
    assert [k['key'] for k in plan['kinds']] == ['ordered'], plan['kinds']
    assert 'isometric cutaway' in plan['kinds'][0]['prompt']
    status, plan = post(page, 'remix/plan', {'batch': B1, 'file': 'quiet-meadow-4.png', 'close': 'close', 'move': 'no-such-move', 'n': 1})
    assert status == 200 and 'isometric' not in plan['kinds'][0]['prompt'], 'an unknown move is ignored'

    folder = BASE / '2026-01-05-moves'
    folder.mkdir(exist_ok=True)
    shutil.copy(BASE / B1 / 'quiet-meadow-4.png', folder / 'ordered-quiet-meadow.png')
    try:
        go(page, f'/b/{B1}/quiet-meadow-4')
        page.wait_for_selector('dialog[open]')
        page.keyboard.press('r')
        page.wait_for_selector(f'{DLG} button.make')
        settled(page)
        assert 'None' in page.inner_text(ROW) and not page.locator(f'{DLG} button.rx-move').count(), 'folded: the row says None'
        page.click(ROW)
        cards = page.locator(f'{DLG} button.rx-move')
        assert cards.count() == len(moves)
        assert page.locator(f'{DLG} button.rx-move[data-focus="move-ordered"] img').count() == 1, 'the move image shows on its card'
        assert page.locator(f'{DLG} button.rx-move[data-focus="move-liminal"] img').count() == 0, 'no image: name only'
        img = page.locator(f'{DLG} button.rx-move[data-focus="move-ordered"] img').bounding_box()
        assert img['width'] <= 60, 'the picture stays small (31 Dec 2026)'
        assert page.locator(f'{DLG} .rx-moves').bounding_box()['height'] <= 160, 'the moves stay a short block'

        page.click(f'{DLG} button.rx-move[data-focus="move-ordered"]')
        assert page.get_attribute(f'{DLG} button.rx-move[data-focus="move-ordered"]', 'aria-pressed') == 'true'
        assert page.get_attribute(f'{DLG} [data-focus="close-close"]', 'aria-pressed') == 'true', 'the level stays'
        assert 'Ordered view' in page.inner_text(ROW) and 'with Ordered view' in page.inner_text(f'{DLG} .rx-will')
        assert page.evaluate("document.activeElement.dataset.focus") == 'move-ordered', 'the focus stays on the card'
        page.click(f'{DLG} button.rx-move[data-focus="move-ordered"]')   # take it off
        assert 'None' in page.inner_text(ROW) and 'Ordered view' not in page.inner_text(f'{DLG} .rx-will')

        page.click(f'{DLG} button.rx-move[data-focus="move-vintage"]')
        page.click(f'{DLG} button.make')
        wait_until(lambda: any('fake photography' in t for t in queued_titles(page)), 'the remix to name the move')
        watch.assert_clean('remix with a move')
    finally:
        quiet(page)
        shutil.rmtree(folder, ignore_errors=True)


def test_the_new_moves_and_the_removed_ones(page, watch):
    """31 Dec 2026: seven realistic moves in, four out. Each new one has its card and its sentence reaches the prompt; a
    removed one still sent by an open page is ignored, not an error; an example picture shows on the Dissonant card."""
    new = {'latent': 'Latent-space motion', 'photoreal': 'Photorealism', 'medium': 'Model as medium', 'synth': 'Synthography',
           'neosurreal': 'Neo-surrealism', 'loop': 'Human in the loop', 'counter': 'The counter-current'}
    gone = ('illusion', 'scale', 'material', 'double')
    moves = {m['key']: m for m in api(page, 'moves')['moves']}
    assert {k: moves[k]['name'] for k in new if k in moves} == new
    assert not [k for k in gone if k in moves]
    ask = {'batch': B1, 'file': 'quiet-meadow-4.png', 'close': 'balanced', 'n': 1}
    for key in new:
        status, plan = post(page, 'remix/plan', {**ask, 'move': key})
        assert status == 200 and [k['key'] for k in plan['kinds']] == [key], (key, plan)
        assert moves[key]['sentence'] in plan['kinds'][0]['prompt'], key
    _, plain = post(page, 'remix/plan', {**ask, 'extra': 'more fog'})
    for key in gone:
        status, plan = post(page, 'remix/plan', {**ask, 'extra': 'more fog', 'move': key})
        assert status == 200 and plan['kinds'][0]['prompt'] == plain['kinds'][0]['prompt'], key

    folder = BASE / '2026-01-05-moves'
    folder.mkdir(exist_ok=True)
    shutil.copy(BASE / B1 / 'quiet-meadow-4.png', folder / 'dissonant-quiet-meadow.png')
    try:
        go(page, f'/b/{B1}/quiet-meadow-4')
        page.wait_for_selector('dialog[open]')
        # Counts saved for a removed move before this change must not break the row or bring its card back.
        page.evaluate("localStorage.setItem('taste-remix-moves', JSON.stringify({double: 9, counter: 1}))")
        page.keyboard.press('r')
        page.wait_for_selector(f'{DLG} button.make')
        settled(page)
        page.click(ROW)
        cards = page.locator(f'{DLG} button.rx-move')
        assert cards.count() == len(moves)
        assert 'The counter-current' in cards.first.inner_text(), 'the most picked move comes first'
        assert page.locator(f'{DLG} button.rx-move[data-focus="move-dissonant"] img').count() == 1
        watch.assert_clean('the new moves')
    finally:
        page.evaluate("localStorage.removeItem('taste-remix-moves')")
        shutil.rmtree(folder, ignore_errors=True)


def test_the_dissonant_figure_move(page, watch):
    """29 Dec 2026: one element breaks the rhythm the rest of the scene shares. Its card is in the row, and its
    sentence reaches the prompt, after which the changes and your words still count."""
    status, plan = post(page, 'remix/plan', {'batch': B1, 'file': 'quiet-meadow-4.png', 'close': 'balanced', 'move': 'dissonant',
                                             'changes': ['light'], 'extra': 'more fog', 'n': 1})
    assert status == 200, plan
    prompt = plan['kinds'][0]['prompt']
    assert 'one single figure or object quietly breaks it' in prompt and 'more fog' in prompt and 'the light' in prompt, prompt

    go(page, f'/b/{B1}/quiet-meadow-4')
    page.wait_for_selector('dialog[open]')
    page.keyboard.press('r')
    page.wait_for_selector(f'{DLG} button.make')
    settled(page)
    page.click(ROW)
    card = f'{DLG} button.rx-move[data-focus="move-dissonant"]'
    assert 'Dissonant figure' in page.inner_text(card)
    page.click(card)
    assert page.get_attribute(card, 'aria-pressed') == 'true'
    assert 'Dissonant figure' in page.inner_text(f'{DLG} .rx-will')
    watch.assert_clean('the dissonant figure move')


def test_a_remix_without_the_original_does_not_point_at_a_seed(page):
    """23 Dec 2026: Loose and Wild send no image, so the earlier prompt's "keep the seed" sentences go; the change
    they asked for stays. Close sends the image and is not touched."""
    folder = BASE / '2026-01-06-seedless'
    folder.mkdir(exist_ok=True)
    shutil.copy(BASE / B1 / 'quiet-meadow-4.png', folder / 'no-row.png')
    old = ('Portrait 4:5 image, the same shape as the seed. Keep everything else of the seed as it is; change only the '
           'subject to: a tin boat. Keep the seed as it is, except for what is asked below.')
    body = {'batch': folder.name, 'file': 'no-row.png', 'prompt': old, 'extra': 'more fog', 'n': 1}
    try:
        status, plan = post(page, 'remix/plan', {**body, 'close': 'loose'})
        assert status == 200, plan
        prompt = plan['kinds'][0]['prompt']
        assert 'seed' not in prompt and 'Change: the subject to: a tin boat.' in prompt and 'more fog' in prompt, prompt
        status, plan = post(page, 'remix/plan', {**body, 'close': 'close'})
        assert status == 200 and plan['prompt'] == old, plan
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test_a_loose_remix_of_a_seeded_remix_gets_the_first_scene_back(page):
    """23 Dec 2026: a seeded remix's prompt has no scene of its own. With no image sent along, the subject of the
    picture it started from goes back in."""
    first, second = BASE / '2026-01-07-scene', BASE / '2026-01-08-scene-remix'
    runs = BASE / 'runs.csv'
    before = runs.read_bytes()
    with open(runs, encoding='utf-8', newline='') as fh:
        header = next(csv.reader(fh))
    try:
        for folder, name, prompt in ((first, 'boat', 'Wide 16:9 desktop wallpaper. Subject: A tin boat in reeds.. Ink wash.'),
                                     (second, '1-light', 'Wide 16:9 desktop wallpaper. Keep everything else of the seed as '
                                                         'it is; change only the light.')):
            folder.mkdir(exist_ok=True)
            shutil.copy(BASE / B1 / 'quiet-meadow-4.png', folder / f'{name}.png')
            row = {'date': '2026-01-07', 'time': '10:00', 'batch': folder.name, 'name': name, 'ok': 'yes', 'prompt': prompt}
            with open(runs, 'a', encoding='utf-8', newline='') as fh:
                csv.DictWriter(fh, header, restval='').writerow(row)
        (second / 'run.json').write_text(json.dumps({'kind': 'remix', 'source': {'batch': first.name, 'file': 'boat.png'}}),
                                         encoding='utf-8')
        status, plan = post(page, 'remix/plan', {'batch': second.name, 'file': '1-light.png', 'close': 'wild', 'extra': 'fog', 'n': 1})
        assert status == 200, plan
        prompt = plan['kinds'][0]['prompt']
        assert prompt.startswith('Wide 16:9 desktop wallpaper. Subject: A tin boat in reeds. Change: the light.'), prompt
    finally:
        runs.write_bytes(before)
        shutil.rmtree(first, ignore_errors=True)
        shutil.rmtree(second, ignore_errors=True)
