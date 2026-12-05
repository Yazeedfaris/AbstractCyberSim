import asyncio
import copy
import hashlib
import json
from types import SimpleNamespace

import httpx
import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import packet17_adapter as adapter
from tests.research.context_experiments import large_neutral_benchmark as large
from tests.research.context_experiments import neutral_quality_benchmark as bench


def test_case_loading_and_frozen_original_eight_unchanged():
    old_fixture=bench.FIXTURE;old_plan=bench.review_plan();old_raw=old_fixture.read_bytes()
    bundle=adapter.case_bundle();case=bundle['cases'][0]
    assert len(bundle['cases'])==1 and case['id']=='packet_17'
    assert case==large.cases(large.dataset())[0]
    assert hashlib.sha256(large.FIXTURE.read_bytes()).hexdigest()==adapter.DATASET_SHA256
    assert json.loads(adapter.ReadOnlyCaseBundle().read_text(encoding='utf-8'))==bundle
    assert bench.FIXTURE is old_fixture and old_fixture.read_bytes()==old_raw
    assert bench.review_plan()==old_plan and len(old_plan['case_order'])==8
    with pytest.raises(ValueError):adapter.review_plan(case_id='packet_42')


def test_exact_bytecode_reused_without_mutating_shared_globals():
    original=bench.execute_reviewed;before=dict(original.__globals__)
    a=adapter.bound_runner();b=adapter.bound_runner()
    assert a.__code__ is b.__code__ is original.__code__
    assert a.__globals__ is not b.__globals__ and a.__globals__ is not original.__globals__
    assert original.__globals__==before
    for name in before:
        if name not in ('FIXTURE','review_plan'):
            assert a.__globals__[name] is before[name]
    assert a.__kwdefaults__==original.__kwdefaults__


def test_exact_v3_input_schema_and_researcher_key_is_not_in_model_packet():
    c=adapter.case_bundle()['cases'][0];p=bench.prepare(c)
    assert len(p['authorized_records'])==24
    full=bench.model_request(p,'full',[]);v2=bench.model_request(p,'v2',[])
    assert full['messages'][0]==v2['messages'][0]==dict(role='system',content=bench.INSTRUCTION)
    assert full['format']==v2['format']==bench.response_schema(list(p['authorized_records']))
    assert full['options']==v2['options']==dict(temperature=0,num_predict=512,num_ctx=24576)
    changed=copy.deepcopy(c);changed['rubric']['expected']['answer']='NOT A MODEL HINT'
    assert bench.model_request(bench.prepare(changed),'full',[])==full
    raw=json.dumps([full,v2]);assert 'NOT A MODEL HINT' not in raw
    assert 'rubric' not in raw and 'packet_17' not in raw and 'answer_record_id' not in raw
    assert all(eid not in raw for eid in ('entry_x26','entry_i69','entry_h07'))
    assert set(full['format']['oneOf'][1]['properties']['sources']['properties'])==set(p['authorized_records'])


def test_reference_answer_source_receipts_and_retrieval_rules():
    c=adapter.case_bundle()['cases'][0];p=bench.prepare(c);a=large.reference_answer(c,p)
    assert a['sources']=={'entry_j31':'mechanic_b'} and a['stale'] is False
    assert a['observation_ticks']=={'entry_j31':14} and a['receipt_ticks']=={'entry_j31':15}
    assert a['answer']==next(r['condition'] for r in c['records'] if r['id']=='entry_j31')
    assert bench.score(c,p,a,full=True)['task_answer_correct']
    good=large.lookup(p,['entry_j31'])['result']
    assert bench.score(c,p,a,retrieved=[good])['task_answer_correct']
    assert large.lookup(p,['entry_x26'])['result']=={'status':'not_available'}
    assert large.lookup(p,['forged'])['result']=={'status':'not_available'}
    assert large.lookup(p,['entry_j31'],2)['result']=={'status':'retrieval_round_limit'}
    assert bench.lookup(p,large.lookup(p,['entry_j31'])['request'],reader='reader_b',
        role=c['role'],rounds_used=0)=={'status':'scope_mismatch'}
    wrong=copy.deepcopy(a);wrong['receipt_ticks']['entry_j31']=14
    assert not bench.score(c,p,wrong,full=True)['task_answer_correct']


