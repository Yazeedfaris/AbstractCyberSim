"""Source-checkout-only Working shadow over the exact Full wire snapshot.

Never called by Full/observe. No HTTP, memory lookup, action, retrieval or oracle.
The candidate is diagnostic data, not a production prompt or authorized decision.
"""
import copy
import json
import time

from backend.app import token_counting as tc
from backend.app.context_accounting import as_record, from_ollama
from tests.research.context_experiments.context_archive import Scope, pack, restore, text
from tests.research.context_experiments.context_builder_v2 import ContextBuilder
from tests.research.context_experiments.working_context import latest_record_groups

VERSION='working_context_shadow_v1'


def build(record, *, tick, namespace, catalog_once=False):
    """Full is the trusted upstream visibility boundary, not arbitrary JSON auth.

    Additional prototype provenance checks may withhold already-legal Full data.
    That is a BLOCKER, never permission to drop it and report a safe optimization.
    Only research_evidence lists are eligible for deferral. A separate default-off
    flag may reuse the existing exact-public-catalog presentation for coordinators.
    """
    if type(catalog_once) is not bool:raise ValueError('Catalog shadow flag must be boolean')
    request=copy.deepcopy(record['request']);view=json.loads(request['messages'][1]['content'])
    if view!=record['input']:raise ValueError('Full wire/input mismatch')
    scope=Scope(record['actor'],record['role'],tick,namespace)
    builder=ContextBuilder(view,scope)
    unavailable=[c for c in builder.classifications() if c['class']=='prohibited']
    base=dict(version=VERSION,actor=scope.actor,role=scope.role,tick=tick,
        snapshot_id=builder.snapshot_id,full_request_sha256=tc.digest(request),
        shadow_dispatched=False,actual_input_tokens_saved=0,need_context_enabled=False,
        production_decision_changed=False,model_facing_evaluation_ready=False,unavailable=unavailable,
        catalog_once_requested=catalog_once,catalog_projection=None)
    if unavailable:
        return dict(base,status='BLOCKED',blockers=['prototype_provenance_or_shape_unverified'],
                    retained=[],deferred=[],candidate_request=None)
    archive=pack(view,scope)
    if restore(archive,scope)!=view:raise ValueError('Shadow archive reconstruction failed')
    candidate=copy.deepcopy(view);retained=[];deferred=[];paths=[]
    if scope.role=='worker':
        paths=[(view,candidate,'/research_evidence',scope.actor)]
    else:
        if scope.actor!='Coordinator':raise ValueError('Coordinator identity mismatch')
        workers=view.get('workers',[])
        if (not isinstance(workers,list) or not all(isinstance(a,str) for a in workers)
                or len(workers)!=len(set(workers))):raise ValueError('Ambiguous worker identities')
        for i,(report,other) in enumerate(zip(view.get('delivered_reports',[]),candidate.get('delivered_reports',[]),strict=True)):
            if report.get('kind')!='report' or report.get('sender') not in workers:
                raise ValueError('Unverified report sender')
            paths.append((report.get('payload',{}),other.get('payload',{}),
                          f'/delivered_reports/{i}/payload/research_evidence',report['sender']))
    # Every cited mechanical/organizational prerequisite stays inline. No target
    # relevance or safety conclusion is inferred from citation membership.
    cited=set()
    def citations(value):
        if isinstance(value,dict):
            ids=value.get('basis_evidence_ids',[])
            if not isinstance(ids,list) or not all(isinstance(x,str) for x in ids):raise ValueError('Invalid citations')
            cited.update(ids)
            for child in value.values():citations(child)
        elif isinstance(value,list):
            for child in value:citations(child)
    citations(view)
    index=[]
    for original,target,path,owner in paths:
        rows=original.get('research_evidence',[])
        if not isinstance(rows,list) or len(rows)>256:raise ValueError('Unsupported evidence collection')
        mapped={}
        for i,r in enumerate(rows):
            if (not isinstance(r,dict) or any(k not in r for k in
                ('host','origin','source','evidence_id','observed_tick','received_tick'))
                or not all(isinstance(r[k],str) and r[k] for k in ('host','origin','source','evidence_id'))
                or not r['evidence_id'].startswith(r['origin']+':')
                or any(type(r[k]) is not int for k in ('observed_tick','received_tick'))
                or not 0<=r['observed_tick']<=r['received_tick']<=tick
                or r['source'] not in ('self_observed','verified_peer_report')
                or r['source']=='self_observed' and r['origin']!=owner):
                raise ValueError('Incomplete or ambiguous evidence provenance')
            # Original records are never normalized. Grouping includes owner,
            # source and origin: peer and local observations cannot overwrite.
            pointer=path+'/'+str(i)
            mapped[pointer]=dict(id=pointer,subject=tc.digest([owner,r['host'],r['origin'],r['source']]),
                                 observed_tick=r['observed_tick'])
        selected={r['id'] for r in latest_record_groups(mapped,{r['subject'] for r in mapped.values()})}
        kept=[]
        for i,r in enumerate(rows):
            pointer=path+'/'+str(i);keep=pointer in selected or r['evidence_id'] in cited
            entry=dict(path=pointer,owner=owner,record_sha256=tc.digest(r),
                **{k:copy.deepcopy(r[k]) for k in ('host','origin','source','evidence_id','observed_tick','received_tick')},
                details='retained' if keep else 'deferred')
            (retained if keep else deferred).append(entry)
            if keep:kept.append(copy.deepcopy(r))
            else:index.append(entry)
        if 'research_evidence' in original:target['research_evidence']=kept
    # The index describes deferral; it grants neither retrieval nor ownership.
    if deferred:
        if 'working_shadow_index' in candidate:raise ValueError('Reserved shadow field collision')
        candidate['working_shadow_index']=dict(version=VERSION,snapshot_id=builder.snapshot_id,
            entries=index,retrieval_available=False)
    catalog_audit=None
    if catalog_once and scope.role=='coordinator' and not deferred:
        # Reuse the already-reviewed serializer; never intern arbitrary data.
        # Composition with deferred evidence is deliberately unsupported.
        from tests.research.context_experiments.analyze import coordinator_catalog_view
        candidate,catalog_audit=coordinator_catalog_view(candidate,scope,experimental=True)
    alternate=copy.deepcopy(request);alternate['messages'][1]['content']=text(candidate)
    # Host-side reconstruction verifies the complete candidate/archive binding.
    restore_candidate(alternate,archive,scope,deferred,request,catalog_audit=catalog_audit)
    blockers=['deferred_evidence_relevance_unproven_no_production_retrieval'] if deferred else []
    catalog_changed=bool(catalog_audit and catalog_audit['report_indices'])
    if catalog_changed:blockers.append('catalog_reference_model_comprehension_unqualified')
    return dict(base,status='BLOCKED' if blockers else 'NO_DEFERRAL',blockers=blockers,
        catalog_projection=catalog_audit,
        retained=retained,deferred=deferred,candidate_request=alternate,archive=archive,
        archive_scope=dict(actor=scope.actor,role=scope.role,tick=scope.tick,episode_id=scope.episode_id),
        unchanged_top_level_fields=sorted(k for k in view if k not in ('research_evidence','delivered_reports')),
        non_evidence_fields_unchanged=not catalog_changed,information_deleted=False,
        quality_equivalence_verified=False)


