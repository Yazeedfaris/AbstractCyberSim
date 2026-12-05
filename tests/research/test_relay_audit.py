import copy

import pytest

from tests.research.context_experiments.relay_audit import matches_disclosed_field, verify_chain


def chain():
    return dict(evidence_id="Red_1:1:3", origin="Red_1", recipient="Red_0", decision_tick=3,
        observed_tick=1, source_receipt_tick=1,
        reports=[dict(id="m1", sender="Red_1", recipient="Coordinator", kind="report", status="delivered",
                      created_tick=1, due_tick=2, resolved_tick=2, evidence_ids=["Red_1:1:3"])],
        assignments=[dict(id="m2", sender="Coordinator", recipient="Red_0", kind="assignment", status="delivered",
                          created_tick=2, due_tick=3, resolved_tick=3, evidence_ids=["Red_1:1:3"])],
        accepted_events=[dict(type="intel_delivery", message_id="m2", origin="Red_1", recipient="Red_0",
                              evidence_ids=["Red_1:1:3"], tick=3)])


def test_complete_chain_and_recorded_projection():
    result=verify_chain(**chain())
    assert result["confirmed"] and result["coordinator_received_tick"]==2 and result["recipient_received_tick"]==3
    assert matches_disclosed_field("System info", {"Hostname":"known"}, {"Hostname":"known","OS":"hidden"})
    assert matches_disclosed_field("Interface", [{"IP Address":"fixture","Subnet":"net"}],
                                  [{"IP Address":"fixture","Subnet":"net","interface_name":"eth0"}])
    assert not matches_disclosed_field("System info", {"Hostname":"known","OS":"hidden"}, {"Hostname":"known"})
    assert not matches_disclosed_field("Interface", [{"IP Address":"other"}], [{"IP Address":"fixture"}])


@pytest.mark.parametrize('invalid',['source','receipt','report','forward','recipient','acceptance','late','origin'])
def test_incomplete_chain_cannot_be_confirmed(invalid):
    args=copy.deepcopy(chain())
    if invalid=='source':args['observed_tick']=4
    if invalid=='receipt':args['source_receipt_tick']=None
    if invalid=='report':args['reports']=[]
    if invalid=='forward':args['assignments'][0]['created_tick']=1
    if invalid=='recipient':args['assignments'][0]['recipient']='Red_2'
    if invalid=='acceptance':args['accepted_events']=[]
    if invalid=='late':args['decision_tick']=2
    if invalid=='origin':args['origin']='Red_2'
    assert not verify_chain(**args)['confirmed']