def test_new_plan_keeps_existing_ceilings_and_pins_all_dependencies():
    old=bench.review_plan(large.ASSUMPTIONS,case_id='one_required_note');plan=adapter.review_plan()
    assert plan==adapter.review_plan() and tc.digest(plan)!=tc.digest(old)
    assert plan['version']==bench.REVIEW_VERSION=='neutral_quality_interface_v3'
    assert plan['settings']==old['settings'] and plan['limits']==old['limits']
    assert plan['limits']['accounted_tokens']==12000 and plan['limits']['accounted_tokens_per_arm']==6000
    assert plan['limits']['model_requests']==4 and plan['limits']['per_request_seconds']==180
    assert plan['limits']['total_seconds_best_effort']==900 and plan['limits']['retrieval_rounds']==2
    assert plan['case_order'][0]['modes']==['v2','full'] and len(plan['case_order'])==1
    assert plan['selected_case']=='packet_17' and plan['automatic_retries']==plan['format_repairs']==0
    assert all(hashlib.sha256((tc.ROOT/path).read_bytes()).hexdigest()==h for path,h in plan['source_sha256'].items())
    raw=json.dumps(plan)
    assert 'entry_j31' not in raw and 'rubric' not in raw and 'mechanic_b' not in raw


@pytest.mark.parametrize('mode',['missing','wrong','old_v3','old_large_design'])
def test_authorization_rejected_before_resources_or_http(mode):
    plan=adapter.review_plan()
    kwargs={'authorization':True,'approved_sha256':tc.digest(plan)}
    if mode=='missing':kwargs['authorization']=False
    elif mode=='wrong':kwargs['approved_sha256']='incorrect'
    elif mode=='old_v3':kwargs['approved_sha256']=tc.digest(bench.review_plan(case_id='one_required_note'))
    else:kwargs['approved_sha256']='fea26292a27f92e924919ab1104640bc40b7ac406a46351e8362e3eb609c5797'
    with pytest.raises(PermissionError):asyncio.run(adapter.execute_reviewed(plan,**kwargs))


@pytest.mark.parametrize('field',['limits','settings','source_sha256','branch','case_order'])
def test_even_rehashed_modified_plan_fails_canonical_drift_gate(field):
    plan=adapter.review_plan()
    if field=='limits':plan[field]['model_requests']=5
    elif field=='settings':plan[field]['temperature']=1
    elif field=='source_sha256':plan[field]['not-reviewed.py']='a'*64
    elif field=='branch':plan[field]='research-workbench'
    else:plan[field][0]['case_id']='packet_42'
    with pytest.raises(ValueError,match='drift'):
        asyncio.run(adapter.execute_reviewed(plan,authorization=True,approved_sha256=tc.digest(plan)))


def test_dataset_drift_fails_closed_without_changing_fixture(monkeypatch,tmp_path):
    changed=tmp_path/'changed.json';changed.write_text(large.FIXTURE.read_text()+' ')
    monkeypatch.setattr(large,'FIXTURE',changed)
    with pytest.raises(ValueError,match='changed'):adapter.review_plan()


@pytest.mark.parametrize('behavior',['normal','two_rounds','endless','unauthorized','timeout','missing_usage',
    'mismatch','bad_json','thinking','context','count_failure','count_identity','arm_budget','shared_budget',
    'request_cap','global_timeout','cancel','resource_failure'])
