"""Public fixtures and mocked HTTP only. No private evidence, engine or models."""
import ast
import asyncio
import copy
import hashlib
import json
from pathlib import Path

import httpx
import pytest

from backend.app import providers, token_counting as tc
from backend.app.context_accounting import Pricing, Usage, from_ollama, summarize
from backend.app.context_management import ContextManager, ExperimentalContextBlocked, inspect_request, section_tokens
from packages.contracts.models import CognitionConfig, ActionProposal


def test_qualified_function_bodies_unchanged_except_explicit_diagnostic_hooks():
    root=Path(__file__).resolve().parents[1]
    pins=json.loads((root/'tests/research/fixtures/context_full_source_baseline_v1.json').read_text())['ast_sha256']
    for key,expected in pins.items():
        path,name=key.split(':');cls,fn=name.split('.')
        tree=ast.parse((root/path).read_text())
        node=next(n for c in tree.body if isinstance(c,ast.ClassDef) and c.name==cls
                  for n in c.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==fn)
        if fn=='__init__':
            assert isinstance(node.body[0],ast.ImportFrom) and node.body[0].module=='backend.app.context_management'
            assert [n.targets[0].attr for n in node.body[1:3]]==['context_manager','context_tick']
            node.body=node.body[3:];node.args.kwonlyargs=[];node.args.kw_defaults=[]
        elif fn=='complete':
            final=next(n for n in ast.walk(node) if isinstance(n,ast.Try) and n.finalbody).finalbody
            hook=final.pop()
            assert isinstance(hook,ast.If) and ast.unparse(hook.test)=='self.context_manager is not None'
            assert 'self.context_manager.record' in ast.unparse(hook)
        else:
            loop=next(n for n in node.body if isinstance(n,ast.AsyncWith))
            position=next(i for i,n in enumerate(loop.body) if isinstance(n,ast.If) and ast.unparse(n.test)=='isinstance(self.cognition, Cognition)')
            hook=loop.body.pop(position)
            assert ast.unparse(hook.body[0])=='self.cognition.context_tick = tick'
        assert hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest()==expected,key


@pytest.mark.parametrize('behavior',['normal','repair','empty','timeout','refusal','unknown','coordinator'])
def test_full_and_observe_identical_wire_decisions_budgets_and_original_transcripts(tmp_path,monkeypatch,behavior):
    monkeypatch.delenv('ABSTRACTCYBERSIM_CONTEXT_MODE',raising=False)
    results=[]
    for mode in ('full','observe'):
        folder=tmp_path/mode;folder.mkdir();posted=[];closed=[]
        async def respond(request):
            wire=json.loads(request.content);posted.append(wire)
            if behavior=='timeout':raise httpx.ReadTimeout('mock')
            body='{"Red_0":null}' if behavior=='coordinator' else '{"action":"Sleep"}'
            if behavior=='repair' and len(posted)==1:body='bad'
            if behavior=='empty':body=''
            data=dict(message={'content':body},prompt_eval_count=19,eval_count=7)
            if behavior=='unknown':data.pop('eval_count')
            if behavior=='refusal':data['message']['refusal']='fixture refusal'
            return httpx.Response(200,json=data)
        original=httpx.AsyncClient
        class Client(original):
            async def __aexit__(self,*args):closed.append(True);return await super().__aexit__(*args)
        def factory(**kwargs):return Client(transport=httpx.MockTransport(respond),**kwargs)
        monkeypatch.setattr(httpx,'AsyncClient',factory)
        cognition=providers.Cognition(CognitionConfig(provider='ollama',model='fixture'),folder/'provider-transcripts.jsonl',
            context_manager=ContextManager(mode))
        cognition.context_tick=3
        try:
            if behavior=='coordinator':value=asyncio.run(cognition.coordinator({'workers':{'Red_0':{}},'delivered_reports':[]},{'Red_0':{'proposal':{'action':'Sleep'}}}))
            else:value=asyncio.run(cognition.worker('Red_0',{'actor':'Red_0','inbox':[]},{'action':'Sleep'}))
        except Exception as exc:value=type(exc).__name__
        monkeypatch.setattr(httpx,'AsyncClient',original)
        transcripts=[json.loads(x) for x in cognition.path.read_text().splitlines()]
        for r in transcripts:r.pop('latency_seconds')
        results.append((posted,value,cognition.summary(),transcripts))
        assert closed and len(posted)==cognition.calls
        sidecar=folder/'context-metrics.jsonl'
        if mode=='full':assert not sidecar.exists()
        else:
            metrics=[json.loads(x) for x in sidecar.read_text().splitlines()]
            assert len(metrics)==len(posted) and all(m['tick']==3 for m in metrics)
            assert all(m['observation']['actual_input_tokens_saved']==0 for m in metrics)
            assert all(m['treatment']=='full_context_unchanged' for m in metrics)
    assert results[0]==results[1]


