"""Generate one image with Codex CLI (Marc's ChatGPT plan, no API key) and log the run.

Usage (from the project root):
  .venv/Scripts/python -I scripts/codex_run.py gen --out generated/codex/<batch> --name <name> --prompt "<text>"
        [--ref <seed image>] [--ref <more> --refs-kept] [--style <style>] [--mode variations|text|test] [--change "<what this one changes>"]
  .venv/Scripts/python -I scripts/codex_run.py gen --out ... --name ... --style <style> --subject "<scene>"
        [--ratio wide|square|portrait|teams] [--look N]   # prompt from taste/taste.json; N picks one of the style's looks
        [--mix SEED] [--extreme light|framing|palette|scale|detail|mood]
        # --mix: light, framing, mood and palette each picked on their own (seeded, so repeatable);
        # --extreme: push one dimension to an extreme, the rest of the style unchanged. Both go in "change".
  .venv/Scripts/python -I scripts/codex_run.py read      # usage now, from the newest Codex session log
  gen --route cloudflare (or TASTE_ROUTE=cloudflare): the same prompt made by FLUX on Cloudflare (scripts/cf_run.py);
        the "route" column of runs.csv says which; for cloudflare, "tokens" holds the estimated neurons.
  gen --route local --model klein|zimage|playground|dreamshaper|juggernaut|zavychroma|animagine|dev (or TASTE_ROUTE=local TASTE_MODEL=...): the same prompt made by
        an open model on this laptop through ComfyUI (scripts/local_run.py); session "local:<model>", no tokens.

One fresh `codex exec` per image, on the model scripts/codex_models.py names. Codex only generates: this script
copies the PNG into --out. Codex never views the result and never touches the taste files. Afterwards this script
reads tokens, cost and the five-hour / weekly allowance from Codex's own session log (~/.codex/sessions) and the PNG's real pixel size, and appends
one row to generated/codex/runs.csv (git-ignored). Numbers are never typed by hand.
The PNG comes from ~/.codex/generated_images/<session>/. If there is none, the image is logged as failed; do not loop on it (a run goes on to its next image).
"""
import argparse, csv, datetime, json, os, random, re, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from progress import Progress, is_child  # noqa: E402
import codex_models  # noqa: E402
import image_day  # noqa: E402
LOG = ROOT / 'generated' / 'codex' / 'runs.csv'
CODEX = Path.home() / '.codex'
HEADER = ['date', 'time', 'batch', 'name', 'mode', 'style', 'change', 'seed', 'ok', 'width', 'height',
          'tokens', 'five_hour_first', 'five_hour_last', 'weekly_first', 'weekly_last', 'seconds', 'session', 'prompt', 'route', 'model', 'credits']
ROUTES = ['codex', 'cloudflare', 'local']   # cloudflare: scripts/cf_run.py, FLUX on Workers AI's free allowance (23 Nov 2026)
LOCAL_MODELS = ['klein', 'zimage', 'playground', 'dreamshaper', 'juggernaut', 'zavychroma', 'animagine', 'dev']   # local: scripts/local_run.py, open models in ComfyUI (25 Nov 2026)

JOB = """Image job. Call the image_gen tool exactly once, straight away. Do not read any file, do not run a command, do not write code, do not view or describe the result.{whole}
{ref}Image prompt: {prompt}
When it is done, reply: done. If the tool returns an error instead, reply with the whole error, word for word."""
# Only for new images: in a remix or variation Codex may word the prompt after looking at the original.
WHOLE = ' Give image_gen the image prompt complete and unchanged.'
REF = ('The attached image ({path}) is the seed: pass it to image_gen as referenced_image_paths. '
       'Keep its overall look unless the prompt says what to change; make a new image, not a copy.\n')
REF_KEPT = ('The attached images ({paths}) are examples of the look wanted: pass them to image_gen as '
            "referenced_image_paths. Match their palette, light and feel; make a new image of the prompt's subject, not a copy.\n")

# Fix the body (31 Dec 2026): a repair of one picture, so "a new image, not a copy" would work against it.
BODY_FIX_CHANGE = 'fix the body'   # how such a run's change starts (app.py spec_fix)
REF_FIX = ('The attached image ({path}) is the picture to repair: pass it to image_gen as referenced_image_paths. '
           'Keep it the same everywhere except the part the prompt says to repair.\n')
BODY_FIX = ('Repair the body in the attached picture. What is wrong: {}. Redraw that part and whatever it touches; an arm, '
            'hand, leg or foot may move if that is what makes it join the body naturally. Everyone has two arms, two hands, '
            'two legs and two feet, each joined at a real joint, none doubled, cut short or passing through an object. '
            'Keep everything else the same: the same people, faces, hair, clothes, setting, framing, light, colours and '
            'drawing style.')


def is_body_fix(a):
    return (a.change or '').startswith(BODY_FIX_CHANGE)


