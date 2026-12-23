"""23 Dec 2026: every Codex call names its model from scripts/codex_models.py, and each run logs the model and what
it cost. An older runs.csv or text-runs.csv still loads. No Codex call: reads the scripts in the copy."""
import csv
import importlib.util
import json

from conftest import COPY


def models():
    spec = importlib.util.spec_from_file_location('codex_models_under_test', COPY / 'scripts' / 'codex_models.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_codex_exec_names_its_model():
    m = models()
    for role, (model, effort) in m.ROLES.items():
        assert model in m.RATES, role
        assert m.command('codex', model, effort)[:5] == ['codex', 'exec', '--skip-git-repo-check', '-m', model]
    for script in ('codex_run.py', 'codex_text.py'):
        text = (COPY / 'scripts' / script).read_text(encoding='utf-8')
        assert "'exec'" not in text and 'codex_models.command(' in text, script


def test_cost_counts_cached_input_once(tmp_path):
    usage = {'input_tokens': 1_100_000, 'cached_input_tokens': 1_000_000, 'output_tokens': 1_000, 'total_tokens': 1_101_000}
    log = tmp_path / 'rollout-x.jsonl'
    log.write_text('\n'.join(json.dumps(x) for x in (
        {'type': 'turn_context', 'payload': {'model': 'gpt-6.3-astra'}},
        {'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {'total_token_usage': usage}}})), encoding='utf-8')
    assert models().cost(log) == ('gpt-6.3-astra', 1_101_000, 31.0)   # 0.1M at 200 + 1M at 10 + 0.001M at 1000


def test_an_older_csv_gets_the_new_columns_and_keeps_its_rows(tmp_path):
    m = models()
    p = tmp_path / 'text-runs.csv'
    p.write_text('date,time,task,seconds,ok\r\n2026-12-01,10:00,rewrite,12,yes\r\n', encoding='utf-8', newline='')
    m.with_columns(p, ['date', 'time', 'task', 'seconds', 'ok', 'model', 'tokens', 'credits'])
    with open(p, encoding='utf-8', newline='') as fh:
        rows = list(csv.DictReader(fh))
    assert rows[0]['task'] == 'rewrite' and rows[0]['ok'] == 'yes' and not rows[0]['model'] and not rows[0]['credits']


def test_cost_per_image_is_measured_per_model():
    m = models()
    row = lambda i, model: {'date': '2026-12-23', 'time': f'10:{i:02d}', 'model': model, 'route': 'codex',  # noqa: E731
                            'weekly_last': str(i // 10), 'five_hour_last': str(i // 2)}
    assert m.per_image([row(i, 'gpt-6-luna') for i in range(5)], 'gpt-6.3-astra') == m.EST['gpt-6.3-astra']
    week, low, high = m.per_image([row(i, 'gpt-6-luna') for i in range(41)], 'gpt-6-luna')
    assert (week, low, high) == (0.1, 0.5, 0.5)
