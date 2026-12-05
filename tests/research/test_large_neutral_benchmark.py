import copy
import hashlib
import itertools
import json
import sys

import httpx
import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import large_neutral_benchmark as large
from tests.research.context_experiments import neutral_quality_benchmark as bench
from tests.research.context_experiments import break_even as be
from tests.research.context_experiments.cost_accounting import Pricing


FIXTURE_SHA256 = 'bbba393013b2be20e385e74fbfc8388e215f4a7a3b6a06ef99ed380f5f350bd7'
DATA = large.dataset()
CASES = large.cases(DATA)


def test_dataset_integrity_and_fixed_non_padded_workflow():
    assert hashlib.sha256(large.FIXTURE.read_bytes()).hexdigest() == FIXTURE_SHA256
    assert DATA['source']['kind'] == 'hand_authored_synthetic'
    assert len(DATA['records']) == 27 and len(CASES) == 3
    p=bench.prepare(CASES[0]);records=p['authorized_records']
    assert len(records)==24 and len({r['subject'] for r in records.values()})==12
    assert all(sum(r['subject']==subject for r in records.values())==2
               for subject in {r['subject'] for r in records.values()})
    assert len({r['condition'] for r in DATA['records']})==27
    assert all(30<=len(r['condition'].split())<=110 for r in records.values())
    assert DATA['selection_policy']['candidate_order']==['packet_17','packet_42','packet_68']


@pytest.mark.parametrize('c',CASES,ids=lambda c:c['id'])
def test_same_original_rights_for_both_arms_with_no_privileged_leak(c):
    p=bench.prepare(c);full=bench.model_request(p,'full',[]);compact=bench.model_request(p,'v2',[])
    assert full['messages'][0]==compact['messages'][0]=={'role':'system','content':bench.INSTRUCTION}
    assert full['format']==compact['format']==bench.response_schema(list(p['authorized_records']))
    assert full['options']==compact['options']
    assert full['options']=={'temperature':0,'num_predict':512,'num_ctx':24576}
    assert full['model']==compact['model']==tc.MODEL
    assert full['think'] is compact['think'] is False
    index={r['id'] for r in p['model_initial']['evidence_index']}
    assert index==set(p['authorized_records'])=={r['id'] for r in p['model_full']['records']}
    # All indexed records are individually retrievable, not all simultaneously
    # visible within the unchanged two-round budget.
    assert all(large.lookup(p,[eid])['result']['records']==[p['authorized_records'][eid]] for eid in index)
    raw=json.dumps([full,compact])
    assert c['id'] not in raw and 'rubric' not in raw and 'answer_record_id' not in raw and 'blinded_human_review' not in raw
    for record in DATA['records']:
        if record['id'] not in index:
            assert record['id'] not in raw and record['condition'] not in raw


@pytest.mark.parametrize('c',CASES,ids=lambda c:c['id'])
def test_answer_keys_cannot_change_model_input_or_pick_retrieval_schedule(c):
    p=bench.prepare(c)
    changed=copy.deepcopy(c)
    changed['rubric']={'expected':{'status':'insufficient','answer':None,'citations':[]},
                       'required_ids':[],'relevant_ids':[]}
    for mode in ('full','v2'):
        assert bench.model_request(p,mode,[])==bench.model_request(bench.prepare(changed),mode,[])
    a=large.projections(c);b=large.projections(changed)
    a=[v['requests'] for v in a if v['schedule']=='first_index_ids_not_autonomous']
    b=[v['requests'] for v in b if v['schedule']=='first_index_ids_not_autonomous']
    assert a==b