def readings(path):
    """All usage readings in one session log, oldest first: (total tokens, five-hour %, weekly %)."""
    out = []
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            if '"token_count"' not in line:
                continue
            try:
                p = json.loads(line).get('payload', {})
            except json.JSONDecodeError:
                continue
            r = p.get('rate_limits') or {}
            if p.get('type') == 'token_count' and r.get('primary'):
                tok = ((p.get('info') or {}).get('total_token_usage') or {}).get('total_tokens')
                out.append((tok, r['primary']['used_percent'], r['secondary']['used_percent']))
    return out


def reset_at(path):
    """When a Codex limit that is used up (100 %) resets, from the last reading in one session log, as a datetime;
    None when neither the five-hour nor the weekly limit is full or the log has no reading."""
    last = None
    try:
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                if '"resets_at"' in line and '"rate_limits"' in line:
                    last = line
        rl = json.loads(last)['payload']['rate_limits']
        full = [rl[k]['resets_at'] for k in ('primary', 'secondary') if (rl.get(k) or {}).get('used_percent', 0) >= 100]
        return datetime.datetime.fromtimestamp(max(full)) if full else None
    except (TypeError, KeyError, ValueError, OSError):
        return None


def image_limit(raw):
    """When Codex's daily image limit resets (epoch s), read from the error its image tool passes on (27 Dec 2026);
    None when that is not what failed. Images have this 24-hour limit of their own: the five-hour and weekly
    readings can be nearly empty while it is full, and Codex's session log does not show it."""
    import re
    m = re.search(r'image generation failed[^\n]*?usage_limit_reached[^\n]*?resets_at\W+(\d{10})\b[^\n]*?limit_window_minutes\W+1440\b', raw or '')
    return int(m.group(1)) if m else None


def limit_message(raw, session=None, now=None):
    """Plain words when a failed image was the Codex usage limit (21 Dec 2026), else '' (the caller keeps its own
    message). Codex's own data first (the session's rate_limits at 100 %), then the "try again at ..." in its
    output; the limit is spotted by that text too, because a failed attempt can leave no reading."""
    import re
    daily = image_limit(raw)
    when = datetime.datetime.fromtimestamp(daily) if daily else reset_at(session) if session else None
    text = re.search(r'try again (at [^.\n]+|in [^.\n]+)', raw or '', re.I)
    if not when and 'usage limit' not in (raw or '').lower():
        return ''
    if when:
        now = now or datetime.datetime.now()
        day = '' if when.date() == now.date() else when.strftime(' on %a %d %b')
        stamp = f"resets at {when.strftime('%H:%M')}{day}"
    else:
        stamp = f'resets {text.group(1).strip()}' if text else 'resets later'
    which = 'the daily image limit (separate from the five-hour and weekly ones) ' if daily else ''
    return f'Codex limit reached: {which}{stamp}. The remaining images wait; Resume then.'


def filter_message(raw):
    """Plain words when OpenAI's safety filter refused the image (23 Dec 2026), else ''. The stage says whether it
    refused the prompt (input) or the finished image (output); app.py failure_reason reads the same log."""
    import re
    if 'moderation_blocked' not in (raw or '') and 'safety system' not in (raw or ''):
        return ''
    stage = re.search(r'moderation_stage\W+(\w+)', raw)
    what = {'input': 'the prompt', 'output': 'the finished image'}.get(stage.group(1) if stage else '', 'this image')
    return f"Blocked by OpenAI's safety filter: it refused {what}."


def find_session(cwd, since):
    """Newest Codex session log started after `since` whose working folder is `cwd`."""
    want = os.path.normcase(os.path.abspath(cwd))
    cands = [p for p in (CODEX / 'sessions').rglob('rollout-*.jsonl') if p.stat().st_mtime >= since]
    for p in sorted(cands, key=lambda p: p.stat().st_mtime, reverse=True):
        with open(p, encoding='utf-8') as fh:
            meta = json.loads(fh.readline()).get('payload', {})
        if os.path.normcase(os.path.abspath(meta.get('cwd', ''))) == want:
            return p, meta.get('id', '')
    return None, ''


RATIOS = {'wide': 'Wide 16:9 desktop wallpaper.', 'square': 'Square 1:1 image for a LinkedIn post.',
          'portrait': 'Portrait 4:5 image for a LinkedIn post.'}
# Teams (31 Dec 2026): 16:9 like wide, but composed to sit behind a person on a call, and saved at exactly TEAMS_SIZE.
# One sentence, starting with TEAMS: Remix, Redo and the resize know a Teams image by it.
TEAMS = 'Wide 16:9 video-call background'
RATIOS['teams'] = (TEAMS + ': a person will sit in front of the middle, so keep the centre and lower middle calm, soft and '
                   'uncluttered, and place the subject and the detail towards the left, the right and the upper corners, '
                   'whatever the composition notes below say.')
TEAMS_SIZE = (1920, 1080)


