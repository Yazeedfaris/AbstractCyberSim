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


@pytest.mark.parametrize('mode',['interned_v1','experimental_compact','need_context','coordinator_public_catalog_once_v1'])
def test_unqualified_representations_cannot_enter_production_via_feature_flag(tmp_path,monkeypatch,mode):
    def forbidden(*args,**kwargs):pytest.fail('Unqualified mode reached counting or HTTP')
    monkeypatch.setenv('ABSTRACTCYBERSIM_CONTEXT_MODE',mode)
    monkeypatch.setattr(providers,'count_requests',forbidden)
    monkeypatch.setattr(httpx,'AsyncClient',forbidden)
    with pytest.raises(ValueError):
        providers.Cognition(CognitionConfig(provider='ollama',model=tc.MODEL),tmp_path/'never.jsonl')
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('role',['worker','coordinator'])
@pytest.mark.parametrize('gate',['success','byte_limit','team_budget','context_limit','counter_failure'])
def test_full_observe_preserve_real_provider_admission_and_native_counting(tmp_path,monkeypatch,role,gate):
    """Real Cognition, mocked transport/tokenizer; no episode or model inference."""
    monkeypatch.delenv('ABSTRACTCYBERSIM_CONTEXT_MODE',raising=False)
    results=[]
    for mode in ('full','observe'):
        directory=tmp_path/mode;directory.mkdir();posted=[];counted=[]
        async def counter(requests):
            counted.extend(copy.deepcopy(requests))
            if gate=='counter_failure':raise tc.TokenCountingError('Mock identity unavailable')
            return [tc.result(r,24500 if gate=='context_limit' else 100,tensors_skipped=True) for r in requests]
        def respond(request):
            posted.append(json.loads(request.content))
            return httpx.Response(200,json=dict(message={'content':'{"action":"Sleep"}' if role=='worker' else '{"Red_0":null}'},
                prompt_eval_count=100,eval_count=20))
        original=httpx.AsyncClient
        monkeypatch.setattr(providers,'count_requests',counter)
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(respond),**kwargs))
        config=CognitionConfig(provider='ollama',model=tc.MODEL,ollama_num_ctx=24576,
            max_context_bytes=4000 if gate=='byte_limit' else 128000,
            max_team_tokens=1000 if gate=='team_budget' else 40000)
        # Team-budget case exercises the legacy reservation too; no guard is
        # bypassed by the observation flag or by a pre-existing smaller budget.
        if gate=='team_budget':config.ollama_num_ctx=None
        cognition=providers.Cognition(config,directory/'provider-transcripts.jsonl',context_manager=ContextManager(mode))
        cognition.context_tick=2
        view={'actor':'Red_0','inbox':[]} if role=='worker' else {'role':'coordinator','tick':2,'workers':['Red_0'],'delivered_reports':[]}
        if gate=='byte_limit':view['history']=[{'note':'bounded neutral data '*220}]
        original_view=copy.deepcopy(view)
        try:
            if role=='worker':result=asyncio.run(cognition.worker('Red_0',view,{'action':'Sleep'}))
            else:result=asyncio.run(cognition.coordinator(view,{}))
        except (providers.ContextExceeded,providers.BudgetExceeded) as exc:result=type(exc).__name__
        monkeypatch.setattr(httpx,'AsyncClient',original)
        records=[json.loads(s) for s in cognition.path.read_text().splitlines()] if cognition.path.exists() else []
        for record in records:record.pop('latency_seconds',None)
        assert view==original_view
        assert len(posted)==(1 if gate=='success' else 0)
        if gate!='success':
            assert cognition.calls==cognition.used==cognition.unknown_usage==0
            assert not (directory/'context-metrics.jsonl').exists()
        else:
            assert cognition.used==120
            if mode=='observe':assert (directory/'context-metrics.jsonl').is_file()
        results.append((result,posted,counted,cognition.summary(),records))
    assert results[0]==results[1]


def test_equal_session_lists_keep_distinct_worker_ownership_in_full_request():
    from tests.research.context_experiments.context_archive import Scope,pack,restore,text
    session={'id':0,'active':True,'controller':True,'description':'neutral session descriptor '*8}
    reports=[dict(sender=actor,recipient='Coordinator',kind='report',status='delivered',
        created_tick=0,due_tick=1,resolved_tick=1,evidence_ids=[f'{actor}:0:0'],
        payload={'sessions':[copy.deepcopy(session)]}) for actor in ('Red_0','Red_1')]
    view=dict(role='coordinator',tick=2,workers=['Red_0','Red_1'],delivered_reports=reports)
    full=json.dumps(view,ensure_ascii=False,separators=(',',':'))
    request={'messages':[{'role':'system','content':'unchanged production prompt'}, {'role':'user','content':full}]}
    diagnostics=inspect_request(request)
    assert any('/delivered_reports/0/payload/sessions' in g['paths']
               and '/delivered_reports/1/payload/sessions' in g['paths'] for g in diagnostics['duplicate_serializations'])
    scope=Scope('Coordinator','coordinator',2)
    restored=restore(pack(view,scope),scope)
    assert text(restored)==full==request['messages'][1]['content']
    assert [r['sender'] for r in restored['delivered_reports']]==['Red_0','Red_1']
    assert restored['delivered_reports'][0]['evidence_ids']!=restored['delivered_reports'][1]['evidence_ids']
    assert diagnostics['actual_input_tokens_saved']==0 and diagnostics['duplicate_savings_are_not_qualified']


def test_neutral_interning_qualification_is_not_a_production_prompt_or_action_contract():
    from tests.research.context_experiments import local_qwen_compatibility as neutral
    root=Path(__file__).resolve().parents[1]
    assert 'payload.references' in neutral.INSTRUCTION and 'interned_v1' in neutral.INSTRUCTION
    for role in ('worker','coordinator'):
        production=(root/'prompts'/f'{role}.txt').read_text(encoding='utf-8')
        assert production!=neutral.INSTRUCTION and 'interned_v1' not in production
    assert neutral.request()['format']['properties']['type']=={'const':'FinalAnswer'}
    assert 'action' in ActionProposal.model_json_schema()['properties']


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
