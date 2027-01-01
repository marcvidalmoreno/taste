"""A picture's prompt, rewritten for Midjourney: what the picture shows and how it looks, as plain description.

The app's prompts are written for ChatGPT: labelled parts, hex colours, an "Avoid" list, and sentences that point at
an attached picture. Midjourney draws whatever it reads, so those words would end up in the image. Rules only, no AI:
the answer is there at once and costs nothing. Used by GET /api/midjourney (Copy for Midjourney, both large views).
"""
import colorsys, re

LIMIT = 4096                  # characters V9 takes (the default since 9 Dec 2026)
LABELS = ['Light', 'Composition', 'Medium', 'Mood', 'Detail', 'Palette', 'Lean towards', 'Avoid', 'Wildcard', 'Anatomy', 'Colours']
NOTES = re.compile(r'Style notes(?: \([^)]*\))?:\s*')
SHAPE = re.compile(r'^(?:(?:Wide|Portrait|Square|Tall) [^.:]*(?::[^.]*)?\.)\s*')
BODY = re.compile(r'exactly two arms|arms start at|five fingers|feet point in the direction', re.I)
NO_ALWAYS = ['text', 'logos', 'watermark']
NO_MAX = 15                   # exclusions in one prompt
# Never in --no: Midjourney's filter reads each word alone ("no revealing clothes" can read as a request for nudity).
NO_SKIP = re.compile(r'\b(?:text|word|letter|logo|watermark|people|person|figure|face|eyes|hand|finger|arm|leg|limb|skin|cloth|dress|'
                     r'linger|nud|sex|explicit|vulgar|child|minor|youth|young|likeness|named|actor|artist|character|famous|copies|public|weapon|blood|gore)', re.I)
# Sentences that talk about an attached picture or to the model, not about the image.
TALK = re.compile(r'\b(?:of|as|to|from|if) the seed\b|\bthe seed(?: as|,|;|\.| is)|\battached (?:image|picture)|\boriginal prompt\b|\bstyle notes\b|'
                  r'\bKeep the seed\b|^Keep everything else|^The reference is a starting point|^Reinterpret boldly|^Do not play it safe|^No text, no logos', re.I)
RATIOS = [(1, 1), (5, 4), (4, 3), (3, 2), (16, 9), (2, 1), (21, 9), (4, 5), (3, 4), (2, 3), (9, 16)]


def colour_name(hexa):
    """A plain colour word for #rrggbb: nothing in Midjourney's docs says it reads hex codes."""
    r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    h *= 360
    if l < .13:
        return 'near-black'
    if s < .12 or (l > .88 and s < .5):
        return 'charcoal' if l < .3 else 'mid grey' if l < .6 else 'pale grey' if l < .85 else 'cream' if 20 < h < 75 and s > .1 else 'off-white'
    tone = 'deep ' if l < .3 else 'pale ' if l > .72 else 'dusty ' if s < .35 else ''
    if h < 45 and l < .4 or (15 <= h < 45 and s < .35 and l < .62):
        return ('dark ' if l < .25 else 'dusty ' if s < .3 else '') + 'brown'
    if 20 <= h < 50 and l >= .6 and s < .6:
        return 'sand' if l < .8 else 'cream'
    for top, name in ((12, 'red'), (24, 'rust orange'), (42, 'orange'), (52, 'amber'), (68, 'yellow'), (95, 'olive green'), (160, 'green'),
                      (195, 'teal'), (225, 'blue'), (250, 'indigo'), (290, 'violet'), (335, 'pink'), (361, 'red')):
        if h < top:
            return tone + name


def parts(text):
    """{label: text} of one style block; '' holds the words before the first label."""
    cut = re.split(r'(?<!\S)(' + '|'.join(LABELS) + r'):\s*', text)
    out = {'': cut[0].strip()}
    for k, v in zip(cut[1::2], cut[2::2]):
        out.setdefault(k, v.strip())
    return out


def tidy(s):
    s = re.sub(r'\s+', ' ', s).strip(' ;')
    s = re.sub(r'\.(\s*\.)+', '.', re.sub(r'\.;', '.', s))
    return s.strip()


def sentence(s):
    s = tidy(s).rstrip('.')
    return s[:1].upper() + s[1:] + '.' if s else ''