def fit_teams(png, prompt):
    """A Teams image, resized (and cropped a little if the model's shape differs) to exactly TEAMS_SIZE."""
    if not (prompt.startswith(TEAMS) and png.exists()):
        return
    from PIL import Image, ImageOps
    with Image.open(png) as im:
        if im.size == TEAMS_SIZE:
            return
        out = ImageOps.fit(im.convert('RGB'), TEAMS_SIZE, Image.LANCZOS)
    out.save(png, 'PNG')


# One dimension pushed to an extreme (a wildcard image). Several concrete options per dimension; the seed picks one.
EXTREMES = {
    'light': ['a single hard light from very low on one side, long deep shadows',
              'deep night, the scene lit only by one small source',
              'strong backlight, the main shapes almost in silhouette against the glow',
              'blinding high-key light, everything pale and washed out'],
    'framing': ['an extreme close-up, the main shape cropped by the edges',
                'the main shape tiny, lost in a vast empty space',
                "a steep bird's-eye view straight down",
                "a low worm's-eye view looking up"],
    'palette': ['only two colours of the palette plus black or white',
                'near-monochrome: one hue of the palette in many shades',
                'the palette at full saturation, every colour at its loudest',
                'the palette faded almost to grey, one colour kept bright'],
    'scale': ['something enormous next to something tiny',
              'one element blown up to fill the whole frame',
              'a crowd of very many small repeated elements'],
    'detail': ['extremely dense and intricate, every part filled',
               'stripped to the barest minimum, a few shapes on a plain ground'],
    'mood': ['the mood pushed to its most intense version',
             'the opposite mood to the usual one for this style, kept in the same medium'],
}


# Experimental runs (23 Nov 2026): a palette the style never uses, in place of its own. The seed picks one per image.
NEW_PALETTES = [
    'deep indigo, saffron yellow, coral and bone white',
    'acid lime, plum, charcoal and pale pink',
    'burnt orange, teal, cream and ink black',
    'cobalt blue, vermilion red and warm off-white only',
    'mint green, lilac, butter yellow and soft grey',
    'oxblood, mustard, olive and parchment',
    'electric magenta, cyan and near-black',
    'sage, terracotta, sand and dusty blue',
    'emerald, gold leaf, black lacquer and ivory',
    'peach, cornflower blue, chocolate brown and white',
    'fluorescent orange, slate grey and icy blue',
    'rust, petrol blue, pale ochre and chalk',
]


AXIS = {'light': 'light', 'framing': 'composition', 'palette': 'palette', 'mood': 'mood'}  # extreme -> template slot


def lean_weights(style, taste):
    try:
        from leaning import weights
        return weights(style, taste)
    except Exception:   # no ratings file yet, or a bad row: pick evenly rather than fail the run
        return {}


def spread(rnd, w, length):
    """A sequence of option numbers: weighted picks, each pick cutting that option's weight to a third, so a batch
    still varies (with even weights: nearly every option once before a repeat) while liked options come up more."""
    w, out = list(w), []
    for _ in range(length):
        i = rnd.choices(range(len(w)), weights=w)[0] if len(w) > 1 else 0
        out.append(i)
        w[i] /= 3
    return out


def new_palette(a, rnd):
    a.new_palette_i = (rnd or random.Random()).randrange(len(NEW_PALETTES))
    return f'Palette: {NEW_PALETTES[a.new_palette_i]} (a new palette for this style, used boldly).'