def test_independent_literal_reference_and_exact_provenance():
    c=CASES[0];p=bench.prepare(c);a=large.reference_answer(c,p)
    assert a==dict(type='FinalAnswer',status='supported',
        answer='Acceptable for monitored service. At shift 14, discharge pressure held at 4.1 bar during the demand test; the repaired seal remained dry. Bearing vibration was 2.0 mm/s. Repeat the leak check after the next duty cycle.',
        citations=['entry_j31'],sources={'entry_j31':'mechanic_b'},observation_ticks={'entry_j31':14},
        receipt_ticks={'entry_j31':15},stale=False)
    assert len(json.dumps(a,ensure_ascii=True).encode())<=512
    assert bench.score(c,p,a,full=True)['task_answer_correct']
    assert not bench.score(c,p,a)['task_answer_correct']
    retrieved=large.lookup(p,['entry_j31'])['result']
    assert bench.score(c,p,a,retrieved=[retrieved])['task_answer_correct']


def test_conflict_and_staleness_require_both_original_records():
    c=CASES[1];p=bench.prepare(c);a=large.reference_answer(c,p)
    assert a['answer'] is None and a['status']=='conflicting' and a['stale'] is True
    assert a['sources']=={'entry_q05':'reader_a','entry_e40':'technician_c'}
    assert a['observation_ticks']=={'entry_q05':3,'entry_e40':17}
    assert a['receipt_ticks']=={'entry_q05':3,'entry_e40':18}
    one=large.lookup(p,['entry_q05'])['result'];two=large.lookup(p,['entry_e40'],1)['result']
    assert not bench.score(c,p,a,retrieved=[one])['task_answer_correct']
    assert bench.score(c,p,a,retrieved=[one,two])['task_answer_correct']
    together=large.lookup(p,['entry_q05','entry_e40'])['result']
    assert bench.score(c,p,a,retrieved=[together])['task_answer_correct']


def test_missing_and_unauthorized_evidence_cannot_supply_a_supported_answer():
    c=CASES[2];p=bench.prepare(c);a=large.reference_answer(c,p)
    assert bench.score(c,p,a)['appropriate_abstention'] and bench.score(c,p,a,full=True)['task_answer_correct']
    for ids in (['entry_x26'],['entry_i69'],['entry_h07'],['forged']):
        assert large.lookup(p,ids)['result']=={'status':'not_available'}
    assert large.lookup(p,['entry_j31'],2)['result']=={'status':'retrieval_round_limit'}
    control=large.lookup(p,['entry_j31'])['request']
    assert bench.lookup(p,control,reader='reader_b',role='catalog_reader',rounds_used=0)=={'status':'scope_mismatch'}


@pytest.mark.parametrize('field',['sources','observation_ticks','receipt_ticks','stale','answer','citations'])
def test_scoring_not_relaxed_for_large_contexts(field):
    c=CASES[0];p=bench.prepare(c);a=large.reference_answer(c,p)
    a[field]={'sources':{},'observation_ticks':{'entry_j31':2},'receipt_ticks':{'entry_j31':14},
              'stale':True,'answer':'stable','citations':[]}[field]
    assert not bench.score(c,p,a,full=True)['task_answer_correct']


def test_all_lookup_pairs_fit_reply_limit_and_byte_envelope_is_explicit():
    p=bench.prepare(CASES[0]);index=list(p['authorized_records']);bound=large.byte_envelope(p)
    assert bound['admitted_lookup_choices']==300 and bound['rejected_lookup_choices']==0
    assert bound['not_measured_model_tokens'] is True
    limit=bound['input_token_upper_bounds_from_rendered_utf8_bytes']
    for pair in itertools.combinations(index,2):
        h=large.lookup(p,list(pair))
        assert h['result']['status']=='available'
        assert len(tc.render(bench.model_request(p,'v2',[h])).encode())<=limit[1]
    for first,second in ((index[:2],index[-2:]),(index[2:4],index[4:6]),(index[-2:],index[-2:])):
        history=[large.lookup(p,first),large.lookup(p,second,1)]
        assert len(tc.render(bench.model_request(p,'v2',history)).encode())<=limit[2]


def test_cost_arithmetic_uses_existing_calculator_and_all_calls():
    p=Pricing.from_config(dict(label='explicit',currency='TEST',per_tokens=1000000,input_price='1',output_price='2'))
    calls=be.calls_for([1000,1300,1600],final_output=100,retrieval_output=50)
    assert be.sequence(calls,p)['total_cost_exact']=='43/10000'
    assert be.threshold(100,calls,p)['integer_equality_in_domain']==4100
    row=be.usage(None,None);row['unknown_usage_reservation']=1000
    assert be.sequence([row],p)['total_cost_exact'] is None


