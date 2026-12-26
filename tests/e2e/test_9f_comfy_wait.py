"""26 Dec 2026: the local text model waits for ComfyUI before it loads. The laptop's one graphics chip cannot hold both:
ComfyUI's worker crashed with out of memory. The jobs may be another app's (prompt-lab), so taste only looks and asks
to unload. A fake ComfyUI and a fake Ollama on free ports: the real ones are never called."""
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import B1, api, go
from test_9e_flux_dev import script

WAITING = 'Waiting for ComfyUI to finish an image'
STUCK = 'ComfyUI takes jobs but no longer runs them. Restart ComfyUI.'
IDLE, BUSY = (0, 0), (1, 0)


class Fake:
    """ComfyUI and Ollama in one server. queue: (running, pending) per look at /queue; vram: GB held, per look at
    /system_stats after /free. The last value of each repeats. events: what happened, in order."""

    def __init__(self):
        self.queue, self.vram, self.events = [IDLE], [0.5], []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def answer(self, data):
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == '/queue':
                    running, pending = fake.queue.pop(0) if len(fake.queue) > 1 else fake.queue[0]
                    fake.events.append('busy' if running or pending else 'idle')
                    return self.answer({'queue_running': [0] * running, 'queue_pending': [0] * pending})
                if self.path == '/system_stats':
                    gb = 12
                    if 'POST /free' in fake.events:
                        gb = fake.vram.pop(0) if len(fake.vram) > 1 else fake.vram[0]
                        fake.events.append(f'holds {gb}')
                    return self.answer({'devices': [{'torch_vram_total': int(gb * 1024 ** 3)}]})
                return self.answer({'models': [{'name': 'qwen3:8b'}]})

            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length') or 0))
                fake.events.append('load' if self.path == '/api/generate' else f'POST {self.path}')
                self.answer({'response': '{"subjects": ["a hill"]}'})

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def laptop(monkeypatch, tmp_path):
    """(fake, codex_text, local_run): the two scripts of the copy, pointed at the fake, with short waits."""
    fake = Fake()
    local = script('local_run')
    monkeypatch.setitem(sys.modules, 'local_run', local)   # the one `import local_run` finds
    text = script('codex_text')
    local.API = text.OLLAMA = fake.url
    local.POLL, local.STUCK, local.UNLOAD_WAIT = 0.02, 0.5, 5
    text.LOG = tmp_path / 'text-runs.csv'
    monkeypatch.delenv('TASTE_COMFY_WAIT', raising=False)
    yield fake, text, local
    fake.server.shutdown()
    fake.server.server_close()


def last(events, what):
    return len(events) - 1 - events[::-1].index(what)


def test_the_local_model_waits_while_an_image_runs(laptop):
    fake, text, _ = laptop
    fake.queue = [BUSY, (1, 2), BUSY, IDLE]
    answer, _ = text.ask_local('subjects', 'x')
    e = fake.events
    assert 'a hill' in answer and e.count('load') == 1
    assert last(e, 'busy') < e.index('POST /free') < e.index('load'), e
    assert [x for x in e if x.startswith('POST')] == ['POST /free'], 'never interrupts or clears another job'


def test_the_local_model_waits_for_the_memory(laptop):
    fake, text, _ = laptop
    fake.vram = [12, 12, 12, 1.5]
    text.ask_local('subjects', 'x')
    assert fake.events.count('holds 12') == 3 and fake.events.index('holds 1.5') < fake.events.index('load'), fake.events


def test_an_image_that_starts_while_the_memory_frees_is_waited_for(laptop):
    fake, text, _ = laptop
    fake.queue, fake.vram = [IDLE, BUSY, BUSY, BUSY, BUSY, IDLE], [12, 0.5]
    text.ask_local('subjects', 'x')
    assert last(fake.events, 'busy') < fake.events.index('load'), fake.events


def test_the_memory_wait_ends_by_itself(laptop):
    fake, text, local = laptop
    fake.vram, local.UNLOAD_WAIT = [12], 0.3
    start = time.time()
    text.ask_local('subjects', 'x')
    assert fake.events.count('load') == 1 and 0.3 <= time.time() - start < 15


