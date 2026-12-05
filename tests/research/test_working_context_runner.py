"""Existing paired-loop integration: mocked providers/clocks only, no inference."""
import asyncio
import copy
import json
from types import SimpleNamespace

import httpx
import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import working_context_runner as a
from tests.research.context_experiments import working_context as w
from tests.research.context_experiments import neutral_quality_benchmark as bench
from tests.research.context_experiments import packet17_adapter as packet
from tests.research.context_experiments import large_neutral_benchmark as large


def test_exact_existing_loop_and_private_bindings_preserve_default_full():
    before=dict(bench.execute_reviewed.__globals__);runner=a.bound_runner()
    assert runner.__code__ is bench.execute_reviewed.__code__ is packet.bound_runner().__code__
    assert runner.__globals__ is not bench.execute_reviewed.__globals__
    assert bench.execute_reviewed.__globals__==before
    assert bench.ANSWER_QUALITY_CONTINUATION is False and bench.EXPECTED_EXECUTION_BRANCH=='experiment/context-builder-v2'
    case=packet.case_bundle()['cases'][0];prepared=bench.prepare(case)
    full=bench.model_request(prepared,'full',[])
    assert full['messages'][0]['content']==bench.INSTRUCTION
    state=w.prepare(case)
    assert a.model_request(state,'full',[])==w.request(state,'full')
    assert a.model_request(state,'v2',[])==w.request(state,'working')
    assert bench.model_request(prepared,'full',[])==full
    assert bench.review_plan(case_id='one_required_note')['limits']['accounted_tokens_per_arm']==6000


def test_plan_is_one_pair_equal_context_and_explicit_accounting_without_oracle():
    plan=a.review_plan();assert plan==a.review_plan()
    assert plan['branch']==a.BRANCH and plan['version']==w.VERSION
    assert plan['settings']==dict(model=tc.MODEL,temperature=0,think=False,num_ctx=24576,num_predict=512,truncate=False,shift=False)
    assert plan['case_order'][0]['modes']==['full','v2'] and len(plan['case_order'])==1
    limits=plan['limits']
    assert limits['model_requests']==4 and limits['retrieval_rounds']==2
    assert limits['accounted_tokens']==limits['accounted_tokens_per_arm']==12000
    assert limits['seconds_per_arm']==450 and limits['per_request_seconds']==180 and limits['total_seconds_best_effort']==900
    assert limits['metadata_http_requests_ceiling']==20 and limits['all_http_requests_ceiling']==24
    assert 'entry_j31' not in json.dumps(plan) and 'rubric' not in json.dumps(plan)
    assert 'mechanic_b' not in json.dumps(plan) and plan['automatic_retries']==plan['format_repairs']==0


@pytest.mark.parametrize('missing',['authorization','hash','exclusive'])
def test_authorization_before_lock_preflight_count_or_http(monkeypatch,tmp_path,missing):
    plan=a.review_plan();kwargs=dict(authorization=True,approved_sha256=tc.digest(plan),exclusive_confirmed=True)
    kwargs[dict(authorization='authorization',hash='approved_sha256',exclusive='exclusive_confirmed')[missing]]=False
    monkeypatch.setattr(a,'LOCK_ROOT',tmp_path/'lock')
    with pytest.raises(PermissionError):asyncio.run(a.execute_reviewed(plan,**kwargs))
    assert not (tmp_path/'lock').exists()


@pytest.mark.parametrize('field',['source','limits','settings','branch','head','case_order'])
def test_even_rehashed_drift_is_rejected(field):
    plan=a.review_plan()
    if field=='source':plan['source_sha256']['new']='x'
    elif field=='limits':plan['limits']['model_requests']+=1
    elif field=='settings':plan['settings']['num_ctx']=4096
    elif field=='case_order':plan['case_order'][0]['case_id']='packet_42'
    else:plan[field]='changed'
    with pytest.raises(ValueError):asyncio.run(a.execute_reviewed(plan,authorization=True,approved_sha256=tc.digest(plan),exclusive_confirmed=True))


