"""Read-only, ordered token allocation over existing authorized Full requests.

Not a serializer, context selector, provider or agent tool. No generation calls.
The null-skeleton allocation is conditional and signed, not intrinsic field cost.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path

from backend.app import token_counting as tc
from tests.research.context_experiments.context_archive import _at, text

VERSION='context_token_breakdown_v1'
GROUPS=('organization_guidance','static_public_catalog','current_observation_state','beliefs_history',
        'updates_transitions','evidence_provenance','candidates','remaining')


def category(path):
    root=path[0]
    if root=='catalog' or path[:2]==['native','catalog']:return 'static_public_catalog'
    if root=='eligible_candidates':return 'candidates'
    if root in ('mission','budget','coordination','suggested_action','format_repair'):return 'organization_guidance'
    if root in ('actor','role','tick','workers','native','local_state'):return 'current_observation_state'
    if root=='beliefs':return 'updates_transitions' if path[1:2]==['events'] else 'beliefs_history'
    if root in ('history','belief_epoch','completed_action_keys'):return 'updates_transitions'
    if root in ('hosts','reported_hosts','research_evidence','inbox'):return 'evidence_provenance'
    if root=='delivered_reports':
        if path[2:3]!=['payload']:return 'evidence_provenance'
        field=path[3] if len(path)>3 else None
        return {'catalog':'static_public_catalog','candidates':'candidates','recent_actions':'updates_transitions',
                'research_evidence':'evidence_provenance','sessions':'current_observation_state',
                'known':'current_observation_state','access_resources':'current_observation_state',
                'possessed_tokens':'current_observation_state','beliefs':'beliefs_history',
                'evidence_ids':'evidence_provenance'}.get(field,'remaining')
    return 'remaining'


def stages(request):
    tc.render(request);view=json.loads(request['messages'][1]['content'])
    if type(view) is not dict or text(view)!=request['messages'][1]['content']:
        raise ValueError('Expected original compact object; no reordering or wire normalization')
    leaves=[]
    def skeleton(value,path):
        if type(value) is dict:return {k:skeleton(v,path+[k]) for k,v in value.items()}
        if type(value) is list:return [skeleton(v,path+[i]) for i,v in enumerate(value)]
        leaves.append((path,copy.deepcopy(value),category(path)));return None
    state=skeleton(view,[])
    def wire(content,system=None):
        r=copy.deepcopy(request);r['messages'][1]['content']=content
        if system is not None:r['messages'][0]['content']=system
        return r
    variants={'template':wire('',system=''),'system':wire(''),'structural':wire(text(state))}
    for group in GROUPS:
        for path,value,owner in leaves:
            if owner==group:_at(state,path[:-1])[path[-1]]=copy.deepcopy(value)
        variants[group]=wire(text(state))
    if variants[GROUPS[-1]]!=request:raise ValueError('Allocation did not recover exact Full request')
    # Independent ablation marginals are diagnostic only and are NOT additive.
    for group in GROUPS:
        masked=copy.deepcopy(view)
        for path,_,owner in leaves:
            if owner==group:_at(masked,path[:-1])[path[-1]]=None
        variants['without_'+group]=wire(text(masked))
        # Whole-subtree removal is a separate cost diagnostic including keys.
        # It is never an authorized presentation or a dispatch candidate.
        missing=object()
        def prune(value,path):
            if type(value) is dict:
                children={k:prune(v,path+[k]) for k,v in value.items()}
                kept={k:v for k,v in children.items() if v is not missing}
                return missing if path and children and not kept else kept
            if type(value) is list:
                children=[prune(v,path+[i]) for i,v in enumerate(value)]
                kept=[v for v in children if v is not missing]
                return missing if path and children and not kept else kept
            return missing if category(path)==group else copy.deepcopy(value)
        variants['prune_'+group]=wire(text(prune(view,[])))
    return variants


def load_fixed(path):
    from tests.research.context_experiments.final_context_efficiency import BASELINE_SHA256
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=BASELINE_SHA256:raise ValueError('Fixed baseline fingerprint differs')
    return json.loads(raw)['items']


def measure(items,counter):
    from tests.research.context_experiments.offline_vocab import validate
    if not 1<=len(items)<=44:raise ValueError('Bounded audit supports at most 44 snapshots')
    prepared=[];unique={}
    for item in items:
        variants=stages(item['request']);prepared.append((item,variants))
        for request in variants.values():unique[tc.digest(request)]=request
    requests=list(unique.values());counts=[]
    for start in range(0,len(requests),tc.MAX_BATCH):
        batch=requests[start:start+tc.MAX_BATCH];counts.extend(validate(batch,counter(copy.deepcopy(batch))))
    measured={tc.digest(r):c['input_tokens'] for r,c in zip(requests,counts,strict=True)};rows=[]
    for item,variants in prepared:
        n={k:measured[tc.digest(r)] for k,r in variants.items()};full=n[GROUPS[-1]]
        if item.get('expected_input_tokens',full)!=full:raise ValueError('Historical Full baseline differs')
        allocation={'template':n['template'],'system_instructions':n['system']-n['template'],
                    'structural_null_skeleton':n['structural']-n['system']}
        previous=n['structural']
        for group in GROUPS:allocation[group]=n[group]-previous;previous=n[group]
        assert sum(allocation.values())==full
        rows.append(dict(role=item['role'],input_tokens=full,allocation=allocation,
            independent_marginals={g:full-n['without_'+g] for g in GROUPS},
            whole_subtree_marginals={g:full-n['prune_'+g] for g in GROUPS},request_sha256=tc.digest(item['request'])))
    summary={}
    for role in ('worker','coordinator'):
        selected=[r for r in rows if r['role']==role]
        if not selected:continue
        total=sum(r['input_tokens'] for r in selected)
        allocation={k:sum(r['allocation'][k] for r in selected) for k in selected[0]['allocation']}
        assert sum(allocation.values())==total
        summary[role]=dict(requests=len(selected),full_input_tokens=total,allocation=allocation,
            percentages={k:100*v/total for k,v in allocation.items()},
            independent_marginals={g:sum(r['independent_marginals'][g] for r in selected) for g in GROUPS},
            whole_subtree_marginals={g:sum(r['whole_subtree_marginals'][g] for r in selected) for g in GROUPS})
    return dict(version=VERSION,summary=summary,rows=rows,method='ordered_null_skeleton_leaf_allocation_v1',
        allocation_order=['template','system_instructions','structural_null_skeleton',*GROUPS],
        independent_marginals_additive=False,structural_contains_null_placeholders=True,
        schema_prompt_tokens=0,production_requests_changed=False,generation_requests=0)


def main():
    parser=argparse.ArgumentParser(description=__doc__);group=parser.add_mutually_exclusive_group()
    group.add_argument('--baseline',type=Path);group.add_argument('--public-fixtures',action='store_true')
    parser.add_argument('--output',type=Path);args=parser.parse_args()
    if not args.baseline and not args.public_fixtures:
        print(text(dict(mode='preview_only',generation_requests=0)));return
    if args.output is None:parser.error('Use a NEW ignored .local output')
    output=args.output.resolve()
    if not output.is_relative_to((tc.ROOT/'.local').resolve()) or output.exists():parser.error('Use a NEW ignored .local output')
    if args.baseline:items=load_fixed(args.baseline)
    else:
        from tests.research.test_working_context_shadow import record
        items=[dict(role=role,request=record(role)['request']) for role in ('worker','coordinator')]
    from tests.research.context_experiments.offline_vocab import count
    result=measure(items,count);output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2)
    print(text(dict(output=str(output),summary=result['summary'],generation_requests=0)))


if __name__=='__main__':main()
