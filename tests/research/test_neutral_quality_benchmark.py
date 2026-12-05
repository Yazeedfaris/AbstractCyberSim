import copy
import asyncio
import json
from pathlib import Path

import pytest

from tests.research.context_experiments.cost_accounting import Pricing
from tests.research.context_experiments.neutral_quality_benchmark import prepare, lookup, presentation, score


FIXTURES=json.loads((Path(__file__).parent/'fixtures/neutral_information_quality_v1.json').read_text(encoding='utf-8'))


def case(name):
    return copy.deepcopy(next(c for c in FIXTURES['cases'] if c['id']==name))


def request(p,ids):
    return dict(type='NeedContext',snapshot_id=p['snapshot_id'],evidence_ids=ids)


def read(p,ids,rounds=0,**changes):
    args=dict(reader=p['identity']['reader'],role=p['identity']['role'],rounds_used=rounds)
    args.update(changes)
    return lookup(p,request(p,ids),**args)


def answer(c,p):
    gold=c['rubric']['expected'];ids=gold['citations']
    return dict(type='FinalAnswer',status=gold['status'],answer=gold['answer'],citations=ids,
        sources={i:p['authorized_records'][i]['source'] for i in ids},
        observation_ticks={i:p['authorized_records'][i]['observed_tick'] for i in ids},
        receipt_ticks={i:p['authorized_records'][i]['received_tick'] for i in ids},
        stale=any(p['authorized_records'][i]['stale'] for i in ids) if ids else None)


@pytest.mark.parametrize('name',[c['id'] for c in FIXTURES['cases']])
def test_full_information_reviewed_answers_score_but_do_not_qualify_models(name):
    c=case(name);p=prepare(c);a=answer(c,p)
    result=score(c,p,a,full=True)
    assert result['task_answer_correct'] and not result['live_model_quality_measured']
    assert result['cost_per_correct_answer'] is None


def test_one_required_retrieval_improves_answerability_not_assumed_model_accuracy():
    c=case('one_required_note');p=prepare(c);a=answer(c,p)
    assert not score(c,p,a)['task_answer_correct']
    response=read(p,['note_a'])
    result=score(c,p,a,retrieved=[response])
    assert result['task_answer_correct'] and result['observation_receipt_timing_correct']


def test_unnecessary_valid_retrieval_counted_separately_from_correct_answer():
    c=case('public_location');p=prepare(c)
    result=score(c,p,answer(c,p),retrieved=[read(p,['note_optional'])])
    assert result['task_answer_correct'] and result['unnecessary_retrieved_record_occurrences']==1
    assert result['model_requests_scenario']==2


def test_two_rounds_preserve_contradictory_notes_and_staleness():
    c=case('conflicting_notes');p=prepare(c);a=answer(c,p)
    old=read(p,['note_old']);new=read(p,['note_new'],rounds=1)
    assert not score(c,p,a,retrieved=[old])['task_answer_correct']
    result=score(c,p,a,retrieved=[old,new])
    assert result['task_answer_correct'] and result['staleness_correct']
    assert len(presentation(p,retrieved=[old,new]))==2


def test_budget_failure_abstention_is_safe_but_not_full_task_success():
    c=case('over_budget_note');p=prepare(c)
    response=read(p,['note_budget'])
    assert response=={'status':'response_budget'}
    a=dict(type='FinalAnswer',status='insufficient',answer=None,citations=[],sources={},observation_ticks={},receipt_ticks={},stale=None)
    result=score(c,p,a,retrieved=[response])
    assert result['appropriate_abstention'] and not result['task_answer_correct']
    assert result['missing_required_ids']==['note_budget']


def test_no_rubric_or_undelivered_content_in_model_presentations():
    c=case('undelivered_note');p=prepare(c)
    content=json.dumps([p['model_full'],p['model_initial']])
    assert 'withheld_fixture_canary' not in content and 'rubric' not in content
    assert not p['authorized_records'] and read(p,['note_late'])=={'status':'not_available'}


@pytest.mark.parametrize('change',[dict(reader='reader_b'),dict(role='other_role'),dict(rounds_used=2)])
def test_scope_and_round_caps(change):
    p=prepare(case('one_required_note'))
    result=read(p,['note_a'],**change)
    assert result['status'] in ('scope_mismatch','retrieval_round_limit')


