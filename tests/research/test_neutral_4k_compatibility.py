import asyncio
import copy
import json

import httpx
import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import development_4k_counter as dev
from tests.research.context_experiments import neutral_4k_compatibility as harness


def counted(request, tokens):
    reference = dev.reference_request(request)
    return {**tc.result(reference, tokens, tensors_skipped=True), "development_profile": dev.VERSION,
            "configured_capacity": 4096, "development_request_sha256": tc.digest(request),
            "fits_capacity": tokens + 1536 <= 4096}


def plan():
    return {"version": harness.VERSION, "counter_profile": dev.VERSION,
            "calls": [{"request": harness.request(n), "count": counted(harness.request(n), tokens)}
                      for n, tokens in ((0, 60), (2000, 2400))],
            "local_overflow": {"request": harness.request(3000), "count": counted(harness.request(3000), 3000)}}


def test_default_preview_has_no_metadata_or_generation(monkeypatch, capsys):
    monkeypatch.setattr('sys.argv', ['neutral_4k_compatibility'])
    def forbidden(*args, **kwargs): raise AssertionError('No execution in preview')
    monkeypatch.setattr(harness, 'prepare', forbidden)
    harness.main()
    assert json.loads(capsys.readouterr().out)['mode'] == 'preview'


def test_authorization_required_before_any_count_or_dispatch():
    with pytest.raises(PermissionError):
        asyncio.run(harness.execute(plan()))


@pytest.mark.parametrize('mutation', ['extra_call', 'changed_request', 'no_overflow', 'overbudget_call'])
def test_invalid_or_changed_plans_reject(mutation):
    p = plan()
    if mutation == 'extra_call': p['calls'].append(copy.deepcopy(p['calls'][0]))
    if mutation == 'changed_request': p['calls'][0]['request']['think'] = True
    if mutation == 'no_overflow': p['local_overflow'] = copy.deepcopy(p['calls'][0])
    if mutation == 'overbudget_call': p['calls'][0]['count'] = counted(p['calls'][0]['request'], 3000)
    with pytest.raises((ValueError, tc.TokenCountingError)):
        harness.validate_plan(p)


@pytest.mark.parametrize('behavior', ['success', 'mismatch', 'invalid_json', 'context_rejection', 'unknown_context', 'timeout', 'thinking'])
def test_mocked_runtime_is_bounded_and_records_only_final_content(monkeypatch, behavior):
    p = plan()
    sent = []
    async def counter(requests):
        return [counted(r, p['calls'][i]['count']['input_tokens']) for i, r in enumerate(requests)]
    monkeypatch.setattr(dev, 'count_requests', counter)
    class Client:
        def __init__(self, **kwargs): assert kwargs['trust_env'] is False
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, url, json):
            sent.append(json)
            assert url == harness.URL + '/api/chat'
            assert json['options']['num_ctx'] == 4096 and json['truncate'] is json['shift'] is False
            if behavior == 'timeout': raise httpx.ReadTimeout('synthetic timeout')
            if behavior == 'context_rejection':
                return httpx.Response(400, json={'error':'context limit exceeded'}, request=httpx.Request('POST', url))
            predicted = p['calls'][len(sent)-1]['count']['input_tokens']
            data = {'model':tc.MODEL, 'done':True, 'done_reason':'stop', 'prompt_eval_count':predicted,
                    'eval_count':8, 'message':{'content':'invalid' if behavior=='invalid_json' else '{"status":"ok","item":"ceramic"}',
                                             'thinking':'PRIVATE TEXT MUST NOT BE LOGGED' if behavior=='thinking' else ''}}
            if behavior == 'mismatch': data['prompt_eval_count'] -= 1
            return httpx.Response(200, json=data, request=httpx.Request('POST', url))
        async def get(self, url):
            return httpx.Response(200, json={'models':[{'name':tc.MODEL,'digest':tc.MODEL_DIGEST,
                'context_length':8192 if behavior=='unknown_context' else 4096}]},request=httpx.Request('GET',url))
    monkeypatch.setattr(httpx,'AsyncClient',Client)
    result=asyncio.run(harness.execute(p,authorization=True))
    assert len(sent)==result['provider_calls']==(2 if behavior=='success' else 1)
    assert 'PRIVATE TEXT MUST NOT BE LOGGED' not in json.dumps(result)
    assert (result['classification']=='NEUTRAL_4K_COMPATIBILITY_CONFIRMED') is (behavior=='success')
