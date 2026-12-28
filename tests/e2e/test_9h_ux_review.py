"""28 Dec 2026, the first UX review (ux-audit/handoff/TO-CODE.md H-001 to H-005): what each chosen design promises."""
from conftest import B1, go

TALL = "sel => [...document.querySelectorAll(sel)].filter(e => e.checkVisibility()).map(e => [e.textContent.trim().slice(0, 20), Math.round(e.getBoundingClientRect().height)]).filter(([, h]) => h < 44)"


def test_targets_are_at_least_44_px(page, watch):
    """H-003 / F-004: the rating buttons, the header links, New run and a toast's close are 44 px tall or more."""
    go(page, f'/b/{B1}', wait='.tile-marks .mark-btn')
    for sel in ('.tile-marks .mark-btn', '.tile-publish', '.topbar nav a[data-nav]:not(.more-list a)', '#nav-more', '.topbar .nav-new'):
        small = page.evaluate(TALL, sel)
        assert not small, f'{sel} under 44 px: {small}'
    go(page, f'/b/{B1}/quiet-meadow-3', wait='dialog[open] .mark-btn')
    assert not page.evaluate(TALL, 'dialog[open] .mark-btn'), 'large view: a thumb under 44 px'
    page.evaluate("async () => (await import('/js/ui.js')).toast('A message', { timeout: 20000 })")
    box = page.evaluate("() => { const r = document.querySelector('.toast .toast-close').getBoundingClientRect(); return [r.width, r.height]; }")
    assert min(box) >= 44, f'toast close is {box}'
    watch.assert_clean('targets')