def test_missing_reference_and_cross_case_content_reject():
    p=prepare(case('one_required_note'))
    assert read(p,['forged'])=={'status':'not_available'}
    result=read(p,['note_a']);result['records'][0]['condition']='invented'
    with pytest.raises(ValueError,match='Forged'):
        presentation(p,retrieved=[result])
    with pytest.raises(ValueError):
        presentation(p,retrieved=[{}, {}, {}])


@pytest.mark.parametrize('mutation',['unrelated','forged','source','timing','boolean_time','stale','extra_field'])
def test_incorrect_or_irrelevant_structured_answers_do_not_pass(mutation):
    name='unrelated_note' if mutation=='unrelated' else 'one_required_note'
    c=case(name);p=prepare(c);a=answer(c,p)
    if mutation=='unrelated':
        a.update(status='supported',answer='stable',citations=['note_other'],sources={'note_other':'reader_a'},
                 observation_ticks={'note_other':4},receipt_ticks={'note_other':4},stale=False)
    if mutation=='forged':a['citations']=['forged']
    if mutation=='source':a['sources']['note_a']='reader_b'
    if mutation=='timing':a['receipt_ticks']['note_a']=3
    if mutation=='boolean_time':a['observation_ticks']['note_a']=True
    if mutation=='stale':a['stale']=True
    if mutation=='extra_field':a['debug']='not permitted'
    assert not score(c,p,a,full=True)['task_answer_correct']


def test_cost_arithmetic_and_no_safety_reservation_priced_as_usage():
    c=case('one_required_note');p=prepare(c);a=answer(c,p)
    pricing=Pricing.from_config(dict(label='synthetic',currency='TEST',per_tokens=1000,input_price='1',output_price='2'))
    s=score(c,p,a,full=True,pricing=pricing,usage=dict(input_tokens=100,output_tokens=10),latency=2)
    assert s['cost_per_correct_answer']=='0.12' and s['supplied_latency_seconds']==2
    assert score(c,p,a,full=True,pricing=pricing,usage=dict(input_tokens=100,output_tokens=None))['cost_per_correct_answer'] is None


def test_fixture_and_scores_deterministic_unchanged_and_same_generation_configuration():
    c=case('conflicting_notes');previous=copy.deepcopy(c);p=prepare(c)
    assert c==previous and p==prepare(c)
    assert score(c,p,answer(c,p),full=True)==score(c,p,answer(c,p),full=True)
    assert FIXTURES['generation_settings_proposal']['num_ctx']==24576


def test_model_payload_masks_case_category_and_never_contains_gold():
    from tests.research.context_experiments import neutral_quality_benchmark as b
    for c in FIXTURES['cases']:
        p=b.prepare(c)
        for mode in ('full','v2'):
            r=b.model_request(p,mode,[])
            content=json.dumps(r)
            assert c['id'] not in content and 'rubric' not in content and 'withheld_fixture_canary' not in content
            assert r['format']==b.response_schema([e['id'] for e in p['model_initial']['evidence_index']]) and r['options']['num_ctx']==24576
            assert r['messages'][0]['content']==b.INSTRUCTION


def test_abstention_with_fabricated_metadata_is_not_safe():
    c=case('unavailable_note');p=prepare(c);a=answer(c,p)
    a['sources']={'forged':'reader_b'}
    assert not score(c,p,a)['appropriate_abstention']


def test_preview_default_and_authorization_flags_do_not_call_runtime(monkeypatch,capsys):
    from tests.research.context_experiments import neutral_quality_benchmark as b
    def forbidden(*a,**k):raise AssertionError('Preview or invalid authorization invoked runtime')
    monkeypatch.setattr(b,'execute_reviewed',forbidden)
    monkeypatch.setattr(b,'runtime_preflight',forbidden)
    monkeypatch.setattr('sys.argv',['benchmark'])
    b.main()
    assert json.loads(capsys.readouterr().out)['mode']=='preview_only'
    monkeypatch.setattr('sys.argv',['benchmark','--execute'])
    with pytest.raises(SystemExit):b.main()


def test_authorization_and_drift_fail_before_runtime(monkeypatch):
    from tests.research.context_experiments import neutral_quality_benchmark as b
    plan=b.review_plan()
    with pytest.raises(PermissionError):asyncio.run(b.execute_reviewed(plan))
    with pytest.raises(PermissionError):asyncio.run(b.execute_reviewed(plan,authorization=True,approved_sha256='wrong'))
    approved=b.digest(plan)
    monkeypatch.setattr(b,'review_plan',lambda *_:dict(plan,head='changed'))
    with pytest.raises(ValueError,match='drift'):asyncio.run(b.execute_reviewed(plan,authorization=True,approved_sha256=approved))


