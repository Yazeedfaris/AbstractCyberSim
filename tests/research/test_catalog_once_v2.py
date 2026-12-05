"""Public, deterministic neutral comparison tests. No live service or evidence needed."""
import asyncio
import copy
import json
from types import SimpleNamespace

import httpx
import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import analyze
from tests.research.context_experiments import local_qwen_compatibility as w
from tests.research.context_experiments import neutral_4k_compatibility as shared
from tests.research.context_experiments.context_archive import text


def counter(requests):
    values=[]
    for request in requests:
        if request['messages'][0]['content']==w.CATALOG_V2_INSTRUCTION:
            catalog=json.loads(request['messages'][1]['content'])['context']['delivered_reports'][0]['payload']['catalog']
            n=1000 if 'public_definitions' in catalog else 1600
        else:n=3965  # Existing local overflow fixture, not a generation request.
        values.append(tc.result(request,n,tensors_skipped=True))
    return values


def plan():return w.prepare(counter,'compare','catalog-comprehension-v2')


def test_original_v1_interpretation_and_failure_remain_strict():
    assert 'compares the recorded values, not current world truth' in w.CATALOG_INSTRUCTION
    answer=w.catalog_expected();answer['records_disagree']=False
    result=w.validate_catalog_final(answer)
    assert result['structured_answer_valid'] and not result['conflict_preserved']
    assert not result['task_answer_correct']
    assert all(result[k] for k in ('catalog_definition_correct','citations_correct',
        'source_attribution_correct','timestamps_correct','ownership_correct'))
    assert w.catalog_expected()['records_disagree'] is True
    assert not w.validate_catalog_v2_final(answer)['structured_answer_valid']


@pytest.mark.parametrize('same_subject',[True,False])
@pytest.mark.parametrize('same_time',[True,False])
@pytest.mark.parametrize('same_value',[True,False])
def test_explicit_record_predicates(same_subject,same_time,same_value):
    records=[dict(host='subject-a',observed_tick=0,value='open'),
             dict(host='subject-a' if same_subject else 'subject-b',observed_tick=0 if same_time else 1,
                  value='open' if same_value else 'closed')]
    assert w.catalog_record_comparisons(records)==dict(recorded_values_differ=not same_value,
        same_subject_same_time_contradiction=same_subject and same_time and not same_value)
    records[1]['value']='OPEN'
    assert w.catalog_record_comparisons(records)['recorded_values_differ']  # Explicit case-sensitive predicate.


def test_v2_only_versions_question_instructions_schema_not_data_or_representation():
    full=w.catalog_v2_request('full');compact=w.catalog_v2_request('catalog_once')
    old=w.catalog_request('full');view,scope=w.catalog_fixture()
    a=json.loads(full['messages'][1]['content']);b=json.loads(compact['messages'][1]['content'])
    assert a['context']==json.loads(old['messages'][1]['content'])['context']==view
    assert a['question']==b['question']==w.CATALOG_V2_QUESTION
    assert full['messages'][0]==compact['messages'][0]
    assert full['format']==compact['format']==w.CatalogSummaryV2.model_json_schema()
    for key in ('model','options','think','stream','truncate','shift'):assert full[key]==compact[key]==old[key]
    _,audit=analyze.coordinator_catalog_view(view,scope,experimental=True)
    assert text(analyze.restore_coordinator_catalog(b['context'],audit,scope))==text(view)
    gold=w.catalog_v2_expected()
    assert gold['recorded_values_differ'] is True and gold['same_subject_same_time_contradiction'] is False
    assert all(w.validate_catalog_v2_final(gold).values())
    assert 'open' not in w.CATALOG_V2_INSTRUCTION and 'closed' not in w.CATALOG_V2_INSTRUCTION
    assert 'const' not in full['format']['properties']['duration']
    assert 'expected' not in a and 'action' not in full['format']['properties']


@pytest.mark.parametrize('defect',['values','contradiction','subject','source','citation','observed','received',
    'delivered','owner','value','duplicate_actor','extra','schema','boolean_session'])
def test_v2_quality_is_not_relaxed(defect):
    answer=w.catalog_v2_expected()
    if defect=='values':answer['recorded_values_differ']=False
    elif defect=='contradiction':answer['same_subject_same_time_contradiction']=True
    elif defect=='subject':answer['reports'][0]['subject']='another-subject'
    elif defect=='source':answer['reports'][0]['source']='verified_peer_report'
    elif defect=='citation':answer['reports'][0]['evidence_id']='forged'
    elif defect in ('observed','received','delivered'):answer['reports'][0][defect+'_tick']+=1
    elif defect=='owner':answer['reports'][0]['session']['owner']='Red_1'
    elif defect=='value':answer['reports'][1]['value']='open'
    elif defect=='duplicate_actor':answer['reports'][1]=copy.deepcopy(answer['reports'][0])
    elif defect=='extra':answer['new_permission']=True
    elif defect=='schema':answer.pop('reports')
    else:answer['reports'][0]['session']['id']=False
    assert not w.validate_catalog_v2_final(answer)['task_answer_correct']
    good=w.catalog_v2_expected();good['reports'].reverse()
    assert w.validate_catalog_v2_final(good)['task_answer_correct']


