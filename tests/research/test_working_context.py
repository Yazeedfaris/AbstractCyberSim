"""Neutral Working Context checks: scripted decisions, no live model or engine."""
import copy
import json

import httpx
import pytest
from pydantic import ValidationError

from backend.app import token_counting as tc
from tests.research.context_experiments import working_context as w
from tests.research.context_experiments import neutral_quality_benchmark as bench
from tests.research.context_experiments import large_neutral_benchmark as large
from tests.research.context_experiments.context_archive import restore


def cases():return {c['id']:c for c in json.loads(bench.FIXTURE.read_text())['cases']}
def counter(requests):return [dict(tc.result(r,len(tc.render(r))),tensors_skipped=True) for r in requests]
def control(state,ids):return dict(type='NeedContext',snapshot_id=state['prepared']['snapshot_id'],evidence_ids=ids)
def read(state,ids,**scope):
    p=state['prepared']['identity']
    return w.retrieve(state,control(state,ids),reader=scope.get('reader',p['reader']),role=scope.get('role',p['role']))
def abstain():return dict(type='FinalAnswer',status='insufficient',answer=None,citations=[],sources={},observation_ticks={},receipt_ticks={},stale=None)


def test_policy_is_independent_of_answer_keys_and_original_inputs_are_untouched():
    case=large.cases(large.dataset())[0];original=copy.deepcopy(case);state=w.prepare(case)
    altered=copy.deepcopy(case);altered['rubric']={'MUST_NOT_BE_READ':object()}
    assert state['initial']==w.prepare(altered)['initial']
    assert w.request(state,'working')==w.request(w.prepare(altered),'working')
    assert case==original
    full=w.request(state,'full');work=w.request(state,'working')
    assert full['messages'][0]==work['messages'][0]
    assert full['format']==work['format'] and full['options']==work['options']
    assert set(r['id'] for r in state['initial']['records'])=={'entry_j31'}  # Latest named-subject observation.
    archived=restore(state['archive'],state['scope'])
    assert len(archived['original_records'])==24
    assert all(r['recipient']==case['reader'] for r in archived['original_records'])
    assert {r['id'] for r in archived['model_full']['records']}==set(state['prepared']['authorized_records'])
    encoded=json.dumps(state['initial'])
    assert 'rubric' not in encoded and 'entry_i69' not in encoded and 'entry_h07' not in encoded and 'entry_x26' not in encoded


@pytest.mark.parametrize('name',list(cases()))
def test_existing_neutral_scorer_remains_strict_with_inline_or_legally_retrieved_details(name):
    case=cases()[name];state=w.prepare(case)
    full_answer=large.reference_answer(case,state['prepared'])
    # Reference responses are researcher-only scripted probes, never model success.
    score=w.quality(case,state,full_answer)
    if name not in ('conflicting_notes','over_budget_note'):
        assert score['strict_quality']['task_answer_correct']
    if name=='conflicting_notes':
        assert not score['strict_quality']['task_answer_correct']
        assert read(state,['note_old'])['status']=='available'
        score=w.quality(case,state,full_answer)
        assert score['strict_quality']['task_answer_correct']
        assert score['strict_quality']['staleness_correct']
    if name=='over_budget_note':
        assert read(state,['note_budget'])['status']=='response_budget'
        # It was already inline; a rejected lookup never creates additional visibility.
        score=w.quality(case,state,full_answer)
        assert score['strict_quality']['task_answer_correct']
    assert not score['live_model_quality_measured']
    assert score['retrieval_rounds']==len(state['history'])
    bad=copy.deepcopy(full_answer)
    if bad['citations']:
        bad['sources'][bad['citations'][0]]='forged-source'
        assert not w.quality(case,state,bad)['strict_quality']['task_answer_correct']


def test_two_historical_records_and_same_time_conflicts_remain_retrievable():
    case=copy.deepcopy(cases()['conflicting_notes'])
    case['id']='historical_pair_unit_only'
    case['question']='Compare the recorded conditions of exhibit_a observed on shifts 0 and 4, citing both original notes.'
    case['records'].append(dict(id='note_latest',subject='exhibit_a',condition='repaired',source='reader_a',recipient='reader_a',observed_tick=5,received_tick=5))
    state=w.prepare(case);answer=large.reference_answer(case,state['prepared'])
    assert not w.quality(case,state,answer)['strict_quality']['required_evidence_visible']
    assert read(state,['note_old','note_new'])['status']=='available'
    score=w.quality(case,state,answer)
    assert score['strict_quality']['task_answer_correct'] and score['retrieval_rounds']==1
    state=w.prepare(case)
    assert read(state,['note_old'])['status']=='available'
    assert not w.quality(case,state,answer)['strict_quality']['required_evidence_visible']
    assert read(state,['note_new'])['status']=='available'
    assert w.quality(case,state,answer)['strict_quality']['task_answer_correct']
    assert read(state,['note_latest'])['status']=='retrieval_round_limit'
    assert len(state['history'])==2
    simultaneous=copy.deepcopy(case);simultaneous['records'][0].update(observed_tick=5,received_tick=5)
    simultaneous['records'][1].update(observed_tick=5,delivered_tick=5,received_tick=5)
    assert len(w.prepare(simultaneous)['initial']['records'])==3  # Never select a winning same-time record.