def restore_candidate(candidate,archive,scope,deferred,full_request,*,catalog_audit=None):
    original=restore(archive,scope);restored=json.loads(candidate['messages'][1]['content'])
    if catalog_audit is not None:
        from tests.research.context_experiments.analyze import restore_coordinator_catalog
        restored=restore_coordinator_catalog(restored,catalog_audit,scope)
    if deferred:
        index=restored.pop('working_shadow_index')
        if index!=dict(version=VERSION,snapshot_id=ContextBuilder(original,scope).snapshot_id,
                       entries=deferred,retrieval_available=False):raise ValueError('Shadow index binding changed')
    def parent(root,path):
        parts=path.strip('/').split('/');node=root
        for part in parts[:-1]:node=node[int(part)] if isinstance(node,list) else node[part]
        return node,parts[-1]
    # Reconstitute lists in original order, without deduplicating IDs or content.
    collections={e['path'].rsplit('/',1)[0] for e in deferred}
    for collection in collections:
        old,key=parent(original,collection);new,_=parent(restored,collection)
        for entry in deferred:
            if entry['path'].rsplit('/',1)[0]==collection:
                r=old[key][int(entry['path'].rsplit('/',1)[1])]
                if entry['record_sha256']!=tc.digest(r):raise ValueError('Deferred evidence hash mismatch')
        omitted={int(e['path'].rsplit('/',1)[1]) for e in deferred if e['path'].rsplit('/',1)[0]==collection}
        if new[key]!=[r for i,r in enumerate(old[key]) if i not in omitted]:raise ValueError('Retained evidence changed')
        new[key]=copy.deepcopy(old[key])
    if restored!=original:raise ValueError('Candidate changed non-deferred information')
    expected=copy.deepcopy(full_request);expected['messages'][1]['content']=candidate['messages'][1]['content']
    if candidate!=expected:raise ValueError('Shadow changed system/schema/generation settings')
    if json.loads(full_request['messages'][1]['content'])!=original:raise ValueError('Archive/snapshot mismatch')
    return original


