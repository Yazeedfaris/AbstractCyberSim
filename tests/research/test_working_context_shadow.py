"""Real memory/cognition contracts, mocked HTTP; no model or native engine."""
import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from backend.app import providers, token_counting as tc
from backend.app.context_management import ContextManager
from backend.app.knowledge import PrivateMemory
from backend.app.policies import Organization
from packages.contracts.models import ActionProposal, CognitionConfig, EpisodeConfig
from packages.contracts.research_catalog import PUBLIC_CATALOG
from tests.research.context_experiments import working_context_shadow as shadow
from tests.research.context_experiments.context_archive import Scope


def worker_view():
    memory=PrivateMemory('Red_0')
    native=dict(actor='Red_0',sessions=[],known=dict(hostname=[],ip_address=[],subnet=[]),
                scan_cache={},pending_action=None,pivot_enabled=False,catalog=copy.deepcopy(PUBLIC_CATALOG))
    for tick,value in ((1,'Recorded maintenance state: waiting for review.'),(2,'Reviewed maintenance state: approved.')):
        memory.observe(dict(tick=tick,evidence_id=f'Red_0:{tick}:0',
            data={'record_room':{'Research evidence':[dict(kind='neutral_status',value=value)]}}),native)
    view=memory.public_view({'objective':'Review attributed records'}, {'remaining_team_tokens':12000})
    view['suggested_action']={'action':'Sleep'}
    return memory,view


def coordinator_view():
    _,worker=worker_view()
    reports=[]
    for actor in ('Red_0','Red_1'):
        evidence=copy.deepcopy(worker['research_evidence'])
        for r in evidence:r.update(origin=actor,evidence_id=r['evidence_id'].replace('Red_0',actor))
        reports.append(dict(sender=actor,recipient='Coordinator',kind='report',status='delivered',
            created_tick=2,due_tick=3,resolved_tick=3,evidence_ids=[r['evidence_id'] for r in evidence],
            payload=dict(research_evidence=evidence,sessions=[dict(id=0,owner=actor)],candidates=[])))
    organization=Organization(EpisodeConfig(),['Red_0','Red_1'])
    result=organization.coordinator_view(reports,3)
    result.update(mission={'objective':'Review attributed records'},catalog=copy.deepcopy(PUBLIC_CATALOG))
    return result


def record(role='worker',view=None):
    view=copy.deepcopy(view if view is not None else worker_view()[1] if role=='worker' else coordinator_view())
    projected,_=providers.project_candidate_input(view)
    schema=ActionProposal.model_json_schema() if role=='worker' else dict(type='object',additionalProperties=False,
        properties={a:{'anyOf':[ActionProposal.model_json_schema(),{'type':'null'}]} for a in view['workers']})
    request=dict(model=tc.MODEL,think=False,stream=False,truncate=False,shift=False,
        options=dict(temperature=0,num_predict=512,num_ctx=24576),format=schema,
        messages=[dict(role='system',content=(tc.ROOT/'prompts'/f'{role}.txt').read_text(encoding='utf-8')),
                  dict(role='user',content=json.dumps(projected,ensure_ascii=False,separators=(',',':')))])
    return dict(role=role,actor='Red_0' if role=='worker' else 'Coordinator',request=request,input=projected,
                model_requested=tc.MODEL,response=dict(prompt_eval_count=10,eval_count=3))


def counter(requests):
    # Synthetic counts verify contracts; these are never reported as measured
    # Qwen token savings. Separate opt-in offline vocabulary measurements do that.
    return [tc.result(r,len(tc.render(r)),tensors_skipped=True) for r in requests]


@pytest.mark.parametrize('role',['worker','coordinator'])
def test_real_authorized_view_reconstructs_and_preserves_every_other_field(role):
    row=record(role);original=copy.deepcopy(row)
    result=shadow.capture(row,tick=3,namespace='public-fixture',counter=counter)
    assert row==original and result['status']=='BLOCKED'
    assert len(result['deferred'])==(1 if role=='worker' else 2)
    assert result['blockers']==['deferred_evidence_relevance_unproven_no_production_retrieval']
    scope=Scope(**result['archive_scope'])
    assert shadow.restore_candidate(result['candidate_request'],result['archive'],scope,result['deferred'],row['request'])==row['input']
    assert result['token_comparison']['actual_billed_tokens_saved']==0
    assert result['full_usage']['input_tokens']==10
    assert result['candidate_request']['format']==row['request']['format']


