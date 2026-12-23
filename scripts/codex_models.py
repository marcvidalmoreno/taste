"""Which Codex model each job uses, and what a job costs (23 Dec 2026). The one place for both.

The app names the model itself, so a change of the default in ~/.codex/config.toml no longer changes what a run
costs or how its pictures look. codex_run.py (images) and codex_text.py (text) read it from here.
"""
import datetime, json, os, re
from pathlib import Path

# role: (model, reasoning effort)
ROLES = {
    'plain': ('gpt-6-luna', 'low'),        # a new image: the prompt goes to the image tool as it is
    'remix': ('gpt-6.2-sol', 'low'),       # Codex looks at the original and may rewrite the prompt
    'variations': ('gpt-6.2-sol', 'low'),
    'light': ('gpt-6.2-sol', 'low'),       # subjects, rewrite, describe, compose
    'style': ('gpt-6.3-astra', 'low'),     # new style, change the style, distil, fork, merge: they shape the taste
}
# What one image takes when runs.csv can't say yet: (% of the week, % of the five-hour window low, high), measured on
# Marc's plan, December 2026. A model with no entry shows Sol's figures until it has its own runs.
EST = {
    'gpt-6.3-astra': (0.13, 0.75, 0.87),
    'gpt-6.2-sol': (0.10, 0.50, 0.55),
    'gpt-6-luna': (0.01, 0.03, 0.06),   # 18 images on 23 Dec moved neither meter, so these are upper bounds
}
TRY = 'TASTE_CODEX_MODEL'   # environment: run images on another model, for a trial

# Credits per 1M tokens: (input, cached input, output). https://help.openai.com/en/articles/20001106-codex-rate-card
RATES = {
    'gpt-6.3-astra': (200, 10, 1000),
    'gpt-6.2-sol': (50, 2.5, 250),
    'gpt-6.1-terra': (25, 1.25, 125),
    'gpt-6-luna': (2.5, 0.25, 12.5),
}


def image_role(mode):
    return mode if mode in ('remix', 'variations') else 'plain'


def image_model(mode):
    """(model, effort) for one image job of this mode."""
    model, effort = ROLES[image_role(mode)]
    return os.environ.get(TRY) or model, effort


def per_image(rows, model, need=20):
    """(% of the week, % of the five-hour window low, high) one image takes on this model, from runs.csv rows: the
    rise from one image to the next one made right after it on the same model. Codex reports whole percentages, so
    it needs `need` such pairs; until then the estimate in EST."""
    week = five = pairs = 0
    prev = None
    for r in rows:
        if (r.get('route') or 'codex') != 'codex':
            continue
        try:
            t = datetime.datetime.fromisoformat(f"{r['date']}T{r['time']}")
            now = (t, r.get('model'), float(r['weekly_last']), float(r['five_hour_last']))
        except (KeyError, TypeError, ValueError):
            continue
        if prev and now[1] == prev[1] == model and (now[0] - prev[0]).total_seconds() <= 600 \
                and now[2] >= prev[2] and now[3] >= prev[3]:   # a fall means a limit reset in between
            week, five, pairs = week + now[2] - prev[2], five + now[3] - prev[3], pairs + 1
        prev = now
    low = EST.get(model, EST['gpt-6.2-sol'])
    if pairs < need or not week or not five:
        return low
    return round(week / pairs, 3), round(five / pairs, 2), round(five / pairs, 2)


def command(codex, model, effort):
    """The start of every `codex exec` command: the model is always named."""
    return [codex, 'exec', '--skip-git-repo-check', '-m', model, '-c', f'model_reasoning_effort="{effort}"']


# An image job needs the image tool and nothing else: without these it takes 2 model calls instead of 4, each
# smaller. --ignore-user-config leaves out the plugins and tools of ~/.codex/config.toml, for these runs only.
LEAN = ['--ignore-user-config', '-c', 'project_doc_max_bytes=0', '-c', 'skills.bundled.enabled=false',
        '-c', 'skills.include_instructions=false']
for _f in ('apps', 'multi_agent', 'browser_use', 'browser_use_external', 'computer_use', 'plugins', 'shell_tool'):
    LEAN += ['--disable', _f]


def session_id(stderr):
    """The session `codex exec` says it started; '' if it did not."""
    m = re.search(r'session id: ([0-9a-f-]{36})', stderr or '')
    return m.group(1) if m else ''


def credits(model, uncached, cached, output):
    """What these tokens cost, or '' for a model with no price here."""
    if model not in RATES:
        return ''
    i, c, o = RATES[model]
    return round((uncached * i + cached * c + output * o) / 1e6, 3)


def cost(log):
    """(model, total tokens, credits) of one session log, from Codex's own counts; '' for what it lacks.
    Its input_tokens include the cached ones. The credits cover the text only, not the picture."""
    model, total = '', None
    try:
        with open(log, encoding='utf-8') as fh:
            for line in fh:
                if '"turn_context"' not in line and '"total_token_usage"' not in line:
                    continue
                try:
                    p = json.loads(line).get('payload') or {}
                except json.JSONDecodeError:
                    continue
                model = p.get('model') or model
                total = (p.get('info') or {}).get('total_token_usage') or total
    except (OSError, TypeError):
        pass
    if not total:
        return model, '', ''
    cached = total.get('cached_input_tokens', 0)
    return model, total.get('total_tokens', ''), credits(model, total.get('input_tokens', 0) - cached, cached,
                                                         total.get('output_tokens', 0))


def session_log(home, sid):
    """The log of one session under ~/.codex/sessions; None if there is none."""
    return next((Path(home) / 'sessions').rglob(f'rollout-*{sid}.jsonl'), None) if sid else None


def with_columns(path, header):
    """Add the columns an older CSV file lacks to its header line, once. Old rows stay as they are (the new
    columns read as empty)."""
    if not path.exists():
        return
    with open(path, encoding='utf-8', newline='') as fh:
        head, rest = fh.readline(), fh.read()
    have = head.strip().split(',')
    missing = [c for c in header if c not in have]
    if head.strip() and missing:
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(head.rstrip('\r\n') + ',' + ','.join(missing) + '\r\n' + rest)