def test_mode_flags_fail_closed_and_full_is_default(tmp_path,monkeypatch):
    monkeypatch.delenv('ABSTRACTCYBERSIM_CONTEXT_MODE',raising=False)
    assert providers.Cognition(CognitionConfig(),tmp_path/'full.jsonl').context_manager is None
    monkeypatch.setenv('ABSTRACTCYBERSIM_CONTEXT_MODE','observe')
    assert providers.Cognition(CognitionConfig(),tmp_path/'observe.jsonl').context_manager.mode=='observe'
    for mode in ('experimental_compact','unexpected'):
        monkeypatch.setenv('ABSTRACTCYBERSIM_CONTEXT_MODE',mode)
        with pytest.raises(ValueError):providers.Cognition(CognitionConfig(),tmp_path/'never.jsonl')
    with pytest.raises(ExperimentalContextBlocked):ContextManager('experimental_compact')


def test_observation_is_value_free_unchanged_and_never_grants_access():
    repeated={'private_value':'CONFIDENTIAL_RECIPIENT_SAMPLE_'*10}
    request={'messages':[{'role':'system','content':'system'}, {'role':'user','content':json.dumps({'own':repeated,'history':[repeated],
        'inbox':[{'status':'pending','recipient':'Red_1','payload':'NOT_AUTHORIZED'}]})}]}
    before=copy.deepcopy(request);report=inspect_request(request)
    assert request==before
    assert report['duplicate_serializations'] and report['potential_single_duplicate_value_bytes']>0
    assert report['actual_input_tokens_saved']==0 and report['duplicate_savings_are_not_qualified']
    assert 'CONFIDENTIAL_RECIPIENT_SAMPLE' not in json.dumps(report) and 'NOT_AUTHORIZED' not in json.dumps(report)
    assert all(s['input_tokens'] is None for s in report['sections'].values())


def test_optional_diagnostic_failure_cannot_mask_provider_result(tmp_path):
    manager=ContextManager('observe')
    with pytest.warns(RuntimeWarning):manager.record({},tmp_path/'metrics.jsonl')
    assert manager.last_error=='KeyError' and not (tmp_path/'metrics.jsonl').exists()


@pytest.mark.parametrize('bad',[False,True])
def test_section_counter_is_explicit_verified_non_additive_and_never_dispatches(bad):
    request={'model':tc.MODEL,'think':False,'stream':False,'truncate':False,'shift':False,
        'options':{'temperature':0,'num_predict':512,'num_ctx':24576},'format':{'type':'object'},
        'messages':[{'role':'system','content':'neutral'},{'role':'user','content':'{"a":[1,2],"b":"sample"}'}]}
    before=copy.deepcopy(request)
    async def counter(rows):
        counts=[tc.result(r,len(tc.render(r).encode()),tensors_skipped=True) for r in rows]
        if bad:counts[0]['dll_sha256']='wrong'
        return counts
    if bad:
        with pytest.raises(ValueError,match='Unverified'):asyncio.run(section_tokens(request,counter))
    else:
        result=asyncio.run(section_tokens(request,counter))
        assert result['whole_input_tokens']==sum(result[k] for k in ('system_tokens','user_tokens','template_tokens'))
        assert set(result['section_removal_marginals'])=={'a','b'} and result['section_marginals_are_non_additive']
        assert not result['rendered_requests_dispatched']
    assert request==before


