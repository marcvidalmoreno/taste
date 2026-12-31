"""Image sizes of the free routes (31 Dec 2026): about 1 MP, the shapes the app promises, Cloudflare at the minimum price."""
from test_9e_flux_dev import script


def test_cloudflare_and_local_ask_for_about_one_megapixel():
    cf, local = script('cf_run'), script('local_run')
    want = {'wide': (1344, 768), 'portrait': (896, 1120), 'square': (1024, 1024)}
    assert cf.SIZES == want and local.SIZES == want
    for w, h in want.values():
        assert w % 16 == 0 and h % 16 == 0 and w * h <= 1024 * 1024
        assert cf.neurons(w, h, 0) == 104.2, 'at most 1 MP: the minimum price'
    assert cf.neurons(1920, 1088, 0) > 200, 'above 1 MP the price grows with the pixels'
