"""Text jobs for Codex CLI (ChatGPT plan, no API key): fresh subjects for a style, or a rewritten image prompt.

Usage (from the project root):
  .venv/Scripts/python -I scripts/codex_text.py subjects --style <style> [--n 4] [--hint "winter, at night"] [--wild]
  .venv/Scripts/python -I scripts/codex_text.py rewrite --prompt "<old prompt>" --change "<what should change>"
        [--keep subject,palette,composition,light]
  .venv/Scripts/python -I scripts/codex_text.py rewrite --image <file> --change "<what should change>" [--style <style>]
        # no prompt on record: Codex looks at the image and writes a prompt for it with the change made (23 Nov 2026)
  .venv/Scripts/python -I scripts/codex_text.py style --style <style> --change "<what should change>"
  .venv/Scripts/python -I scripts/codex_text.py distil --style <style> --ratings <ratings.json>
        # ratings.json: [{"rating": "keep"|"no", "why": "...", "change": "...", "prompt": "..."}], the ratings of this
        # style since the last distil; answers like style (a proposal), or {"changes": {}} when nothing should change
  .venv/Scripts/python -I scripts/codex_text.py new --images ref-1.jpg [ref-2.jpg ...] [--name "..."] [--notes "..."]
        # a whole new style from 1-4 reference images (Codex looks at them); answers {"style": {...}, "summary": "..."}
  .venv/Scripts/python -I scripts/codex_text.py fork --style <style> --change "<what should differ>" [--name "..."]
        # a variant of a style (24 Nov 2026): answers {"style": {...whole style, parent's shape...}, "summary": "..."}
  .venv/Scripts/python -I scripts/codex_text.py merge --styles a,b[,c,d] [--name "..."] [--note "what to take from each"]
        # a blend of 2-4 styles (20 Dec 2026): answers {"style": {...every field any source has...}, "base": {...}, "summary": "..."}
  .venv/Scripts/python -I scripts/codex_text.py compose --text "<what Marc wants>" --palette "#112233,#aabbcc" --ratio "<sentence>"
        # palette only, no style (24 Nov 2026): Codex writes the whole prompt from Marc's text and the palette
  .venv/Scripts/python -I scripts/codex_text.py name --batch <folder> [--parent "<title>"] [--source <batch>/<file>] [--avoid "<t1>|<t2>"]
        # a 2-4 word title from what the batch shows (21 Dec 2026); always the local model, never Codex; {"title": "..."}
  add --dry-run to any of them: no Codex call, a stand-in answer at once (for trying the web app)
  add --local to subjects, rewrite (with --prompt) or compose: a local Ollama model writes it instead of Codex, no
        tokens (the web app's "Local only", 25 Nov 2026). It waits for ComfyUI's images, unloads its models and calls
        Ollama with keep_alive 0, so the two never hold the laptop's shared memory at once. Model: TASTE_TEXT_MODEL, else the
        first of LOCAL_TEXT_MODELS that Ollama has.

Prints one JSON object on stdout: {"subjects": [...]}, {"prompt": "...", "summary": "..."} or, for style,
{"changes": {<field>: <new value>}, "summary": "..."}: a proposal only. This script never writes the style; the web
app shows the proposal and applies it after Marc's OK (21 Nov 2026).

Added 21 Nov 2026 (Marc chose "Codex text + queue"): Codex may write subjects and prompts, never style files.
The taste stays with Claude Code: these jobs read taste/styles/*.json and taste/taste.json, write nothing there.
One fresh `codex exec` per job, read-only sandbox, in an empty folder (generated/codex/.text/), low reasoning:
about 10-30 s. One line per job goes to generated/codex/text-runs.csv (git-ignored).
"""
import argparse, csv, datetime, json, os, random, re, shutil, subprocess, sys, time, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import codex_models  # noqa: E402
BASE = ROOT / 'generated' / 'codex'
WORK = BASE / '.text'
LOG = BASE / 'text-runs.csv'
OLLAMA = 'http://127.0.0.1:11434'
LOCAL_TEXT_MODELS = ['qwen3:8b', 'qwen2.5-coder:7b', 'qwen2.5-coder:14b']   # first one installed wins
LOCAL = [False]   # --local: ask() goes to Ollama

SUBJECTS = """You write subjects for image prompts. Do not run commands, do not read or write files. Answer with JSON only.

Style: {name}
What it is: {description}
Medium: {medium}
Subjects that fit (examples, do not repeat them): {examples}
Never: {avoid}
Already used recently (do not repeat or closely echo): {recent}
Marc rated these up (go further in their direction, new scenes, not copies): {liked}
Marc rated these down (steer away from what they have in common): {disliked}
{hint}
Write {n} new subjects for this style. Each one: a concrete scene in 8-20 words, different from the others in place,
scale and main shape. No text, letters, logos, brands, real named people or characters from films, games or comics.
Answer exactly: {{"subjects": ["...", "..."]}}"""

# Experimental runs (23 Nov 2026): subjects pushed a bit to the extreme, still recognisably this style.
WILD = ('This is an experimental run: push each subject a bit to the extreme. Unusual places, odd scales, surprising '
        'pairings, strange weather or times, a touch of the surreal; still something this style could paint. '
        'Make them clearly bolder than the examples and the subjects used before.\n')

REWRITE = """You edit one image prompt. Do not run commands, do not read or write files. Answer with JSON only.

Old prompt:
{prompt}

What Marc wants changed: {change}
Keep as it is: {keep}

Rewrite the prompt so it makes that change and nothing else. Keep its structure (first the ratio sentence, then
"Subject: ...", then the style notes) and keep every part that the change does not touch word for word.
If the change contradicts a style note, change that note too. No text, logos or real named people.
Answer exactly: {{"prompt": "<the new prompt>", "summary": "<what you changed, under 15 words>"}}"""

DESCRIBE = """You write one image prompt. Do not run commands, do not read or write files. Answer with JSON only.

The attached image has no prompt on record. Write a prompt that would make an image like it, with this change made:
{change}
Keep as it is: {keep}
{style}
Structure: first one sentence with the ratio and use (e.g. "Wide 16:9 desktop wallpaper." or "Tall 9:16 phone
wallpaper.", matching the image's shape), then "Subject: ..." (what the image shows, with the change made), then
"Style notes: ..." (medium, light, composition, palette, mood, as the image shows them). Plain, concrete words.
Never name artists, studios, brands or real people. No text or logos.
Answer exactly: {{"prompt": "<the prompt>", "summary": "<what you changed against the image, under 15 words>"}}"""