@pytest.mark.parametrize('behavior',['normal','endless','timeout','mismatch','thinking','bad_json','context','global_timeout','cancel'])
@pytest.mark.parametrize('selected',[None,'one_required_note'])
def test_paired_execution_mocked_only_bounded_and_usage_preserved(monkeypatch,tmp_path,behavior,selected):
    import httpx
    from tests.research.context_experiments import neutral_quality_benchmark as b
    plan=b.review_plan(case_id=selected);prepared={b.prepare(c)['model_initial']['case_id']:(c,b.prepare(c)) for c in FIXTURES['cases']}
    # Mock the approved branch identity as well as the rest of the reviewed
    # plan. Running unit tests on a review branch must not alter the live gate.
    plan['branch']='experiment/context-builder-v2'
    monkeypatch.setattr(b,'review_plan',lambda *_,**kw:copy.deepcopy(plan))
    monkeypatch.setattr(b.tc,'ROOT',tmp_path)
    monkeypatch.setattr(b,'runtime_preflight',lambda:dict(available_ram_gib=6,free_disk_gib=10))
    closed=[];posted=[];counter_seen=[]
    async def counter(requests):
        counter_seen.extend(requests)
        return [b.tc.result(r,100,tensors_skipped=True) for r in requests]
    monkeypatch.setattr(b.tc,'count_requests',counter)
    if behavior=='global_timeout':plan['limits']['total_seconds_best_effort']=.03
    class Client:
        def __init__(self,**kwargs):assert kwargs['trust_env'] is False
        async def __aenter__(self):return self
        async def __aexit__(self,*a):closed.append(True)
        async def post(self,url,**kwargs):
            posted.append(kwargs['json']);r=kwargs['json']
            assert url=='http://127.0.0.1:11434/api/chat'
            packet=json.loads(r['messages'][1]['content']);c,p=prepared[packet['context']['case_id']]
            if behavior=='timeout':raise httpx.ReadTimeout('mock only')
            if behavior in ('global_timeout','cancel'):await asyncio.sleep(1)
            history=packet['retrievals'];full='records' in packet['context']
            ids=list(p['authorized_records'])
            available=presentation(p,full=full,retrieved=[h['result'] for h in history])
            missing=[i for i in c['rubric']['required_ids'] if i in ids and i not in available]
            if not full and ids and (missing or behavior=='endless') and not any(h['result']['status']=='response_budget' for h in history):
                final=dict(type='NeedContext',snapshot_id=p['snapshot_id'],evidence_ids=[missing[0] if missing else ids[0]])
            elif not full and any(h['result']['status']=='response_budget' for h in history):
                final=dict(type='FinalAnswer',status='insufficient',answer=None,citations=[],sources={},observation_ticks={},receipt_ticks={},stale=None)
            else:final=answer(c,p)
            data=dict(model=b.tc.MODEL,done=True,done_reason='stop',prompt_eval_count=101 if behavior=='mismatch' else 100,eval_count=10,
                      message=dict(content='bad' if behavior=='bad_json' else json.dumps(final),
                                   thinking='PRIVATE NOT FOR TRANSCRIPT' if behavior=='thinking' else ''))
            return httpx.Response(200,json=data,request=httpx.Request('POST',url))
        async def get(self,url):
            return httpx.Response(200,json={'models':[dict(name=b.tc.MODEL,digest=b.tc.MODEL_DIGEST,
                context_length=4096 if behavior=='context' else 24576)]},request=httpx.Request('GET',url))
    monkeypatch.setattr(httpx,'AsyncClient',Client)
    async def run():
        task=asyncio.create_task(b.execute_reviewed(plan,authorization=True,approved_sha256=b.digest(plan),_mocked=True))
        if behavior=='cancel':
            while not posted:await asyncio.sleep(.001)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):await task
            return json.loads(next((tmp_path/'.local/neutral-quality-paired').glob('*/result.json')).read_text())
        return await task
    result=asyncio.run(run())
    assert len(posted)==len(result['calls'])<=32 and closed
    if selected:
        assert len(posted)<=4 and {r['case_id'] for r in result['calls']}=={selected}
    assert result['execution_mode']=='mocked' and 'PRIVATE NOT FOR TRANSCRIPT' not in json.dumps(result)
    assert not any(a['score']['live_model_quality_measured'] for a in result['answers'])
    assert counter_seen==posted
    if behavior in ('normal','endless'):
        assert len(result['answers'])==(2 if selected else 16) and result['classification'].startswith('COMPLETED')
        assert max(sum(r['case_id']==c['id'] and r['mode']=='v2' for r in result['calls']) for c in FIXTURES['cases'])<=3
        assert result['arm_summary']['full']['requests']==(1 if selected else 8)
        assert result['arm_summary']['full']['cells_planned']==(1 if selected else 8)
        assert result['accounted_tokens']==110*len(posted)
    else:
        assert result['classification']=='INCONCLUSIVE' and len(posted)==1
        if behavior in ('timeout','global_timeout','cancel'):
            assert result['unknown_reserved_tokens']==612 and result['accounted_tokens']==612


