"""Colour/composition features shared by clustering and the inbox (same recipe as build/cluster.py)."""
import numpy as np
from PIL import Image
from matplotlib.colors import rgb_to_hsv

Image.MAX_IMAGE_PIXELS = 300_000_000


def thumb64(path):
    """Open an image and return (64x64 RGB array, width, height, 128px thumbnail)."""
    im = Image.open(path)
    w, h = im.size
    im.draft('RGB', (256, 256))
    im = im.convert('RGB')
    t = im.copy()
    t.thumbnail((128, 128))
    return np.asarray(t.resize((64, 64))), w, h, t


def features(a64, w, h):
    a = a64 / 255.
    hsv = rgb_to_hsv(a)
    H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    hist = np.zeros(12)
    for b in range(12):
        hist[b] = (((H * 12).astype(int) % 12 == b) * S * V).sum()
    hist /= hist.sum() + 1e-6
    g = V.reshape(4, 16, 4, 16).mean((1, 3)).ravel()
    gy, gx = np.gradient(V)
    edge = np.hypot(gx, gy).mean()
    ar = w / h
    return np.r_[V.mean(), V.std(), S.mean(), S.std(), hist * 1.5, g * 0.7, edge * 5,
                 min(ar, 2.5) * 0.5, (S < 0.12).mean()]


def palette(thumbs, n=7):
    """Measured palette for a list of 64x64 RGB arrays: 5 base colours (k-means, dark to light) + up to 2 accents
    (k-means on saturated, bright pixels only). Same recipe as build/restyle.py and build/collection_styles.py.
    n > 7 (a new style whose notes ask for more colours, 19 Dec 2026): up to n colours, about a third of them accents."""
    from sklearn.cluster import KMeans
    n = max(5, min(12, int(n)))
    n_acc = 2 if n <= 7 else n // 3
    n_base = n - n_acc if n > 7 else 5
    px = np.concatenate([t[::4, ::4].reshape(-1, 3) for t in thumbs]).astype(float)
    lum = lambda c: c @ [0.299, 0.587, 0.114]
    base = sorted(KMeans(n_base, n_init=4, random_state=0).fit(px).cluster_centers_, key=lum)
    sat = (px.max(1) - px.min(1)) / (px.max(1) + 1e-6)
    vivid = px[(sat > 0.55) & (px.max(1) > 110)]
    acc = KMeans(n_acc, n_init=4, random_state=0).fit(vivid).cluster_centers_ if len(vivid) > 50 else []
    if n > 7:
        acc = hue_accents(thumbs, base, n_acc, list(acc))
    return ['#%02x%02x%02x' % tuple(int(v) for v in c) for c in list(base) + list(acc)]


def hue_accents(thumbs, base, k, fallback, bins=12):
    """k accents of distinct hues for a bigger palette (19 Dec 2026). Cluster means of vivid pixels came out as
    muddy mid-tones next to one bright accent; small bright areas of other hues vanished. Here: every
    pixel, vivid ones grouped by hue, the most common hues first (those a strong base colour already shows last),
    each taken from its most vivid pixels, at least ~30 degrees apart and not a near-copy of a base colour.
    Topped up from the cluster-mean accents when the images hold too few distinct hues."""
    px = np.concatenate([t.reshape(-1, 3) for t in thumbs]).astype(float)
    mx = px.max(1)
    sat = (mx - px.min(1)) / (mx + 1e-6)
    keep = (sat > 0.35) & (mx > 100)
    v, s = px[keep], sat[keep]
    if len(v) < 15:
        return fallback
    hue = lambda c: float(rgb_to_hsv(np.asarray(c, float) / 255)[0])
    h = (rgb_to_hsv(v / 255)[:, 0] * bins).astype(int) % bins
    counts = np.bincount(h, minlength=bins)
    covered = {int(hue(c) * bins) % bins for c in base if (max(c) - min(c)) / (max(c) + 1e-6) > 0.5}
    cand = [b for b in np.argsort(-counts, kind='stable') if counts[b] >= 15]
    cand = [b for b in cand if b not in covered] + [b for b in cand if b in covered]
    picks = []
    for b in cand:
        sel = v[h == b]
        score = s[h == b] * sel.max(1)
        picks.append(np.median(sel[score >= np.percentile(score, 85)], 0))
    near = lambda c, others: any(np.linalg.norm(c - o) < 45 for o in others)
    out = []
    for gap in (0.08, 0.04):
        for c in picks:
            if len(out) == k:
                return out
            hc = hue(c)
            if near(c, base) or near(c, out) or any(min(abs(hc - hue(o)), 1 - abs(hc - hue(o))) < gap for o in out):
                continue
            out.append(c)
    for c in fallback:
        if len(out) < k and not near(np.asarray(c), out):
            out.append(c)
    return out