# Palette only (24 Nov 2026): no style, Marc writes what he wants in his own words and picks a palette in New run.
COMPOSE = """You write one image prompt from a short text. Do not run commands, do not read or write files. Answer with JSON only.

What Marc wants: {text}
Palette (use these colours and nothing far from them): {palette}

Write the prompt an image model will follow. Structure: first exactly this sentence: "{ratio}", then
"Subject: ..." (what the image shows, concrete, from Marc's text), then "Style notes: ..." (medium, light,
composition, mood and texture that suit the text; then "Palette: " with the colours above, as hex codes, and how
they are used). Keep everything Marc asked for; add only what the text leaves open. Plain, concrete words, under
120 words. Never name artists, studios, brands or real people. End with "No text, no logos, no watermark."
Answer exactly: {{"prompt": "<the prompt>", "summary": "<what you added to the text, under 15 words>"}}"""


STYLE = """You edit the written description of one visual style that an image model follows. Do not run commands,
do not read or write files. Answer with JSON only.

The style now (JSON):
{style}

What Marc wants changed, after looking at images made with it: {change}

Change only the fields that need it, with the smallest edit that makes the change felt in every image (the
model reads description, light, composition, medium, mood, detail, prefer and avoid; light, composition and mood
are lists of alternatives, one picked per image, so a change meant for every image may need each item, or a
line in "prefer" or "avoid"). Keep each field's type (a list stays a list of short phrases). Keep the language
plain and concrete. Never add text, logos, real named people or named artists.
Answer exactly: {{"changes": {{"<field>": <new value>, ...}}, "summary": "<what you changed, under 20 words>"}}"""

STYLE_PICTURES = """You shift the written description of one visual style that an image model follows, towards some
pictures. Do not run commands, do not read or write files. Answer with JSON only.

The style now (JSON):
{style}

The attached pictures show where Marc wants the style to go: a clear shift towards what they share (medium, line and
edge, light, colour, composition, mood, texture), not a copy of them and not a new style. What Marc says about them
(may be empty; his words steer what to take from the pictures): {change}

Rewrite every field the pictures touch, so the shift is felt in every image made with the style (the model reads
description, light, composition, medium, mood, detail, prefer and avoid; light, composition and mood are lists of
alternatives, one picked per image, so a shift meant for every image may need each item, or a line in "prefer" or
"avoid"). Keep every field the pictures do not touch word for word, and leave it out of the answer. Keep each field's
type (a list stays a list of short phrases). Describe the look itself, so the style still works for any subject.
Plain, concrete words. Never add text, logos, real named people or named artists, and never write "in the style of".
The colours are handled elsewhere: do not write a palette.
Answer exactly: {{"changes": {{"<field>": <new value>, ...}}, "summary": "<what shifted, under 25 words>"}}"""

# Widen (28 Dec 2026): the pictures add to a style, nothing in it is rewritten. Codex answers with additions only and
# widened() appends them, so a line Marc already has can never be lost, whatever Codex writes.
STYLE_WIDEN = """You widen the written description of one visual style that an image model follows, with what some pictures
bring. Do not run commands, do not read or write files. Answer with JSON only.

The style now (JSON):
{style}

Marc likes the style as it is. The attached pictures show something he also wants it to be able to do. What he says
about them (may be empty; his words steer what to take from the pictures): {change}

Write only additions; everything in the style stays word for word and your lines are put after it. Find what the
pictures bring that the style does not say yet (shapes, light, depth, framing, surface) and leave out what it already
says. How the model reads the fields:
- "light", "composition", "mood" are alternatives, one picked per image: a new line is one more option. Add 1 or 2 to
  light, 1 to 3 to composition, at most 1 to mood. Each works alone and fits the rest of the style.
- "subjects" are example scenes: add 1 to 3 that show what is new, invented, never the scene of a picture itself.
- "prefer" and "avoid" go into every image: add at most 2 and 1, only if needed. Never contradict or narrow a line
  that is there; write a new shape as one option among the others ("Some towers may ..."), not as the rule.
- "description", "camera_or_medium", "texture_detail": at most one short sentence or phrase to add to the end, and
  only if the style reads incomplete without it. Leave "camera_or_medium" out unless the medium itself is wider.
Leave out every field with nothing to add. Plain, concrete words. Never add text, logos, real named people or named
artists, ignore any lettering in the pictures, and never write "in the style of". Do not write a palette.
Answer exactly: {{"add": {{"<field>": ["<new line>", ...], ...}}, "summary": "<what the style can do now that it could not, under 25 words>"}}"""

# Batch titles (21 Dec 2026): a 2-4 word title from what is in a batch, written by the local model only.
NAME = """You give one short title to a batch of AI-made pictures so its owner finds it again among hundreds of others.
Do not run commands, do not read or write files. Answer with JSON only.

What the pictures show (one line each):
{subjects}
{derived}
Write the title: 2 to 5 words naming the concrete things in the pictures: the main object, creature, person or place,
with one telling detail when it helps (a material, a colour, a time of day). Good: "Orbital foundry", "Robot and child
on a beach", "Striped cell maze", "Woman on a sea terrace", "Radio dishes at night". If the lines show different things,
name the two that stand out ("Robot, radio dishes"), never a vague theme above them.
Never vague category words such as structures, forms, elements, shapes, scenes, spaces, moments, landscapes,
infrastructure, celestial, digital, cosmic, urban, nightscape, frames, bodies. Never ethereal, symphony, tapestry,
whispers, journey, dreamscape. No style names, no image-model names, no brands, no real people. Capital letter on the
first word only. No quotes, no full stop, no colon.
{change_rule}{avoid}Answer exactly: {{"title": "<the title>"}}"""
NAME_DERIVED = """
These pictures were remade from {parent}. What was changed (one line each, some repeat):
{change}
"""
NAME_CHANGE_RULE = ('Because they were remade, the title is the earlier title (cut to 1-3 words) + a comma + the actual '
                    'change in 1-3 plain words, taken from the lines above: "Glasshouse, warmer light"; "Foundry, brown '
                    'and cream"; "Terrace, closer view"; "Foundry, now an archive"; "Woman on a bed, anatomy fixed". '
                    'Never "new colours" or "new composition" when the lines say which colours or which view; '
                    'with several changes, name the most visible one or two.\n')
NAME_AVOID = ('These titles are taken by related batches; yours must differ from each, by a detail true for these '
              'pictures:\n{taken}\n')
BAD_WORDS = ('ethereal', 'symphony', 'tapestry', 'whisper', 'journey', 'dreamscape', 'undefined')

EDITABLE = ('description', 'light', 'composition', 'camera_or_medium', 'mood', 'texture_detail', 'prefer', 'avoid',
            'subjects')


def style_info(key):
    p = ROOT / 'taste' / 'styles' / f'{key}.json'
    if not p.exists():
        sys.exit(f'unknown style "{key}"')
    return json.load(open(p, encoding='utf-8'))