def ratio(w, h):
    if not (w and h):
        return '16:9'
    return '%d:%d' % min(RATIOS, key=lambda r: abs(r[0] / r[1] - w / h))


def said(rx, text):
    """The last match: in a remix of a remix the newest change counts."""
    found = re.findall(rx, text)
    return found[-1] if found else ''


def exclusions(avoid):
    """The short, safe things of a style's Avoid list, for --no (Marc's pick, 31 Dec 2026)."""
    out = []
    for x in re.split(r'[;,]|\band\b|\bor\b', re.sub(r'No text, no logos.*$', '', avoid)):
        x = re.sub(r'^(?:an?|the|including|any) ', '', x.strip(' .')).lower().replace('3d', '3D')
        n = len(x.split())
        if 1 <= n <= 3 and not NO_SKIP.search(x) and (n > 1 or re.search(r'([^s]s|ism|neon)$', x)) and x not in out:
            out.append(x)
    return out[:NO_MAX - len(NO_ALWAYS)]


def convert(prompt, width=0, height=0, scene='', short=False):
    """The prompt as Midjourney takes it. scene: what the picture shows, when the prompt itself never says it (it was
    made from a picture). short: the scene, medium, light, framing, mood and colours only."""
    p = SHAPE.sub('', re.sub(r'\s+', ' ', prompt or '').strip())
    new_subject = said(r'the subject to: (.+?)\.+(?= |$)', p)
    new_framing = said(r'the composition to (.+?)(?:\.(?= |$)| and the )', p)
    new_palette = said(r'the colour palette to these colours, dark to light: ([#0-9a-fA-F, ]+)', p)
    asked = list(dict.fromkeys(re.findall(r'In every image(?:, and above the style notes)?: (.+?)\.(?= [A-Z]|$)', p)
                              + re.findall(r'One bold turn in this image[^:]*: (.+?)\.(?= [A-Z]|$)', p)))   # a Wild remix
    base, *notes = NOTES.split(p)
    subject = re.search(r'Subject:\s*(.+?)\.+(?= |$)', base)
    first = base[subject.end():] if subject else base
    first = re.split(r'\s*(?:Keep (?:everything else of |(?:the [a-z, ]+? of )?the (?:seed|original prompt)\b)|Same kind of scene as |Change: |Change the (?:colour|subject|light|composition)|One bold turn |In every image)', first)[0]
    if not subject and not scene and not notes and not re.search(r'(?:Light|Medium|Palette): ', first):
        scene, first = first, ''   # a prompt written by hand: all of it is the scene
    look, old = parts(notes[-1] if notes else first), parts(first) if notes else {}   # the newest style notes win
    wild = re.sub(r'^push the [\w ]+? to an extreme:\s*', '', look.get('Wildcard') or old.get('Wildcard') or '')
    colours = re.sub(r'\s*\([^)]*\)', '', new_palette or look.get('Palette') or look.get('Colours') or '').strip(' .')
    if '#' in colours:
        colours = ', '.join(dict.fromkeys(colour_name(c) for c in re.findall(r'#[0-9a-fA-F]{6}', colours)))
    lean = [x for x in re.split(r';\s*', look.get('Lean towards', '')) if x and not BODY.search(x)]
    said_parts = [new_subject or (subject and subject.group(1)) or scene, not short and look[''], look.get('Medium'), look.get('Light'),
                  new_framing or look.get('Composition'), look.get('Mood'), not short and look.get('Detail'), wild, *asked,
                  colours and f'Colour palette of {colours}', *([] if short else lean)]
    text = ' '.join(sentence(x) for x in said_parts if x)
    text = re.sub(r' in every (?:image|picture)\b', '', text, flags=re.I)
    text = re.sub(r'#[0-9a-fA-F]{6}\b', lambda m: colour_name(m.group()), text)
    text = tidy(' '.join(s for s in re.split(r'(?<=\.)\s+', text) if not TALK.search(s)).replace('--', '–'))
    tail = f" --no {', '.join(NO_ALWAYS + exclusions(look.get('Avoid', '')))} --ar {ratio(width, height)}"
    while len(text) + len(tail) > LIMIT:   # whole sentences go, from the end: the scene is first
        shorter = text.rstrip('.').rpartition('. ')[0]
        text = f'{shorter}.' if shorter else text[:LIMIT - len(tail)]
    return (text + tail).strip()
