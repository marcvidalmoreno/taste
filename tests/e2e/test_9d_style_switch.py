"""24 Dec 2026, Styles page: the On / Off switch answers the click at once. The list is read again after a switch, about a
second with many images; until then the switch still said On, so it looked dead."""
import pytest

from conftest import COPY, go, post

STYLE = 'paper-lanterns'
LIVE, SHELF = (COPY / 'taste' / 'styles' / f'{STYLE}.json', COPY / 'taste' / 'styles' / 'archived' / f'{STYLE}.json')
SWITCH = f'#row-{STYLE} button.switch'


@pytest.fixture(autouse=True)
def _back_on(page):
    yield
    if SHELF.exists():
        post(page, 'styles/switch', {'style': STYLE, 'on': True})


def hold(page):
    """Keeps each new read of the list waiting; the returned call lets them all through."""
    held, let_go = [], []
    page.route('**/api/styles/overview', lambda r: r.continue_() if let_go else held.append(r))

    def release():
        let_go.append(True)
        for r in held:
            r.continue_()
    return release


def test_the_switch_moves_at_the_click_and_undo_brings_the_style_back(page, watch):
    go(page, '/styles')
    release = hold(page)
    page.click(SWITCH)
    page.wait_for_selector(f'{SWITCH}[aria-checked="false"]:has-text("Off")', timeout=700)   # before the list is read again
    page.wait_for_selector('#toasts :text("is off")')
    release()
    page.wait_for_selector(f'.archived-box #row-{STYLE}', state='attached', timeout=8000)
    assert SHELF.exists() and not LIVE.exists()
    page.click('#toasts button:has-text("Undo")')
    page.wait_for_selector(f'.style-list {SWITCH}[aria-checked="true"]', timeout=8000)
    assert LIVE.exists() and not SHELF.exists()
    watch.assert_clean('style switch')


def test_a_second_click_before_the_list_is_read_again_switches_it_back(page, watch):
    go(page, '/styles')
    release = hold(page)
    page.click(SWITCH)
    page.wait_for_selector('#toasts :text("is off")')
    page.click(SWITCH)
    page.wait_for_selector('#toasts :text("is back on")')
    release()
    page.wait_for_load_state('networkidle')   # both reads have landed
    page.wait_for_timeout(300)
    assert page.locator(f'.style-list {SWITCH}[aria-checked="true"]').count() == 1
    assert LIVE.exists() and not SHELF.exists()
    watch.assert_clean('switch off and on again')


def test_a_refused_switch_goes_back_to_on_and_says_why(page):
    go(page, '/styles')
    page.route('**/api/styles/switch', lambda r: r.fulfill(status=409, json={'error': 'Cannot switch it off now: test'}))
    page.click(SWITCH)
    page.wait_for_selector('#toasts :text("Cannot switch it off now")')
    page.wait_for_selector(f'{SWITCH}[aria-checked="true"]:has-text("On"):not([aria-busy])')
    assert LIVE.exists()
