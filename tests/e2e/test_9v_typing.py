"""31 Dec 2026: "ink" typed in New run's style filter became "kni". Each letter redraws the form, and the new field got
the focus back with its cursor at the start. Typing goes key by key here, as a person types: fill() hides the fault."""
import pytest

from conftest import go

FILTER = '.newrun-form [data-focus="filter"]'


def test_new_run_filter_keeps_the_cursor_while_typing(page, watch):
    go(page, '/new', wait='.count-seg')
    page.click(FILTER)
    page.keyboard.type('quit', delay=40)
    assert page.input_value(FILTER) == 'quit'
    # A correction in the middle: the cursor stays where the letter went in, not at the end.
    page.keyboard.press('ArrowLeft')
    page.keyboard.type('e', delay=40)
    assert page.input_value(FILTER) == 'quiet'
    assert page.evaluate('s => { const e = document.querySelector(s); return [e.selectionStart, e.selectionEnd]; }', FILTER) == [4, 4]
    assert 'Quiet' in page.inner_text('.style-picker')
    page.keyboard.press('Backspace')
    assert page.input_value(FILTER) == 'quit'
    watch.assert_clean('New run filter')


@pytest.mark.parametrize('address', ['/gallery', '/batches', '/styles'])
def test_the_other_search_fields_keep_the_order_of_the_letters(page, watch, address):
    go(page, address)
    for field in page.locator('#view input[type=search]').all():
        if not field.is_visible():
            continue
        field.click()
        page.keyboard.type('quiet', delay=40)
        page.wait_for_timeout(400)   # a delayed redraw would land here
        assert page.evaluate('document.activeElement.value') == 'quiet', address
        page.keyboard.type(' m', delay=40)
        assert page.evaluate('document.activeElement.value') == 'quiet m', address
    watch.assert_clean(address)
