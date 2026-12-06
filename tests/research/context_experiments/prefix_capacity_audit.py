"""Read-only prefix/capacity audit. No model context, generation, cache changes.

Token IDs are captured from the existing fingerprint-checked native_counts call
in a disposable offline-only child; no new native ABI entry point is introduced.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys

from backend.app import token_counting as tc
from tests.research.context_experiments import context_token_breakdown as breakdown
from tests.research.context_experiments.context_archive import text

VERSION='prefix_capacity_audit_v1'
MODULE='tests.research.context_experiments.prefix_capacity_audit'
CAPACITIES=(4096,8192,10240,12288,24576)
MAX_PREFIX_BYTES=2*1024*1024  # Bound reversible token-ID output, not just input.


class TokenizeTap:
    """Delegate the original function, including its audited argtypes/restype."""
    def __init__(self,fn,captured):
        object.__setattr__(self,'fn',fn);object.__setattr__(self,'captured',captured)
    def __getattr__(self,name):return getattr(self.fn,name)
    def __setattr__(self,name,value):setattr(self.fn,name,value)
    def __call__(self,*args):
        n=self.fn(*args)
        if args[3] is not None and n>0:self.captured.append([int(args[3][i]) for i in range(n)])
        return n


class LibraryTap:
    def __init__(self,library,captured):
        self.library=library;self.tokenize=TokenizeTap(library.llama_tokenize,captured)
    def __getattr__(self,name):return self.tokenize if name=='llama_tokenize' else getattr(self.library,name)


def validate_tokens(requests,data):
    from tests.research.context_experiments.offline_vocab import validate
    counts=validate(requests,data['counts']);tokens=data['tokens']
    if len(tokens)!=len(requests):raise ValueError('Missing native token sequences')
    for row,ids in zip(counts,tokens,strict=True):
        if len(ids)!=row['input_tokens'] or any(type(t) is not int or not 0<=t<248320 for t in ids):
            raise ValueError('Unverified native token sequence')
    return data


def token_worker():
    import httpx
    from tests.research.context_experiments import offline_vocab
    def denied(*a,**kw):raise tc.TokenCountingError('HTTP prohibited in offline prefix audit')
    httpx.Client=denied;httpx.AsyncClient=denied
    raw=sys.stdin.buffer.read(MAX_PREFIX_BYTES+1)
    if len(raw)>MAX_PREFIX_BYTES:raise ValueError('Oversized prefix input')
    requests=json.loads(raw)
    if not isinstance(requests,list) or not 1<=len(requests)<=tc.MAX_BATCH:raise ValueError('Invalid prefix batch')
    captured=[];original=tc.C.CDLL
    tc.verify_assets=offline_vocab.assets
    tc.C.CDLL=lambda *a,**kw:LibraryTap(original(*a,**kw),captured)
    try:counts=tc.native_counts(requests)
    finally:tc.C.CDLL=original
    data=validate_tokens(requests,dict(counts=counts,tokens=captured))
    sys.stdout.write(json.dumps(data))


def native_token_ids(requests):
    if not 1<=len(requests)<=tc.MAX_BATCH:raise ValueError('Bounded prefix batch required')
    for r in requests:tc.render(r)
    payload=json.dumps(requests,ensure_ascii=False).encode()
    if len(payload)>MAX_PREFIX_BYTES:raise ValueError('Oversized prefix payload')
    process=subprocess.run([sys.executable,'-B','-m',MODULE,'--token-worker'],input=payload,cwd=tc.ROOT,
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=tc.HELPER_TIMEOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    if len(process.stdout)>tc.MAX_PAYLOAD:raise ValueError('Oversized prefix result')
    return validate_tokens(requests,json.loads(process.stdout))


def leading_tokens(left,right):
    for i,(a,b) in enumerate(zip(left,right)):
        if a!=b:return i
    return min(len(left),len(right))


def first_text_change(left,right):
    """Text attribution is labelled separately from exact token divergence."""
    if left['messages'][0]['content']!=right['messages'][0]['content']:
        return dict(section='system_instructions',catalog_after_change=None,root_order_changed=None)
    a,b=[r['messages'][1]['content'] for r in (left,right)];n=leading_tokens(a,b)
    if a==b:return dict(section='identical_user_text',catalog_after_change=False,root_order_changed=False)
    view=json.loads(b);spans=[];catalog=[]
    def walk(value,path,start):
        size=len(text(value));spans.append((path,start,start+size))
        if isinstance(value,dict):
            pos=start+1
            for k,v in value.items():
                pos+=len(text(k))+1
                if k=='catalog':catalog.append(pos)
                walk(v,path+[k],pos);pos+=len(text(v))+1
        elif isinstance(value,list):
            pos=start+1
            for i,v in enumerate(value):walk(v,path+[i],pos);pos+=len(text(v))+1
    if text(view)!=b:return dict(section='UNKNOWN_NONCANONICAL_TEXT',catalog_after_change=None,root_order_changed=None)
    walk(view,[],0);containing=[p for p,s,e in spans if s<=n<e]
    deepest=max(containing,key=len,default=[])
    section=breakdown.category(deepest) if deepest else 'JSON_KEY_OR_BOUNDARY'
    root=deepest[0] if deepest else None
    # Expose semantic categories/known root names only, never private path keys.
    if root not in ('actor','role','tick','native','mission','budget','beliefs','history','delivered_reports',
                    'hosts','inbox','reported_hosts','local_state','eligible_candidates','coordination',
                    'research_evidence','suggested_action','completed_action_keys','catalog','workers','belief_epoch'):
        root='OTHER_OR_BOUNDARY'
    return dict(section=section,root_field=root,catalog_after_change=any(pos>n for pos in catalog),
        root_order_changed=list(json.loads(a))!=list(view),
        attribution='first_text_divergence; exact token-to-byte boundary UNKNOWN')


def prefix_report(items,tokenizer=native_token_ids):
    data=tokenizer([r['request'] for r in items]);validate_tokens([r['request'] for r in items],data)
    groups={}
    for i,item in enumerate(items):
        request=item['request'];view=json.loads(request['messages'][1]['content'])
        actor='Coordinator' if item['role']=='coordinator' else view['actor']
        label=item['label'].split('/');match=re.search(r'(?:frame|request)-(\d+)',label[-1])
        if len(label)!=3 or not match:raise ValueError('Unknown source ordering; no guessed pairs')
        if data['counts'][i]['input_tokens']!=item['expected_input_tokens']:raise ValueError('Baseline/prefix count mismatch')
        config={k:v for k,v in request.items() if k!='messages'}
        key=(tuple(label[:2]),actor,item['role'],tc.digest(config))
        groups.setdefault(key,[]).append((int(match[1]),i))
    pairs=[]
    for key,group in groups.items():
        ordered=sorted(group)
        if len({n for n,_ in ordered})!=len(ordered):raise ValueError('Ambiguous source order')
        for (_,a),(_,b) in zip(ordered,ordered[1:]):
            left,right=data['tokens'][a],data['tokens'][b];common=leading_tokens(left,right)
            pairs.append(dict(role=key[2],source=items[b]['source'],previous_input_tokens=len(left),
                input_tokens=len(right),common_prefix_tokens=common,prefix_percent=100*common/len(right),
                first_nonshared_token_position_1_based=None if left==right else common+1,
                shorter_input_ended=common==min(len(left),len(right)),
                text_change=first_text_change(items[a]['request'],items[b]['request'])))
    summary={}
    for role in ('worker','coordinator'):
        rows=[p for p in pairs if p['role']==role]
        if not rows:continue
        total=sum(p['input_tokens'] for p in rows);shared=sum(p['common_prefix_tokens'] for p in rows);ratio=100*shared/total
        values=[p['common_prefix_tokens'] for p in rows]
        summary[role]=dict(eligible_pairs=len(rows),later_input_tokens=total,common_prefix_tokens=shared,
            weighted_percent=ratio,min_prefix=min(values),median_prefix=statistics.median(values),max_prefix=max(values),
            min_percent=min(p['prefix_percent'] for p in rows),max_percent=max(p['prefix_percent'] for p in rows),
            earliest_nonshared_token=min((p['first_nonshared_token_position_1_based'] for p in rows if p['first_nonshared_token_position_1_based'] is not None),default=None),
            catalogs_after_first_text_change=sum(p['text_change'].get('catalog_after_change') is True for p in rows),
            root_order_changed=sum(p['text_change'].get('root_order_changed') is True for p in rows),
            opportunity='substantial' if ratio>=50 else 'modest' if ratio>=10 else 'negligible')
    return dict(version=VERSION,summary=summary,pairs=pairs,model_generations=0,token_ids_persisted=False,
        actual_cache_hits=None,cached_input_tokens=None,latency_savings=None,prompt_token_consumption_reduced=False,
        policy='same episode, actor, role, model/config; logical consecutive requests, not verified cache-slot continuity')


def capacity(input_tokens,context):
    if type(input_tokens) is not int or input_tokens<0 or context not in CAPACITIES:raise ValueError('Unsupported capacity input')
    required=input_tokens+512+1024
    return dict(input_tokens=input_tokens,output_reservation=512,safety_reservation=1024,required_tokens=required,
        compared_capacity=context,headroom=context-required,
        status='PASS_CALCULATED_ONLY' if required<=context else 'BLOCKED_OVERFLOW',
        configured_request_changed=False,live_readiness='NOT_CHECKED',
        capacity_profile='existing_pinned_24576' if context==24576 else 'candidate_arithmetic_only_unqualified')


def main():
    if sys.argv[1:]==['--token-worker']:token_worker();return
    parser=argparse.ArgumentParser(description=__doc__);g=parser.add_mutually_exclusive_group()
    g.add_argument('--baseline',type=Path);g.add_argument('--request-file',type=Path)
    g.add_argument('--input-tokens',type=int,help='Arithmetic only; supplied count is not verified')
    parser.add_argument('--capacity',type=int,choices=CAPACITIES,default=24576);parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.baseline is None and args.request_file is None and args.input_tokens is None:
        print(text(dict(mode='preview_only',generation_requests=0)));return
    if args.input_tokens is not None:
        result=capacity(args.input_tokens,args.capacity);result['token_count_origin']='supplied_not_recounted'
        print(text(result));return
    if args.request_file:
        from tests.research.context_experiments.offline_vocab import count
        try:
            if args.request_file.stat().st_size>tc.MAX_PAYLOAD:raise ValueError('Oversized request file')
            request=json.loads(args.request_file.read_text(encoding='utf-8'))
            request=request.get('request',request)
            result=capacity(count([request])[0]['input_tokens'],args.capacity)
        except Exception as exc:result=dict(status='BLOCKED',error_type=type(exc).__name__,generation_requests=0)
        print(text(result));return
    if args.output is None:parser.error('Use a NEW ignored .local output path')
    output=args.output.resolve()
    if not output.is_relative_to((tc.ROOT/'.local').resolve()) or output.exists():parser.error('Use a NEW ignored .local output path')
    result=prefix_report(breakdown.load_fixed(args.baseline));output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2)
    print(text(dict(output=str(output),summary=result['summary'],model_generations=0,actual_cache_hits=None)))


if __name__=='__main__':main()
