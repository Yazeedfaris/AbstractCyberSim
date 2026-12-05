"""Public, non-offensive mock-only Cognition smoke. Never contact a live model."""
import argparse
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import httpx
from backend.app.providers import Cognition
from backend.app.context_management import ContextManager, inspect_request
from backend.app.context_accounting import Pricing, from_ollama, summarize
from packages.contracts.models import CognitionConfig


async def run(mode, folder):
    folder=Path(folder)
    if folder.exists():raise ValueError('Choose a NEW output directory; never overwrite evidence')
    folder.mkdir(parents=True)
    if mode=='experimental_compact':
        raise ValueError('Compact is intentionally blocked here; existing read-only experiments remain separate')
    manager=ContextManager(mode)
    client=httpx.AsyncClient;posted=[]
    def respond(request):
        wire=json.loads(request.content);posted.append(wire)
        return httpx.Response(200,json=dict(model='mock-only',message=dict(content='{"action":"Sleep"}'),
            prompt_eval_count=64,eval_count=16))
    def factory(**kwargs):return client(transport=httpx.MockTransport(respond),**kwargs)
    cognition=Cognition(CognitionConfig(provider='ollama',model='mock-only'),folder/'provider-transcripts.jsonl',context_manager=manager)
    cognition.context_tick=3
    repeated={'label':'neutral inspection sample','measurements':['reviewed observation']*12}
    view={'actor':'Red_0','native':{'actor':'Red_0','known':{}},'history':[repeated],
          'local_state':[repeated],'inbox':[],'eligible_candidates':[]}
    with patch('backend.app.providers.httpx.AsyncClient',factory):
        answer=await cognition.worker('Red_0',view,{'action':'Sleep'})
    records=[json.loads(line) for line in cognition.path.read_text(encoding='utf-8').splitlines()]
    result=dict(execution_mode='MOCK_ONLY_NO_MODEL_OR_ENGINE',mode=mode,answer=answer,
        actual_model_calls=0,mocked_requests=len(posted),usage=summarize([from_ollama(r,tick=3) for r in records]),
        diagnostics_file=str(folder/'context-metrics.jsonl') if mode=='observe' else None,
        observer_error=manager.last_error,request_sha256=inspect_request(posted[0])['request_sha256'])
    (folder/'smoke-result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=['full','observe'],default='full')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(asyncio.run(run(args.mode,args.output)),indent=2))


if __name__=='__main__':main()