@pytest.mark.parametrize('change',['actor','native_actor','tick','undelivered','future_receipt','unknown_field','origin','missing_source'])
def test_unverifiable_snapshot_cannot_be_claimed_safe(change):
    _,view=worker_view()
    if change=='actor':view['actor']='Red_1'
    elif change=='native_actor':view['native']['actor']='Red_1'
    elif change=='tick':view['tick']=99
    elif change=='unknown_field':view['hidden_world_truth']={'secret':True}
    elif change=='undelivered':view['inbox']=[dict(recipient='Red_0',status='queued')]
    elif change=='future_receipt':view['research_evidence'][0]['received_tick']=99
    elif change=='origin':view['research_evidence'][0]['origin']='Red_1'
    else:view['research_evidence'][0].pop('source')
    row=record(view=view);calls=[]
    result=shadow.capture(row,tick=3,namespace='fixture',counter=lambda r:calls.append(r))
    assert result['status']=='BLOCKED' and result['token_comparison'] is None and not calls


def test_pins_all_candidate_citations_and_does_not_merge_conflicts_or_sessions():
    view=coordinator_view()
    first=view['delivered_reports'][0]['payload'];current=copy.deepcopy(first['research_evidence'][-1])
    current['value']='Different contemporaneous record';current['evidence_id']='Red_0:2:1'
    first['research_evidence'].append(current)
    first['candidates']=[dict(action='Sleep',basis_evidence_ids=['Red_0:1:0'])]
    row=record('coordinator',view);result=shadow.capture(row,tick=3,namespace='fixture',counter=counter)
    paths={e['path'] for e in result['retained']}
    assert all(f'/delivered_reports/0/payload/research_evidence/{i}' in paths for i in (0,1,2))
    candidate=json.loads(result['candidate_request']['messages'][1]['content'])
    for before,after in zip(view['delivered_reports'],candidate['delivered_reports'],strict=True):
        assert before['payload']['sessions']==after['payload']['sessions']
        assert before['resolved_tick']==after['resolved_tick']
    assert candidate['delivered_reports'][0]['payload']['research_evidence'][-1]==current


@pytest.mark.parametrize('fault',['counter','identity','overflow','mutating_counter'])
def test_measurement_errors_fail_closed_without_changing_full(fault):
    row=record();before=copy.deepcopy(row)
    def bad(requests):
        if fault=='counter':raise RuntimeError('Unavailable pinned assets')
        if fault=='mutating_counter':requests[0]['messages'][0]['content']='mutated'
        rows=counter(requests)
        if fault=='identity':rows[0]['renderer']='unverified'
        if fault=='overflow':rows=[tc.result(r,30000,tensors_skipped=True) for r in requests]
        return rows
    result=shadow.capture(row,tick=3,namespace='fixture',counter=bad)
    assert row==before and result['status']=='BLOCKED'
    if fault!='overflow':assert result['token_comparison'] is None
    else:assert 'shadow_context_overflow' in result['blockers']


@pytest.mark.parametrize('role',['worker','coordinator'])
@pytest.mark.parametrize('behavior',['valid','repair','timeout','unknown','invalid','cancel'])
def test_cognition_full_and_shadow_identical_wire_admission_usage_and_decisions(tmp_path,monkeypatch,role,behavior):
    results=[]
    for mode in ('full','working_shadow'):
        folder=tmp_path/mode;folder.mkdir();posted=[];wire_bytes=[]
        original=httpx.AsyncClient
        def respond(request):
            wire_bytes.append(bytes(request.content))
            posted.append(json.loads(request.content))
            if behavior=='timeout':raise httpx.ReadTimeout('mock')
            if behavior=='cancel':raise asyncio.CancelledError()
            content='{"action":"Sleep"}' if role=='worker' else '{"Red_0":null}'
            if behavior=='invalid' or behavior=='repair' and len(posted)==1:content='invalid'
            reply=dict(message=dict(content=content),prompt_eval_count=23,eval_count=4)
            if behavior=='unknown':reply.pop('eval_count')
            return httpx.Response(200,json=reply)
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(respond),**kw))
        async def count(requests):return counter(requests)
        monkeypatch.setattr(providers,'count_requests',count)
        c=providers.Cognition(CognitionConfig(provider='ollama',model=tc.MODEL,ollama_num_ctx=24576),
            folder/'provider-transcripts.jsonl',context_manager=ContextManager(mode,shadow_counter=counter))
        c.context_tick=3
        view=worker_view()[1] if role=='worker' else coordinator_view();before=copy.deepcopy(view)
        try:
            answer=asyncio.run(c.worker('Red_0',view,{'action':'Sleep'}) if role=='worker' else c.coordinator(view,{}))
        except (Exception,asyncio.CancelledError) as exc:answer=type(exc).__name__
        monkeypatch.setattr(httpx,'AsyncClient',original)
        transcripts=[json.loads(line) for line in c.path.read_text().splitlines()]
        for t in transcripts:t.pop('latency_seconds')
        assert view==before
        if mode=='working_shadow':
            audits=[json.loads(line) for line in (folder/'working-shadow.jsonl').read_text().splitlines()]
            assert len(audits)==len(posted)
            assert all(a['shadow_dispatched'] is False for a in audits)
        else:assert not (folder/'working-shadow.jsonl').exists()
        results.append((wire_bytes,posted,answer,c.summary(),transcripts))
    assert results[0]==results[1]


