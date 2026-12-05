import copy
import io
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import break_even as be, offline_vocab as vocab
from tests.research.context_experiments import neutral_quality_benchmark as bench
from tests.research.context_experiments.cost_accounting import Pricing


CONFIG=json.loads((Path(__file__).parent/'fixtures/context_break_even_assumptions_v1.json').read_text())
CASES=json.loads(bench.FIXTURE.read_text())['cases']


def price(**changes):
    values=dict(label='TEST',currency='TEST_UNITS',per_tokens=1000,input_price='1',output_price='2')
    values.update(changes);return Pricing.from_config(values)


def test_exact_fixed_sequence_threshold_and_integer_inequality():
    calls=[be.usage(100,10),be.usage(150,20)]
    point=be.threshold(30,calls,price())
    assert point['full_input_at_equality_exact']=='250' and point['integer_equality_in_domain']==250
    assert point['minimum_full_input_for_v2_strictly_cheaper']==251
    assert be.sequence(calls,price())['total_cost_decimal']=='0.31'
    assert be.sequence([be.usage(250,30)],price())['total_cost_exact']==be.sequence(calls,price())['total_cost_exact']


def test_fractional_break_even_is_not_rounded_to_a_false_equality():
    t=be.threshold(0,[be.usage(100,1)],price(input_price='3',output_price='1'))
    assert t['full_input_at_equality_exact']=='301/3' and t['integer_equality_in_domain'] is None
    assert t['minimum_full_input_for_v2_not_more_expensive']==101


def test_cached_prices_and_fixed_cache_domain():
    p=price(cached_input_price='.25')
    calls=[be.usage(500,100,cached=100)]
    assert be.threshold(50,calls,p,full_cached_input=100)['full_input_at_equality_exact']=='600'
    assert be.sequence(calls,p)['total_cost_decimal']=='0.625'
    assert be.sequence([be.usage(600,50,cached=100)],p)['total_cost_exact']==be.sequence(calls,p)['total_cost_exact']
    assert be.threshold(50,calls,price(),full_cached_input=100)['status']=='unknown'


def test_zero_input_price_and_nonpositive_threshold():
    assert be.threshold(5,[be.usage(100,5)],price(input_price='0'))=={'status':'constant_full_cost','relation':'equal'}
    point=be.threshold(10,[be.usage(0,0)],price())
    assert point['full_input_at_equality_exact']=='-20' and point['minimum_full_input_for_v2_strictly_cheaper']==0


@pytest.mark.parametrize('calls',[ [be.usage(None,10)], [be.usage(100,None)], [be.usage(100,10,cached=None)] ])
def test_missing_usage_is_unknown_not_free(calls):
    assert be.sequence(calls,price())['total_cost_exact'] is None
    assert be.threshold(10,calls,price())['status']=='unknown'


def test_reservations_never_become_billed_tokens_or_cost():
    row=be.usage(None,None);row['unknown_usage_reservation']=1536
    result=be.sequence([row],price())
    assert result['total_tokens'] is None and result['unknown_usage_reservations_not_priced']==1536
    assert result['total_cost_decimal'] is None and not result['safety_reservations_billed']


@pytest.mark.parametrize('rounds',[0,1,2])
def test_all_requests_including_repeated_input_are_charged(rounds):
    calls=be.calls_for([100]*(rounds+1),final_output=20,retrieval_output=10)
    s=be.sequence(calls,price())
    assert s['requests']==rounds+1 and s['known_input_tokens']==100*(rounds+1)
    assert s['known_output_tokens']==20+10*rounds


def test_latency_unknowns_and_invalid_values():
    assert be.sequence([be.usage(1,1,latency=2),be.usage(1,1)],price())['latency_seconds'] is None
    with pytest.raises(ValueError):be.sequence([be.usage(1,1,latency=float('nan'))],price())
    with pytest.raises(ValueError):be.calls_for([1,2,3,4],final_output=1,retrieval_output=1)
    with pytest.raises(ValueError):be.calls_for([1],final_output=513,retrieval_output=1)


def test_price_ratios_shift_break_even_instead_of_assuming_equal_billing():
    calls=[be.usage(100,50)]
    assert be.threshold(10,calls,price())['full_input_at_equality_exact']=='180'
    assert be.threshold(10,calls,price(output_price='4'))['full_input_at_equality_exact']=='260'


def test_neutral_scripted_retrieval_and_scope_are_preserved():
    before=copy.deepcopy(CASES)
    cases={c['id']:c for c in CASES}
    s=be.neutral_scenarios(cases['one_required_note'])
    assert len(s[2]['requests'])==3 and s[2]['requested_ids_scripted']==['note_a','note_a']
    assert s[2]['repeated_reference'] is True
    conflict=be.neutral_scenarios(cases['conflicting_notes'])
    assert conflict[-1]['batch_ids'] and len(conflict[-1]['requests'])==2
    unavailable=be.neutral_scenarios(cases['undelivered_note'])
    assert unavailable[1]['status']=='no_authorized_indexed_reference'
    assert 'withheld_fixture_canary' not in json.dumps(unavailable)
    budget=be.neutral_scenarios(cases['over_budget_note'])
    assert budget[1]['lookup_statuses']==['response_budget']
    assert budget[1]['coverage']['required_ids_available_for_reviewed_task'] is False
    assert CASES==before


