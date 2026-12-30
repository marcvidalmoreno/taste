"""Stands in for the Vercel CLI in the regression check (TASTE_VERCEL). It runs in the fake gallery folder, records each
call and "deploys" by copying public/ to ../live. Files beside the gallery steer it:
  vercel-fail           answer like an expired sign-in
  vercel-meanwhile.json the picks Marc changes while this update runs (taken once)"""
import os, shutil, sys, uuid
from pathlib import Path

gallery = Path.cwd()
beside = gallery.parent
with open(beside / 'vercel-calls.txt', 'a', encoding='utf-8') as fh:
    fh.write(' '.join(sys.argv[1:]) + '\n')
if (beside / 'vercel-fail').exists():
    print('Error: The specified token is not valid. Use `vercel login` to generate a new token.')
    sys.exit(1)
live = beside / 'live'
shutil.rmtree(live, ignore_errors=True)
shutil.copytree(gallery / 'public', live)
meanwhile = beside / 'vercel-meanwhile.json'
if meanwhile.exists():
    base = beside / 'generated' / 'codex'
    os.replace(meanwhile, base / 'publish.json')
    (base / '.gallery-sync.pending').write_text(uuid.uuid4().hex, encoding='utf-8')
