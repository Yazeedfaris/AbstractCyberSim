"""Public deterministic visibility diagnostics, no inference or private evidence."""
import copy
import json

import httpx
import pytest

from tests.research.context_experiments import working_context as w
from tests.research.context_experiments import working_retrieval_audit as audit
from tests.research.context_experiments import neutral_quality_benchmark as bench
from tests.research.context_experiments import large_neutral_benchmark as large


def case(name):return next(c for c in json.loads(bench.FIXTURE.read_text())['cases'] if c['id']==name)
def retrieve(state,ids,**changes):
    p=state['prepared'];control=dict(type='NeedContext',snapshot_id=p['snapshot_id'],evidence_ids=ids)
    control.update(changes.pop('control',{}))
    return w.retrieve(state,control,reader=changes.get('reader',p['identity']['reader']),role=changes.get('role',p['identity']['role']))


def test_already_visible_complete_record_remains_an_allowed_charged_lookup(monkeypatch):
    state=w.prepare(case('one_required_note'));before=w.request(state,'working')
    retrieve(state,['note_a']);original=copy.deepcopy(state)
    def forbidden(*args,**kwargs):pytest.fail('Visibility audit attempted network or created model input')
    monkeypatch.setattr(httpx,'Client',forbidden);monkeypatch.setattr(httpx,'AsyncClient',forbidden)
    monkeypatch.setattr(w,'request',forbidden)
    result=audit.visibility_audit(state)
    assert state==original and len(state['history'])==1
    assert result==audit.visibility_audit(state)
    event=result['events'][0]
    assert event['classification']=='fully_redundant' and event['newly_visible_ids']==[]
    assert event['already_visible_complete_ids']==event['returned_already_visible_ids']==['note_a']
    assert json.loads(before['messages'][1]['content'])['context']['records'][0]==state['history'][0]['result']['records'][0]
    assert result['attempted_rounds']==1 and not result['existing_metrics_redefined']


def test_index_only_is_not_complete_visibility_and_older_evidence_is_not_merged():
    state=w.prepare(case('conflicting_notes'))
    assert next(r for r in state['initial']['evidence_index'] if r['id']=='note_old')['details']=='deferred'
    retrieve(state,['note_old'])
    event=audit.visibility_audit(state)['events'][0]
    assert event['classification']=='new_information' and not event['already_visible_complete_ids']
    assert event['newly_visible_ids']==['note_old']
    answer=large.reference_answer(case('conflicting_notes'),state['prepared'])
    assert w.quality(case('conflicting_notes'),state,answer)['strict_quality']['task_answer_correct']


def test_mixed_request_is_not_called_fully_redundant_and_repeated_lookup_is_not_suppressed():
    state=w.prepare(case('conflicting_notes'));retrieve(state,['note_new','note_old'])
    first=audit.visibility_audit(state)['events'][0]
    assert first['classification']=='mixed_existing_and_new'
    assert first['returned_already_visible_ids']==['note_new'] and first['newly_visible_ids']==['note_old']
    retrieve(state,['note_old'])
    result=audit.visibility_audit(state)
    assert result['events'][1]['classification']=='fully_redundant'
    assert result['attempted_rounds']==2 and len(state['history'])==2
    assert retrieve(state,['note_old'])['status']=='retrieval_round_limit'


@pytest.mark.parametrize('failure',['reader','role','snapshot','foreign','undelivered','nonforwardable','budget'])
def test_rejected_lookup_is_never_successful_redundancy_or_new_visibility(failure):
    c=large.cases(large.dataset())[0];state=w.prepare(c);ids=['entry_j31'];kwargs={}
    if failure in ('reader','role'):kwargs[failure]='another'
    elif failure=='snapshot':kwargs['control']={'snapshot_id':'0'*64}
    elif failure=='foreign':ids=['entry_i69']
    elif failure=='undelivered':ids=['entry_x26']
    elif failure=='nonforwardable':ids=['entry_h07']
    else:
        c=copy.deepcopy(case('conflicting_notes'));c['reply_bytes']=32;state=w.prepare(c);ids=['note_old']
    retrieve(state,ids,**kwargs);event=audit.visibility_audit(state)['events'][0]
    assert event['classification']=='rejected' and not event['successful_fully_redundant']
    assert event['returned_ids']==event['newly_visible_ids']==[]


@pytest.mark.parametrize('change',['id','source','time','condition'])
def test_equal_text_or_subject_does_not_collapse_distinct_records(change):
    c=copy.deepcopy(case('conflicting_notes'))
    c['records'][0]['condition']=c['records'][1]['condition']
    if change=='id':c['records'][0]['id']='note_distinct'
    elif change=='source':c['records'][0].update(source='technician_c',delivered_tick=1,received_tick=1,forwarding_authorized=True)
    elif change=='time':c['records'][0].update(observed_tick=1,received_tick=1)
    elif change=='condition':c['records'][0]['condition']='another recorded condition'
    requested=c['records'][0]['id'];state=w.prepare(c);retrieve(state,[requested])
    event=audit.visibility_audit(state)['events'][0]
    assert event['classification']=='new_information'
    assert event['already_visible_complete_ids']==[] and event['newly_visible_ids']==[requested]


@pytest.mark.parametrize('change',['missing_source','missing_time','history_content','scope'])
def test_incomplete_or_forged_visibility_fails_closed(change):
    state=w.prepare(case('one_required_note'));retrieve(state,['note_a'])
    if change=='missing_source':state['initial']['records'][0].pop('source')
    elif change=='missing_time':state['initial']['records'][0].pop('received_tick')
    elif change=='history_content':state['history'][0]['result']['records'][0]['source']='forged'
    else:state['history'][0]['reader']='another'
    with pytest.raises(ValueError):audit.visibility_audit(state)


def test_no_history_needs_no_private_files_and_keeps_full_unchanged():
    state=w.prepare(case('one_required_note'));full=w.request(state,'full');work=w.request(state,'working')
    result=audit.visibility_audit(state)
    assert result['events']==[] and result['attempted_rounds']==0
    assert w.request(state,'full')==full and w.request(state,'working')==work
