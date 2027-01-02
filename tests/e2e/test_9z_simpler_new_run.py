"""1 Jan 2027: New run keeps what is rarely changed in closed rows, says how many / how long / near a limit, opens the
meters only on a click, and keeps Start inside the window at every size."""
import json

import pytest

from conftest import api, assert_no_bad_text, go

FORM = '.newrun-form'


def allowance(page, **change):
    """The app's own answer with other numbers in it: a reading of the limits (the copy has none)."""
    real = api(page, 'allowance')
    now = {'five_hour': 13.0, 'weekly': 5.0, 'weekly_resets': '2027-01-08T02:50', 'as_of': '2027-01-01T14:41'}
    day = {'images': 131, 'cap': 480, 'left': 349, 'reset': None, 'used_up': False, 'going': 0}
    body = {**real, 'queued_images': 0, 'five_per_image': [0.04, 0.04], 'week_per_image': 0.01, 'now': {**now, **change.pop('now', {})}, 'image_day': {**day, **change.pop('day', {})}, **change}
    page.unroute('**/api/allowance')
    page.route('**/api/allowance', lambda route: route.fulfill(content_type='application/json', body=json.dumps(body)))


def open_page(page, styles='quiet-meadow'):
    go(page, f'/new?style={styles}', wait='.count-seg')
    page.reload()   # the page shares one reading of the limits for a minute
    page.wait_for_selector('.limits summary')


def test_rarely_used_parts_are_closed_rows_that_say_their_value(page, watch):
    open_page(page, 'quiet-meadow,tin-harbour')
    assert page.locator(f'{FORM} textarea, {FORM} .route-pick, {FORM} [data-focus="name"]').count() == 0
    value = lambda key: page.inner_text(f'[data-value="{key}"]')
    assert value('subjects') == 'Codex writes them' and value('model') == 'GPT Image' and value('options').startswith('Wildcard')
    page.click('[data-focus="row-subjects"]')
    page.click('[data-focus="row-style-tin-harbour"]')
    page.keyboard.type('a crane in fog')   # the field has the focus
    assert page.input_value('[data-focus="subjects-tin-harbour"]') == 'a crane in fog'
    assert '1 of 4 written' in page.inner_text('.count-note')
    page.click('[data-focus="row-options"]')   # one row at a time: Subjects closes and keeps its words
    assert page.locator(f'{FORM} textarea').count() == 0 and value('subjects') == '1 written, Codex adds 7'
    page.fill('[data-focus="name"]', 'harbour')
    page.uncheck('[data-focus="wild"]')
    assert 'Model' in page.inner_text('[data-focus="row-model"]') and 'Made with' not in page.inner_text(FORM)
    page.click('[data-focus="row-model"]')
    assert value('options').startswith('No wildcard') and '“harbour”' in value('options')
    page.click('[data-focus="model-klein"]')
    assert '16 images' in page.inner_text('.newrun-summary h2') and '× 2 models' in page.inner_text('.nr-math')
    page.click('[data-focus="row-model"]')
    assert value('model') == 'GPT Image, FLUX local'
    page.click('.count-seg button:has-text("Other")')   # a typed number while every row is closed
    page.keyboard.type('5')
    assert value('subjects') == '1 written, Codex adds 9'
    assert_no_bad_text(page, 'New run, closed rows')
    watch.assert_clean('closed rows')


def test_one_style_opens_its_subjects_at_once(page, watch):
    open_page(page)
    page.click('[data-focus="row-subjects"]')
    page.keyboard.type('a gate')
    assert page.input_value('[data-focus="subjects-quiet-meadow"]') == 'a gate'
    watch.assert_clean('one style')


def test_the_summary_says_how_many_how_long_and_if_a_limit_is_near(page, watch):
    summary = lambda: page.inner_text('.newrun-summary')
    allowance(page)
    open_page(page)
    assert '4 images · about 4 min' in summary() and 'Well within your limits' in summary()
    assert not page.locator('.meters').is_visible(), 'the meters wait for a click'
    page.click('.limits summary')
    assert page.locator('.meters .meter').count() == 3 and '131 of about 480' in summary() and 'The week: resets 02:50 on Fri 8 Jan' in summary()
    page.click('.count-seg button:text-is("8")')
    assert page.locator('.meters').is_visible(), 'open stays open when the run changes'
    page.click('.limits summary')
    for change, words in (({'now': {'five_hour': 85.0}}, 'Close to the five-hour limit: about 85 % after this run.'),
                          ({'now': {'weekly': 100.0}}, 'This run may go past the weekly limit.'),
                          ({'day': {'images': 440, 'left': 40}}, "Close to today's image limit: about 93 % after this run."),
                          ({'day': {'images': 478, 'left': 2}}, '8 images, about 2 left today. The rest would wait')):
        allowance(page, **change)
        page.reload()
        page.wait_for_selector('.limits summary')
        assert words in summary(), (words, summary())
        assert 'Well within' not in summary() and not page.locator('.meters').is_visible()
        assert page.locator('button.start').is_enabled(), 'it informs, it does not block'
    watch.assert_clean('limits')


@pytest.mark.parametrize('size', [(1280, 620), (900, 700), (375, 700)])
def test_start_is_always_in_the_window(page, watch, size):
    page.set_viewport_size({'width': size[0], 'height': size[1]})
    open_page(page, 'quiet-meadow,tin-harbour,paper-lanterns')
    page.click('[data-focus="row-subjects"]')
    page.click('[data-focus="row-style-tin-harbour"]')
    page.click('.limits summary')
    for y in (0, 300, 99999):
        page.evaluate('y => scrollTo(0, y)', y)
        page.wait_for_timeout(100)
        box = page.locator('button.start').bounding_box()
        assert box['y'] >= 0 and box['y'] + box['height'] <= size[1], (size, y, box)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'nothing sticks out sideways'
    watch.assert_clean(f'Start in view {size}')