def compose(a):
    """Short prompt: ratio + subject + one style block from the generated taste file.
    With --mix or --extreme, a.change records what was picked (e.g. "mix l2 c0 m3 p1 x:light1")."""
    taste = json.load(open(ROOT / 'taste' / 'taste.json', encoding='utf-8'))['styles']
    if a.style not in taste:
        sys.exit(f'unknown style "{a.style}"; pick one of: {", ".join(taste)}')
    st = taste[a.style]
    rnd = random.Random(f'{a.mix}-{a.style}-{a.name}') if a.mix is not None else None
    wild = ''
    if a.extreme:
        opts = EXTREMES[a.extreme]
        i = (rnd or random.Random()).randrange(len(opts))
        wild = f'Wildcard: push the {a.extreme} to an extreme: {opts[i]}. Keep everything else in this style.'
    leaned = False
    if st.get('axes') and (rnd or a.extreme):
        # Leaning (21 Nov 2026): options Marc rated up weigh more, rated down less (scripts/leaning.py).
        w = {} if a.no_lean else lean_weights(a.style, taste)
        leaned = any(abs(x - 1) > 1e-9 for ws in w.values() for x in ws if len(ws) > 1)
        if rnd and a.slot is not None:
            # spread: one order per axis for the whole style (same seed); image K takes entry K of each. Each pick
            # halves that option's weight for the next, so a batch still varies, but liked options come up more
            # often and disliked ones less (with no ratings: every option once before any repeats, as before).
            srnd = random.Random(f'{a.mix}-{a.style}')
            order = {k: spread(srnd, w.get(k) or [1.0] * len(v), a.slot + 1) for k, v in st['axes'].items()}
            pick = {k: order[k][a.slot] for k in order}
        else:
            pick = {k: (rnd.choices(range(len(v)), weights=(w.get(k) or [1.0] * len(v)))[0] if rnd else (a.look or 0) % len(v))
                    for k, v in st['axes'].items()}
        fill = {k: st['axes'][k][i] for k, i in pick.items()}
        slot = AXIS.get(a.extreme)
        if a.new_palette and 'palette' in fill:
            fill['palette'] = new_palette(a, rnd)
            pick.pop('palette', None)
        if slot:  # the wildcard replaces its own axis, so the prompt never asks for two lights at once
            fill[slot], wild = wild, ''
            pick.pop(slot)
        block = st['template'].format(**fill)
        tags = (['mix'] if rnd else []) + (['lean'] if leaned else []) + [f'{k[0]}{i}' for k, i in pick.items()]  # l(ight) c(omposition) m(ood) p(alette)
    else:
        looks = st.get('looks') or [st['prompt']]
        block = looks[a.look % len(looks)] if a.look is not None else st['prompt']
        tags = []
    if a.new_palette and not (st.get('axes') and (rnd or a.extreme) and 'palette' in st['axes']):
        block += ' ' + new_palette(a, rnd)
    if a.new_palette:
        tags.insert(0, f'newpal{a.new_palette_i}')
    if wild:
        block += ' ' + wild
    if a.extreme:
        tags.append(f'x:{a.extreme}{i}')
    if tags:
        a.change = ' '.join(tags + ([a.change] if a.change else []))
    return f"{RATIOS[a.ratio]} Subject: {a.subject}. {block}"


def gen(a):
    if not a.prompt:
        if not (a.style and a.subject):
            sys.exit('give --prompt, or --style and --subject')
        a.prompt = compose(a)
    if a.print:
        print(json.dumps({'name': a.name, 'change': a.change, 'prompt': a.prompt,
                          'refs': [Path(r).name for r in a.ref] if a.refs_kept else []}, ensure_ascii=False))
        return
    out = (ROOT / a.out).resolve() if not os.path.isabs(a.out) else Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    refs = [Path(r).resolve() for r in a.ref]
    ref = refs[0] if refs else None
    if a.refs_kept and refs:
        note = REF_KEPT.format(paths=', '.join(str(r) for r in refs))
    else:
        note = (REF_FIX if is_body_fix(a) else REF).format(path=ref) if ref else ''
    if a.route == 'cloudflare':
        return gen_cloudflare(a, out, refs, ref)
    if a.route == 'local':
        return gen_local(a, out, refs, ref)
    job = JOB.format(ref=note, prompt=a.prompt, whole=WHOLE if codex_models.image_role(a.mode) == 'plain' else '')
    cmd = codex_models.command(shutil.which('codex') or 'codex', *codex_models.image_model(a.mode))
    cmd += ['-s', 'read-only', *codex_models.LEAN]
    for r in refs:
        cmd += ['-i', str(r)]
    prog = None
    if not is_child():  # run alone from chat: show it in the web app (batch.py / variations.py do it otherwise)
        prog = Progress(out, [a.name], a.mode)
        prog.begin(a.name, a.subject or a.change)
    start = time.time()
    try:
        res = subprocess.run(cmd, input=job, cwd=out, capture_output=True, text=True, encoding='utf-8',
                             errors='replace', timeout=900)
    except subprocess.TimeoutExpired as e:   # say so in the log and runs.csv, so the web app can tell (23 Nov 2026)
        tail = lambda x: (x.decode('utf-8', 'replace') if isinstance(x, bytes) else x or '')  # noqa: E731
        res = subprocess.CompletedProcess(cmd, 124, tail(e.stdout), tail(e.stderr) + '\nTIMED OUT: codex exec ran over 900 s and was stopped')
    secs = round(time.time() - start)
    sid = codex_models.session_id(res.stderr)
    session = codex_models.session_log(CODEX, sid)
    if not session:
        session, sid = find_session(out, start - 5)
    (out / f'{a.name}.codex.log').write_text(f'session id: {sid}\n' + (res.stdout or '')[-3000:] + '\n--- stderr ---\n'
                                             + (res.stderr or '')[-3000:], encoding='utf-8')
    png = out / f'{a.name}.png'
    found = sorted((CODEX / 'generated_images' / sid).glob('*.png'), key=lambda p: p.stat().st_mtime) if sid else []
    if found:
        shutil.copy2(found[-1], png)
        fit_teams(png, a.prompt)
    w = h = ''
    if png.exists():
        from PIL import Image
        w, h = Image.open(png).size
    r = readings(session) if session else []
    first, last = (r[0], r[-1]) if r else ((None, '', ''), (None, '', ''))
    now = datetime.datetime.now()
    row = [now.date().isoformat(), now.strftime('%H:%M'), out.name, a.name, a.mode, a.style, a.change,
           ('kept ' + ' + '.join(r.name for r in refs)) if (a.refs_kept and refs) else ref.name if ref else '', 'yes' if png.exists() else 'no', w, h, last[0] if last[0] is not None else '',
           first[1], last[1], first[2], last[2], secs, sid, a.prompt, 'codex']
    model, _, spent = codex_models.cost(session) if session else ('', '', '')
    row += [model, spent]
    log_row(row)
    print(json.dumps(dict(zip(HEADER[:18], row[:18]))))
    raw = (res.stdout or '') + '\n' + (res.stderr or '')
    known = '' if png.exists() else limit_message(raw, session) or filter_message(raw)
    daily = None if png.exists() else image_limit(raw)
    if daily:   # how many images fitted this time: the app's estimate learns from it (28 Dec 2026)
        try:
            image_day.record(daily)
        except (OSError, ValueError) as e:
            print(f'image limit not noted: {e}', file=sys.stderr)
    if prog:
        prog.ok(a.name) if png.exists() else prog.fail(a.name, known or f'Codex exit code {res.returncode}')
        prog.end()
    if not png.exists():
        print(known or f'FAILED: no image. Codex exit code {res.returncode}; see {a.name}.codex.log', file=sys.stderr)
        sys.exit(2)


