"""Public fixtures and mocked vocabulary only. No model or native execution."""
import copy
import json
from dataclasses import replace

import httpx
import pytest

from backend.app import token_counting as tc
from packages.contracts.research_catalog import PUBLIC_CATALOG
from tests.research.context_experiments import analyze as a
from tests.research.context_experiments.context_archive import Scope,ArchiveError,text


def fixture():
    row=a.public_coordinator_fixture()[0]
    return row,json.loads(row['request']['messages'][1]['content']),Scope('Coordinator','coordinator',2,'fixture')


def counter(requests):
    return [dict(tc.result(r,len(tc.render(r))),tensors_skipped=True) for r in requests]


def test_default_is_identical_and_experiment_changes_only_matching_catalog_values():
    _,view,scope=fixture();before=copy.deepcopy(view)
    default,audit=a.coordinator_catalog_view(view,scope)
    assert text(default)==text(before) and audit['status']=='full_default'
    assert text(a.restore_coordinator_catalog(default,audit,scope))==text(before)
    projected,audit=a.coordinator_catalog_view(view,scope,experimental=True)
    assert audit['report_indices']==[0,1] and audit['fallback_reports']==[]
    assert audit['status']=='catalog_once' and view==before
    assert projected['catalog']==PUBLIC_CATALOG
    for i,report in enumerate(projected['delivered_reports']):
        assert report['payload']['catalog']==a.CATALOG_NOTE
        assert 'top-level catalog' in report['payload']['catalog']['public_definitions']
        unchanged=copy.deepcopy(report);unchanged['payload']['catalog']=before['delivered_reports'][i]['payload']['catalog']
        assert unchanged==before['delivered_reports'][i]
    assert text(a.restore_coordinator_catalog(projected,audit,scope))==text(before)


def test_conflicting_evidence_times_and_same_numbered_sessions_remain_separate():
    _,view,scope=fixture()
    for i,report in enumerate(view['delivered_reports']):
        actor=report['sender']
        report['payload']['sessions']=[dict(id=0,owner=actor,controller=True,hostname=f'neutral-{i}')]
        report['payload']['research_evidence']=[dict(evidence_id=actor+':0:0',origin=actor,source='self_observed',
            observed_tick=0,received_tick=0,host='neutral-record',value='open' if i==0 else 'closed')]
    before=copy.deepcopy(view);projected,audit=a.coordinator_catalog_view(view,scope,experimental=True)
    restored=a.restore_coordinator_catalog(projected,audit,scope)
    assert view==before==restored
    for original,changed in zip(view['delivered_reports'],projected['delivered_reports'],strict=True):
        assert changed['payload']['sessions']==original['payload']['sessions']
        assert changed['payload']['research_evidence']==original['payload']['research_evidence']
        assert changed['sender']==original['sender'] and changed['evidence_ids']==original['evidence_ids']
        assert changed['created_tick']==original['created_tick'] and changed['resolved_tick']==original['resolved_tick']
    assert projected['delivered_reports'][0]['payload']['research_evidence']!=projected['delivered_reports'][1]['payload']['research_evidence']


@pytest.mark.parametrize('change',['root','report','missing_report_catalog'])
def test_unknown_or_distinct_catalog_falls_back_without_omission(change):
    _,view,scope=fixture()
    if change=='root':view['catalog']['version']='unverified'
    elif change=='report':view['delivered_reports'][1]['payload']['catalog']['uncertainty']='distinct retained observation'
    else:view['delivered_reports'][1]['payload'].pop('catalog')
    before=copy.deepcopy(view);projected,audit=a.coordinator_catalog_view(view,scope,experimental=True)
    assert a.restore_coordinator_catalog(projected,audit,scope)==before==view
    if change=='root':assert projected==view and audit['status']=='full_fallback_unverified_public_catalog'
    else:
        assert audit['report_indices']==[0] and audit['fallback_reports']==[1]
        assert projected['delivered_reports'][1]==before['delivered_reports'][1]


@pytest.mark.parametrize('change',['worker','wrong_tick','pending','recipient','sender','future','missing_time','unknown_provenance','invalid_report'])
def test_unverified_identity_delivery_or_private_provenance_fails_closed(change):
    _,view,scope=fixture()
    if change=='worker':view['role']='worker'
    elif change=='wrong_tick':scope=replace(scope,tick=3)
    elif change=='pending':view['delivered_reports'][0]['status']='pending'
    elif change=='recipient':view['delivered_reports'][0]['recipient']='Red_1'
    elif change=='sender':view['delivered_reports'][0]['sender']='unknown'
    elif change=='future':view['delivered_reports'][0]['resolved_tick']=3
    elif change=='missing_time':view['delivered_reports'][0].pop('created_tick')
    elif change=='invalid_report':view['delivered_reports'][0]=None
    else:view['hidden_world_truth']={'not_visible':'must not be authorized'}
    before=copy.deepcopy(view)
    with pytest.raises(ArchiveError):a.coordinator_catalog_view(view,scope,experimental=True)
    assert view==before