def test_selection_does_not_read_answer_or_outcome_scores():
    policy=CONFIG['selection_policy']
    rows=[dict(case_id='large',full_input_tokens=3000,authorized_records=8,has_successful_lookup=True),
          dict(case_id='small',full_input_tokens=800,authorized_records=2,has_successful_lookup=True),
          dict(case_id='previous',full_input_tokens=5000,authorized_records=9,has_successful_lookup=True)]
    first=be.select_candidates(rows,policy,[663,670],{'previous'})
    changed=[dict(r,known_answer='do not read',model_outcome=False) for r in rows]
    assert first==be.select_candidates(changed,policy,[663,670],{'previous'})
    assert first['large_context_candidates']==['large'] and first['effective_minimum_full_input']==2048
    assert be.select_candidates(rows[1:2],policy,[663,670],set())['large_context_candidates']==[]


def test_offline_counter_identity_and_no_shell_or_metadata(monkeypatch):
    request=bench.model_request(bench.prepare(CASES[0]),'full',[])
    calls=[]
    def run(args,**kwargs):
        calls.append(args)
        assert '--count-worker' in args and 'shell' not in kwargs and kwargs['timeout']==tc.HELPER_TIMEOUT
        rows=json.loads(kwargs['input'])
        return SimpleNamespace(stdout=json.dumps({'counts':[tc.result(r,42,tensors_skipped=True) for r in rows]}).encode())
    monkeypatch.setattr(subprocess,'run',run)
    assert vocab.count([request])[0]['input_tokens']==42 and len(calls)==1
    bad=tc.result(request,42,tensors_skipped=True);bad['dll_sha256']='wrong'
    with pytest.raises(tc.TokenCountingError):vocab.validate([request],[bad])
    changed=copy.deepcopy(request);changed['think']=True
    with pytest.raises(tc.TokenCountingError):vocab.count([changed])
    assert len(calls)==1


def test_offline_worker_reuses_vocab_only_and_explicitly_denies_http(monkeypatch,capsys):
    request=bench.model_request(bench.prepare(CASES[0]),'full',[])
    monkeypatch.setattr(vocab.sys,'stdin',SimpleNamespace(buffer=io.BytesIO(json.dumps([request]).encode())))
    monkeypatch.setattr(vocab,'assets',lambda:('pinned.dll','pinned.gguf'))
    monkeypatch.setattr(tc,'verify_assets',tc.verify_assets)
    monkeypatch.setattr(vocab.httpx,'Client',vocab.httpx.Client)
    monkeypatch.setattr(vocab.httpx,'AsyncClient',vocab.httpx.AsyncClient)
    def native(rows):
        assert tc.verify_assets()==('pinned.dll','pinned.gguf')
        with pytest.raises(tc.TokenCountingError,match='HTTP prohibited'):vocab.httpx.Client()
        return [tc.result(r,42,tensors_skipped=True) for r in rows]
    monkeypatch.setattr(tc,'native_counts',native)
    vocab.worker();result=json.loads(capsys.readouterr().out)['counts'][0]
    assert result['offline_local_assets_verified'] and result['current_ollama_runtime_verified'] is False


def test_offline_report_deterministic_with_mocked_counts_and_no_private_evidence(monkeypatch,tmp_path):
    records=[]
    for name in ('one_required_note','stale_note'):
        case=next(c for c in CASES if c['id']==name);p=bench.prepare(case)
        records.append({'plan':{'selected_case':name},'calls':[{'mode':m,'request':bench.model_request(p,m,[]),
            'response':{'prompt_eval_count':100,'eval_count':20},'total_request_seconds':1} for m in ('full','v2')],
            'answers':[{'mode':m,'score':{'task_answer_correct':True}} for m in ('full','v2')]})
    monkeypatch.setattr(be,'load_live',lambda root:(records,{}))
    measure=tmp_path/'.local/context-builder-v2/final-measurements.json';measure.parent.mkdir(parents=True);measure.write_text('{}')
    config=copy.deepcopy(CONFIG)
    config.update(final_output_sensitivity=[109],retrieval_output_sensitivity=[95],full_input_grid=[512],
                  payload_input_increments=[64],cache_sensitivity=[config['cache_sensitivity'][0]])
    def counter(requests):return [tc.result(r,100,tensors_skipped=True) for r in requests]
    a=be.build_report(tmp_path,config,counter);b=be.build_report(tmp_path,config,counter)
    assert json.dumps(a,sort_keys=True)==json.dumps(b,sort_keys=True)
    assert len(a['neutral_cases'])==8 and a['historical_input_matches']==4 and a['live_calls_this_task']==0
    def wrong(requests):
        rows=counter(requests);rows[0]['request_sha256']='wrong';return rows
    with pytest.raises(ValueError,match='identity'):be.build_report(tmp_path,config,wrong)
