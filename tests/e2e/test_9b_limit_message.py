"""21 Dec 2026: a Codex image that fails because the usage limit is used up says so in plain words, with the reset
time; so does one the safety filter refused (23 Dec 2026); every other failure keeps its own message. No browser: reads scripts/codex_run.py in the copy."""
import datetime
import importlib.util
import json

from conftest import COPY


def codex_run():
    spec = importlib.util.spec_from_file_location('codex_run_under_test', COPY / 'scripts' / 'codex_run.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def session(tmp_path, five, weekly, resets):
    rl = {'primary': {'used_percent': five, 'window_minutes': 300, 'resets_at': resets},
          'secondary': {'used_percent': weekly, 'window_minutes': 10080, 'resets_at': resets + 86400 * 3}}
    p = tmp_path / 'rollout-x.jsonl'
    p.write_text(json.dumps({'payload': {'type': 'token_count', 'info': None, 'rate_limits': rl}}) + '\n', encoding='utf-8')
    return p


def test_limit_from_codex_own_reading(tmp_path):
    m = codex_run()
    when = datetime.datetime(2026, 12, 21, 14, 20)
    out = m.limit_message('Codex exited 1', session(tmp_path, 100.0, 40.0, int(when.timestamp())), now=when)
    assert out == 'Codex limit reached: resets at 14:20. The remaining images wait; Resume then.', out
    assert 'exit code' not in out and 'codex.log' not in out
    later = m.limit_message('', session(tmp_path, 100.0, 40.0, int(when.timestamp())), now=when - datetime.timedelta(days=1))
    assert later.startswith('Codex limit reached: resets at 14:20 on ') and 'Mon 21 Dec' in later, later


def test_limit_from_the_codex_text_when_no_reading(tmp_path):
    m = codex_run()
    raw = "ERROR: You've hit your usage limit. Upgrade to Pro (https://x.example) or try again at 6:30 AM."
    out = m.limit_message(raw, None)
    assert out == 'Codex limit reached: resets at 6:30 AM. The remaining images wait; Resume then.', out
    assert 'http' not in out
    assert 'resets later' in m.limit_message("You've hit your usage limit.", None)
    low = session(tmp_path, 12.0, 20.0, 1797185965)   # a reading below 100 does not make it a limit failure
    assert m.limit_message('', low) == ''


IMAGE_LIMIT = (r'ERROR codex_core::tools::router: error=image generation failed: http 429 Too Many Requests: Some("{\"error\":'
               r'{\"type\":\"usage_limit_reached\",\"message\":\"The usage limit has been reached\",\"plan_type\":\"plus\",'
               r'\"resets_at\":%d,\"eligible_promo\":null,\"limit_window_minutes\":1440,\"resets_in_seconds\":8951}}")')


def test_daily_image_limit_is_its_own_limit(tmp_path):
    """27 Dec 2026: images have a 24-hour limit of their own, full while the five-hour and weekly ones are nearly
    empty. The message says which limit it is and when it resets, from the error Codex passes on."""
    m = codex_run()
    when = datetime.datetime(2026, 12, 27, 23, 52)
    raw = IMAGE_LIMIT % int(when.timestamp())
    out = m.limit_message(raw, session(tmp_path, 2.0, 12.0, 1798419551), now=when)
    assert out == ('Codex limit reached: the daily image limit (separate from the five-hour and weekly ones) resets at 23:52. '
                   'The remaining images wait; Resume then.'), out
    assert 'daily' not in m.limit_message("You've hit your usage limit.", None)


def test_other_failures_keep_their_message(tmp_path):
    m = codex_run()
    for raw in ('ERROR: moderation_blocked: safety system refused', 'TIMED OUT: codex exec ran over 900 s', ''):
        assert m.limit_message(raw, None) == '', raw
        assert m.limit_message(raw, session(tmp_path, 30.0, 30.0, 1797185965)) == '', raw


def test_safety_filter_in_plain_words():
    m = codex_run()
    raw = r'http 400 Bad Request: Some("{\n \"code\": \"moderation_blocked\", \"moderation_details\": {\n \"moderation_stage\": \"%s\"}}")'
    assert m.filter_message(raw % 'input') == "Blocked by OpenAI's safety filter: it refused the prompt."
    assert m.filter_message(raw % 'output') == "Blocked by OpenAI's safety filter: it refused the finished image."
    assert m.filter_message('Your request was rejected by the safety system.') == "Blocked by OpenAI's safety filter: it refused this image."
    for other in ('TIMED OUT: codex exec ran over 900 s', "You've hit your usage limit.", '', None):
        assert m.filter_message(other) == '', other