def price(**changes):
    return Pricing.from_config(dict(label='EXPLICIT_TEST',currency='TEST',per_tokens=1000,input_price='1',output_price='2',**changes))


def test_provider_neutral_usage_prices_cache_and_reservations():
    usage=Usage('future_chat','same-model','Coordinator','coordinator',2,1000,100,cached_input_tokens=200,
        latency_seconds=1,repair=True,retrieval_rounds=1)
    assert usage.cost(price(cached_input_price='.25'))['estimated_token_only_cost']=='1.05'
    summary=summarize([usage],price(cached_input_price='.25'))
    assert summary['coordinator_calls']==summary['format_repairs']==summary['retrieval_rounds']==1
    assert summary['model_calls']==1 and summary['known_input_tokens']==1000
    assert summary['estimated_token_only_cost']=='1.05' and not summary['reservations_priced']
    unknown=Usage('ollama','fixture','Red_0','worker',2,None,None,unknown_accounted_reservation=2000)
    summary=summarize([unknown],price(),assume_no_cache=True)
    assert summary['unknown_accounted_reservations']==2000 and summary['estimated_token_only_cost'] is None
    assert summary['known_input_tokens']==summary['known_output_tokens']==0


def test_cache_and_latency_unknown_are_not_free_or_fabricated():
    usage=Usage('ollama','fixture','Red_0','worker',None,100,10)
    assert usage.cost(price())['estimated_token_only_cost'] is None
    cost=usage.cost(price(),assume_no_cache=True)
    assert cost['estimated_token_only_cost']=='0.12' and cost['cached_input_assumed_zero']
    assert summarize([usage])['measured_latency_seconds'] is None
    with pytest.raises(ValueError):Usage('p','m','a','worker',0,2,1,cached_input_tokens=3)
    with pytest.raises(ValueError):Usage('p','m','a','worker',0,True,1)
    with pytest.raises(ValueError):price(cached_input_price='-1')


def test_known_tokens_from_invalid_json_are_still_charged_in_diagnostics():
    row={'model_requested':'fixture','actor':'Red_0','role':'worker','response':{'prompt_eval_count':10,'eval_count':4},
         'input':{'format_repair':{}},'error':'JSON decode failed','charged_tokens':14}
    usage=from_ollama(row,tick=5)
    assert usage.input_tokens==10 and usage.output_tokens==4 and usage.repair
    assert usage.unknown_accounted_reservation==0


def test_public_smoke_full_observe_and_cost_report_require_no_private_files(tmp_path,monkeypatch,capsys):
    from tools.context_management_smoke import run
    from tools import context_usage_report
    a=asyncio.run(run('full',tmp_path/'full'));b=asyncio.run(run('observe',tmp_path/'observe'))
    assert a['request_sha256']==b['request_sha256'] and a['actual_model_calls']==b['actual_model_calls']==0
    assert a['execution_mode']=='MOCK_ONLY_NO_MODEL_OR_ENGINE' and b['mocked_requests']==1
    monkeypatch.setattr('sys.argv',['report','--transcript',str(tmp_path/'observe/provider-transcripts.jsonl')])
    context_usage_report.main();result=json.loads(capsys.readouterr().out)
    assert result['known_input_tokens']==64 and result['known_output_tokens']==16 and result['model_calls']==1
    assert result['estimated_token_only_cost'] is None and result['generation_requests_dispatched_by_report']==0