def log_row(row):
    """Append one row to runs.csv. An older header gets the newer columns once (route, model, credits); old rows
    read them as empty, and an empty route as codex."""
    LOG.parent.mkdir(parents=True, exist_ok=True)
    codex_models.with_columns(LOG, HEADER)
    new = not LOG.exists()
    with open(LOG, 'a', encoding='utf-8', newline='') as fh:
        wr = csv.writer(fh)
        if new:
            wr.writerow(HEADER)
        wr.writerow(row)


FLUX_REFS, FLUX_POOL = 3, 12   # examples per FLUX image; how many a run turns through
FLUX_STYLE_ONLY = ('The attached images show only the style to match: palette, linework, texture and light. '
                   'Make one new, single scene from the description below. Do not copy the attached images, '
                   'do not combine them and do not place them side by side. ')   # 23 Nov 2026: 2 of 18 came out stitched
# A FLUX remix of one image: FLUX edits the seed, so it gets Marc's change as a short edit instruction, not the
# full scene prompt (with it, 4 of 4 came out as copies and the change was lost; 23 Nov 2026).
FLUX_EDIT = ('Edit the attached image. Make this change, clearly visible: {}. '
             'Keep everything else as it is: the same person, pose, setting, palette and drawing style.')


# People on FLUX (23 Nov 2026): klein 4B merged feet and bent bodies, copied a flawed seed's anatomy, and got
# "Avoid: people in frame" from rooms styles while drawing a person. When the image has a person: that Avoid
# item goes, a positive anatomy line is added (FLUX has no negative prompt), and a subject change that names
# a body part becomes an edit that may re-pose the body instead of "keep the composition of the seed".
PERSON = re.compile(r'\b(woman|women|man|men|person|people|girl|boy|lady|figure|model|she|he|her|his|nude|body|'
                    r'bodies|torso|feet|foot|toes|legs?|arms?|hands?|fingers|portrait|lying|reclin\w*|sitting|posing)\b', re.I)
BODY_PART = re.compile(r'\b(feet|foot|toes?|legs?|knees?|hands?|fingers?|arms?|body|anatomy|pose|limbs?|neck|torso)\b', re.I)
FLUX_ANATOMY = (' Anatomy: natural human proportions; each hand has five fingers and each foot five toes; '
                'both feet are clearly separate; arms and legs join the body naturally; a believable, relaxed pose.')
FLUX_FIX = ('Edit the attached image. Fix the body so it looks natural: {}. You may change the pose of the arms, '
            'legs and feet to get there. Keep the same person, face, hair, clothes, setting, light, palette and style.'
            + FLUX_ANATOMY)


def _drop_people_avoid(prompt):
    """Removes Avoid items about people ("people in frame") from the prompt's Avoid list."""
    def keep(m):
        items = [i for i in m.group(2).split(';') if not re.search(r'\b(people|person|figures?|humans?)\b', i, re.I)]
        return m.group(1) + ';'.join(items).strip() + '.' if items else ''
    return re.sub(r'(Avoid:\s*)([^.]*)\.', keep, prompt, count=1)


def _seed_prompt(ref):
    return ' '.join(_seed_prompts(ref))


