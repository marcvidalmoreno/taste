"""29 Dec 2026: two Codex text answers asked for at the same moment never mix. They shared an answer file named by
the millisecond, so one style got the other's subjects. No browser: runs ask() from scripts/codex_text.py in the copy,
with Codex faked and the clock standing still."""
import importlib.util
import threading
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from conftest import COPY


def codex_text(monkeypatch):
    monkeypatch.syspath_prepend(str(COPY / 'scripts'))
    spec = importlib.util.spec_from_file_location('codex_text_under_test', COPY / 'scripts' / 'codex_text.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_two_answers_at_once_stay_apart(tmp_path, monkeypatch):
    m = codex_text(monkeypatch)
    both_wrote = threading.Barrier(2, timeout=10)

    def fake_codex(cmd, input='', **_):
        Path(cmd[cmd.index('-o') + 1]).write_text(f'answer to {input}', encoding='utf-8')
        both_wrote.wait()   # neither is read before both are written
        return types.SimpleNamespace(stdout='', stderr='', returncode=0)

    monkeypatch.setattr(m, 'WORK', tmp_path)
    monkeypatch.setattr(m, 'log', lambda *a: None)
    monkeypatch.setattr(m, 'time', types.SimpleNamespace(time=lambda: 1798500000.0))
    monkeypatch.setattr(m, 'subprocess', types.SimpleNamespace(run=fake_codex))
    monkeypatch.setattr(m.codex_models, 'session_log', lambda *a: None)
    with ThreadPoolExecutor(2) as pool:
        jobs = {q: pool.submit(m.ask, 'subjects', q) for q in ('warm nights', 'blue haze')}
        got = {q: j.result(timeout=20)[0] for q, j in jobs.items()}
    assert got == {q: f'answer to {q}' for q in got}, got
    assert not list(tmp_path.iterdir()), 'answer files are cleaned up'