def test_shadow_is_opt_in_diagnostics_only_and_artifact_failure_cannot_mask_result(tmp_path,monkeypatch):
    monkeypatch.delenv('ABSTRACTCYBERSIM_CONTEXT_MODE',raising=False)
    assert ContextManager.from_environment() is None
    monkeypatch.setenv('ABSTRACTCYBERSIM_CONTEXT_MODE','working_shadow')
    assert ContextManager.from_environment().mode=='working_shadow'
    def forbidden(*a,**kw):pytest.fail('Full/observe imported shadow')
    monkeypatch.setattr(shadow,'capture',forbidden)
    row=record();before=copy.deepcopy(row)
    ContextManager('full').record(row,tmp_path/'full.jsonl',tick=3)
    ContextManager('observe').record(row,tmp_path/'observe.jsonl',tick=3)
    assert row==before
    m=ContextManager('working_shadow')
    with pytest.warns(RuntimeWarning):m.record(row,tmp_path/'absent'/'metrics.jsonl',tick=3)
    assert m.last_error=='FileNotFoundError' and row==before


def test_reconstruction_rejects_non_evidence_and_cross_snapshot_tampering():
    row=record();result=shadow.build(row,tick=3,namespace='fixture');candidate=copy.deepcopy(result['candidate_request'])
    packet=json.loads(candidate['messages'][1]['content']);packet['native']['sessions']=[dict(id=7,owner='Red_1')]
    candidate['messages'][1]['content']=json.dumps(packet)
    with pytest.raises(ValueError):shadow.restore_candidate(candidate,result['archive'],Scope(**result['archive_scope']),result['deferred'],row['request'])
    with pytest.raises(ValueError):shadow.restore_candidate(result['candidate_request'],result['archive'],Scope('Red_0','worker',4,'fixture'),result['deferred'],row['request'])


def test_delivered_peer_record_is_not_self_observation_or_session_transfer():
    view=worker_view()[1];peer=copy.deepcopy(view['research_evidence'][0])
    peer.update(source='verified_peer_report',origin='Red_1',evidence_id='Red_1:1:0',received_tick=3)
    view['research_evidence'].append(peer)
    view['native']['sessions']=[dict(id=0,owner='Red_0')]
    message=dict(sender='Red_1',recipient='Red_0',kind='intel',status='delivered',created_tick=2,due_tick=3,
        resolved_tick=3,evidence_ids=['Red_1:1:0'],payload=dict(sessions=[dict(id=0,owner='Red_1')]))
    view['inbox']=[message];row=record(view=view)
    result=shadow.build(row,tick=3,namespace='fixture')
    candidate=json.loads(result['candidate_request']['messages'][1]['content'])
    assert peer in candidate['research_evidence'] and candidate['inbox']==[message]
    assert candidate['native']['sessions']==[dict(id=0,owner='Red_0')]
    view['inbox']=[]
    blocked=shadow.capture(record(view=view),tick=3,namespace='fixture',counter=counter)
    assert blocked['status']=='BLOCKED' and blocked['candidate_request'] is None and blocked['unavailable']


def test_source_checkout_adapter_missing_writes_blocker_and_keeps_full(monkeypatch,tmp_path):
    import builtins
    original=builtins.__import__
    def missing(name,*args,**kwargs):
        if name=='tests.research.context_experiments.working_context_shadow':raise ImportError('source checkout required')
        return original(name,*args,**kwargs)
    monkeypatch.setattr(builtins,'__import__',missing)
    row=record();before=copy.deepcopy(row)
    ContextManager('working_shadow').record(row,tmp_path/'metrics.jsonl',tick=3)
    receipt=json.loads((tmp_path/'working-shadow.jsonl').read_text())
    assert row==before and receipt['status']=='BLOCKED' and receipt['blockers']==['shadow_adapter_unavailable','ImportError']