def example_style(key='quiet-landscapes'):
    """The worked example shown to Codex for a new style. It still works when that style is archived or deleted
    (25 Nov 2026: archiving quiet-landscapes broke "Propose the style")."""
    styles = ROOT / 'taste' / 'styles'
    for p in (styles / f'{key}.json', styles / 'archived' / f'{key}.json', *sorted(styles.glob('*.json'))):
        if p.exists():
            return json.load(open(p, encoding='utf-8'))
    sys.exit('no style to show Codex as an example')


def recent_subjects(style, limit=40):
    """Subjects already used for this style, newest first (from the 'Subject: ...' part of logged prompts)."""
    runs = BASE / 'runs.csv'
    if not runs.exists():
        return []
    out = []
    for r in csv.DictReader(open(runs, encoding='utf-8')):
        if r.get('style') == style:
            m = re.search(r'Subject: (.+?)\.(?: |$)', r.get('prompt') or '')
            if m:
                out.append(m.group(1))
    return list(dict.fromkeys(reversed(out)))[:limit]


def ollama(path, body=None, timeout=10):
    import urllib.request
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def local_model():
    """The Ollama model for text jobs; starts Ollama hidden if it isn't running."""
    try:
        have = [m['name'] for m in ollama('/api/tags')['models']]
    except OSError:
        subprocess.Popen(['ollama', 'serve'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=0x08000000 if sys.platform == 'win32' else 0)
        for _ in range(20):
            time.sleep(1)
            try:
                have = [m['name'] for m in ollama('/api/tags')['models']]
                break
            except OSError:
                continue
        else:
            sys.exit('Ollama is not running and did not start')
    want = os.environ.get('TASTE_TEXT_MODEL')
    for m in ([want] if want else []) + LOCAL_TEXT_MODELS:
        if m in have:
            return m
    sys.exit('no local text model in Ollama (wanted one of: ' + ', '.join(LOCAL_TEXT_MODELS) + ')')


def ask_local(task, text):
    """One Ollama call, JSON answer, keep_alive 0 (unloads right after). First ComfyUI finishes its images and unloads
    its models (local_run.make_room); TASTE_COMFY_WAIT shortens how long that may take, in seconds."""
    why, start = '', time.time()
    try:
        sys.path.insert(0, str(ROOT / 'scripts'))
        import local_run
        why = local_run.make_room(int(os.environ.get('TASTE_COMFY_WAIT') or local_run.QUEUE_WAIT))
    except Exception:
        pass
    if why:
        log(f'{task} (local)', round(time.time() - start), False)
        sys.exit(why)
    model = local_model()
    start = time.time()
    try:
        d = ollama('/api/generate', {'model': model, 'prompt': text, 'stream': False, 'format': 'json',
                                     'keep_alive': 0, 'think': False, 'options': {'temperature': 0.8}}, timeout=300)
    except OSError as e:
        log(f'{task} (local)', round(time.time() - start), False)
        sys.exit(f'the local model ({model}) gave no answer: {e}')
    secs = round(time.time() - start)
    answer = d.get('response', '')
    log(f'{task} (local {model})', secs, bool(answer.strip()))
    if not answer.strip():
        sys.exit(f'the local model ({model}) gave no answer')
    return answer, secs


def ask(task, text, effort='', images=(), role='style'):
    """One codex exec, read-only, empty folder, images attached if any. Returns (answer text, seconds).
    With --local (text only): the local Ollama model instead."""
    if LOCAL[0]:
        if images:
            sys.exit('looking at an image uses ChatGPT tokens – turn off Local only')
        return ask_local(task, text)
    WORK.mkdir(parents=True, exist_ok=True)
    out = WORK / f'answer-{uuid.uuid4().hex}.txt'   # never shared: two calls can start in the same millisecond
    model, normal = codex_models.ROLES[role]
    cmd = codex_models.command(shutil.which('codex') or 'codex', model, effort or normal)
    cmd += ['-s', 'read-only', '-o', str(out)]
    for img in images:
        cmd += ['-i', img]
    start = time.time()
    res = subprocess.run(cmd, input=text, cwd=WORK, capture_output=True, text=True, encoding='utf-8',
                         errors='replace', timeout=300)
    secs = round(time.time() - start)
    answer = out.read_text(encoding='utf-8') if out.exists() else ''
    out.unlink(missing_ok=True)
    session = codex_models.session_log(Path.home() / '.codex', codex_models.session_id(res.stderr))
    log(task, secs, bool(answer.strip()), *(codex_models.cost(session) if session else (model, '', '')))
    if not answer.strip():
        sys.exit(no_answer(res.stderr or res.stdout or '', res.returncode))
    return answer, secs


TEXT_HEADER = ['date', 'time', 'task', 'seconds', 'ok', 'model', 'tokens', 'credits']


def log(task, secs, ok, model='', tokens='', credits=''):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    codex_models.with_columns(LOG, TEXT_HEADER)
    new = not LOG.exists()
    with open(LOG, 'a', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(TEXT_HEADER)
        now = datetime.datetime.now()
        w.writerow([now.date().isoformat(), now.strftime('%H:%M'), task, secs, 'yes' if ok else 'no', model, tokens, credits])


def parse_json(answer):
    m = re.search(r'\{.*\}', answer, re.S)
    if not m:
        sys.exit('Codex answered without JSON: ' + answer.strip()[:200])
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        sys.exit('Codex answered with broken JSON: ' + answer.strip()[:200])


def no_answer(raw, code):
    """The line the app shows when Codex wrote nothing (19 Dec 2026). Its usage limit reads in plain words with when
    to try again, found anywhere in Codex's output: the raw last line was cut before the time and carried upgrade
    links. The app still spots "usage limit" and "try again at" in it (the queue waits, the time shows)."""
    import re
    if 'usage limit' in raw.lower():
        m = re.search(r'try again (at [^.\n]+|in [^.\n]+)', raw, re.I)
        return f'Codex hit its usage limit, try again {m.group(1).strip()}. Nothing was spent.' if m \
            else 'Codex hit its usage limit, try again later. Nothing was spent.'
    tail = raw.strip().splitlines()[-1:] or ['no answer']
    return f'Codex gave no answer (exit {code}): {tail[0][:200]}'


def clean(s, n=300):
    return ' '.join(str(s).split())[:n]


def subjects(a):
    s = style_info(a.style)
    if a.dry_run and 'e2e usage limit' in a.hint:   # the regression check's stand-in for Codex at its limit (17 Dec 2026)
        sys.exit(no_answer('ERROR: You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), visit '
                           'https://chatgpt.com/settings/usage to purchase more credits or try again at 9:45 PM.', 1))
    if a.dry_run:
        pool = list(s.get('subjects') or ['a quiet scene that suits the style'])
        random.shuffle(pool)
        return {'subjects': [f'{pool[i % len(pool)]} (dry run)' for i in range(a.n)], 'seconds': 0, 'dry_run': True}
    try:   # what Marc's thumbs said about earlier subjects of this style (scripts/leaning.py)
        sys.path.insert(0, str(ROOT / 'scripts'))
        from leaning import leaning
        lean = leaning(a.style)
    except Exception:
        lean = {}
    text = SUBJECTS.format(name=s.get('name', a.style), description=s.get('description', ''),
                           medium=s.get('camera_or_medium', ''), examples='; '.join(s.get('subjects') or []),
                           avoid='; '.join(s.get('avoid') or []) or 'nothing listed',
                           recent='; '.join(recent_subjects(a.style)) or 'none yet',
                           liked='; '.join(lean.get('liked_subjects') or []) or 'none yet',
                           disliked='; '.join(lean.get('disliked_subjects') or []) or 'none yet',
                           hint=f'Marc asks for: {a.hint}\n' if a.hint else '', n=a.n)
    answer, secs = ask(f'subjects{"-wild" if a.wild else ""}:{a.style}', text, role='light')
    got = [clean(x, 200) for x in parse_json(answer).get('subjects', []) if str(x).strip()]
    if not got:
        sys.exit('Codex returned no subjects')
    return {'subjects': got[:a.n], 'seconds': secs}


def rewrite(a):
    keep = a.keep or 'everything the change does not touch'
    if not a.prompt and not a.image:
        sys.exit('give --prompt or --image')
    if a.dry_run:
        old = a.prompt or 'Wide 16:9 desktop wallpaper. Subject: what the image shows (dry run).'
        return {'prompt': f'{old} Change: {a.change}.', 'summary': f'dry run: added "{a.change}"', 'seconds': 0,
                'dry_run': True}
    if a.prompt:
        answer, secs = ask('rewrite', REWRITE.format(prompt=a.prompt, change=a.change, keep=keep), role='light')
    else:   # no prompt on record: Codex looks at the image and writes one with the change made
        style = ''
        if a.style:
            s = style_info(a.style)
            style = (f'It was made in this style, use it for the style notes: {s.get("description", "")} '
                     f'Medium: {s.get("camera_or_medium", "")}\n')
        answer, secs = ask('describe', DESCRIBE.format(change=a.change, keep=keep, style=style),
                           images=[str(Path(a.image).resolve())], role='light')
    d = parse_json(answer)
    prompt = clean(d.get('prompt', ''), 3000)
    if not prompt:
        sys.exit('Codex returned an empty prompt')
    return {'prompt': prompt, 'summary': clean(d.get('summary', ''), 160), 'seconds': secs}


_ROWS = {}


def runs_rows():
    """runs.csv rows by batch, read once per call of the script."""
    if not _ROWS:
        runs = BASE / 'runs.csv'
        _ROWS['by'] = {}
        if runs.exists():
            for r in csv.DictReader(open(runs, encoding='utf-8')):
                _ROWS['by'].setdefault(r.get('batch'), []).append(r)
    return _ROWS['by']


def colour_word(h):
    """'#2a221f' -> 'dark brown': a rough plain name, enough for a title."""
    import colorsys
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    deg = hue * 360
    if light < 0.1:
        return 'black'
    if light > 0.93:
        return 'white'
    if sat < 0.12:
        return 'grey' if light < 0.75 else 'pale grey'
    name = next(n for top, n in ((15, 'red'), (45, 'orange'), (68, 'yellow'), (165, 'green'), (200, 'teal'),
                                 (255, 'blue'), (290, 'violet'), (335, 'pink'), (361, 'red')) if deg < top)
    if name in ('red', 'orange', 'yellow') and light < 0.45 and sat < 0.7:
        name = 'brown'
    elif name in ('orange', 'yellow') and light > 0.75:
        name = 'cream'
    elif name in ('red', 'orange', 'yellow') and sat < 0.35:
        name = 'tan'
    return ('dark ' if light < 0.3 and name != 'brown' else 'pale ' if light > 0.78 and name != 'cream' else '') + name


def hex_words(text):
    """A list of hex colours in a change line becomes plain colour names, once each."""
    def words(m):
        names = list(dict.fromkeys(colour_word(h) for h in re.findall(r'#[0-9a-fA-F]{6}', m.group(0))))
        return ', '.join(names)
    return re.sub(r'#[0-9a-fA-F]{6}(?:\s*,\s*#[0-9a-fA-F]{6})*', words, text)


def prompt_subject(prompt):
    """The subject a prompt was written for: 'Subject: ...' when it says so, '' for a remix prompt (its subject is the
    seed's), else its first sentence that is not the format line ('Wide 16:9 desktop wallpaper.')."""
    p = (prompt or '').replace('\ufffd', "'")
    m = re.search(r'Subject: (.+?)\.(?: |$)', p)
    if m:
        return m.group(1)
    if re.search(r'\bseed\b|\breference\b', p[:400]):
        return ''
    for sent in re.split(r'(?<=\.)\s+', p.strip()):
        if sent and not re.search(r'wallpaper|background|\b\d+:\d+\b|\bformat\b', sent, re.I):
            return sent.rstrip('.')
    return ''


def read_run(batch):
    try:
        return json.load(open(BASE / batch / 'run.json', encoding='utf-8')) or {}
    except (OSError, ValueError):
        return {}


def subjects_of(batch, stem=None, source=None, depth=0):
    """What the pictures of a batch (or one picture of it) show. A remix or variations batch whose prompts only say
    'keep the seed' shows what its source picture showed, so the source is followed, up to four steps back."""
    rec = read_run(batch)
    rows = [r for r in runs_rows().get(batch, []) if stem is None or r.get('name') == stem]
    subs = []
    if stem is None and isinstance(rec.get('subjects'), dict):
        for v in rec['subjects'].values():
            subs += [str(x) for x in v if str(x).strip()]
    if not subs:
        subs = [s for s in (prompt_subject(r.get('prompt')) for r in rows) if s]
    subs = [re.sub(r'^In every image, and above the style notes:\s*', '', s) for s in subs]
    src = rec.get('source') or source
    remade = any(re.search(r'\bseed\b', (r.get('prompt') or '')[:600]) for r in rows)
    if (not subs or remade) and depth < 4 and isinstance(src, dict) and src.get('batch') and src.get('batch') != batch:
        # a remade picture shows its source's subject; a 'Subject:' of its own is only what was asked on top
        subs = subjects_of(src['batch'], Path(str(src.get('file') or '')).stem or None, None, depth + 1) + subs
    return subs


def row_change(r, extra=''):
    """What one remade picture changed, in words: the runs.csv change ('remix: ...'), else the prompt's
    'change only ...' sentence; hex colours become colour names. The batch's extra text is said once, apart."""
    c = str(r.get('change') or '')
    if c.startswith('remix: '):
        c = c[7:]
        if extra:
            c = '; '.join(x for x in c.split('; ') if not extra.startswith(x[:40]))
    else:
        m = re.search(r'change only (?:the )?(.+?)(?:\.(?: |$)|$)', r.get('prompt') or '')
        c = m.group(1) if m else c
    c = re.sub(r'\s*(?:that suits|to match) the style notes', '', c)
    c = re.sub(r'^(?:the )?colour palette to these colours, dark to light:', 'colours:', hex_words(c))
    return clean(c, 140)


def batch_content(batch, source=None):
    """What a batch shows and what changed in it, from its folder: ([subjects], [changes], kind). run.json when the
    folder has one, else the runs.csv rows (older folders); `source` is the picture it was made from when run.json
    does not say (older variations batches). Reads only; nothing is written."""
    folder = BASE / batch
    if not batch or '/' in batch or '\\' in batch or not folder.is_dir():
        sys.exit(f'no batch "{batch}"')
    rec = read_run(batch)
    rows = runs_rows().get(batch, [])
    kind = rec.get('kind') or ('variations' if any(folder.glob('seed.*')) else 'batch')
    subs = subjects_of(batch, source=source)
    if not subs and rec.get('subject') and kind == 'batch':
        subs = [str(rec['subject'])]
    if not subs:   # nothing on record: what the styles look like, else the old title
        for k in (rec.get('styles') or list(dict.fromkeys(r.get('style') for r in rows if r.get('style'))))[:3]:
            try:
                d = json.load(open(ROOT / 'taste' / 'styles' / f'{k}.json', encoding='utf-8'))
                subs.append(re.split(r'(?<=[.:])\s', str(d.get('description') or ''))[0])
            except (OSError, ValueError):
                pass
        subs = [s for s in subs if s] or [str(rec.get('title') or batch)]
    subs = list(dict.fromkeys(clean(s.replace('\ufffd', "'"), 140) for s in subs))[:6]
    bits = []
    if kind in ('remix', 'variations'):
        if 'Redo of' in str(rec.get('title') or ''):
            bits.append('made again with the body fixed')
        else:
            bits += [row_change(r, str(rec.get('extra') or '')) for r in rows]
            if rec.get('move'):
                bits.append('a twist: ' + str(rec['move']).replace('-', ' '))
            if rec.get('extra'):
                bits.append('asked for: ' + clean(str(rec['extra']), 120))
            if kind == 'variations' and rec.get('subject'):
                bits.append('subject: ' + clean(str(rec['subject']), 120))
            if not [b for b in bits if b] and rec.get('changes'):
                bits += [str(c) for c in rec['changes']]
    bits = list(dict.fromkeys(b.strip() for b in bits if b and b.strip()))[:6]
    return subs, [b.replace('\ufffd', "'") for b in bits], kind


def name_title(raw, fallback=''):
    """A model's title cleaned up: 2-4 words, one capital, no quotes or end stop. '' when nothing usable."""
    t = ' '.join(str(raw or '').replace('"', '').replace('“', '').replace('”', '').replace(':', ',').split()).strip(' .,;')
    words = t.split()
    if len(words) > 6:
        t = ' '.join(words[:6]).rstrip(' ,;')
    if not t or any(b in t.lower() for b in BAD_WORDS):
        return fallback
    ws = t.split()
    if len(ws) > 1 and all(w[0].isupper() for w in ws):   # Title Case: first word only keeps its capital
        t = ' '.join([ws[0]] + [w[0].lower() + w[1:] for w in ws[1:]])
    return t[0].upper() + t[1:]


def name_job(a):
    src = None
    if a.source and '/' in a.source:
        sb, sf = a.source.split('/', 1)
        src = {'batch': sb, 'file': sf}
    subs, changes, kind = batch_content(a.batch, src)
    parent = clean(a.parent, 80)
    taken = [clean(t, 60) for t in (a.avoid or '').split('|') if clean(t, 60)][:12]
    if a.dry_run:
        base = clean(subs[0], 40) if subs else a.batch
        t = ' '.join(re.sub(r'[^\w ]', '', base).split()[:2]) or 'Dry run'
        return {'title': name_title(f'{parent.split(",")[0] if parent else t}{", " + changes[0][:20] if changes and parent else ""} (dry)'),
                'seconds': 0, 'dry_run': True}
    derived = ''
    if kind != 'batch' or parent:
        derived = NAME_DERIVED.format(parent=f'an earlier batch titled "{parent}"' if parent else 'one earlier picture',
                                      change='\n'.join('- ' + c for c in changes) or '- (not on record)')
    text = NAME.format(subjects='\n'.join('- ' + s for s in subs), derived=derived,
                       change_rule=NAME_CHANGE_RULE.replace('the earlier title', 'what the pictures show')
                       if derived and not parent else NAME_CHANGE_RULE if derived else '',
                       avoid=NAME_AVOID.format(taken='\n'.join('- ' + t for t in taken)) if taken else '')
    LOCAL[0] = True   # naming never goes to Codex
    answer, secs = ask(f'name:{a.batch}', text)
    t = name_title(parse_json(answer).get('title', ''))
    if not t:
        sys.exit('the local model gave no usable title')
    return {'title': t, 'seconds': secs}


def compose(a):
    palette = ', '.join(c for c in a.palette.split(',') if re.fullmatch(r'#[0-9a-fA-F]{6}', c.strip()))
    if not palette:
        sys.exit('give --palette as hex codes, e.g. #112233,#aabbcc,#ffffff')
    if a.dry_run:
        return {'prompt': f'{a.ratio} Subject: {a.text} (dry run). Style notes: Palette: {palette}. No text, no logos, no watermark.',
                'summary': 'dry run stand-in', 'seconds': 0, 'dry_run': True}
    answer, secs = ask('compose', COMPOSE.format(text=a.text, palette=palette, ratio=a.ratio), role='light')
    d = parse_json(answer)
    prompt = clean(d.get('prompt', ''), 3000)
    if not prompt:
        sys.exit('Codex returned an empty prompt')
    return {'prompt': prompt, 'summary': clean(d.get('summary', ''), 160), 'seconds': secs}


DISTIL = """You keep the written description of one visual style that an image model follows. Do not run commands,
do not read or write files. Answer with JSON only.

The style now (JSON):
{style}

Marc rated {n} images made with it since the last review ({ups} up, {downs} down). Each line: his thumb, his words
if any, what was picked for that image ("mix l2 c0 m3 p1" = option numbers of light, composition, mood, palette;
"x:" = one part pushed to an extreme; "lean" = picked by earlier ratings), and the prompt:
{ratings}

Find what the ups share and what the downs share. Propose the smallest edits to the style that would give more of
the first and less of the second in every future image: sharpen or replace an option that keeps getting thumbs down,
add a "prefer" line for what the ups share, an "avoid" line for what the downs share. Keep each field's type (lists
stay lists of short phrases), plain concrete language, no text, logos, real named people or named artists. If the
ratings are too few or too mixed to say anything, change nothing.
Answer exactly: {{"changes": {{"<field>": <new value>, ...}}, "summary": "<what the ratings say and what you changed, under 30 words>"}}"""


NEW = """You describe one visual style in words, so that an image model can reproduce the look. The attached
images are references Marc collected because they share a look he likes. Do not run commands, do not read or write
files. Answer with JSON only.

Marc's name for it: {name}
What draws Marc to them: {notes}

Describe the look itself (medium, line and edge, light, colour, composition, mood, texture), not just what the
images show, so the style works for any subject. Never name artists, illustrators, photographers, studios, brands,
real people, films or the source of the images, and never write "in the style of". Plain, concrete words.
- name: Marc's name if he gave one, else a short plain name (2-4 words)
- description: one or two sentences, what the style is
- palette: 5-7 hex colours seen in the references, dark to light (up to palette_size when that is more)
- palette_size: 7, or 8-12 only when Marc asks for more colours than usual (a rich, many-coloured palette)
- light, composition, mood: 4 alternatives each, every one true to the references, each clearly different
- camera_or_medium, texture_detail: one short phrase each
- prefer: 2-4 lines for what most defines the look
- avoid: 3-6 things that would break the look; always include "text and logos"
- subjects: 5 concrete scenes of 8-20 words that suit the style and are not copies of the references
- use: from "desktop", "teams", "phone", "post", the ones the look suits
Another style, for the form only:
{example}
Answer exactly: {{"style": {{"name": "...", "description": "...", "palette": ["#..."], "light": ["..."],
"composition": ["..."], "camera_or_medium": "...", "mood": ["..."], "texture_detail": "...", "prefer": ["..."],
"avoid": ["..."], "subjects": ["..."], "use": ["..."], "palette_size": 7}}, "summary": "<what the references share, under 25 words>"}}"""

NEW_LISTS = ('light', 'composition', 'mood', 'prefer', 'avoid', 'subjects')
NEW_TEXTS = ('name', 'description', 'camera_or_medium', 'texture_detail')
USES = ('desktop', 'teams', 'phone', 'post')


def new_fields(d):
    """A whole style from Codex's answer, typed like the files in taste/styles (lists stay lists)."""
    out = {}
    for k in NEW_TEXTS:
        v = d.get(k)
        out[k] = clean(' '.join(v) if isinstance(v, list) else v or '', 80 if k == 'name' else 1200)
    for k in NEW_LISTS:
        v = d.get(k) or []
        out[k] = [clean(x, 300) for x in (v if isinstance(v, list) else [v]) if clean(x, 300)][:8]
    out['palette'] = [x.lower() for x in (d.get('palette') or []) if re.fullmatch(r'#[0-9a-fA-F]{6}', str(x))][:12]
    out['use'] = [u for u in (d.get('use') or []) if u in USES] or ['desktop']
    if not any('text' in a.lower() for a in out['avoid']):
        out['avoid'].append('text and logos')
    return out


def new_style(a):
    images = [str(Path(p).resolve()) for p in a.images][:8]   # MAX_REFS in app.py
    if a.dry_run:
        name = a.name or 'New style (dry run)'
        return {'style': new_fields({
            'name': name, 'description': f'Dry run stand-in for {len(images)} reference image(s). {a.notes}'.strip(),
            'palette': ['#1d1c22', '#4a4652', '#8a7f8c', '#c9b8a8', '#efe6dc'],
            'light': ['soft dusk light', 'flat overcast light', 'low warm sun', 'cool moonlight'],
            'composition': ['one subject, wide empty space', 'low horizon', 'close crop', 'high viewpoint'],
            'camera_or_medium': 'flat digital illustration', 'mood': ['calm', 'wistful', 'quiet', 'hopeful'],
            'texture_detail': 'clean flat shapes, faint grain', 'prefer': ['few elements'],
            'avoid': ['busy detail'], 'subjects': ['a lighthouse on a quiet headland at dusk (dry run)'],
            'use': ['desktop']}), 'summary': 'dry run: a stand-in style, Codex was not asked', 'seconds': 0, 'dry_run': True,
            'palette_size': 12 if re.search(r'more colou?rs', a.notes or '', re.I) else 7}
    example = json.dumps({k: v for k, v in example_style().items() if k != 'palettes'}, indent=1,
                         ensure_ascii=False)
    text = NEW.format(name=a.name or 'none given', notes=a.notes or 'not said', example=example)
    answer, secs = ask('new', text, effort='medium', images=images)
    d = parse_json(answer)
    st = new_fields(d.get('style') or d)
    size = palette_size((d.get('style') or {}).get('palette_size') or d.get('palette_size'))
    missing = [k for k in ('description', 'light', 'composition', 'mood', 'camera_or_medium') if not st[k]]
    if missing:
        sys.exit('Codex left out ' + ', '.join(missing))
    return {'style': st, 'summary': clean(d.get('summary', ''), 300), 'seconds': secs, 'palette_size': size}


def palette_size(v):
    """How many colours the measured palette gets: 7, up to 12 when Marc's notes ask for more (19 Dec 2026)."""
    try:
        return max(7, min(12, int(v)))
    except (TypeError, ValueError):
        return 7


def validated(now, d):
    """Only real, well-typed edits of the editable fields."""
    out = {}
    for k, v in (d.get('changes') or {}).items():
        if k not in EDITABLE:
            continue
        if isinstance(v, list):
            v = [clean(x, 300) for x in v if clean(x, 300)]
            if not v or (k in now and isinstance(now[k], str) and k != 'texture_detail'):
                continue
        elif isinstance(v, str):
            v = clean(v, 1200)
            if not v or (k in now and isinstance(now[k], list)):
                continue
        else:
            continue
        if v != now.get(k):
            out[k] = v
    return out


def widened(now, d):
    """{field: [new lines]} from Codex's additions: editable fields the style has, no line it already has. A text field
    (description, medium) gets one addition at most, and only if it fits the field's length."""
    out = {}
    for k, v in (d.get('add') or {}).items():
        if k not in EDITABLE:
            continue
        lines = [clean(x, 300) for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and clean(x, 300)]
        cur = now.get(k)
        if isinstance(cur, str):
            lines = [x for x in lines[:1] if x.lower() not in cur.lower() and len(cur) + len(x) < 1190]
        else:
            seen = {str(x).lower() for x in cur or []}
            lines = [x for x in dict.fromkeys(lines) if x.lower() not in seen][:3]
        if lines:
            out[k] = lines
    return out


def distil(a):
    s = style_info(a.style)
    now = {k: s[k] for k in EDITABLE if k in s}
    rows = json.load(open(a.ratings, encoding='utf-8'))
    ups = sum(1 for r in rows if r.get('rating') == 'keep')
    downs = sum(1 for r in rows if r.get('rating') == 'no')
    if a.dry_run:
        return {'changes': {'prefer': list(s.get('prefer') or []) + [f'dry run: {ups} up, {downs} down']},
                'summary': f'dry run: {ups} up, {downs} down; a stand-in line added to lean towards', 'seconds': 0, 'dry_run': True}
    lines = '\n'.join(f"- {'UP' if r.get('rating') == 'keep' else 'DOWN'}"
                      + (f" ({clean(r.get('why'), 200)})" if r.get('why') else '')
                      + f" [{clean(r.get('change'), 80) or '-'}] {clean(r.get('prompt'), 900)}" for r in rows[-24:])
    answer, secs = ask(f'distil:{a.style}', DISTIL.format(style=json.dumps(now, indent=1, ensure_ascii=False), n=len(rows),
                                                         ups=ups, downs=downs, ratings=lines), effort='medium')
    d = parse_json(answer)
    return {'changes': validated(now, d), 'summary': clean(d.get('summary', ''), 300), 'seconds': secs}


def style_edit(a):
    s = style_info(a.style)
    now = {k: s[k] for k in EDITABLE if k in s}
    images = [str(Path(p).resolve()) for p in (a.images or [])][:8]   # MAX_REFS in app.py
    if a.widen and images:
        if a.dry_run:
            return {'added': widened(now, {'add': {'description': ['Dry run: one more sentence.'], 'light': ['dry run: one more light'],
                                                   'composition': ['dry run: a first new framing', 'dry run: a second new framing']}}),
                    'summary': 'dry run: stand-in additions; Codex was not asked', 'seconds': 0, 'dry_run': True}
        answer, secs = ask(f'style:{a.style}', STYLE_WIDEN.format(style=json.dumps(now, indent=1, ensure_ascii=False),
                                                                 change=a.change or '(none)'), effort='medium', images=images)
        d = parse_json(answer)
        added = widened(now, d)
        if not added:
            sys.exit('Codex found nothing in the pictures that the style does not say already')
        return {'added': added, 'summary': clean(d.get('summary', ''), 200), 'seconds': secs}
    if a.dry_run:
        line = a.change or f'dry run: shifted towards {len(images)} picture{"s" if len(images) != 1 else ""}'
        out = {'prefer': list(s.get('prefer') or []) + [line]}
        if images:   # pictures rewrite more than one field
            out['description'] = clean(f"{s.get('description', '')} (dry run: leans towards {len(images)} picture{'s' if len(images) != 1 else ''})", 1200)
        return {'changes': out, 'summary': f'dry run: added "{line}" to lean towards' if not images
                else f'dry run: a stand-in shift towards {len(images)} picture{"s" if len(images) != 1 else ""}; Codex was not asked',
                'seconds': 0, 'dry_run': True}
    style = json.dumps(now, indent=1, ensure_ascii=False)
    if images:
        text, effort = STYLE_PICTURES.format(style=style, change=a.change or '(none)'), 'medium'
    else:
        text, effort = STYLE.format(style=style, change=a.change), 'low'
    answer, secs = ask(f'style:{a.style}', text, effort=effort, images=images)
    d = parse_json(answer)
    out = validated(now, d)
    if not out:
        sys.exit('Codex proposed no change to the style')
    return {'changes': out, 'summary': clean(d.get('summary', ''), 200), 'seconds': secs}


FORK = """You write a variant of one visual style that an image model follows. Do not run commands, do not read or
write files. Answer with JSON only.

The style now (JSON, the parent):
{style}

The variant is called: {name}
What Marc wants to be different in the variant: {change}

Write the whole variant. Keep everything the change does not touch word for word. Make the change felt in every
field it touches: the description, light, composition, mood, detail, prefer and avoid (light, composition and mood
are lists of alternatives, one picked per image, so a change meant for every image may need each item). Change
the colours only if the change asks for it (a new "palette" of 5-7 hex colours, and "palettes" with it if the
parent has them, the first one equal to "palette"). Keep each field's type (a list stays a list of short phrases).
Plain, concrete words. Never add text, logos, real named people or named artists. Give the variant a "name" (short).
Answer exactly: {{"style": {{<every field of the parent, with the variant's values>}}, "summary": "<what differs from the parent, under 25 words>"}}"""

FORK_TEXTS = ('description', 'camera_or_medium')


def fork_fields(parent, d, name=''):
    """The parent's file, whole, with Codex's values where they have the same type; the parent's shape stays."""
    hexes = lambda v: [x.lower() for x in (v if isinstance(v, list) else []) if re.fullmatch(r'#[0-9a-fA-F]{6}', str(x))][:7]  # noqa: E731
    out = {}
    for k, v in parent.items():
        n = d.get(k)
        if k == 'name':
            out[k] = clean(name or n or v, 80)
        elif k == 'palette':
            out[k] = hexes(n) if len(hexes(n)) >= 3 else v
        elif k == 'palettes':
            ps = [hexes(p) for p in n] if isinstance(n, list) and all(isinstance(p, list) for p in n) else []
            out[k] = [p for p in ps if len(p) >= 3] or v
        elif k == 'use':
            out[k] = [u for u in (n if isinstance(n, list) else []) if u in USES] or v
        elif isinstance(v, list):
            lst = [clean(x, 300) for x in (n if isinstance(n, list) else []) if clean(x, 300)][:8]
            out[k] = lst or v
        elif isinstance(v, str):
            out[k] = clean(n, 1200) if isinstance(n, str) and clean(n, 1200) else v
        else:
            out[k] = v
    if out.get('palettes') and out.get('palette') and out['palettes'][0] != out['palette']:
        out['palettes'] = [out['palette']] + out['palettes'][1:]   # palette is always palettes[0]
    return out


def fork_style(a):
    parent = style_info(a.style)
    if a.recipe:   # "Fork from here" (18 Dec 2026): the words of a past version replace the current ones
        parent = {k: v for k, v in {**parent, **json.loads(a.recipe)}.items() if v is not None}
    name = clean(a.name, 80) or f"{parent.get('name', a.style)} (fork)"
    if a.dry_run:
        st = fork_fields(parent, {'description': f"{parent.get('description', '')} (dry run: {a.change})"}, name)
        return {'style': st, 'summary': f'dry run: the description carries "{a.change}"; Codex was not asked',
                'seconds': 0, 'dry_run': True}
    answer, secs = ask(f'fork:{a.style}', FORK.format(style=json.dumps(parent, indent=1, ensure_ascii=False), name=name,
                                                     change=a.change), effort='medium')
    d = parse_json(answer)
    st = fork_fields(parent, d.get('style') or d, name)
    if st == {**parent, 'name': name}:
        sys.exit('Codex proposed no difference from the parent')
    return {'style': st, 'summary': clean(d.get('summary', ''), 300), 'seconds': secs}


MERGE = """You blend {n} visual styles into one new style that an image model follows. Do not run commands, do not read
or write files. Answer with JSON only.

The styles to blend (JSON, in the order Marc picked them):
{styles}

The new style is called: {name}
What to take from each (Marc's note, may be empty): {note}

Write one coherent style, not a list of leftovers: keep what the styles share, take the best of each where they
differ, and where two ideas clash choose one (the first style wins a tie) instead of averaging them into mush.
Light, composition and mood are lists of alternatives, one picked per image: mix the strongest options of every
style. Write a new "palette" of 5-7 hex colours that sits between the palettes (and "palettes" with it if a style
has them, the first one equal to "palette"). Keep each field's type (a list stays a list of short phrases). Plain,
concrete words. Never add text, logos, real named people or named artists.
Answer exactly: {{"style": {{<these fields: {fields}>}}, "summary": "<what the blend takes from each, under 30 words>"}}"""


def merge_base(parents):
    """Every field any source style has, in the order the styles were picked: a field several share keeps the
    first style's value (and type). palette comes from the first style; palettes (when any style has them) from the
    first that does, with palette first."""
    base = {}
    for p in parents:
        for k, v in p.items():
            base.setdefault(k, v)
    if base.get('palettes') and base.get('palette'):
        base['palettes'] = [base['palette']] + [x for x in base['palettes'] if x != base['palette']]
    return base


def merge_style(a):
    keys = [k for k in a.styles.split(',') if k.strip()]
    keys = list(dict.fromkeys(k.strip() for k in keys))
    if not 2 <= len(keys) <= 4:
        sys.exit('Merge needs 2 to 4 different styles')
    parents = [style_info(k) for k in keys]
    base = merge_base(parents)
    names = [p.get('name', k) for p, k in zip(parents, keys)]
    name = clean(a.name, 80) or ' + '.join(names)[:80]
    note = clean(a.note, 400)
    if a.dry_run:
        desc = f"{base.get('description', '')} (dry run: blend of {', '.join(names)}{'; ' + note if note else ''})"
        return {'style': fork_fields(base, {'description': desc}, name), 'base': base,
                'summary': f'dry run: the description names the blend of {len(keys)} styles; Codex was not asked',
                'seconds': 0, 'dry_run': True}
    shown = '\n'.join(f'--- style {i + 1}: {n}\n{json.dumps(p, indent=1, ensure_ascii=False)}'
                      for i, (p, n) in enumerate(zip(parents, names)))
    answer, secs = ask('merge:' + '+'.join(keys), MERGE.format(n=len(keys), styles=shown, name=name, note=note or '(none)',
                                                               fields=', '.join(base)), effort='medium')
    d = parse_json(answer)
    st = fork_fields(base, d.get('style') or d, name)
    if st == {**base, 'name': name}:
        sys.exit('Codex proposed no blend of the styles')
    return {'style': st, 'base': base, 'summary': clean(d.get('summary', ''), 300), 'seconds': secs}


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')   # errors the app shows: never in the Windows code page (17 Dec 2026)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('subjects')
    s.add_argument('--style', required=True)
    s.add_argument('--n', type=int, default=4)
    s.add_argument('--hint', default='')
    s.add_argument('--wild', action='store_true', help='experimental: subjects pushed a bit to the extreme')
    s.add_argument('--dry-run', action='store_true')
    r = sub.add_parser('rewrite')
    r.add_argument('--prompt', default='')
    r.add_argument('--image', default='')
    r.add_argument('--style', default='')
    r.add_argument('--change', required=True)
    r.add_argument('--keep', default='')
    r.add_argument('--dry-run', action='store_true')
    c = sub.add_parser('compose')
    c.add_argument('--text', required=True)
    c.add_argument('--palette', required=True, help='hex codes, comma-separated')
    c.add_argument('--ratio', required=True, help='the ratio sentence the prompt starts with')
    c.add_argument('--dry-run', action='store_true')
    e = sub.add_parser('style')
    e.add_argument('--style', required=True)
    e.add_argument('--change', default='')
    e.add_argument('--images', nargs='*', default=[], help='pictures that shift the style (words optional then)')
    e.add_argument('--widen', action='store_true', help='the pictures only add to the style: nothing in it is rewritten')
    e.add_argument('--dry-run', action='store_true')
    t = sub.add_parser('distil')
    t.add_argument('--style', required=True)
    t.add_argument('--ratings', required=True)
    t.add_argument('--dry-run', action='store_true')
    w = sub.add_parser('new')
    w.add_argument('--images', nargs='+', required=True)
    w.add_argument('--name', default='')
    w.add_argument('--notes', default='')
    w.add_argument('--dry-run', action='store_true')
    f = sub.add_parser('fork')
    f.add_argument('--style', required=True)
    f.add_argument('--change', required=True)
    f.add_argument('--name', default='')
    f.add_argument('--recipe', default='')
    f.add_argument('--dry-run', action='store_true')
    m = sub.add_parser('merge')
    m.add_argument('--styles', required=True, help='2 to 4 style keys, comma-separated')
    m.add_argument('--name', default='')
    m.add_argument('--note', default='')
    m.add_argument('--dry-run', action='store_true')
    nm = sub.add_parser('name')
    nm.add_argument('--batch', required=True, help='the batch folder name; its subjects and what changed are read here')
    nm.add_argument('--parent', default='', help='the title of the batch it was made from (remix, redo, variations)')
    nm.add_argument('--source', default='', help='<batch>/<file> of the picture it was made from, when run.json does not say')
    nm.add_argument('--avoid', default='', help='titles taken by related batches, separated by |')
    nm.add_argument('--dry-run', action='store_true')
    nm.add_argument('--local', action='store_true', help='accepted; naming is always local')
    for sp in (s, r, c):
        sp.add_argument('--local', action='store_true', help='a local Ollama model writes it (no tokens)')
    a = ap.parse_args()
    LOCAL[0] = bool(getattr(a, 'local', False))
    a.n = max(1, min(24, getattr(a, 'n', 4)))
    run = {'subjects': subjects, 'rewrite': rewrite, 'compose': compose, 'style': style_edit, 'distil': distil, 'new': new_style, 'fork': fork_style, 'merge': merge_style, 'name': name_job}[a.cmd]
    print(json.dumps(run(a), ensure_ascii=False))
