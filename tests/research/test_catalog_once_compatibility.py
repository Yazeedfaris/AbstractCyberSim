"""Neutral catalog comprehension, public data and mocked HTTP only."""
import asyncio
import copy
import json

import httpx
import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import analyze
from tests.research.context_experiments import local_qwen_compatibility as w
from tests.research.context_experiments.context_archive import text


def counter(requests):
    values=[]
    for r in requests:
        if r['messages'][0]['content']==w.INSTRUCTION:
            n=1200 if json.loads(r['messages'][1]['content'])['encoding']=='full' else 800
        elif r['messages'][0]['content']!=w.CATALOG_INSTRUCTION:n=3965
        else:n=1000 if 'public_definitions' in json.loads(r['messages'][1]['content'])['context']['delivered_reports'][0]['payload']['catalog'] else 1600
        values.append(tc.result(r,n,tensors_skipped=True))
    return values


def plan():return w.prepare(counter,'compare','catalog-comprehension')


@pytest.mark.parametrize('task',['memory','catalog-comprehension'])
def test_plan_json_roundtrip_preserves_identity_and_validates_after_sorted_save(task):
    p=w.prepare(counter,'compare',task)
    loaded=json.loads(json.dumps(p,sort_keys=True))
    assert w.validate_plan(loaded) is None
    assert tc.digest(loaded)==tc.digest(p)
    assert [c['request']['messages'] for c in loaded['calls']]==[c['request']['messages'] for c in p['calls']]


def test_neutral_pair_keeps_same_task_schema_settings_and_all_report_content():
    full=w.catalog_request('full');changed=w.catalog_request('catalog_once')
    view,scope=w.catalog_fixture();original=copy.deepcopy(view)
    a=json.loads(full['messages'][1]['content']);b=json.loads(changed['messages'][1]['content'])
    assert a['context']==view and a['question']==b['question']==w.CATALOG_QUESTION
    assert full['messages'][0]==changed['messages'][0]
    for key in ('model','options','format','think','stream','truncate','shift'):assert full[key]==changed[key]
    assert full['options']==dict(temperature=0,num_predict=512,num_ctx=4096)
    _,audit=analyze.coordinator_catalog_view(view,scope,experimental=True)
    assert text(analyze.restore_coordinator_catalog(b['context'],audit,scope))==text(view)
    for i in range(2):
        old=copy.deepcopy(view['delivered_reports'][i]);new=copy.deepcopy(b['context']['delivered_reports'][i])
        old['payload'].pop('catalog');new['payload'].pop('catalog');assert old==new
    assert view==original and w.validate_catalog_final(w.catalog_expected())['task_answer_correct']
    schema=full['format'];assert schema['properties']['duration']['type']=='integer'
    assert 'const' not in schema['properties']['duration']
    assert 'expected' not in a and 'open' not in w.CATALOG_INSTRUCTION and 'closed' not in w.CATALOG_INSTRUCTION
    assert 'action' not in schema['properties']


@pytest.mark.parametrize('defect',['duration','citation','origin','source','observed','received','delivered','owner',
    'conflict','shared','value','missing_report','duplicate_actor','extra','boolean_session_id'])
def test_unchanged_strict_scorer_requires_catalog_and_both_independent_records(defect):
    answer=w.catalog_expected()
    if defect=='duration':answer['duration']+=1
    elif defect=='citation':answer['reports'][0]['evidence_id']='forged'
    elif defect=='origin':answer['reports'][0]['origin']='Red_1'
    elif defect=='source':answer['reports'][0]['source']='verified_peer_report'
    elif defect=='observed':answer['reports'][0]['observed_tick']+=1
    elif defect=='received':answer['reports'][0]['received_tick']+=1
    elif defect=='delivered':answer['reports'][0]['delivered_tick']+=1
    elif defect=='owner':answer['reports'][0]['session']['owner']='Red_1'
    elif defect=='conflict':answer['records_disagree']=False
    elif defect=='shared':answer['shared_ownership']=True
    elif defect=='value':answer['reports'][1]['value']='open'
    elif defect=='missing_report':answer['reports'].pop()
    elif defect=='duplicate_actor':answer['reports'][1]=copy.deepcopy(answer['reports'][0])
    elif defect=='extra':answer['action']='Sleep'
    else:answer['reports'][0]['session']['id']=False
    assert not w.validate_catalog_final(answer)['task_answer_correct']
    correct=w.catalog_expected();correct['reports'].reverse()
    assert w.validate_catalog_final(correct)['task_answer_correct']  # Actor binding, not array order.