def test_public_cli_is_preview_by_default_and_preserves_existing_outputs(monkeypatch,tmp_path,capsys):
    import sys
    monkeypatch.setattr(sys,'argv',['shadow'])
    monkeypatch.setattr(shadow,'capture',lambda *a,**kw:pytest.fail('Preview performed measurement'))
    shadow.main();assert json.loads(capsys.readouterr().out)['inference_authorized'] is False
    target=tmp_path/'.local/old.json';target.parent.mkdir();target.write_text('old')
    monkeypatch.setattr(tc,'ROOT',tmp_path)
    monkeypatch.setattr(sys,'argv',['shadow','--count-public-offline','--output',str(target)])
    with pytest.raises(SystemExit):shadow.main()
    assert target.read_text()=='old'


@pytest.mark.parametrize('tamper',['hash','index','namespace'])
def test_deferred_manifest_and_snapshot_are_bound(tamper):
    row=record();r=shadow.build(row,tick=3,namespace='fixture')
    candidate=copy.deepcopy(r['candidate_request']);entries=copy.deepcopy(r['deferred']);scope=Scope(**r['archive_scope'])
    if tamper=='namespace':scope=Scope('Red_0','worker',3,'other-run')
    else:
        packet=json.loads(candidate['messages'][1]['content'])
        if tamper=='hash':
            entries[0]['record_sha256']='0'*64;packet['working_shadow_index']['entries']=entries
        else:packet['working_shadow_index']['snapshot_id']='0'*64
        candidate['messages'][1]['content']=json.dumps(packet)
    with pytest.raises(ValueError):shadow.restore_candidate(candidate,r['archive'],scope,entries,row['request'])


@pytest.mark.parametrize('gate',['bytes','budget','counter'])
def test_shadow_cannot_bypass_existing_pre_dispatch_gates(tmp_path,monkeypatch,gate):
    def forbidden(*a,**kw):pytest.fail('Rejected provider call reached HTTP/shadow')
    monkeypatch.setattr(httpx,'AsyncClient',forbidden);monkeypatch.setattr(shadow,'capture',forbidden)
    async def fail(requests):raise tc.TokenCountingError('Mock unavailable')
    monkeypatch.setattr(providers,'count_requests',fail)
    c=providers.Cognition(CognitionConfig(provider='ollama',model=tc.MODEL,
        ollama_num_ctx=24576 if gate=='counter' else None,max_context_bytes=4000 if gate=='bytes' else 128000,
        max_team_tokens=1000 if gate=='budget' else 40000),tmp_path/'transcripts.jsonl',
        context_manager=ContextManager('working_shadow'))
    view=worker_view()[1]
    if gate=='bytes':view['history']=[dict(note='public bound test '*500)]
    with pytest.raises((providers.ContextExceeded,providers.BudgetExceeded)):
        asyncio.run(c.worker('Red_0',view,{'action':'Sleep'}))
    assert c.calls==0 and not (tmp_path/'working-shadow.jsonl').exists()


def catalog_view():
    view=coordinator_view()
    for report in view['delivered_reports']:
        report['payload']['research_evidence']=report['payload']['research_evidence'][-1:]
        report['payload']['catalog']=copy.deepcopy(PUBLIC_CATALOG)
    return view


@pytest.mark.parametrize('source',['self_observed','verified_peer_report'])
def test_catalog_shadow_reuses_existing_serializer_without_merging_report_identity(source):
    from tests.research.context_experiments import analyze
    view=catalog_view()
    # The coordinator's peer provenance is intentionally not invented. The
    # unsupported peer variant must fail closed, not be repaired for savings.
    if source=='verified_peer_report':view['delivered_reports'][0]['payload']['research_evidence'][0]['source']=source
    row=record('coordinator',view);before=copy.deepcopy(row)
    r=shadow.capture(row,tick=3,namespace='fixture',counter=counter,catalog_once=True)
    assert row==before and r['status']=='BLOCKED' and not r['model_facing_evaluation_ready']
    if source=='verified_peer_report':
        assert r['candidate_request'] is None and r['unavailable'];return
    scope=Scope(**r['archive_scope'])
    expected,manifest=analyze.coordinator_catalog_view(row['input'],scope,experimental=True)
    actual=json.loads(r['candidate_request']['messages'][1]['content'])
    assert actual==expected and r['catalog_projection']==manifest
    assert shadow.restore_candidate(r['candidate_request'],r['archive'],scope,r['deferred'],row['request'],catalog_audit=r['catalog_projection'])==row['input']
    assert r['blockers']==['catalog_reference_model_comprehension_unqualified']
    for original,new in zip(row['input']['delivered_reports'],actual['delivered_reports'],strict=True):
        assert original['payload']['research_evidence']==new['payload']['research_evidence']
        assert original['payload']['sessions']==new['payload']['sessions']
        assert {k:v for k,v in original.items() if k!='payload'}=={k:v for k,v in new.items() if k!='payload'}


