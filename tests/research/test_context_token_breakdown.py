"""Public allocation tests with mocked token counts; no local assets required."""
import copy
import json

import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import context_token_breakdown as b
from tests.research.test_working_context_shadow import record


def counter(requests):return [tc.result(r,len(tc.render(r)),tensors_skipped=True) for r in requests]


@pytest.mark.parametrize('role',['worker','coordinator'])
def test_exact_full_request_restored_and_total_reconciles(role):
    request=record(role)['request'];original=copy.deepcopy(request)
    result=b.measure([dict(role=role,request=request)],counter)
    row=result['rows'][0]
    assert request==original and b.stages(request)[b.GROUPS[-1]]==request
    assert sum(row['allocation'].values())==row['input_tokens']
    assert sum(result['summary'][role]['percentages'].values())==pytest.approx(100)
    assert result['structural_contains_null_placeholders'] and not result['independent_marginals_additive']


def test_nested_categories_do_not_double_count_catalog_candidates_or_report_envelopes():
    assert b.category(['native','catalog','method'])=='static_public_catalog'
    assert b.category(['native','sessions',0,'owner'])=='current_observation_state'
    assert b.category(['delivered_reports',0,'payload','catalog','method'])=='static_public_catalog'
    assert b.category(['delivered_reports',0,'payload','candidates',0,'basis_evidence_ids'])=='candidates'
    assert b.category(['delivered_reports',0,'resolved_tick'])=='evidence_provenance'
    assert b.category(['beliefs','events',0,'type'])=='updates_transitions'
    assert b.category(['unknown_field'])=='remaining'


@pytest.mark.parametrize('bad',['identity','baseline'])
def test_unverified_count_or_baseline_is_rejected(bad):
    r=record()['request']
    def wrong(requests):
        rows=counter(requests)
        if bad=='identity':rows[0]['renderer']='other'
        return rows
    item=dict(role='worker',request=r)
    if bad=='baseline':item['expected_input_tokens']=1
    with pytest.raises((ValueError,tc.TokenCountingError)):b.measure([item],wrong)


def test_wire_normalization_and_fixed_data_replacement_are_not_silent(tmp_path):
    request=record()['request'];request['messages'][1]['content']=json.dumps(json.loads(request['messages'][1]['content']),indent=2)
    with pytest.raises(ValueError):b.stages(request)
    p=tmp_path/'changed.json';p.write_text('{}')
    with pytest.raises(ValueError):b.load_fixed(p)


def test_preview_and_output_guard_do_not_tokenize(monkeypatch,tmp_path,capsys):
    import sys
    monkeypatch.setattr(sys,'argv',['breakdown']);b.main()
    assert json.loads(capsys.readouterr().out)['generation_requests']==0
    monkeypatch.setattr(tc,'ROOT',tmp_path);old=tmp_path/'.local/old.json';old.parent.mkdir();old.write_text('old')
    monkeypatch.setattr(sys,'argv',['breakdown','--public-fixtures','--output',str(old)])
    with pytest.raises(SystemExit):b.main()
    assert old.read_text()=='old'
