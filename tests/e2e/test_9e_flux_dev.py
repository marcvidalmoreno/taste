"""24 Dec 2026: FLUX dev, the slow local model. It is picked on purpose (never first), and its wait shows wherever it
can be picked: New run, Remix, Try with, Models. Dry runs: ComfyUI is never called."""
import csv
import importlib.util
import re
import shutil

from conftest import B1, BASE, COPY, api, assert_no_bad_text, go
from test_2_actions import quiet, wait_until
from test_8j_blocked import RUNS, blocked_batch, hold_queue


def script(name):
    spec = importlib.util.spec_from_file_location(f'{name}_under_test', COPY / 'scripts' / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_new_run_shows_the_wait_and_queues_flux_dev(page, watch):
    quiet(page)
    hold_queue(page)
    try:
        go(page, '/new?mode=batch')
        page.click('button.style-chip:has-text("Tin harbour")')
        page.click('[data-focus="row-model"]')
        chip = page.locator('.route-pick button:has-text("FLUX dev")')
        assert chip.get_attribute('aria-pressed') == 'false', 'never picked by itself'
        assert page.locator('.route-pick .rseg-btn').last.inner_text() == 'FLUX dev'
        chip.click()
        page.locator('.route-pick button:has-text("GPT Image")').click()   # drop the first model: FLUX dev alone
        page.wait_for_selector('.route-pick button[aria-pressed="true"]:has-text("FLUX dev")')
        text = page.inner_text('#view')
        assert 'about 7 min per image' in text and "fills the laptop's memory" in text, text[-900:]
        assert 'Free, no limit' in text and re.search(r'4 images · about \d+ min', text), text[-900:]
        assert_no_bad_text(page, 'New run, FLUX dev')
        page.click('button.start:not([disabled])')
        spec = wait_until(lambda: next((q for q in api(page, 'job')['queue'] if 'FLUX dev' in q['title']), None), 'FLUX dev in the queue')
        assert spec['batch'].endswith('-dev'), spec
        watch.assert_clean('New run, FLUX dev')
    finally:
        quiet(page)


def test_remix_shows_the_wait(page, watch):
    go(page, f'/b/{B1}/quiet-meadow-4')
    page.wait_for_selector('dialog[open]')
    page.keyboard.press('r')
    page.click('dialog.remix [data-focus="row-model"]')
    chip = page.locator('dialog.remix [data-focus="model-dev"]')
    chip.wait_for()
    assert chip.get_attribute('aria-pressed') == 'false' and '~7 min each' in chip.inner_text(), chip.inner_text()
    chip.click()
    page.wait_for_function("() => /FLUX dev: Free, no tokens · about 28 min on this laptop/.test(document.querySelector('.rx-costs')?.innerText)")   # 4 images
    watch.assert_clean('Remix, FLUX dev')


def test_try_with_models_card_and_gallery_filter(page, watch):
    quiet(page)
    before = RUNS.read_bytes()
    folder = blocked_batch('2026-01-08-blocked-dev', ['input'])
    with open(RUNS, encoding='utf-8', newline='') as fh:
        header = next(csv.reader(fh))
    with open(RUNS, 'a', encoding='utf-8', newline='') as fh:   # its one picture was made by FLUX dev, in 400 s
        csv.DictWriter(fh, header, restval='').writerow({
            'date': '2026-01-08', 'time': '10:09', 'batch': folder.name, 'name': 'quiet-meadow-1', 'mode': 'batch', 'style': 'quiet-meadow',
            'ok': 'yes', 'seconds': '400', 'session': 'local:dev', 'prompt': 'Fake prompt 1.', 'route': 'local'})
    try:
        go(page, '/')
        option = page.locator('.finish-bar select.try-with option[value="dev"]')
        option.wait_for(state='attached')
        assert option.inner_text() == 'FLUX dev (this laptop, ~7 min each)'
        go(page, '/models')
        card = page.locator('.model-card:has(.route-badge:text-is("FLUX dev"))')
        text = card.inner_text()
        assert '6.7 min per image' in text and 'Black Forest Labs' in text and 'non-commercial use' in text, text
        assert 'slowest' not in page.locator('.model-card:has(.route-badge:text-is("Z-Image"))').inner_text()
        go(page, '/gallery')
        page.locator('.model-tags button:has-text("FLUX dev")').click()
        page.wait_for_selector('.model-tags button[aria-pressed="true"]:has-text("FLUX dev")')
        assert 'model=dev' in page.url
        watch.assert_clean('Models and Gallery, FLUX dev')
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        RUNS.write_bytes(before)


def test_every_list_of_local_models_agrees():
    """The model lists live in several files (server, runner, public site, page): one left out breaks only later."""
    local = script('local_run')
    keys = list(local.MODELS)
    js = (COPY / 'app' / 'js' / 'cost.js').read_text(encoding='utf-8')
    assert re.findall(r"'(\w+)'", re.search(r'export const LOCAL = \[(.*?)\]', js).group(1)) == keys
    assert script('codex_run').LOCAL_MODELS == keys
    badges = script('publish').BADGES
    assert all(badges.get(k) == m['badge'] for k, m in local.MODELS.items())


def test_the_graph_starts_from_noise_or_from_the_seed():
    local = script('local_run')
    prompt, negative = local.prompts('dev', 'quiet-meadow', 'Subject: a hill. Avoid: text. No text, no logos, no watermark.')
    assert 'Avoid: text' in prompt and negative == '', 'the prompt goes in full, as for FLUX local'
    plain = local.graph('dev', prompt, negative, 1, 1024, 576)
    sampler = next(n for n in plain.values() if n['class_type'] == 'KSampler')['inputs']
    assert sampler['denoise'] == 1.0 and plain[sampler['latent_image'][0]]['inputs']['width'] == 1024
    seeded = local.graph('dev', prompt, negative, 1, 1024, 576, ref='seed.png')
    sampler = next(n for n in seeded.values() if n['class_type'] == 'KSampler')['inputs']
    assert sampler['denoise'] == local.DENOISE and seeded[sampler['latent_image'][0]]['class_type'] == 'VAEEncodeTiled'
    assert not [link for n in seeded.values() for link in n['inputs'].values() if isinstance(link, list) and link[0] not in seeded]