def test_a_long_wait_gives_up_with_words_and_no_model(laptop, monkeypatch):
    fake, text, _ = laptop
    fake.queue = [BUSY]
    monkeypatch.setenv('TASTE_COMFY_WAIT', '1')
    with pytest.raises(SystemExit) as e:
        text.ask_local('subjects', 'x')
    assert str(e.value) == ('ComfyUI is still making images after 1 minute. Try again when they are done; '
                            'if it hangs, restart ComfyUI.')
    assert 'load' not in fake.events and 'POST /free' not in fake.events


def test_a_stuck_comfyui_is_named(laptop):
    fake, text, _ = laptop
    fake.queue = [(0, 2)]
    with pytest.raises(SystemExit) as e:
        text.ask_local('subjects', 'x')
    assert str(e.value) == STUCK and 'load' not in fake.events


def test_goes_on_when_comfyui_is_off(laptop):
    fake, text, local = laptop
    local.API = 'http://127.0.0.1:9'   # nothing listens there
    start = time.time()
    text.ask_local('subjects', 'x')
    assert fake.events == ['load'] and time.time() - start < 20


# ---------------------------------------------------------------- the app around it

@pytest.fixture
def app(laptop, monkeypatch):
    mod = script('app')
    monkeypatch.setattr(mod, 'local_only', lambda: True)
    return mod


def test_a_run_says_it_waits_and_stop_ends_the_wait(app, laptop):
    fake, _, _ = laptop
    fake.queue = [BUSY, BUSY, IDLE]
    said = []
    app.CUR.clear()
    app.comfy_wait(said.append)
    assert app.CUR['phase'] == WAITING and said == [WAITING]
    fake.queue = [BUSY]
    app.CUR['cancel'] = True
    with pytest.raises(RuntimeError, match='stopped before the first image'):
        app.comfy_wait(said.append)
    fake.queue, app.CUR['cancel'] = [(0, 1)], False
    with pytest.raises(RuntimeError, match='Restart ComfyUI'):
        app.comfy_wait(said.append)


def test_the_app_gives_the_local_text_step_time_to_wait(app, monkeypatch):
    calls = []

    def run(cmd, **kw):
        calls.append(kw)
        return type('R', (), {'returncode': 0, 'stdout': '{"subjects": ["a"]}', 'stderr': ''})()

    monkeypatch.setattr('subprocess.run', run)
    app.text_job('subjects', '--style', 'x')   # a run: the script's own 10 minutes
    handler = app.Handler.__new__(app.Handler)
    monkeypatch.setattr(app, 'style_file', lambda key: {})
    handler.read_body = lambda: {'style': 'x', 'n': 2}
    handler.post_text_subjects()   # a button: the browser gives up after about 5 minutes
    handler.read_body = lambda: {'prompt': 'a hill', 'change': 'warmer'}
    handler.post_text_rewrite()
    assert [kw['timeout'] for kw in calls] == [1000] * 3
    assert [(kw['env'] or {}).get('TASTE_COMFY_WAIT') for kw in calls] == [None, '180', '180']


def test_a_busy_comfyui_is_not_held_against_a_batch_title(app, monkeypatch):
    for name, fn in (('title_of', lambda b: ''), ('lineage', dict), ('related_titles', lambda b: []), ('is_batch', lambda b: True)):
        monkeypatch.setattr(app, name, fn)
    seen = []

    def run(cmd, **kw):
        seen.append(kw['timeout'])
        return type('R', (), {'returncode': 1, 'stdout': '', 'stderr': STUCK})()

    monkeypatch.setattr('subprocess.run', run)
    assert app.auto_title(B1) is False
    assert B1 not in app._NAME_FAILED and app._NAME_BACKOFF[0] > time.time() + 800 and seen == [1000]


def test_the_header_chip_says_it_waits(page):
    job = {**api(page, 'job'), 'running': True, 'phase': WAITING, 'batch': B1, 'kind': 'batch', 'made': [], 'failed': [],
           'expected': ['a', 'b'], 'started': time.time(), 'queue': [], 'exists': True, 'dry_run': False, 'current': None}
    page.route(re.compile(r'/api/job(\?|$)'), lambda route: route.fulfill(json=job))
    go(page, '/gallery')   # on Batches the run's own row says it, and the chip is hidden
    page.wait_for_selector('.job-chip .label:has-text("Waiting for ComfyUI")')
    assert 'Writing subjects' not in page.inner_text('.job-chip')