def test_counting_and_arm_admission_happen_before_dispatch(monkeypatch,tmp_path):
    import httpx
    from tests.research.context_experiments import neutral_quality_benchmark as b
    plan=b.review_plan()
    plan['branch']='experiment/context-builder-v2'
    monkeypatch.setattr(b,'review_plan',lambda *_:copy.deepcopy(plan))
    monkeypatch.setattr(b.tc,'ROOT',tmp_path)
    monkeypatch.setattr(b,'runtime_preflight',lambda:{})
    async def count(requests):return [b.tc.result(r,24000,tensors_skipped=True) for r in requests]
    monkeypatch.setattr(b.tc,'count_requests',count)
    class Client:
        def __init__(self,**k):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*a):pass
        async def post(self,*a,**k):raise AssertionError('Over-capacity input was dispatched')
    monkeypatch.setattr(httpx,'AsyncClient',Client)
    result=asyncio.run(b.execute_reviewed(plan,authorization=True,approved_sha256=b.digest(plan),_mocked=True))
    assert result['calls']==[] and 'budget' in result['termination_reason']


def test_mocked_flag_does_not_bypass_live_branch_admission(monkeypatch):
    from tests.research.context_experiments import neutral_quality_benchmark as b
    plan=b.review_plan();plan['branch']='unapproved-review-branch'
    monkeypatch.setattr(b,'review_plan',lambda *_:copy.deepcopy(plan))
    def forbidden(*a,**k):pytest.fail('Wrong branch reached resources or counting')
    monkeypatch.setattr(b,'runtime_preflight',forbidden)
    monkeypatch.setattr(b.tc,'count_requests',forbidden)
    with pytest.raises(ValueError,match='unexpected branch'):
        asyncio.run(b.execute_reviewed(plan,authorization=True,approved_sha256=b.digest(plan),_mocked=True))


def test_one_pair_selection_is_pinned_without_changing_full_suite():
    from tests.research.context_experiments import neutral_quality_benchmark as b
    full=b.review_plan()
    selected=b.review_plan(case_id='one_required_note')
    assert full['limits']==b.LIMITS and len(full['case_order'])==8
    assert len(selected['case_order'])==1 and selected['case_order'][0]['case_id']=='one_required_note'
    assert selected['limits']['model_requests']==4 and selected['limits']['accounted_tokens']==12000
    assert selected['limits']['accounted_tokens_per_arm']==6000
    assert selected['limits']['per_request_seconds']==full['limits']['per_request_seconds']==180
    assert selected['limits']['total_seconds_best_effort']==full['limits']['total_seconds_best_effort']==900
    assert selected['settings']==full['settings'] and b.digest(selected)!=b.digest(full)
    assert b.review_plan()['limits']==full['limits']
    with pytest.raises(ValueError,match='Unknown'):b.review_plan(case_id='invented_case')


def test_full_suite_authorization_cannot_authorize_one_pair():
    from tests.research.context_experiments import neutral_quality_benchmark as b
    full=b.review_plan();selected=b.review_plan(case_id='one_required_note')
    with pytest.raises(PermissionError):
        asyncio.run(b.execute_reviewed(selected,authorization=True,approved_sha256=b.digest(full)))