def measure(shadow,full_request,counter):
    """Exact rendered counts, conditional on pinned local assets; not inference."""
    from tests.research.context_experiments.offline_vocab import validate
    requests=[copy.deepcopy(full_request),copy.deepcopy(shadow['candidate_request'])]
    counts=validate(requests,counter(copy.deepcopy(requests)))
    full,working=counts
    return dict(full=full,working=working,input_difference=full['input_tokens']-working['input_tokens'],
        both_fit_context=all(c['required_tokens']<=r['options']['num_ctx'] for c,r in zip(counts,requests,strict=True)),
        measurement='offline_pinned_renderer_not_model_usage',generation_requests_added=0,
        output_tokens=None,latency_benefit=None,actual_billed_tokens_saved=0)


def capture(record, *, tick, namespace, counter=None, catalog_once=False):
    """Diagnostics fail closed; failures never change the completed Full result."""
    started=time.monotonic()
    result=dict(version=VERSION,actor=record['actor'],role=record['role'],tick=tick,
                status='BLOCKED',blockers=[],shadow_dispatched=False,token_comparison=None,
                model_facing_evaluation_ready=False)
    try:
        result=build(record,tick=tick,namespace=namespace,catalog_once=catalog_once)
        result['token_comparison']=None
        result['full_usage']=as_record(from_ollama(record,tick=tick))
        if result['candidate_request'] is not None:
            if counter is None:
                from tests.research.context_experiments.offline_vocab import count
                counter=count
            result['token_comparison']=measure(result,record['request'],counter)
            if not result['token_comparison']['both_fit_context']:
                result['status']='BLOCKED';result['blockers'].append('shadow_context_overflow')
    except Exception as exc:
        result['status']='BLOCKED';result.setdefault('blockers',[]).append(type(exc).__name__)
    result['shadow_diagnostic_seconds']=time.monotonic()-started
    return result


def main():
    """Public source-checkout smoke, explicitly offline and generation-free."""
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count-public-offline',action='store_true')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if not args.count_public_offline:
        print(text(dict(mode='preview_only',shadow_dispatched=False,inference_authorized=False)));return
    if args.output is None:parser.error('Use a NEW ignored .local output path')
    path=args.output.resolve()
    if not path.is_relative_to((tc.ROOT/'.local').resolve()) or path.exists():
        parser.error('Use a NEW ignored .local output path')
    # Public fixtures exercise real memory materialization and delivered reports;
    # no private historical files or simulator are loaded.
    from tests.research.test_working_context_shadow import record
    report=dict(version=VERSION,mode='offline_public_pinned_vocabulary',generation_requests=0,
                production_input_tokens_saved=0,rows=[])
    for role in ('worker','coordinator'):
        report['rows'].append(capture(record(role),tick=3,namespace='public-cli'))
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2)
    print(text(dict(output=str(path),generation_requests=0,rows=[dict(role=r['role'],status=r['status'],
        blockers=r['blockers'],token_comparison=r['token_comparison']) for r in report['rows']])))


if __name__=='__main__':main()