@pytest.mark.parametrize('behavior',['normal','two_rounds','endless','unauthorized','wrong_full','wrong_working',
    'bad_json_full','bad_json_working','invalid_control','timeout','global_timeout','cancel','cancel_count',
    'missing_usage','overreported','mismatch','thinking','length','context','http_error','bad_envelope',
    'counter_identity','capacity','arm_budget','shared_budget','request_cap','resources','scope_failure','schema_failure','wrong_model'])
def test_mocked_loop_accounting_quality_safety_limits_and_owned_cleanup(monkeypatch,tmp_path,behavior):
    plan=a.review_plan();case=packet.case_bundle()['cases'][0];prepared=bench.prepare(case)
    if behavior=='timeout':plan['limits']['per_request_seconds']=.02
    if behavior=='global_timeout':plan['limits']['total_seconds_best_effort']=.02
    if behavior=='shared_budget':plan['limits']['accounted_tokens']=611
    if behavior=='request_cap':plan['limits']['model_requests']=1
    monkeypatch.setattr(a,'review_plan',lambda *args,**kw:copy.deepcopy(plan))
    monkeypatch.setattr(a,'LOCK_ROOT',tmp_path/'lock')
    runner=a.bound_runner();proxy=SimpleNamespace(**vars(tc));proxy.ROOT=tmp_path
    runner.__globals__['tc']=proxy
    posted=[];closed=[];counted=[];count_cancelled=[];preflights=[]
    async def count(requests):
        counted.extend(requests)
        if behavior=='cancel_count':
            try:await asyncio.sleep(1)
            finally:count_cancelled.append(True)
        n=24576 if behavior=='capacity' else 12000 if behavior=='arm_budget' else 100
        result=tc.result(requests[0],n,tensors_skipped=True)
        if behavior=='counter_identity':result['dll_sha256']='wrong'
        return [result]
    proxy.count_requests=count
    def preflight():
        preflights.append(True)
        if behavior=='resources':raise RuntimeError('RAM below threshold')
        return dict(available_ram_gib=6,free_disk_gib=10,num_ctx_requested=24576)
    runner.__globals__['runtime_preflight']=preflight
    class Client:
        def __init__(self,**kwargs):assert kwargs==dict(timeout=180,trust_env=False)
        async def __aenter__(self):return self
        async def __aexit__(self,*args):closed.append(True)
        async def post(self,url,**kwargs):
            request=kwargs['json'];posted.append(request);packet=json.loads(request['messages'][1]['content'])
            assert url.endswith('/api/chat') and request['options']['num_ctx']==24576
            assert request['messages'][0]['content']==w.INSTRUCTION and request['format']==bench.response_schema(list(prepared['authorized_records']))
            assert 'original_records' not in request['messages'][1]['content'] and 'rubric' not in json.dumps(request)
            mode=packet['presentation_mode'];history=packet['retrievals']
            if mode=='v2':assert [r['id'] for r in packet['context']['records']]==['entry_j31']
            if behavior in ('timeout','global_timeout','cancel'):await asyncio.sleep(1)
            if behavior=='http_error':return httpx.Response(503,text='mock',request=httpx.Request('POST',url))
            if behavior=='bad_envelope':return httpx.Response(200,json=[],request=httpx.Request('POST',url))
            final=large.reference_answer(case,prepared)
            if behavior=='schema_failure' and mode=='full':final={'type':'Unknown'}
            if mode=='v2' and (behavior in ('endless','unauthorized','scope_failure') and not history
                              or behavior=='endless' or behavior=='two_rounds' and len(history)<2):
                eid='entry_x26' if behavior=='unauthorized' else 'entry_f61' if not history else 'entry_v13'
                final=dict(type='NeedContext',snapshot_id=prepared['snapshot_id'],evidence_ids=[eid])
                if behavior=='scope_failure':final['snapshot_id']='0'*64
            elif mode=='v2' and behavior=='invalid_control':final=dict(type='NeedContext',snapshot_id='bad',evidence_ids=[])
            if behavior=='wrong_full' and mode=='full' or behavior=='wrong_working' and mode=='v2':final['sources']['entry_j31']='wrong'
            raw='broken' if behavior=='bad_json_full' and mode=='full' or behavior=='bad_json_working' and mode=='v2' else json.dumps(final)
            body=dict(model='wrong-model' if behavior=='wrong_model' else tc.MODEL,done=True,done_reason='length' if behavior=='length' else 'stop',
                prompt_eval_count=101 if behavior=='mismatch' else 100,eval_count=900 if behavior=='overreported' else 10,
                message=dict(content=raw,thinking='PRIVATE NEVER PRINTED' if behavior=='thinking' else ''))
            if behavior=='missing_usage':body.pop('eval_count')
            return httpx.Response(200,json=body,request=httpx.Request('POST',url))
        async def get(self,url):
            return httpx.Response(200,json=dict(models=[dict(name=tc.MODEL,digest=tc.MODEL_DIGEST,
                context_length=4096 if behavior=='context' else 24576)]),request=httpx.Request('GET',url))
    runner.__globals__['httpx']=SimpleNamespace(AsyncClient=Client)
    monkeypatch.setattr(a,'bound_runner',lambda:runner)
    async def run():
        task=asyncio.create_task(a.execute_reviewed(plan,authorization=True,approved_sha256=tc.digest(plan),exclusive_confirmed=True,_mocked=True))
        if behavior in ('cancel','cancel_count'):
            while not (posted if behavior=='cancel' else counted):await asyncio.sleep(.001)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):await task
            return json.loads(next((tmp_path/'.local/neutral-quality-paired').glob('*/result.json')).read_text())
        return await asyncio.wait_for(task,5)
    result=asyncio.run(run())
    assert preflights and not (tmp_path/'lock/active.lock').exists()
    assert result['execution_mode']=='mocked' and len(result['calls'])==len(posted)<=4
    assert 'PRIVATE NEVER PRINTED' not in json.dumps(result)
    if behavior!='resources':assert closed
    quality=('normal','two_rounds','endless','unauthorized','scope_failure','wrong_full','wrong_working','bad_json_full','bad_json_working','invalid_control','schema_failure')
    if behavior in quality:
        assert result['comparison_completed'] and not result['execution_errors'] and len(result['answers'])==2
        assert result['accounted_tokens']==110*len(posted) and result['unknown_reserved_tokens']==0
        assert len(posted)==(4 if behavior in ('two_rounds','endless') else 3 if behavior in ('unauthorized','scope_failure') else 2)
        correct=behavior not in ('endless','wrong_full','wrong_working','bad_json_full','bad_json_working','invalid_control','schema_failure')
        assert result['both_answers_correct']==correct
        assert bool(result['quality_failures'])==(not correct)
        assert all(a['score']['live_model_quality_measured'] is False for a in result['answers'])
        assert result['arm_summary']['full']['requests']==1
        if behavior=='unauthorized':assert result['answers'][1]['retrievals'][0]['result']=={'status':'not_available'}
        if behavior=='scope_failure':assert result['answers'][1]['retrievals'][0]['result']=={'status':'scope_mismatch'}
    else:
        assert not result['comparison_completed'] and result['execution_errors']
        assert len(posted)==(0 if behavior in ('cancel_count','counter_identity','capacity','arm_budget','shared_budget','resources') else 1)
        if behavior in ('timeout','global_timeout','cancel','missing_usage','overreported','http_error','bad_envelope'):
            assert result['unknown_reserved_tokens']==612
        if behavior=='cancel_count':assert count_cancelled and result['accounted_tokens']==0


