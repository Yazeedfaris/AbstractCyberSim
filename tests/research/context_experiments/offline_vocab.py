"""Disposable filesystem-only use of the existing pinned vocab ABI. NEVER dispatch.

Production counter/renderer files remain unchanged. Only this child process swaps
its asset locator for the same local hash checks, without Ollama metadata HTTP.
Counts are conditional on the historical pinned renderer, not current runtime
verification. No context/tensors/sampler is loaded; native_counts verifies that.
"""
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import httpx

from backend.app import token_counting as tc


def assets():
    if os.name!='nt' or platform.machine().lower() not in ('amd64','x86_64'):
        raise tc.TokenCountingError('Pinned vocabulary requires Windows AMD64')
    models=Path(os.environ.get('OLLAMA_MODELS',str(Path.home()/'.ollama/models')))
    manifest=models/'manifests/registry.ollama.ai/library/qwen3.5/4b'
    tc._hash_file(manifest,tc.MANIFEST_DIGEST,'offline pinned manifest')
    if not any(layer.get('digest')=='sha256:'+tc.GGUF_DIGEST
               and layer.get('mediaType')=='application/vnd.ollama.image.model'
               for layer in json.loads(manifest.read_bytes())['layers']):
        raise tc.TokenCountingError('Pinned vocabulary layer missing')
    dll=Path(os.environ.get('LOCALAPPDATA',''))/'Programs/Ollama/lib/ollama/libllama.dll'
    blob=models/'blobs'/('sha256-'+tc.GGUF_DIGEST)
    tc._hash_file(dll,tc.DLL_DIGEST,'offline libllama')
    tc._hash_file(blob,tc.GGUF_DIGEST,'offline GGUF')
    return dll,blob


def validate(requests,counts):
    if len(counts)!=len(requests):raise tc.TokenCountingError('Incomplete offline count batch')
    for request,row in zip(requests,counts,strict=True):
        tc.render(request)
        n=row.get('input_tokens')
        if type(n) is not int or not 0<=n<=tc.MAX_PAYLOAD:
            raise tc.TokenCountingError('Invalid offline count')
        if any(row.get(k)!=v for k,v in tc.result(request,n).items()) or row.get('tensors_skipped') is not True:
            raise tc.TokenCountingError('Offline request/model/ABI fingerprint mismatch')
    return counts


def count(requests):
    if not 1<=len(requests)<=tc.MAX_BATCH:raise tc.TokenCountingError('Offline batch outside 1..128')
    for request in requests:tc.render(request)
    payload=json.dumps(requests,ensure_ascii=False).encode()
    if len(payload)>tc.MAX_PAYLOAD:raise tc.TokenCountingError('Offline payload too large')
    completed=subprocess.run([sys.executable,'-B','-m',__name__,'--count-worker'],cwd=tc.ROOT,input=payload,
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=tc.HELPER_TIMEOUT,check=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    if len(completed.stdout)>tc.MAX_PAYLOAD:raise tc.TokenCountingError('Offline result too large')
    return validate(requests,json.loads(completed.stdout)['counts'])


def worker():
    def denied(*args,**kwargs):raise tc.TokenCountingError('HTTP prohibited in offline vocab worker')
    httpx.Client=denied;httpx.AsyncClient=denied
    payload=sys.stdin.buffer.read(tc.MAX_PAYLOAD+1)
    if len(payload)>tc.MAX_PAYLOAD:raise tc.TokenCountingError('Offline payload too large')
    requests=json.loads(payload)
    if not isinstance(requests,list) or not 1<=len(requests)<=tc.MAX_BATCH:
        raise tc.TokenCountingError('Offline batch outside scope')
    tc.verify_assets=assets  # This disposable process only; same mandatory local hashes.
    counts=validate(requests,tc.native_counts(requests))
    for row in counts:
        row.pop('initialization_and_batch_seconds',None)
        row.update(offline_local_assets_verified=True,current_ollama_runtime_verified=False)
    print(json.dumps({'counts':counts}))


if __name__=='__main__':
    if sys.argv[1:]!=['--count-worker']:raise SystemExit('Internal counting worker only')
    worker()