def test_original_execution_mocked_accounting_limits_and_cleanup(monkeypatch,tmp_path,behavior):
    plan=adapter.review_plan();c=adapter.case_bundle()['cases'][0];p=bench.prepare(c)
    plan['branch']='experiment/context-builder-v2'  # Reviewed identity is mocked; live branch gate is unchanged.
    posted=[];closed=[];counted=[];preflight=[]
    # Short deadlines and injected limits exercise unchanged loop gates without
    # waiting real minutes. Other tests exercise the actual canonical plan gate.
    if behavior=='global_timeout':plan['limits']['total_seconds_best_effort']=.02
    if behavior=='timeout':plan['limits']['per_request_seconds']=.02
    if behavior=='shared_budget':plan['limits']['accounted_tokens']=611
    if behavior=='request_cap':plan['limits']['model_requests']=1
    monkeypatch.setattr(adapter,'review_plan',lambda *args,**kwargs:copy.deepcopy(plan))
    runner=adapter.bound_runner()
    proxy=SimpleNamespace(**vars(tc));proxy.ROOT=tmp_path
    async def counter(requests):
        counted.extend(requests)
        if behavior=='count_failure':raise RuntimeError('mocked counter failure')
        n=5600 if behavior=='arm_budget' else 100
        result=tc.result(requests[0],n,tensors_skipped=True)
        if behavior=='count_identity':result['dll_sha256']='wrong'
        return [result]
    proxy.count_requests=counter
    runner.__globals__['tc']=proxy
    def resources():
        preflight.append(True)
        if behavior=='resource_failure':raise RuntimeError('mocked resource preflight failure')
        return {'available_ram_gib':6,'free_disk_gib':10}
    runner.__globals__['runtime_preflight']=resources
    class Client:
        def __init__(self,**kwargs):assert kwargs==dict(timeout=180,trust_env=False)
        async def __aenter__(self):return self
        async def __aexit__(self,*args):closed.append(True)
        async def post(self,url,**kwargs):
            request=kwargs['json'];posted.append(request)
            packet=json.loads(request['messages'][1]['content'])
            assert packet['context']['case_id']==p['model_initial']['case_id']
            assert url=='http://127.0.0.1:11434/api/chat'
            assert request['think'] is False and request['options']['num_predict']==512
            if behavior in ('timeout','global_timeout','cancel'):await asyncio.sleep(1)
            histories=packet['retrievals']
            if packet['presentation_mode']=='v2' and (not histories or behavior in ('endless','request_cap')
                    or behavior=='two_rounds' and len(histories)==1):
                eid=('entry_x26' if behavior=='unauthorized' else 'entry_f61' if behavior=='two_rounds' and not histories else 'entry_j31')
                final=dict(type='NeedContext',snapshot_id=p['snapshot_id'],evidence_ids=[eid])
            elif behavior=='unauthorized' and packet['presentation_mode']=='v2':
                final=dict(type='FinalAnswer',status='insufficient',answer=None,citations=[],sources={},
                           observation_ticks={},receipt_ticks={},stale=None)
            else:final=large.reference_answer(c,p)
            data=dict(model=tc.MODEL,done=True,done_reason='stop',prompt_eval_count=101 if behavior=='mismatch' else 100,
                eval_count=10,message=dict(content='broken' if behavior=='bad_json' else json.dumps(final),
                    thinking='PRIVATE NEVER LOGGED' if behavior=='thinking' else ''))
            if behavior=='missing_usage':data.pop('eval_count')
            return httpx.Response(200,json=data,request=httpx.Request('POST',url))
        async def get(self,url):
            return httpx.Response(200,json={'models':[dict(name=tc.MODEL,digest=tc.MODEL_DIGEST,
                context_length=4096 if behavior=='context' else 24576)]},request=httpx.Request('GET',url))
    runner.__globals__['httpx']=SimpleNamespace(AsyncClient=Client)
    async def run():
        task=asyncio.create_task(runner(plan,authorization=True,approved_sha256=tc.digest(plan),_mocked=True))
        if behavior=='cancel':
            while not posted:await asyncio.sleep(.001)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):await task
            return json.loads(next((tmp_path/'.local/neutral-quality-paired').glob('*/result.json')).read_text())
        return await asyncio.wait_for(task,5)
    result=asyncio.run(run())
    assert result['execution_mode']=='mocked' and len(posted)==len(result['calls'])<=4
    assert all(row['case_id']=='packet_17' for row in result['calls'])
    assert 'PRIVATE NEVER LOGGED' not in json.dumps(result)
    assert not any(a['score']['live_model_quality_measured'] for a in result['answers'])
    assert preflight
    if behavior!='resource_failure':assert closed
    if behavior in ('normal','two_rounds','endless','unauthorized'):
        assert len(posted)==(4 if behavior in ('two_rounds','endless') else 3)
        assert len(result['answers'])==2 and result['classification'].startswith('COMPLETED')
        assert result['accounted_tokens']==110*len(posted) and result['unknown_reserved_tokens']==0
        v2=next(a for a in result['answers'] if a['mode']=='v2')
        assert v2['score']['task_answer_correct']==(behavior in ('normal','two_rounds'))
        assert result['arm_summary']['full']['requests']==1
        if behavior=='unauthorized':assert v2['retrievals'][0]['result']=={'status':'not_available'}
    else:
        assert result['classification']=='INCONCLUSIVE'
        if behavior in ('timeout','global_timeout','cancel','missing_usage'):
            assert result['unknown_reserved_tokens']==612 and result['accounted_tokens']==612
        if behavior in ('arm_budget','shared_budget','count_failure','count_identity','resource_failure'):
            assert posted==[] and result['accounted_tokens']==0
        if behavior=='request_cap':assert len(posted)==1 and len(counted)==2


def test_cli_preview_only_and_invalid_authorization_never_enters_runtime(monkeypatch,capsys,tmp_path):
    def forbidden(*args,**kwargs):raise AssertionError('Preview or invalid flags entered execution')
    monkeypatch.setattr(adapter,'execute_reviewed',forbidden)
    monkeypatch.setattr(httpx,'Client',forbidden);monkeypatch.setattr(httpx,'AsyncClient',forbidden)
    monkeypatch.setattr('sys.argv',['adapter'])
    adapter.main();packet=json.loads(capsys.readouterr().out)
    assert packet['mode']=='preview_only' and not packet['execution_authorized']
    assert packet['plan_sha256']==tc.digest(packet['plan'])
    for args in (['--execute'],['--authorize-neutral-quality'],['--case-id','packet_42'],
                 ['--execute','--authorize-neutral-quality','--plan-sha256','wrong','--write-plan',str(tmp_path/'plan.json')]):
        monkeypatch.setattr('sys.argv',['adapter',*args])
        with pytest.raises(SystemExit):adapter.main()
    assert not (tmp_path/'plan.json').exists()