def _seed_prompts(ref):
    """The prompts behind the seed image, back along its chain of variations (runs.csv + each batch's run.json
    source, up to 6 steps), joined; '' if unknown. A variation's own prompt often says only "keep the subject"."""
    if not ref:
        return []
    base = ROOT / 'generated' / 'codex'
    try:
        prompts = {(r.get('batch'), r.get('name')): r.get('prompt', '')
                   for r in csv.DictReader(open(base / 'runs.csv', encoding='utf-8'))}
    except OSError:
        return []
    out, batch, name = [], ref.parent.name, ref.stem
    for _ in range(6):
        out.append(prompts.get((batch, name), ''))
        try:
            run = json.load(open(base / batch / 'run.json', encoding='utf-8'))
        except (OSError, ValueError):
            break
        out.append(run.get('subject', '') if isinstance(run.get('subject'), str) else '')
        src = run.get('source') or {}
        if not (src.get('batch') and src.get('file')):
            break
        batch, name = src['batch'], Path(src['file']).stem
    return [p for p in out if p]


def has_person(prompt, ref=None):
    """True if the prompt (minus its Avoid list) or the seed's own prompt shows a person."""
    strip = lambda p: re.sub(r'Avoid:[^.]*\.', '', p)  # noqa: E731
    return bool(PERSON.search(strip(prompt)) or PERSON.search(strip(_seed_prompt(ref))))


def flux_people(a, prompt, refs, style_only):
    """The FLUX prompt adjusted for people (see PERSON above); returns (prompt, note for the log) or (prompt, '')."""
    seed = refs[0] if refs and not style_only else None
    if not has_person(prompt, seed):
        return prompt, ''
    wish = (a.subject or '').strip()
    if seed and a.mode == 'variations' and a.change == 'subject' and BODY_PART.search(wish):
        return FLUX_FIX.format(wish), 'person: body fix sent as an edit that may re-pose (FLUX_FIX)'
    if 'Anatomy:' in prompt:   # a Redo already carries the line (app.py spec_redo)
        return _drop_people_avoid(prompt), 'person: people dropped from Avoid (anatomy line already there)'
    return _drop_people_avoid(prompt) + FLUX_ANATOMY, 'person: anatomy line added, people dropped from Avoid'


