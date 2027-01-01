"""Teams shape (31 Dec 2026): 16:9 composed to sit behind a person on a call, always saved at 1920 x 1080, and it
stays a Teams image through Remix. Dry runs and stubs: no model is called."""
import argparse
import sys
import types

from conftest import B1, go, post
from test_9e_flux_dev import script

STYLE = 'quiet-meadow'


def test_new_run_offers_teams_and_previews_its_composition(page, watch):
    go(page, f'/new?style={STYLE}', wait='.count-seg')
    page.click('.rseg-btn:text-is("Teams")')
    assert '1920 × 1080' in page.get_attribute('.rseg-btn:text-is("Teams")', 'title')
    assert page.get_attribute('.rseg-btn:text-is("Teams")', 'aria-pressed') == 'true'
    status, body = post(page, 'preview', {'styles': [STYLE], 'n': 6, 'ratio': 'teams', 'wildcards': True, 'experimental': True})
    assert status == 200, body
    rows = body['prompts'] if isinstance(body, dict) else body
    assert len(rows) == 6 and all(r['prompt'].startswith('Wide 16:9 video-call background') for r in rows), rows
    wild = [r['change'] for r in rows if 'x:' in r['change']]
    assert wild and not any(k in c for c in wild for k in ('x:framing', 'x:scale', 'x:detail')), wild
    watch.assert_clean('Teams shape')


def test_a_teams_image_is_saved_at_1920_by_1080(tmp_path, monkeypatch):
    from PIL import Image
    m = script('codex_run')

    def cf(prompt, ratio, refs, png):
        Image.new('RGB', (1344, 768), 'teal').save(png)
        return True, 104.2, 'ok', ''
    monkeypatch.setitem(sys.modules, 'cf_run', types.SimpleNamespace(make=cf, MODEL='stub'))
    monkeypatch.setattr(m, 'is_child', lambda: True)
    monkeypatch.setattr(m, 'log_row', lambda row: None)
    for name, ratio, size in (('call', 'teams', (1920, 1080)), ('desk', 'wide', (1344, 768))):
        a = argparse.Namespace(change='', prompt=f'{m.RATIOS[ratio]} Subject: a lighthouse.', mode='test', refs_kept=False,
                               name=name, style='', ratio=ratio, subject='a lighthouse', model='klein')
        m.gen_cloudflare(a, tmp_path, [], None)
        with Image.open(tmp_path / f'{name}.png') as im:
            assert im.size == size, name


def test_remix_and_local_models_keep_the_teams_framing(monkeypatch):
    app, local, gen = script('app'), script('local_run'), script('codex_run')
    prompt = f'{gen.RATIOS["teams"]} Subject: a lighthouse. Palette: teal. No text, no logos, no watermark.'
    src = app.BASE / B1 / f'{STYLE}-1.png'
    assert app.seed_shape(src).startswith('Wide 16:9 desktop'), 'an ordinary image is unchanged'
    monkeypatch.setattr(app, 'batch_runs', lambda batch: {src.stem: {'prompt': prompt}})
    assert app.seed_shape(src) == gen.RATIOS['teams'] + ' '
    clip, _ = local.prompts('playground', STYLE, prompt)
    assert clip.startswith('calm uncluttered centre') and 'video-call' not in clip, clip