@pytest.mark.parametrize('defect',['policy','source','request','oracle','resources','calls','budget','task'])
def test_new_plan_rejects_drift_and_old_authorization(monkeypatch,defect):
    p=plan();loaded=json.loads(json.dumps(p,sort_keys=True))
    assert tc.digest(p)==tc.digest(loaded) and w.validate_plan(loaded) is None
    assert p['paired_quality_policy']==shared.MEASURE_BOTH_QUALITY_POLICY
    assert p['automatic_retries']==0 and p['limits']==dict(maximum_chat_calls=2,per_request_seconds=180,total_seconds=420,accounted_tokens=6144)
    assert p['pair_max_usage_tokens']==3624
    with pytest.raises(PermissionError):
        asyncio.run(w.execute_reviewed(p,authorization=True,approved_sha256='16b26bd4883c8fe30c1cfdf609dfa9f907bab7cd0c7c1f9d8ad17d9b01316b52',exclusive_confirmed=True))
    if defect=='policy':p['paired_quality_policy']='ignore_all_failures'
    elif defect=='source':p['source_sha256']['changed']='x'
    elif defect=='request':p['calls'][0]['request']['messages'][0]['content']='changed'
    elif defect=='oracle':p['expected_response_sha256']='x'
    elif defect=='resources':p['resource_requirements']['available_ram_gib']=4
    elif defect=='calls':p['limits']['maximum_chat_calls']=3
    elif defect=='budget':p['limits']['accounted_tokens']+=1
    else:p['task']='catalog-comprehension'
    with pytest.raises(ValueError):w.validate_plan(p)


def test_continuation_policy_cannot_be_injected_into_old_conditions():
    from tests.research.test_catalog_once_compatibility import counter as old_counter
    for task in ('memory','catalog-comprehension'):
        p=w.prepare(old_counter,'compare',task)
        p['paired_quality_policy']=shared.MEASURE_BOTH_QUALITY_POLICY
        with pytest.raises(ValueError):w.validate_plan(p)
        with pytest.raises(ValueError):shared.validate_plan(p)


@pytest.mark.parametrize('behavior',[
    'success','wrong_first','wrong_second','both_wrong','invalid_model_json','invalid_answer_schema','forged_citation',
    'timeout','http_error','invalid_envelope_json','invalid_envelope','unknown_usage','wrong_count','wrong_model',
    'thinking','length','wrong_context','wrong_digest','wrong_branch','count_drift','cancel','wrong_then_timeout',
    'validation_deadline','global_deadline','preparation_deadline'])