def flux_examples(style, name, out):
    """FLUX's default look references (A/B test, 23 Nov 2026): with words only FLUX drifts to its own look, with
    3 of Marc's images of the style it stays close. The style's examples whose turn is next (scripts/examples.py), then
    his newest other thumbs-up images made by ChatGPT; never this run's own folder. Turns through the pool by image
    number, so a batch doesn't lean on the same three. The first image saves the pool in the run's folder
    (.flux-refs.json), so the rest, and a retry or finish later, turn through the same one. TASTE_FLUX_REFS=0 turns it
    off (for A/B tests)."""
    if not style or os.environ.get('TASTE_FLUX_REFS') == '0':
        return []
    base = ROOT / 'generated' / 'codex'
    ok = lambda b, n: b != out.name and (base / b / f'{n}.png').is_file() and ',' not in f'{b}{n}'  # noqa: E731
    import examples
    saved, pools = out / '.flux-refs.json', {}
    try:
        pools = json.loads(saved.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        pass
    pool = [k for k in pools.get(style) or [] if ok(*k.split('/', 1))]
    if not pool:
        pool = _flux_pool(style, base, ok)
        if pool:
            out.mkdir(parents=True, exist_ok=True)
            saved.write_text(json.dumps({**pools, style: pool}, indent=1, ensure_ascii=False), encoding='utf-8')
    if not pool:
        return []
    tail = name.rsplit('-', 1)[-1]
    i = int(tail) - 1 if tail.isdigit() else random.randrange(len(pool))
    picked = [(base / f'{k}.png').resolve() for k in examples.pick(pool, i, FLUX_REFS)]
    examples.mark_used(style, picked)
    return picked


def _flux_pool(style, base, ok):
    """The "batch/name" keys a FLUX run of this style turns through."""
    import examples
    pool = [k for k in (examples.key_of(p) for p in examples.ordered(style)) if ok(*k.split('/', 1))]
    skip = {*pool, *examples.taken_out()}   # the star took those out: an Up of theirs still counts, but they don't go along
    more = []
    try:
        import rate
        rows = list(csv.DictReader(open(base / 'runs.csv', encoding='utf-8')))
        made = {(r['batch'], r['name']): r for r in rows}
        liked = [r for _, r in rate.latest(list(csv.DictReader(open(base / 'ratings.csv', encoding='utf-8'))))
                 if r['rating'] == 'keep' and r['style'] == style]
        for r in reversed(liked):   # newest first
            m = made.get((r['batch'], r['name']), {})
            if (m.get('route') or 'codex') == 'codex' and ok(r['batch'], r['name']) and f"{r['batch']}/{r['name']}" not in skip:
                more.append(f"{r['batch']}/{r['name']}")
    except (OSError, KeyError, ImportError):
        pass
    return (pool + examples.in_turn(style, more))[:FLUX_POOL]


def gen_cloudflare(a, out, refs, ref):
    """The same prompt on FLUX (scripts/cf_run.py). Logged like a Codex run; the allowance columns stay empty.
    With no image given, flux_examples() adds up to 3 of Marc's images of the style (not logged as a seed, so a
    retry picks them again rather than reusing one as a seed)."""
    import cf_run
    examples = [] if refs else flux_examples(a.style, a.name, out)
    prog = None
    if not is_child():
        prog = Progress(out, [a.name], a.mode)
        prog.begin(a.name, a.subject or a.change)
    start = time.time()
    png = out / f'{a.name}.png'
    style_only = bool(examples) or (a.refs_kept and bool(refs))   # examples of a look, not a seed to edit
    sent = (FLUX_STYLE_ONLY if style_only else '') + a.prompt
    wish = (a.change or '').removeprefix('remix:').strip()
    people = ''
    if is_body_fix(a):
        pass   # its prompt is already an edit of the picture
    elif a.mode == 'remix' and refs and not style_only and wish and wish != 'prompt edited':
        sent = FLUX_EDIT.format(wish)   # 23 Nov 2026: with the long prompt FLUX copied the seed and ignored the change
        if has_person(wish, refs[0]):
            sent += FLUX_ANATOMY
    else:
        sent, people = flux_people(a, sent, refs, style_only)
    ok, spent, text, why = cf_run.make(sent, a.ratio, refs or examples, png)
    fit_teams(png, a.prompt)
    if sent != (FLUX_STYLE_ONLY if style_only else '') + a.prompt:
        text = f'sent as {people or "an edit (FLUX_EDIT)"}: {sent}\n' + text
    secs = round(time.time() - start)
    if style_only:
        text = 'prompt starts with the style-only line (FLUX_STYLE_ONLY)\n' + text
    if examples:
        text = 'style examples (FLUX default): ' + ', '.join(f'{p.parent.name}/{p.name}' for p in examples) + '\n' + text
    (out / f'{a.name}.codex.log').write_text(text + '\n', encoding='utf-8')
    w = h = ''
    if ok:
        from PIL import Image
        w, h = Image.open(png).size
    now = datetime.datetime.now()
    row = [now.date().isoformat(), now.strftime('%H:%M'), out.name, a.name, a.mode, a.style, a.change,
           ('kept ' + ' + '.join(r.name for r in refs)) if (a.refs_kept and refs) else ref.name if ref else '',
           'yes' if ok else 'no', w, h, spent if ok else '', '', '', '', '', secs, f'cloudflare:{cf_run.MODEL}', a.prompt, 'cloudflare']
    log_row(row)
    print(json.dumps(dict(zip(HEADER[:18], row[:18]))))
    if prog:
        prog.ok(a.name) if ok else prog.fail(a.name, why)
        prog.end()
    if not ok:
        print(f'FAILED: no image. Cloudflare: {why}; see {a.name}.codex.log', file=sys.stderr)
        sys.exit(2)


def gen_local(a, out, refs, ref):
    """The same prompt on an open model in ComfyUI (scripts/local_run.py). Logged like a Codex run, no tokens.
    Kept examples (--refs-kept) are not sent: the local graphs take one seed image at most. With a seed: FLUX local
    edits it (a remix gets Marc's change as an edit, as on Cloudflare), Playground, the SDXL fine-tunes and FLUX dev start from it, Z-Image can't take
    an image, so it gets the seed's own prompt plus what this image changes."""
    import local_run
    model = a.model
    prog = None
    if not is_child():
        prog = Progress(out, [a.name], a.mode)
        prog.begin(a.name, a.subject or a.change)
    seed = refs[0] if refs and not a.refs_kept else None
    sent, note = a.prompt, ''
    wish = (a.change or '').removeprefix('remix:').strip()
    if model == 'klein' and not seed and has_person(sent):
        # 25 Nov 2026: 8-image test, FLUX local drew an extra arm or hand in 2 of 4 people images, Z-Image in none.
        # New images with a person go to Z-Image; seeded edits stay on FLUX local (Z-Image can't take an image).
        sent = _drop_people_avoid(sent)
        model, note = 'zimage', 'person in a new image: made with Z-Image instead of FLUX local (better bodies)'
    if seed and model == 'klein' and is_body_fix(a):
        note = 'sent as a repair of the seed (BODY_FIX)'
    elif seed and model == 'klein' and a.mode == 'remix' and wish and wish != 'prompt edited':
        sent, note = FLUX_EDIT.format(wish), 'sent as an edit of the seed (FLUX_EDIT)'
    elif seed and model == 'zimage':
        found = _seed_prompts(seed)
        base = max([p for p in found if 'Subject:' in p] or found, key=len, default='')
        if a.mode == 'variations':   # "keep ... of the seed" means nothing without the image: give the seed's prompt
            sent = f'{base} Change for this image: {a.prompt.split("Style notes")[0].strip()}' if base else a.prompt
            note = "Z-Image takes no image: sent the seed's prompt plus the change"
        seed = None
    if model == 'klein':   # people on FLUX local, with or without a seed (25 Nov 2026: new images had no guard)
        if is_body_fix(a):
            pass
        elif note:   # a remix sent as FLUX_EDIT
            if has_person(wish, seed):
                sent += FLUX_ANATOMY
        else:
            sent, people = flux_people(a, sent, [seed] if seed else [], False)
            note = f'sent as {people}' if people else note
    start = time.time()
    png = out / f'{a.name}.png'
    ok, why, text = local_run.make(model, sent, a.style, a.ratio, png, ref=seed)
    fit_teams(png, a.prompt)
    secs = round(time.time() - start)
    if a.refs_kept and refs:
        text = 'kept examples not sent (local models take one seed image at most)\n' + text
    (out / f'{a.name}.codex.log').write_text('\n'.join(x for x in (note, text, why) if x) + '\n', encoding='utf-8')
    w = h = ''
    if ok:
        from PIL import Image
        w, h = Image.open(png).size
    now = datetime.datetime.now()
    row = [now.date().isoformat(), now.strftime('%H:%M'), out.name, a.name, a.mode, a.style, a.change,
           ('kept ' + ' + '.join(r.name for r in refs)) if (a.refs_kept and refs) else ref.name if ref else '',
           'yes' if ok else 'no', w, h, '', '', '', '', '', secs, f'local:{model}', a.prompt, 'local']
    log_row(row)
    print(json.dumps(dict(zip(HEADER[:18], row[:18]))))
    if prog:
        prog.ok(a.name) if ok else prog.fail(a.name, why)
        prog.end()
    if not ok:
        print(f'FAILED: no image. ComfyUI ({model}): {why}; see {a.name}.codex.log', file=sys.stderr)
        sys.exit(2)


def weekly_resets(path):
    """When Codex's weekly window resets (local time, ISO), from the last reading in a session log; None if absent.
    The web app counts "this Codex week" from it (23 Nov 2026)."""
    last = None
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            if '"resets_at"' in line:
                last = line
    try:
        sec = json.loads(last)['payload']['rate_limits']['secondary']
        return datetime.datetime.fromtimestamp(sec['resets_at']).isoformat(timespec='minutes')
    except (TypeError, KeyError, ValueError):
        return None


def read_now():
    files = sorted((CODEX / 'sessions').rglob('rollout-*.jsonl'), key=lambda p: p.stat().st_mtime)
    for p in reversed(files):
        r = readings(p)
        if r:
            print(json.dumps({'five_hour': r[-1][1], 'weekly': r[-1][2], 'weekly_resets': weekly_resets(p),
                              'session_log': p.name,
                              'as_of': datetime.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec='minutes')}))
            return
    sys.exit('Codex has not noted its usage yet. It does with its next job.')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')   # errors the app shows: never in the Windows code page (17 Dec 2026)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    g = sub.add_parser('gen')
    g.add_argument('--out', required=True)
    g.add_argument('--name', required=True)
    g.add_argument('--prompt', default='')
    g.add_argument('--subject', default='')
    g.add_argument('--ratio', default='wide', choices=['wide', 'square', 'portrait', 'teams'])
    g.add_argument('--look', type=int, help='which look of the style (light, framing, mood, palette); 0 = default')
    g.add_argument('--slot', type=int, help='with --mix: image K of the style in this batch; spreads the options')
    g.add_argument('--mix', help='seed: pick light, framing, mood and palette each on their own')
    g.add_argument('--extreme', choices=list(EXTREMES), help='wildcard: push one dimension to an extreme')
    g.add_argument('--print', action='store_true', help='only print the prompt and change; no Codex run')
    g.add_argument('--new-palette', action='store_true', help='experimental: a palette the style never uses, in place of its own')
    g.add_argument('--no-lean', action='store_true', help='pick options evenly, ignoring the ratings (scripts/leaning.py)')
    g.add_argument('--ref', action='append', default=[], help='reference image; repeat for several')
    g.add_argument('--refs-kept', action='store_true', help='the --ref images are kept examples of the style (not a seed)')
    g.add_argument('--style', default='')
    g.add_argument('--mode', default='test')
    g.add_argument('--change', default='')
    g.add_argument('--route', default=os.environ.get('TASTE_ROUTE') or 'codex', choices=ROUTES,
                   help='codex (default), cloudflare (FLUX on the free daily allowance, scripts/cf_run.py) or local (ComfyUI)')
    g.add_argument('--model', default=os.environ.get('TASTE_MODEL') or 'klein', choices=LOCAL_MODELS,
                   help='with --route local: klein (FLUX local), zimage (Z-Image Turbo), playground (Playground v2.5), an SDXL fine-tune (dreamshaper, juggernaut, zavychroma, animagine) or dev (FLUX.1 dev, about 7 min an image)')
    sub.add_parser('read')
    a = ap.parse_args()
    gen(a) if a.cmd == 'gen' else read_now()