@pytest.mark.parametrize('change',['none','different_top','different_report','deferred','worker'])
def test_catalog_option_is_default_off_and_never_compacts_distinct_or_deferred_records(change):
    view=catalog_view();role='coordinator'
    if change=='different_top':view['catalog']={'distinct':True}
    elif change=='different_report':view['delivered_reports'][0]['payload']['catalog']={'distinct':True}
    elif change=='deferred':
        view=coordinator_view()
        for report in view['delivered_reports']:report['payload']['catalog']=copy.deepcopy(PUBLIC_CATALOG)
    elif change=='worker':view=worker_view()[1];role='worker'
    row=record(role,view)
    baseline=shadow.build(row,tick=3,namespace='fixture')
    assert baseline['catalog_projection'] is None and not baseline['catalog_once_requested']
    variant=shadow.build(row,tick=3,namespace='fixture',catalog_once=True)
    if change in ('different_top','deferred','worker'):
        assert variant['candidate_request']==baseline['candidate_request']
    elif change=='different_report':
        assert variant['catalog_projection']['report_indices']==[1]
        actual=json.loads(variant['candidate_request']['messages'][1]['content'])
        assert actual['delivered_reports'][0]['payload']['catalog']=={'distinct':True}
    else:assert variant['catalog_projection']['report_indices']==[0,1]


def test_catalog_flag_is_strict_and_cannot_change_full_or_observe(monkeypatch):
    monkeypatch.setenv('ABSTRACTCYBERSIM_SHADOW_CATALOG_ONCE','1')
    monkeypatch.delenv('ABSTRACTCYBERSIM_CONTEXT_MODE',raising=False)
    assert ContextManager.from_environment() is None
    monkeypatch.setenv('ABSTRACTCYBERSIM_CONTEXT_MODE','observe')
    assert not ContextManager.from_environment().shadow_catalog_once
    monkeypatch.setenv('ABSTRACTCYBERSIM_CONTEXT_MODE','working_shadow')
    assert ContextManager.from_environment().shadow_catalog_once
    monkeypatch.setenv('ABSTRACTCYBERSIM_SHADOW_CATALOG_ONCE','yes')
    with pytest.raises(ValueError):ContextManager.from_environment()
    with pytest.raises(ValueError):ContextManager('full',shadow_catalog_once=True)


def test_catalog_flag_in_real_cognition_changes_only_diagnostic_candidate(tmp_path,monkeypatch):
    results=[]
    for mode,enabled in (('full',False),('working_shadow',False),('working_shadow',True)):
        folder=tmp_path/f'{mode}-{enabled}';folder.mkdir();posted=[];original=httpx.AsyncClient
        def respond(request):
            posted.append(bytes(request.content))
            return httpx.Response(200,json=dict(message=dict(content='{"Red_0":null}'),prompt_eval_count=20,eval_count=3))
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(respond),**kw))
        async def count(requests):return counter(requests)
        monkeypatch.setattr(providers,'count_requests',count)
        c=providers.Cognition(CognitionConfig(provider='ollama',model=tc.MODEL,ollama_num_ctx=24576),folder/'transcript.jsonl',
            context_manager=ContextManager(mode,shadow_counter=counter,shadow_catalog_once=enabled))
        c.context_tick=3
        answer=asyncio.run(c.coordinator(catalog_view(),{}))
        monkeypatch.setattr(httpx,'AsyncClient',original)
        transcript=json.loads(c.path.read_text());transcript.pop('latency_seconds')
        results.append((posted,answer,c.summary(),transcript))
        if enabled:
            audit=json.loads((folder/'working-shadow.jsonl').read_text())
            assert audit['catalog_projection']['report_indices']==[0,1]
            assert audit['shadow_dispatched'] is False
    assert results[0]==results[1]==results[2]
