import copy
import json

import pytest

from tests.research.context_experiments.context_archive import Scope, ArchiveError
from tests.research.context_experiments.context_builder_v2 import AccessDenied
from tests.research.context_experiments.information_quality import audit_context, leaves, pointer, relay_classification


def fixture():
    scope = Scope("Red_0", "worker", 6, "neutral-fixture")
    records = [dict(evidence_id=f"Red_0:{i}:note", origin="Red_0", source="self_observed",
                    observed_tick=i, received_tick=i, host="exhibit", field="condition",
                    value="dry" if i == 1 else "damp", stale=i==1, conflict=True,
                    contradicts=None if i==1 else "Red_0:1:note") for i in (1, 2, 3)]
    return scope, dict(actor="Red_0", tick=6, research_evidence=records, inbox=[], history=[])


def test_storage_initial_retrieval_and_authorized_coverage_are_distinct():
    scope, view = fixture()
    previous = copy.deepcopy(view)
    report = audit_context(view, scope)
    assert view == previous and not report['storage_implies_information_equivalence']
    c=report['coverage']
    assert c['stored_reversible_archive']['field_slots'] == c['full']['field_slots']
    assert c['initial_semantic_defaults']['evidence_record_occurrences_complete'] == 0
    assert c['initial_plus_authorized_archive']['evidence_record_occurrences_complete'] == 3
    assert c['scenario_1']['evidence_record_occurrences_complete'] == 1
    assert c['scenario_2']['evidence_record_occurrences_complete'] == 2
    assert c['scenario_2']['conflict_or_contradiction_records_complete'] == 2
    assert c['scenario_2']['explicitly_stale_records_complete'] == 1
    assert sum(report['field_partition'].values()) == c['full']['field_slots_total']
    assert report['questions'][-1]['representations']['scenario_2']['record_complete'] is False


def test_withheld_not_counted_as_retrievable_or_model_visible():
    scope, view = fixture()
    view['research_evidence'].append(dict(view['research_evidence'][0], source='verified_peer_report',
                                         origin='Red_1', evidence_id='Red_1:1:note'))
    report=audit_context(view,scope)
    assert report['withheld_sections']==1 and report['field_partition']['withheld']>0
    assert report['coverage']['stored_reversible_archive']['evidence_record_occurrences_complete']==4
    assert report['coverage']['initial_plus_authorized_archive']['evidence_record_occurrences_complete']==3
    assert 'dry' not in json.dumps(report) and 'damp' not in json.dumps(report)


def test_default_projection_does_not_fake_semantic_field_loss():
    scope, view=fixture()
    view['eligible_candidates']=[dict(action='Sleep', session=0, target=None, source_host=None, rationale='')]
    report=audit_context(view,scope)
    assert report['coverage']['initial_semantic_defaults']['field_slots'] > report['coverage']['initial_wire']['field_slots']


def test_filtered_message_indices_preserve_original_identity():
    scope, view=fixture()
    message=dict(id='m1', sender='Red_1', recipient='Red_0', kind='claim', status='delivered',
                 created_tick=1,due_tick=2,resolved_tick=2,evidence_ids=[],payload={'label':'neutral'})
    view['inbox']=[dict(message,id='missing',status='pending',resolved_tick=None),message]
    r=audit_context(view,scope)
    assert r['withheld_sections']==1
    assert r['field_partition'].get('unmapped_or_unrepresented',0)==0


def test_ambiguous_unescaped_prototype_paths_do_not_imply_access():
    scope, view=fixture()
    view['hosts']={'a/b':{'label':'one'}, 'a':{'b':{'label':'other'}}}
    r=audit_context(view,scope)
    assert '/hosts/a/b' in r['ambiguous_source_paths']
    assert r['field_partition']['unmapped_or_unrepresented']>0


def test_role_and_actor_mismatch_reject():
    scope, view=fixture()
    with pytest.raises((AccessDenied, ArchiveError)):
        audit_context(view,Scope('Red_1','worker',6,'neutral-fixture'))


def test_leaf_identity_preserves_false_vs_zero_and_escaped_paths():
    assert leaves({'x':False}) != leaves({'x':0})
    assert pointer(('a/b','~x',0)) == '/a~1b/~0x/0'


@pytest.mark.parametrize('proof,expected', [
    (None,'unavailable_information'),
    ({'fully_confirmed':True,'checks':[{'confirmed':True}]},'fully_supported_forwarding_chain'),
    ({'record_timing_valid':True,'checks':[{'confirmed':True}]},'supported_delivery_authorization_unresolved'),
    ({'record_timing_valid':False,'checks':[{'confirmed':False,'reason':'source_time_unverified'}]},'ambiguous_timing'),
    ({'record_timing_valid':True,'checks':[{'confirmed':False,'reason':'source_observation_missing'}]},'missing_provenance'),
])
def test_relay_categories_do_not_grant_access(proof,expected):
    assert relay_classification(proof)==expected


def test_deterministic_reports_and_insufficient_source_metadata():
    scope,view=fixture()
    del view['research_evidence'][0]['received_tick']
    del view['research_evidence'][0]['stale']
    a=audit_context(view,scope)
    assert json.dumps(a,sort_keys=True)==json.dumps(audit_context(view,scope),sort_keys=True)
    assert a['original_record_metadata']['missing_receipt_time']==1
    assert a['original_record_metadata']['staleness_flag_unavailable']==1
