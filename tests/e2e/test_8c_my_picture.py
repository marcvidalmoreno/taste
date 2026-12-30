"""Remix a picture of yours (20 Dec 2026): a picture chosen on Batches (or a style's "Started from" picture) is saved
as <today>-my-pictures/picture-N.png, then the usual Remix dialog opens on it. The same picture twice is reused; a
seeded remix keeps the seed's shape (a portrait asks for portrait 4:5, not wide 16:9). A picture with no style gets
a Style picker in the dialog, "No style" first (20 Dec 2026)."""
import base64, datetime

from conftest import BASE, go, post
from test_2_actions import queued_titles, quiet, wait_until


def portrait(tmp_path):
    from PIL import Image
    im = Image.new('RGB', (80, 100))
    for x in range(80):
        for y in range(100):
            im.putpixel((x, y), (x * 3, y * 2, 120))
    p = tmp_path / 'my-portrait.png'
    im.save(p)
    return str(p)


def test_remix_a_picture_of_yours(page, watch, tmp_path):
    batch = f'{datetime.date.today():%Y-%m-%d}-my-pictures'
    go(page, '/batches')
    page.set_input_files('.batch-tools input[type=file]', portrait(tmp_path))
    page.wait_for_selector('dialog.remix[open] button.make')
    assert 'Remix your picture' in page.inner_text('dialog.remix[open] h3')
    files = sorted(p.name for p in (BASE / batch).glob('picture-*.png'))
    assert files, 'the picture was not saved as a batch image'

    status, again = post(page, 'picture', {'image': 'data:image/png;base64,' + base64.b64encode(open(portrait(tmp_path), 'rb').read()).decode()})
    assert status == 200 and again['batch'] == batch and again['file'] in files, again   # same picture: reused, not saved twice
    assert sorted(p.name for p in (BASE / batch).glob('picture-*.png')) == files

    status, plan = post(page, 'remix/plan', {'batch': batch, 'file': again['file'], 'close': 'close', 'changes': ['light'], 'n': 1})
    assert status == 200 and plan['kinds'][0]['prompt'].startswith('Portrait 4:5'), plan

    # No style yet: the plan's palette asks for one that suits the picture (there are no style notes to follow).
    status, plan = post(page, 'remix/plan', {'batch': batch, 'file': again['file'], 'close': 'close', 'changes': ['palette'], 'n': 1})
    assert status == 200 and plan['style'] == '' and 'suits the picture' in plan['kinds'][0]['prompt'], plan
    assert 'style notes' not in plan['kinds'][0]['prompt'], plan
    # With a style picked, it goes into every image and its notes into the prompt.
    status, plan = post(page, 'remix/plan', {'batch': batch, 'file': again['file'], 'style': 'quiet-meadow', 'close': 'close', 'changes': ['light'], 'n': 1})
    assert status == 200 and plan['style'] == 'quiet-meadow' and 'Style notes' in plan['kinds'][0]['prompt'], plan

    # The dialog's Style picker (only for a picture with no style): picking one names it in the header.
    assert page.locator('dialog.remix[open] #rx-style').input_value() == ''
    page.select_option('dialog.remix[open] #rx-style', 'quiet-meadow')
    wait_until(lambda: 'in its style' in page.inner_text('dialog.remix[open] hgroup p'), 'the picked style to show in the header')
    page.click('dialog.remix[open] button.make')
    wait_until(lambda: any('Remix of picture-' in t for t in queued_titles(page)), 'the remix of your picture to be queued')

    status, bad = post(page, 'picture', {'style': 'nope', 'ref': '../ref-1.jpg'})
    assert status == 404, bad
    status, bad = post(page, 'picture', {'image': 'data:text/plain;base64,aGk='})
    assert status == 400, bad
    watch.assert_clean('remix a picture of yours')
    quiet(page)


def test_remix_from_a_started_from_picture(page, watch, tmp_path):
    """The style's page: each "Started from" picture has its own Remix…; the fake data has no style made from pictures,
    so one reference is put in for quiet-meadow and taken out after."""
    import shutil
    from PIL import Image
    folder = BASE / 'references' / 'quiet-meadow'
    made = not folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    Image.open(portrait(tmp_path)).convert('RGB').save(folder / 'ref-1.jpg')
    try:
        go(page, '/styles/quiet-meadow')
        btn = page.locator('#style-quiet-meadow .sp-started .ref-remix').first
        btn.wait_for()
        btn.click()
        page.wait_for_selector('dialog.remix[open] button.make')
        assert 'Remix your picture' in page.inner_text('dialog.remix[open] h3')
        page.keyboard.press('Escape')
        watch.assert_clean('remix from a started-from picture')
    finally:
        (folder / 'ref-1.jpg').unlink(missing_ok=True)
        if made:
            shutil.rmtree(folder, ignore_errors=True)