def test_existing_lock_blocks_without_running_another_pair(monkeypatch,tmp_path):
    root=tmp_path/'lock';root.mkdir();(root/'active.lock').write_text('other-owner')
    monkeypatch.setattr(a,'LOCK_ROOT',root);plan=a.review_plan()
    with pytest.raises(FileExistsError):asyncio.run(a.execute_reviewed(plan,authorization=True,approved_sha256=tc.digest(plan),exclusive_confirmed=True))
    assert (root/'active.lock').read_text()=='other-owner'


@pytest.mark.parametrize('defect',['none','identity','overflow'])
def test_common_context_initial_counts_and_bounded_followups(defect):
    def count(requests):
        result=[tc.result(r,24576 if defect=='overflow' else 100,tensors_skipped=True) for r in requests]
        if defect=='identity':result[0]['model_digest']='wrong'
        return result
    if defect!='none':
        with pytest.raises((ValueError,tc.TokenCountingError)):a.capacity_review(count)
    else:
        r=a.capacity_review(count)
        assert r['all_legal_followups_fit'] and r['configured_context']==24576
        assert r['initial']['full']['required_tokens']==1636
        assert max(r['followup_required_upper_bounds_from_utf8_bytes'])<=24576
        assert r['followup_bounds_are_not_token_measurements']