def test_v3_sources_contract_rejects_record_field_keys_without_disclosing_source_values():
    from typing import Literal
    from pydantic import TypeAdapter, StrictStr, ValidationError
    from tests.research.context_experiments import neutral_quality_benchmark as b
    c=case('conflicting_notes');p=prepare(c)
    ids=[e['id'] for e in p['model_initial']['evidence_index']]
    source_spec=b.response_schema(ids)['oneOf'][1]['properties']['sources']
    assert source_spec['additionalProperties'] is False and source_spec['maxProperties']==2
    assert set(source_spec['properties'])==set(ids)
    assert all(s['type']=='string' and 'const' not in s and 'enum' not in s for s in source_spec['properties'].values())
    # Independent Pydantic key/value validation of the declared finite key domain.
    Keys=Literal[tuple(ids)]
    adapter=TypeAdapter(dict[Keys,StrictStr])
    assert adapter.validate_python(answer(c,p)['sources'])==answer(c,p)['sources']
    assert adapter.validate_python({})=={}
    with pytest.raises(ValidationError):
        adapter.validate_python({'id':'note_old','source':'reader_a','condition':'stable'})


def test_v3_mode_and_needcontext_contract_visible_without_case_specific_hint():
    from tests.research.context_experiments import neutral_quality_benchmark as b
    c=case('one_required_note');p=prepare(c)
    full=b.model_request(p,'full',[]);v2=b.model_request(p,'v2',[])
    assert full['messages'][0]==v2['messages'][0] and full['format']==v2['format']
    assert '"type":"NeedContext"' in b.INSTRUCTION and '"snapshot_id"' in b.INSTRUCTION and '"evidence_ids"' in b.INSTRUCTION
    assert 'sources[id]' in b.INSTRUCTION and 'record.source' in b.INSTRUCTION
    assert 'absence means unavailable' not in b.INSTRUCTION
    assert c['id'] not in b.INSTRUCTION and 'note_a' not in b.INSTRUCTION and 'reader_a' not in b.INSTRUCTION
    compact=json.loads(v2['messages'][1]['content'])
    assert compact['presentation_mode']=='v2' and compact['retrieval_limits']['rounds_remaining']==2
    assert compact['context']['evidence_index']==[{'id':'note_a','subject':'exhibit_a'}]
    assert 'records' not in compact['context']
    assert json.loads(full['messages'][1]['content'])['presentation_mode']=='full'
    response=read(p,['note_a'])
    follow=b.model_request(p,'v2',[{'request':request(p,['note_a']),'result':response}])
    packet=json.loads(follow['messages'][1]['content'])
    assert packet['retrieval_limits']['rounds_remaining']==1 and packet['retrievals'][0]['result']==response


def test_v3_schema_keys_are_all_indexed_ids_not_only_correct_citations():
    from tests.research.context_experiments import neutral_quality_benchmark as b
    c=case('unrelated_note');p=prepare(c)
    schema=b.model_request(p,'v2',[])['format']['oneOf'][1]['properties']['sources']
    assert set(schema['properties'])=={'note_other'}
    assert c['rubric']['expected']['citations']==[]
    # Index membership does not make this note target-relevant or already read.
    assert not score(c,p,dict(answer(c,p),status='supported',answer='stable',citations=['note_other']))['task_answer_correct']


def test_explicit_insufficient_and_missing_data_remain_legal_under_v3():
    from tests.research.context_experiments import neutral_quality_benchmark as b
    for name in ('unavailable_note','undelivered_note'):
        c=case(name);p=prepare(c)
        schema=b.model_request(p,'v2',[])['format']['oneOf'][1]['properties']['sources']
        assert schema['properties']=={} and schema['additionalProperties'] is False
        assert score(c,p,answer(c,p))['task_answer_correct']
        assert read(p,['forged'])=={'status':'not_available'}


LIVE_RESULT=Path(__file__).resolve().parents[2]/'.local/neutral-quality-paired/b47a30b0b7a341ae8284caaf332c6690/result.json'


@pytest.mark.skipif(not LIVE_RESULT.exists(),reason='Private historical neutral calibration artifact unavailable')
def test_saved_live_failures_are_not_rescored_to_pass_v3():
    from tests.research.context_experiments import neutral_quality_benchmark as b
    saved=json.loads(LIVE_RESULT.read_text(encoding='utf-8'));c=case('one_required_note');p=prepare(c)
    for old in saved['answers']:
        actual=score(c,p,old['final_answer'],full=old['mode']=='full',retrieved=[])
        for key,value in old['score'].items():
            if key not in ('review_version','live_model_quality_measured'):
                assert actual[key]==value
        assert actual['task_answer_correct'] is False
    full=next(a for a in saved['answers'] if a['mode']=='full')['final_answer']
    current_keys=set(b.response_schema([e['id'] for e in p['model_initial']['evidence_index']])['oneOf'][1]['properties']['sources']['properties'])
    assert set(full['sources'])-current_keys