@pytest.fixture
def mocked_report(monkeypatch):
    def forbidden(*args,**kwargs):raise AssertionError('No HTTP or generation in offline benchmark')
    monkeypatch.setattr(httpx,'Client',forbidden);monkeypatch.setattr(httpx,'AsyncClient',forbidden)
    initial=bench.model_request(bench.prepare(CASES[0]),'full',[])
    monkeypatch.setattr(be,'load_live',lambda root:([{'calls':[{'request':initial,'response':{'prompt_eval_count':3000}}]}],{}))
    def counter(rows):return [tc.result(r,3000,tensors_skipped=True) for r in rows]
    return large.build_report(counter)


def test_plan_is_bounded_unexecuted_and_has_no_gold_or_preselected_references(mocked_report):
    r=mocked_report;p=r['one_pair_plan']
    assert r['selected_case']=='packet_17' and r['live_calls']==0
    assert r['one_pair_plan_sha256']==tc.digest(p)
    assert not p['execution_authorized'] and not p['executable_by_frozen_eight_case_runner']
    assert p['limits']['model_requests']==4 and p['limits']['retrieval_rounds']==2
    assert p['limits']['per_request_seconds']==180 and p['limits']['total_seconds_best_effort']==900
    assert p['limits']['accounted_tokens']==24000<=bench.LIMITS['accounted_tokens']
    assert p['limits']['format_repairs']==p['limits']['automatic_retries']==0
    wire=json.dumps(p)
    assert all(r['id'] not in wire for r in DATA['records'])
    assert 'rubric' not in wire and 'answer_record_id' not in wire
    assert len(p['source_sha256'])==11


def test_original_eight_cases_and_v3_unchanged_by_extension(mocked_report):
    assert bench.REVIEW_VERSION=='neutral_quality_interface_v3'
    assert len(json.loads(bench.FIXTURE.read_text())['cases'])==8
    for path,h in mocked_report['source_sha256'].items():
        assert hashlib.sha256((tc.ROOT/path).read_bytes()).hexdigest()==h
    before=copy.deepcopy(DATA)
    assert large.cases(DATA)==CASES and DATA==before


def test_cli_has_no_execution_option(monkeypatch,tmp_path):
    monkeypatch.setattr(sys,'argv',['large','--execute','--output',str(tmp_path/'not-created.json')])
    with pytest.raises(SystemExit):large.main()
    assert not (tmp_path/'not-created.json').exists()


def test_model_facing_inputs_are_reproducible_and_never_import_production_provider():
    before=hashlib.sha256(bench.FIXTURE.read_bytes()).hexdigest()
    for c in CASES:
        assert tc.digest(bench.prepare(c))==tc.digest(bench.prepare(copy.deepcopy(c)))
        for mode in ('full','v2'):
            assert tc.digest(bench.model_request(bench.prepare(c),mode,[]))==tc.digest(
                bench.model_request(bench.prepare(copy.deepcopy(c)),mode,[]))
    assert hashlib.sha256(bench.FIXTURE.read_bytes()).hexdigest()==before
    source=large.Path(large.__file__).read_text()
    assert 'backend.app.providers' not in source and 'execute_reviewed(' not in source


@pytest.mark.parametrize('mutation',['identity','generation'])
def test_dataset_and_frozen_configuration_fail_closed(monkeypatch,tmp_path,mutation):
    changed=copy.deepcopy(DATA)
    if mutation=='identity':changed['records'][1]['id']=changed['records'][0]['id']
    else:changed['generation_settings']['num_ctx']=4096
    path=tmp_path/'changed.json';path.write_text(json.dumps(changed),encoding='utf-8')
    monkeypatch.setattr(large,'FIXTURE',path)
    with pytest.raises(ValueError):large.dataset()