@pytest.mark.parametrize('change',['view','scope','index','duplicate_index','version'])
def test_projection_manifest_is_scope_bound_and_reconstruction_failures_are_explicit(change):
    _,view,scope=fixture();projected,audit=a.coordinator_catalog_view(view,scope,experimental=True)
    if change=='view':projected['delivered_reports'][0]['payload']['sessions']=[{'id':99}]
    elif change=='scope':scope=replace(scope,tick=3)
    elif change=='index':audit['report_indices']=[9]
    elif change=='duplicate_index':audit['report_indices']=[0,0]
    else:audit['version']='unknown'
    with pytest.raises(ArchiveError):a.restore_coordinator_catalog(projected,audit,scope)


def test_complete_envelopes_are_counted_without_prompt_schema_or_generation_changes(monkeypatch):
    rows=a.public_coordinator_fixture();original=copy.deepcopy(rows)
    def denied(*args,**kwargs):pytest.fail('Offline catalog sizing attempted HTTP')
    monkeypatch.setattr(httpx,'Client',denied);monkeypatch.setattr(httpx,'AsyncClient',denied)
    captured=[]
    def collect(requests):captured.extend(copy.deepcopy(requests));return counter(requests)
    report=a.measure_coordinator_catalog(rows,collect)
    assert rows==original and len(captured)==2
    assert captured[0]==original[0]['request']
    for key in ('model','options','format','think','truncate','shift','stream'):
        assert captured[0][key]==captured[1][key]
    assert captured[0]['messages'][0]==captured[1]['messages'][0]
    assert report['full_input_sum']>report['projected_input_sum']
    assert report['actual_pipeline_savings']==report['live_calls']==0
    assert not report['production_wiring'] and not report['model_quality_qualified']
    assert report['output_tokens'] is report['latency_seconds'] is None
    assert report==a.measure_coordinator_catalog(rows,counter)


@pytest.mark.parametrize('defect',['missing_count','wrong_identity','wrong_actual'])
def test_counter_and_historical_alignment_fail_closed(defect):
    rows=a.public_coordinator_fixture()
    if defect=='wrong_actual':rows[0]['actual']=999999
    def bad(requests):
        counts=counter(requests)
        if defect=='missing_count':return counts[:-1]
        if defect=='wrong_identity':counts[0]['gguf_sha256']='wrong'
        return counts
    with pytest.raises((ValueError,tc.TokenCountingError)):a.measure_coordinator_catalog(rows,bad)


def test_over_budget_is_explicit_without_truncation_or_context_increase():
    rows=a.public_coordinator_fixture();before=copy.deepcopy(rows)
    def oversized(requests):
        return [dict(tc.result(r,24576),tensors_skipped=True) for r in requests]
    report=a.measure_coordinator_catalog(rows,oversized)
    assert not report['configured_capacity_satisfied']
    assert not report['rows'][0]['projected_fits_configured_context']
    assert rows==before and report['live_calls']==0


def test_cli_is_offline_opt_in_and_public_fixture_needs_no_private_files(tmp_path,monkeypatch,capsys):
    from pathlib import Path
    from tests.research.context_experiments import offline_vocab
    rows=a.public_coordinator_fixture()
    monkeypatch.setattr(a,'ROOT',tmp_path)
    monkeypatch.setattr(a,'public_coordinator_fixture',lambda:copy.deepcopy(rows))
    def forbidden(*args,**kwargs):pytest.fail('Preview invoked counting or HTTP')
    monkeypatch.setattr(offline_vocab,'count',forbidden)
    monkeypatch.setattr('sys.argv',['analyze','--experimental-coordinator-catalog','--public-coordinator-fixture'])
    a.main();assert json.loads(capsys.readouterr().out)['model_calls']==0
    monkeypatch.setattr('sys.argv',['analyze','--public-coordinator-fixture'])
    with pytest.raises(SystemExit):a.main()
    monkeypatch.setattr(offline_vocab,'count',counter)
    output=tmp_path/'.local/new.json'
    monkeypatch.setattr('sys.argv',['analyze','--count-offline','--experimental-coordinator-catalog',
        '--public-coordinator-fixture','--output',str(output)])
    a.main();report=json.loads(output.read_text())
    assert report['version']==a.CATALOG_ONCE and report['live_calls']==0
    with pytest.raises(FileExistsError):a.main()