def test_paired_quality_continues_but_execution_safeguards_stop(monkeypatch,tmp_path,behavior):
    p=plan();posted=[];closed=[];reads=[];clock=[100.0]
    monkeypatch.setattr(w,'OUTPUT_ROOT',tmp_path/'evidence')
    monkeypatch.setattr(w,'catalog_source_state',lambda:dict(branch='wrong' if behavior=='wrong_branch' else p['required_branch'],head='mock'))
    monkeypatch.setattr(w,'preflight',lambda:dict(available_ram_gib=6,free_disk_gib=10))
    if behavior in ('validation_deadline','preparation_deadline'):
        monkeypatch.setattr(shared,'time',SimpleNamespace(monotonic=lambda:clock[0]))
    if behavior=='global_deadline':
        # Only the shared execution clock is simulated; asyncio itself keeps its real clock.
        monkeypatch.setattr(shared,'asyncio',SimpleNamespace(timeout=lambda seconds:asyncio.timeout(.01 if seconds==420 else seconds),CancelledError=asyncio.CancelledError))
    async def fresh(requests):
        values=w.validated_development_counts(requests,counter([w.dev.reference_request(r) for r in requests]))
        if behavior=='count_drift':values[0]['input_tokens']+=1
        if behavior=='preparation_deadline':clock[0]+=181
        return values
    monkeypatch.setattr(w.dev,'count_requests',fresh)
    original=httpx.AsyncClient
    async def respond(request):
        if request.method=='GET':
            reads.append(request.url.path)
            if behavior=='validation_deadline':clock[0]+=181
            return httpx.Response(200,json={'models':[dict(name=tc.MODEL,
                digest='wrong' if behavior=='wrong_digest' else tc.MODEL_DIGEST,
                context_length=24576 if behavior=='wrong_context' else 4096)]})
        posted.append(json.loads(request.content));i=len(posted)
        if behavior=='timeout' or (behavior=='wrong_then_timeout' and i==2):raise httpx.ReadTimeout('mock')
        if behavior in ('cancel','global_deadline'):await asyncio.sleep(1)
        if behavior=='http_error':return httpx.Response(500,text='mock failure')
        if behavior=='invalid_envelope_json':return httpx.Response(200,text='not-json')
        if behavior=='invalid_envelope':return httpx.Response(200,json={'message':{'content':False}})
        answer=w.catalog_v2_expected()
        if (behavior in ('both_wrong','wrong_then_timeout') or (behavior=='wrong_first' and i==1)
                or (behavior=='wrong_second' and i==2)):answer['duration']+=1
        if behavior=='forged_citation':answer['reports'][0]['evidence_id']='unauthorized-ref'
        if behavior=='invalid_answer_schema':answer.pop('reports')
        final='not-json' if behavior=='invalid_model_json' else json.dumps(answer)
        body=dict(model=tc.MODEL,done=True,done_reason='stop',message=dict(content=final),
            prompt_eval_count=p['calls'][i-1]['count']['input_tokens'],eval_count=120)
        if behavior=='unknown_usage':body.pop('eval_count')
        if behavior=='wrong_count':body['prompt_eval_count']+=1
        if behavior=='wrong_model':body['model']='different-model'
        if behavior=='thinking':body['message']['thinking']='do not persist this text'
        if behavior=='length':body['done_reason']='length'
        return httpx.Response(200,json=body)
    class Client(original):
        async def __aexit__(self,*args):closed.append(True);return await super().__aexit__(*args)
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:Client(transport=httpx.MockTransport(respond),**kw))
    async def run():
        task=asyncio.create_task(w.execute_reviewed(p,authorization=True,approved_sha256=tc.digest(p),exclusive_confirmed=True,_mocked=True))
        if behavior=='cancel':
            while not posted:await asyncio.sleep(.001)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):await task
            return json.loads(next((tmp_path/'evidence').glob('*/result.json')).read_text())
        return await asyncio.wait_for(task,5)
    result=asyncio.run(run())
    assert result['execution_mode']=='mocked' and result['workflow']==w.CATALOG_V2_VERSION
    assert not (tmp_path/'evidence/active.lock').exists()
    assert 'do not persist this text' not in json.dumps(result)
    if posted:assert closed
    quality_cases=('success','wrong_first','wrong_second','both_wrong','invalid_model_json','invalid_answer_schema','forged_citation')
    if behavior in quality_cases:
        assert len(posted)==result['provider_calls']==2 and len(reads)==2
        assert result['comparison_completed'] and not result['errors']
        assert result['classification']=='MOCK_COMPARISON_COMPLETED_NOT_LIVE'
        assert result['both_answers_correct']==(behavior=='success')
        assert result['actual_total_tokens']==2840 and result['usage']['coordinator_calls']==2
        assert len(result['quality_failures'])==(0 if behavior=='success' else 1 if behavior in ('wrong_first','wrong_second') else 2)
        assert all(not c['validation']['live_model_quality_measured'] for c in result['calls'])
        if behavior=='wrong_first':assert result['calls'][1]['validation']['task_answer_correct']
    else:
        assert not result.get('comparison_completed',False)
        assert result['classification'] in ('INCONCLUSIVE','CANCELLED')
        expected=0 if behavior in ('wrong_branch','count_drift','preparation_deadline') else 2 if behavior=='wrong_then_timeout' else 1
        assert len(posted)==expected
        # Attempt reservations may precede an already-expired deadline; no HTTP dispatch follows.
        assert len(posted)<=result['provider_calls']<=2
        if behavior in ('timeout','cancel','unknown_usage','global_deadline'):
            assert result['actual_total_tokens'] is None and result['unknown_reserved_tokens']==2112
        if behavior=='wrong_then_timeout':
            assert result['known_total_tokens']==1720 and result['unknown_reserved_tokens']==1512
            assert result['accounted_tokens']==3232 and len(result['quality_failures'])==1


def test_shared_budget_blocks_before_second_dispatch_after_safe_wrong_answer(monkeypatch):
    p=plan()
    # The public wrapper rejects any changed bounds. Exercise the shared executor's independent cap as well.
    p['calls'][1]['count']['input_tokens']=4000
    async def fresh(requests):return [c['count'] for c in p['calls']]
    monkeypatch.setattr(shared.dev,'count_requests',fresh)
    require_capacity=shared.dev.require_capacity
    monkeypatch.setattr(shared.dev,'require_capacity',lambda c:None if c['input_tokens']==4000 else require_capacity(c))
    posted=[];original=httpx.AsyncClient
    def respond(request):
        if request.method=='GET':return httpx.Response(200,json={'models':[dict(name=tc.MODEL,digest=tc.MODEL_DIGEST,context_length=4096)]})
        posted.append(request)
        return httpx.Response(200,json=dict(model=tc.MODEL,done=True,done_reason='stop',message=dict(content='{}'),prompt_eval_count=1600,eval_count=512))
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(respond),**kw))
    result=asyncio.run(shared.execute(p,authorization=True,validate_final=w.validate_catalog_v2_final))
    assert len(posted)==result['provider_calls']==1 and not result['comparison_completed']
    assert result['errors']==[dict(type='RuntimeError')]
    assert result['accounted_tokens']==2112