def test_current_process_safety_recognizes_working_runner(monkeypatch):
    from tests.research.test_local_qwen_compatibility import process_row
    rows=[process_row(100,command='own'),process_row(300,command='python -m tests.research.context_experiments.working_context_runner --execute')]
    monkeypatch.setattr(a.local.os,'getpid',lambda:100);monkeypatch.setattr(a.local.os,'getppid',lambda:1)
    monkeypatch.setattr(a.local,'process_snapshot',lambda:copy.deepcopy(rows))
    with pytest.raises(a.local.ProcessSafetyError):a.local.check_process_safety()


def test_preview_and_blocked_preparation_never_dispatch(monkeypatch,tmp_path,capsys):
    def denied(*args,**kwargs):pytest.fail('Preview or blocked preparation attempted inference')
    monkeypatch.setattr(a,'execute_reviewed',denied)
    monkeypatch.setattr('sys.argv',['working-runner']);a.main()
    result=json.loads(capsys.readouterr().out)
    assert result['mode']=='preview_only' and not result['ready_for_separate_authorization']
    monkeypatch.setattr(a,'runtime_preflight',lambda:(_ for _ in ()).throw(RuntimeError('RAM below 5 GiB')))
    monkeypatch.setattr('sys.argv',['working-runner','--prepare-plan','--write-plan',str(tmp_path/'unused.json')])
    a.main();assert json.loads(capsys.readouterr().out)['classification']=='BLOCKED'
    assert not (tmp_path/'unused.json').exists()
    for args in (['--execute'],['--authorize-neutral-quality'],['--execute','--authorize-neutral-quality','--plan-sha256','x']):
        monkeypatch.setattr('sys.argv',['working-runner',*args])
        with pytest.raises(SystemExit):a.main()


def test_successful_preparation_is_still_not_execution_authorization(monkeypatch,tmp_path,capsys):
    plan=a.review_plan();target=tmp_path/'.local/ready.json';events=[]
    monkeypatch.setattr(a,'review_plan',lambda:copy.deepcopy(plan))
    monkeypatch.setattr(tc,'ROOT',tmp_path)
    monkeypatch.setattr(a,'runtime_preflight',lambda:events.append('preflight') or {'available_ram_gib':6})
    monkeypatch.setattr(a,'capacity_review',lambda counter:events.append('capacity') or {'all_legal_followups_fit':True})
    monkeypatch.setattr(a,'execute_reviewed',lambda *args,**kw:pytest.fail('Preparation dispatched inference'))
    monkeypatch.setattr('sys.argv',['working-runner','--prepare-plan','--write-plan',str(target)])
    a.main();r=json.loads(capsys.readouterr().out)
    assert events==['preflight','capacity'] and r['ready_for_separate_authorization']
    assert r['execution_authorized'] is False and json.loads(target.read_text())==r
