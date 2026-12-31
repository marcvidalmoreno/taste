"""Change the style with pictures (20 Dec 2026): 1-8 pictures shift a style's words and palette (Codex is never asked
here: the check's app runs with --dry-run, a stand-in). Apply writes the style file, keeps the pictures as the style's
references and logs `how: pictures` + `fed`; Undo restores the file and moves the pictures aside, never deletes them."""
import colorsys, json

from conftest import B1, BASE, COPY, api, assert_no_bad_text, go, post

TIN, MEADOW = 'tin-harbour', 'quiet-meadow'


def style_json(key):
    return json.loads((COPY / 'taste' / 'styles' / f'{key}.json').read_text(encoding='utf-8'))


def pictures(tmp_path, n, hue=0.07):
    """n warm, busy pictures (many colours, so a palette can be measured from them)."""
    from PIL import Image
    out = []
    for i in range(n):
        im = Image.new('RGB', (64, 64))
        for x in range(64):
            for y in range(64):
                r, g, b = colorsys.hsv_to_rgb((hue + ((x // 8) * 0.03 + y // 16 * 0.02) + i * 0.01) % 1, 0.45 + (y % 16) / 30, 0.45 + (x % 8) / 14)
                im.putpixel((x, y), (int(r * 255), int(g * 255), int(b * 255)))
        p = tmp_path / f'shift-{i}.png'
        im.save(p)
        out.append(str(p))
    return out


def log_entry(eid):
    return next(e for e in json.loads((BASE / 'style-edits.json').read_text(encoding='utf-8')) if e['id'] == eid)


def refs(key):
    folder = BASE / 'references' / key
    return sorted(p.name for p in folder.glob('ref-*.jpg')) if folder.is_dir() else []


def test_pictures_shift_a_style_from_its_page_then_undo(page, watch, tmp_path):
    original = style_json(TIN)
    files = pictures(tmp_path, 2)
    refs_before = refs(TIN)
    go(page, f'/styles/{TIN}')
    page.locator(f'#style-{TIN}').locator('button', has_text='Change this style…').click()
    page.wait_for_selector('dialog[open] .se-pics')
    assert page.locator('dialog[open] #se-use-this').count() == 0   # opened from the style's page: no image to use
    assert page.locator('#se-propose').is_disabled()                # no words and no pictures
    page.set_input_files('dialog[open] #se-pics', files)
    page.wait_for_function("() => document.querySelectorAll('dialog[open] .se-pics .ref-tile').length === 2")
    assert page.locator('#se-propose').is_enabled()                 # pictures alone are enough
    assert page.locator('dialog[open] footer .secondary.outline').is_disabled()   # "words as they are" is words only
    page.click('dialog[open] [data-mode="shift"]')                  # the rewrite; Widen it is the default
    page.click('#se-propose')
    page.wait_for_selector('dialog[open] .pal-diff', timeout=30000)
    text = page.inner_text('dialog[open]')
    assert '2 pictures will join' in text and 'about 60%' in text, text[:400]
    assert page.locator('dialog[open] .pal-diff .swatches i').count() == 2 * len(original['palette'])   # same number of colours, before and after
    page.click('dialog[open] footer button:has-text("Apply to the style")')
    page.wait_for_selector('#toasts button:has-text("Undo")', timeout=15000)

    now = style_json(TIN)
    assert now['palette'] != original['palette'] and len(now['palette']) == len(original['palette'])
    assert now['prefer'] != original.get('prefer') and now['description'] != original['description']
    rec = next(e for e in reversed(json.loads((BASE / 'style-edits.json').read_text(encoding='utf-8'))) if e['style'] == TIN)
    assert rec['how'] == 'pictures' and len(rec['fed']) == 2 and 'palette' in rec['before'] and 'palette' in rec['after'], rec
    assert refs(TIN) == sorted(refs_before + rec['fed']) and all(f.startswith('ref-') for f in rec['fed'])

    go(page, f'/styles/{TIN}', wait='.timeline li')
    tl = page.inner_text('.timeline')
    assert 'Fed 2 pictures' in tl, tl
    assert page.locator('.timeline .fed-strip img').count() == 2
    assert page.locator('.sp-started img').count() == len(refs(TIN))   # the style page's references include the fed ones
    assert_no_bad_text(page, 'style page after pictures')

    page.locator('.timeline li', has_text='Fed 2 pictures').locator('button', has_text='View').click()   # a version: the palette of that step
    page.wait_for_selector('.viewing')
    watch.assert_clean('pictures: change to version')

    status, undone = post(page, 'style/undo', {'id': rec['id']})
    assert status == 200 and undone['undone'], undone
    assert style_json(TIN) == original, 'Undo must leave the style file as it was'
    assert refs(TIN) == sorted(refs_before)
    aside = sorted(p.name for p in (BASE / 'removed-styles' / f'{TIN}-{rec["id"]}-fed').glob('ref-*.jpg'))
    assert aside == sorted(rec['fed']), 'the pictures are moved aside, not deleted'
    assert log_entry(rec['id'])['undone'] is True
    hist = api(page, f'styles/history/{TIN}')
    assert not [e for e in hist['events'] if e['id'] == rec['id'] and e.get('fed')]   # no thumbnails of pictures that left


def test_use_this_image_and_unticking_the_palette(page, watch, tmp_path):
    original = style_json(MEADOW)
    name = api(page, f'batch/{B1}')['items'][0]['name']
    go(page, f'/b/{B1}/{name}', wait='dialog.viewer[open] .canvas img')
    page.keyboard.press('e')
    page.wait_for_selector('dialog.style-edit[open] #se-use-this')
    assert page.locator('#se-propose').is_disabled()
    page.check('#se-use-this')
    assert page.locator('#se-propose').is_enabled()                 # this image alone is a picture
    page.set_input_files('dialog.style-edit[open] #se-pics', pictures(tmp_path, 1, hue=0.55))
    page.wait_for_function("() => document.querySelectorAll('dialog.style-edit[open] .se-pics .ref-tile').length === 1")
    page.fill('#se-change', 'take the cool light, not the subject')
    page.click('dialog.style-edit[open] [data-mode="shift"]')
    page.click('#se-propose')
    page.wait_for_selector('dialog.style-edit[open] .pal-diff', timeout=30000)
    assert '2 pictures will join' in page.inner_text('dialog.style-edit[open]')
    page.uncheck('dialog.style-edit[open] input[data-field="palette"]')       # the palette can be left as it is, like any field
    page.click('dialog.style-edit[open] footer button:has-text("Apply to the style")')
    page.wait_for_selector('#toasts button:has-text("Undo")', timeout=15000)
    now = style_json(MEADOW)
    assert now['palette'] == original['palette'], 'an unticked palette stays'
    rec = next(e for e in reversed(json.loads((BASE / 'style-edits.json').read_text(encoding='utf-8'))) if e['style'] == MEADOW)
    assert rec['how'] == 'pictures' and len(rec['fed']) == 2 and 'palette' not in rec['after'] and rec['source']['batch'] == B1, rec
    page.click('#toasts button:has-text("Undo")')
    page.wait_for_function("() => /Style edit undone/.test(document.body.innerText)", timeout=10000)
    assert style_json(MEADOW) == original and not [f for f in refs(MEADOW) if f in rec['fed']]
    watch.assert_clean('use this image')


def test_widen_only_adds_lines_and_each_can_be_dropped(page, watch, tmp_path):
    """Widen it (28 Dec 2026): the default with pictures. Every line and colour of today stays; an unticked line is left out."""
    original = style_json(TIN)
    go(page, f'/styles/{TIN}')
    page.locator(f'#style-{TIN}').locator('button', has_text='Change this style…').click()
    page.wait_for_selector('dialog[open] .se-pics')
    assert page.locator('dialog[open] .se-mode').count() == 0       # no pictures yet: nothing to choose
    page.set_input_files('dialog[open] #se-pics', pictures(tmp_path, 1))
    page.wait_for_selector('dialog[open] [data-mode="widen"][aria-pressed="true"]')
    page.click('#se-propose')
    page.wait_for_selector('dialog[open] [data-line]', timeout=30000)
    assert page.locator('dialog[open] .pal-diff, dialog[open] del').count() == 0   # no colours moved, nothing struck through
    for i in range(page.locator('dialog[open] [data-line]').count()):
        page.locator('dialog[open] [data-line]').nth(i).uncheck()
    apply = page.locator('dialog[open] footer button:has-text("Apply to the style")')
    assert apply.is_disabled()                                      # nothing ticked, nothing to apply
    for line in ('description:0', 'light:0', 'composition:1'):
        page.check(f'dialog[open] [data-line="{line}"]')
    apply.click()
    page.wait_for_selector('#toasts button:has-text("Undo")', timeout=15000)
    now = style_json(TIN)
    assert now['light'] == original['light'] + ['dry run: one more light']
    assert now['composition'] == original['composition'] + ['dry run: a second new framing']
    assert now['description'].startswith(original['description']) and now['description'].endswith('one more sentence.')
    assert {k: v for k, v in now.items() if k not in ('light', 'composition', 'description')} \
        == {k: v for k, v in original.items() if k not in ('light', 'composition', 'description')}
    rec = next(e for e in reversed(json.loads((BASE / 'style-edits.json').read_text(encoding='utf-8'))) if e['style'] == TIN)
    assert rec['how'] == 'pictures' and len(rec['fed']) == 1, rec
    page.click('#toasts button:has-text("Undo")')
    page.wait_for_function("() => /Style edit undone/.test(document.body.innerText)", timeout=10000)
    assert style_json(TIN) == original and not [f for f in refs(TIN) if f in rec['fed']]
    watch.assert_clean('widen a style')


def test_widen_drops_what_the_style_already_says():
    """The guarantee is in the code: a repeated line, an unknown field or a second text addition never gets through."""
    import sys
    sys.path.insert(0, str(COPY / 'scripts'))
    import codex_text
    now = {'description': 'A grey harbour.', 'light': ['soft dusk'], 'mood': ['calm']}
    got = codex_text.widened(now, {'add': {'light': ['Soft dusk', 'hard noon'], 'description': ['Fog too.', 'More.'], 'palette': ['#000000'], 'mood': ['calm']}})
    assert got == {'light': ['hard noon'], 'description': ['Fog too.']}, got


def test_the_palette_only_changes_for_edits_from_pictures(page):
    """Words and Codex edits cannot touch the colours; pictures need a draft; a pictures edit cannot fake palettes."""
    status, text = post(page, 'style/apply', {'style': TIN, 'changes': {'palette': ['#111111', '#222222', '#333333']}, 'change': 'x', 'how': 'words'})
    assert status == 400 and 'cannot be edited' in str(text), text
    status, text = post(page, 'style/apply', {'style': TIN, 'changes': {'palette': ['#111111', '#222222', '#333333']}, 'change': 'x',
                                              'how': 'pictures', 'draft': '123'})
    assert status == 404 and 'gone' in str(text), text
    status, text = post(page, 'style/propose', {'style': TIN, 'images': ['data:image/png;base64,iVBORw0KGgo='] * 9})
    assert status == 400 and '8 images at most' in str(text)
    status, text = post(page, 'style/propose', {'style': TIN})
    assert status == 400 and 'say what should change' in str(text)


DROP_JS = """([kind, n, sel]) => {
  const dt = new DataTransfer();
  for (let i = 0; i < n; i++) {
    const c = document.createElement('canvas'); c.width = c.height = 32;
    const g = c.getContext('2d'); g.fillStyle = `hsl(${i * 40},60%,50%)`; g.fillRect(0, 0, 32, 32);
    const b = atob(c.toDataURL('image/png').split(',')[1]); const a = new Uint8Array(b.length);
    for (let j = 0; j < b.length; j++) a[j] = b.charCodeAt(j);
    dt.items.add(new File([a], `${kind}-${i}.png`, { type: 'image/png' }));
  }
  const el = document.querySelector(sel);
  const ev = kind === 'paste' ? new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })
    : new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true });
  el.dispatchEvent(ev);
}"""


def test_drop_and_paste_add_pictures_and_a_ninth_is_refused_kindly_at_768(page):
    page.set_viewport_size({'width': 768, 'height': 1024})
    go(page, f'/styles/{TIN}')
    page.locator(f'#style-{TIN}').locator('button', has_text='Change this style…').click()
    page.wait_for_selector('dialog[open] .se-pics')
    tiles = "() => document.querySelectorAll('dialog[open] .se-pics .ref-tile').length"
    page.evaluate(DROP_JS, ['drop', 3, 'dialog[open] .drop-zone'])
    page.wait_for_function(f'({tiles})() === 3')
    page.evaluate(DROP_JS, ['paste', 3, 'dialog[open] textarea'])   # paste bubbles up to the dialog
    page.wait_for_function(f'({tiles})() === 6')
    page.evaluate(DROP_JS, ['drop', 5, 'dialog[open] .drop-zone'])  # only 2 fit
    page.wait_for_function(f'({tiles})() === 8')
    assert 'added the first 2, left out drop-2.png, drop-3.png and drop-4.png' in page.inner_text('#toasts')
    assert page.locator('dialog[open] .drop-add').count() == 0      # full: no "Add another"
    page.evaluate(DROP_JS, ['drop', 1, 'dialog[open] .drop-zone'])  # a 9th
    page.wait_for_selector('#toasts :text("left out drop-0.png")')
    assert page.evaluate(f'({tiles})()') == 8
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("""() => { const a = document.querySelector('dialog[open] article').getBoundingClientRect();
        return a.left >= 0 && a.right <= innerWidth; }""")