@pytest.mark.parametrize('defect',['task','mode','identity','request','oracle','limit','resources','pair_budget'])
def test_reviewed_plan_pins_exact_condition_and_rejects_drift(defect):
    p=plan();assert p==plan() and len(p['calls'])==2
    assert [c['representation'] for c in p['calls']]==['full','catalog_once']
    assert p['automatic_retries']==0 and p['limits']['accounted_tokens']==6144
    if defect=='task':p['task']='memory'
    elif defect=='mode':p['mode']='full'
    elif defect=='identity':p['source_sha256']['changed']='x'
    elif defect=='request':p['calls'][1]['request']['messages'][0]['content']='different question'
    elif defect=='oracle':p['expected_response_sha256']='wrong'
    elif defect=='resources':p['resource_requirements']['available_ram_gib']=4
    elif defect=='pair_budget':p['pair_max_usage_tokens']=1
    else:p['limits']['maximum_chat_calls']=3
    with pytest.raises(ValueError):w.validate_plan(p)


@pytest.mark.parametrize('missing',['authorization','hash','exclusive'])
def test_new_pair_authorization_is_required_before_preflight_or_counting(monkeypatch,missing):
    p=plan();kwargs=dict(authorization=True,approved_sha256=tc.digest(p),exclusive_confirmed=True)
    kwargs[{'authorization':'authorization','hash':'approved_sha256','exclusive':'exclusive_confirmed'}[missing]]=False
    monkeypatch.setattr(w,'preflight',lambda:pytest.fail('Unauthorized preflight'))
    with pytest.raises(PermissionError):asyncio.run(w.execute_reviewed(p,**kwargs))


@pytest.mark.parametrize('behavior',['success','wrong_answer','missing_citation','timeout','unknown_usage','count_drift','wrong_branch','cancel'])
def test_existing_executor_handles_catalog_pair_bounded_accounted_and_mock_only(monkeypatch,tmp_path,behavior):
    p=plan();posted=[];closed=[]
    monkeypatch.setattr(w,'OUTPUT_ROOT',tmp_path/'evidence')
    monkeypatch.setattr(w,'catalog_source_state',lambda:dict(branch='wrong' if behavior=='wrong_branch' else p['required_branch'],head='mock'))
    monkeypatch.setattr(w,'preflight',lambda:dict(available_ram_gib=6,free_disk_gib=10))
    async def fresh(requests):
        values=w.validated_development_counts(requests,counter([w.dev.reference_request(r) for r in requests]))
        if behavior=='count_drift':values[0]['input_tokens']+=1
        return values
    monkeypatch.setattr(w.dev,'count_requests',fresh)
    original=httpx.AsyncClient
    async def respond(request):
        if request.method=='GET':return httpx.Response(200,json={'models':[dict(name=tc.MODEL,digest=tc.MODEL_DIGEST,context_length=4096)]})
        posted.append(json.loads(request.content))
        if behavior=='timeout':raise httpx.ReadTimeout('mock only')
        if behavior=='cancel':await asyncio.sleep(1)
        answer=w.catalog_expected()
        if behavior=='wrong_answer':answer['duration']+=1
        if behavior=='missing_citation':answer['reports'][1]['evidence_id']='missing'
        body=dict(model=tc.MODEL,done=True,done_reason='stop',message=dict(content=json.dumps(answer)),
            prompt_eval_count=p['calls'][len(posted)-1]['count']['input_tokens'],eval_count=120)
        if behavior=='unknown_usage':body.pop('eval_count')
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
    assert result['execution_mode']=='mocked' and result['provider_calls']==len(posted)<=2
    assert result['workflow']==w.CATALOG_VERSION
    assert not (tmp_path/'evidence/active.lock').exists()
    if posted:assert closed
    if behavior=='success':
        assert result['classification']=='MOCK_CONTROL_FLOW_CONFIRMED_NOT_LIVE'
        assert result['actual_total_tokens']==2840 and result['usage']['coordinator_calls']==2
        assert all(c['validation']['task_answer_correct'] and not c['validation']['live_model_quality_measured'] for c in result['calls'])
    else:
        assert result['classification'] in ('INCONCLUSIVE','CANCELLED')
        assert len(posted)==(0 if behavior in ('count_drift','wrong_branch') else 1)
        if behavior in ('timeout','cancel','unknown_usage'):
            assert result['actual_total_tokens'] is None and result['unknown_reserved_tokens']==2112
