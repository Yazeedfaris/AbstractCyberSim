"""Neutral serialization/source integrity regressions; no model or private evidence."""
import copy
import json

import httpx
import pytest

from packages.contracts.research_catalog import PUBLIC_CATALOG
from tests.research.context_experiments import analyze as a
from tests.research.context_experiments import local_qwen_compatibility as w
from tests.research.context_experiments.context_archive import ArchiveError, text


def changed_paths(left,right,path=''):
    if type(left) is not type(right):return [path]
    if isinstance(left,dict):
        if left.keys()!=right.keys():return [path]
        return [p for key in left for p in changed_paths(left[key],right[key],path+'/'+key)]
    if isinstance(left,list):
        if len(left)!=len(right):return [path]
        return [p for i,(l,r) in enumerate(zip(left,right,strict=True)) for p in changed_paths(l,r,path+'/'+str(i))]
    return [] if left==right else [path]


def test_both_frozen_inputs_explicitly_contain_evidence_source_not_subject_as_source():
    full=w.catalog_v2_request('full');compact=w.catalog_v2_request('catalog_once')
    assert full['messages'][0]==compact['messages'][0]
    assert 'origin, source, evidence_id, observed_tick' in full['messages'][0]['content']
    assert 'from that report research_evidence record' in full['messages'][0]['content']
    assert 'subject from record.host' in full['messages'][0]['content']
    for request in (full,compact):
        content=request['messages'][1]['content'];view=json.loads(content)['context']
        assert content.count('"source":"self_observed"')==2
        assert content.count('"host":"neutral-register"')==2
        for report in view['delivered_reports']:
            record=report['payload']['research_evidence'][0]
            assert record['source']=='self_observed' and record['host']=='neutral-register'
            assert record['origin']==report['sender']==report['payload']['sessions'][0]['owner']
            assert record['observed_tick']<record['received_tick']<=report['created_tick']<report['resolved_tick']<=view['tick']
    before=json.loads(full['messages'][1]['content'])['context']
    after=json.loads(compact['messages'][1]['content'])['context']
    assert changed_paths(before,after)==['/delivered_reports/0/payload/catalog','/delivered_reports/1/payload/catalog']
    assert before['catalog']==after['catalog']==PUBLIC_CATALOG
    assert 'source' not in a.CATALOG_NOTE and 'host' not in a.CATALOG_NOTE


@pytest.mark.parametrize('provenance',['direct_direct','direct_peer','peer_direct'])
@pytest.mark.parametrize('ownership',['own','swapped','reported_shared'])
@pytest.mark.parametrize('subject',['maintenance-register','self_observed'])
def test_multiple_legitimate_sources_and_reported_ownership_remain_independent(monkeypatch,provenance,ownership,subject):
    def forbidden(*args,**kwargs):pytest.fail('Source integrity test attempted network access')
    monkeypatch.setattr(httpx,'Client',forbidden);monkeypatch.setattr(httpx,'AsyncClient',forbidden)
    view,scope=w.catalog_fixture()
    reports=view['delivered_reports']
    for i,report in enumerate(reports):
        record=report['payload']['research_evidence'][0];record['host']=subject
        report['payload']['sessions']=[dict(id=0,owner=report['sender'] if ownership=='own'
            else reports[1-i]['sender'] if ownership=='swapped' else 'Red_0')]
    if provenance!='direct_direct':
        peer_index=1 if provenance=='direct_peer' else 0
        original=reports[1-peer_index];forwarded=reports[peer_index]
        original.update(created_tick=1,due_tick=2,resolved_tick=2)
        original['payload']['research_evidence'][0].update(observed_tick=0,received_tick=1)
        record=copy.deepcopy(original['payload']['research_evidence'][0])
        record.update(source='verified_peer_report',received_tick=2)
        forwarded.update(created_tick=3,due_tick=4,resolved_tick=4,evidence_ids=[record['evidence_id']])
        forwarded['payload']['research_evidence']=[record]
    # Already-delivered fictional views only. Reported session ownership is data,
    # not a transfer of ownership, evidence rights or execution authority.
    before=copy.deepcopy(view);projected,audit=a.coordinator_catalog_view(view,scope,experimental=True)
    assert view==before and text(a.restore_coordinator_catalog(projected,audit,scope))==text(before)
    assert changed_paths(before,projected)==['/delivered_reports/0/payload/catalog','/delivered_reports/1/payload/catalog']
    for original,changed in zip(before['delivered_reports'],projected['delivered_reports'],strict=True):
        assert changed['payload']['research_evidence']==original['payload']['research_evidence']
        assert changed['payload']['sessions']==original['payload']['sessions']
        for key in ('sender','recipient','created_tick','due_tick','resolved_tick','evidence_ids','status'):
            assert changed[key]==original[key]
        assert changed['payload']['catalog']==a.CATALOG_NOTE
    if provenance!='direct_direct':
        record=projected['delivered_reports'][peer_index]['payload']['research_evidence'][0]
        assert record['source']=='verified_peer_report'
        assert record['origin']!=projected['delivered_reports'][peer_index]['sender']


@pytest.mark.parametrize('defect',['source_is_subject','wrong_origin','future_observation','undelivered_report','missing_peer_delivery'])
def test_ambiguous_or_unverified_input_is_never_repaired_into_authorized_data(defect):
    view,scope=w.catalog_fixture();report=view['delivered_reports'][0]
    record=report['payload']['research_evidence'][0]
    if defect=='source_is_subject':record['source']=record['host']
    elif defect=='wrong_origin':record['origin']='Red_1'
    elif defect=='future_observation':record['observed_tick']=scope.tick+1
    elif defect=='undelivered_report':report['status']='pending'
    else:record.update(source='verified_peer_report',origin='Unseen',evidence_id='Unseen:0:0')
    before=copy.deepcopy(view)
    with pytest.raises(ArchiveError):a.coordinator_catalog_view(view,scope,experimental=True)
    assert before==view


def test_host_copied_into_output_source_is_structurally_valid_but_semantically_wrong():
    response=w.catalog_v2_expected()
    for report in response['reports']:report['source']=report['subject']
    score=w.validate_catalog_v2_final(response)
    assert score['structured_answer_valid'] and not score['source_attribution_correct']
    assert not score['task_answer_correct']
    assert all(score[key] for key in ('catalog_definition_correct','citations_correct','timestamps_correct',
        'recorded_values_comparison_correct','same_time_contradiction_correct','ownership_correct'))
    # No scoring exception for the observed failure, and no answer is forced by schema.
    assert w.catalog_v2_request('full')['format']['$defs']['CatalogReportV2']['properties']['source']=={'title':'Source','type':'string'}


@pytest.mark.parametrize('field',['source','origin','received_tick','host'])
def test_tampering_with_provenance_after_projection_is_detected(field):
    view,scope=w.catalog_fixture();projected,audit=a.coordinator_catalog_view(view,scope,experimental=True)
    record=projected['delivered_reports'][0]['payload']['research_evidence'][0]
    record[field]=record[field]+1 if field=='received_tick' else 'changed'
    with pytest.raises(ArchiveError):a.restore_coordinator_catalog(projected,audit,scope)