@pytest.mark.parametrize('failure',['reader','role','snapshot','unknown','undelivered','foreign','nonforwardable'])
def test_access_failures_do_not_disclose_records_and_consume_a_round(failure):
    case=large.cases(large.dataset())[0];state=w.prepare(case);ids=['entry_f61'];kwargs=dict(reader=case['reader'],role=case['role'])
    if failure in ('reader','role'):kwargs[failure]='another'
    elif failure=='unknown':ids=['unknown_note']
    elif failure=='undelivered':ids=['entry_x26']
    elif failure=='foreign':ids=['entry_i69']
    elif failure=='nonforwardable':ids=['entry_h07']
    c=control(state,ids)
    if failure=='snapshot':c['snapshot_id']='0'*64
    response=w.retrieve(state,c,**kwargs)
    assert response['status'] in ('scope_mismatch','not_available') and 'records' not in response
    assert len(state['history'])==1
    assert set(w.visible(state))=={'entry_j31'}


def test_failed_budget_exhaustion_and_missing_evidence_allow_safe_abstention():
    case=copy.deepcopy(cases()['conflicting_notes']);case['reply_bytes']=32
    state=w.prepare(case)
    assert read(state,['note_old'])['status']=='response_budget'
    assert w.quality(case,state,abstain())['strict_quality']['appropriate_abstention']
    assert not w.quality(case,state,abstain())['strict_quality']['task_answer_correct']
    assert read(state,['unknown_note'])['status']=='not_available'
    assert read(state,['note_old'])['status']=='retrieval_round_limit'
    with pytest.raises(ValidationError):read(w.prepare(case),['note_old','note_old'])


def test_duplicate_identity_in_unauthorized_original_does_not_enter_archive():
    case=copy.deepcopy(cases()['one_required_note'])
    case['records'].append(dict(case['records'][0],recipient='reader_b',condition='foreign_private'))
    state=w.prepare(case);archived=restore(state['archive'],state['scope'])
    assert len(archived['original_records'])==1
    assert 'foreign_private' not in json.dumps(state['initial'])


def test_early_snapshots_do_not_turn_unknown_future_evidence_into_task_success():
    case=large.cases(large.dataset())[0];case['tick']=3
    state=w.prepare(case);score=w.quality(case,state,abstain())['strict_quality']
    assert not score['required_evidence_visible'] and score['appropriate_abstention']
    assert not score['task_answer_correct']


@pytest.mark.parametrize('part',['prepared','initial','archive','history'])
def test_tampering_never_reaches_a_request_or_scoring(part):
    state=w.prepare(cases()['conflicting_notes'])
    if part=='prepared':state['prepared']['authorized_records']['hidden']={'id':'hidden'}
    elif part=='initial':state['initial']['records'][0]['source']='changed'
    elif part=='archive':state['archive']['source_sha256']='changed'
    else:
        read(state,['note_old']);state['history'][0]['result']['records'][0]['source']='changed'
    with pytest.raises(ValueError):w.request(state,'working')


def test_public_growth_report_counts_whole_chains_and_has_no_live_or_private_dependency(monkeypatch):
    from pathlib import Path
    def denied(*args,**kwargs):pytest.fail('Working Context attempted HTTP')
    monkeypatch.setattr(httpx,'Client',denied);monkeypatch.setattr(httpx,'AsyncClient',denied)
    original=Path.read_text
    def public_read(path,*args,**kwargs):
        if '.local' in path.parts:pytest.fail('Private evidence accessed')
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,'read_text',public_read)
    report=w.report(counter)
    assert report==w.report(counter) and report['live_calls']==0 and not report['production_changes']
    assert not report['quality_qualified'] and not report['hidden_rubric_used_for_selection']
    assert len(report['rows'])==4
    for row in report['rows']:
        assert row['information_deleted']==0 and row['original_records_reconstructible']
        assert set(row['retained_ids']).isdisjoint(row['deferred_ids'])
        for chain in row['chains']:
            assert chain['request_count']<=3 and chain['aggregate_input_tokens']==sum(chain['input_tokens_per_request'])
            assert chain['worst_case_output_reservation']==512*chain['request_count']
            assert chain['scripted_not_autonomous'] and chain['actual_model_quality'] is None
    assert report['full_aggregate_input']==sum(r['full_input_tokens'] for r in report['rows'])
    assert len(report['scripted_quality_checks'])==11
    for case in report['scripted_quality_checks']:
        assert case['full_reference_score']['task_answer_correct']
        assert case['working_schedules'][-1]['scripted_reference_score']['strict_quality']['task_answer_correct']
        assert case['scripted_reference_answers_not_model_outputs']


def test_review_proposal_has_no_dispatch_or_implied_authorization_and_pins_sources():
    measured=w.report(counter);measured['source_sha256']=w.source_pins()
    plan=w.comparison_plan(measured)
    assert tc.digest(plan)==tc.digest(json.loads(json.dumps(plan,sort_keys=True)))
    assert plan['execution_authorized'] is False and 'NOT_EXECUTABLE' in plan['status']
    assert plan['limits']['maximum_generation_requests']==4 and plan['limits']['retrieval_rounds']==2
    assert plan['limits']['automatic_retries']==0 and plan['limits']['context']==24576
    measured['source_sha256']['changed']='x'
    with pytest.raises(ValueError):w.comparison_plan(measured)


@pytest.mark.parametrize('defect',['identity','incomplete'])
def test_unknown_or_unaligned_token_count_rejected(defect):
    def bad(requests):
        counts=counter(requests)
        if defect=='identity':counts[0]['dll_sha256']='wrong'
        else:counts.pop()
        return counts
    with pytest.raises(tc.TokenCountingError):w.report(bad)
