"""Offline token-only break-even and frozen neutral-case sizing. No generation."""
import argparse
import copy
from decimal import Decimal
from fractions import Fraction
import hashlib
import itertools
import json
from pathlib import Path

from backend.app import token_counting as tc
from tests.research.context_experiments.cost_accounting import Pricing, quote, tokens
from tests.research.context_experiments import neutral_quality_benchmark as bench

VERSION='neutral_break_even_v1'
LIVE_RUNS=('2f3aedec2d6649e2ae71bcea3dc65a31','69e923530e1b4f84b7f6770b1536209d')


def weight(call,pricing):
    """Exact numerator before dividing by the configured price token-unit."""
    q=quote(pricing,input_tokens=call.get('input_tokens'),output_tokens=call.get('output_tokens'),
            cached_input_tokens=call.get('cached_input_tokens',0))
    if not q['complete']:return None
    cached=call.get('cached_input_tokens',0)
    return ((call['input_tokens']-cached)*Fraction(pricing.input_price)
        +cached*Fraction(pricing.cached_input_price or 0)+call['output_tokens']*Fraction(pricing.output_price))


def sequence(calls,pricing):
    weights=[weight(c,pricing) for c in calls]
    known_cost=sum((w for w in weights if w is not None),Fraction())/pricing.per_tokens
    latency=[c.get('latency_seconds') for c in calls]
    if any(t is not None and (type(t) not in (int,float) or not 0<=t<float('inf')) for t in latency):
        raise ValueError('Invalid latency')
    inputs=[tokens(c.get('input_tokens'),optional=True) for c in calls]
    outputs=[tokens(c.get('output_tokens'),optional=True) for c in calls]
    complete=all(w is not None for w in weights)
    return {'requests':len(calls),'known_input_tokens':sum(i or 0 for i in inputs),'known_output_tokens':sum(o or 0 for o in outputs),
        'total_tokens':sum(inputs)+sum(outputs) if all(n is not None for n in inputs+outputs) else None,
        'missing_usage_calls':sum(w is None for w in weights),
        'unknown_usage_reservations_not_priced':sum(tokens(c.get('unknown_usage_reservation',0)) for c in calls),
        'total_cost_exact':str(known_cost) if complete else None,
        'total_cost_decimal':str(Decimal(known_cost.numerator)/Decimal(known_cost.denominator)) if complete else None,
        'peak_input_tokens':max((n for n in inputs if n is not None),default=None),
        'latency_seconds':sum(latency) if all(t is not None for t in latency) else None,
        'known_latency_component':sum(t or 0 for t in latency),'currency':pricing.currency,
        'safety_reservations_billed':False}


def threshold(full_output,v2_calls,pricing,*,full_cached_input=0):
    """Exact fixed-sequence break-even. Variable F must satisfy F>=fixed cache C."""
    tokens(full_output,optional=True);tokens(full_cached_input,optional=True)
    weights=[weight(call,pricing) for call in v2_calls]
    if full_output is None or full_cached_input is None or any(w is None for w in weights):
        return {'status':'unknown','reason':'Usage/cache/output unavailable'}
    if full_cached_input and pricing.cached_input_price is None:
        return {'status':'unknown','reason':'No supplied cache rate'}
    pi,po,pc=Fraction(pricing.input_price),Fraction(pricing.output_price),Fraction(pricing.cached_input_price or 0)
    v=sum(weights,Fraction())
    fixed=full_output*po+full_cached_input*(pc-pi)
    if pi==0:
        return {'status':'constant_full_cost','relation': 'equal' if fixed==v else 'full_cheaper' if fixed<v else 'v2_cheaper'}
    t=(v-fixed)/pi
    ceiling=-(-t.numerator//t.denominator)
    return {'status':'known','full_input_at_equality_exact':str(t),'domain_minimum_full_input':full_cached_input,
        'integer_equality_in_domain':t.numerator if t.denominator==1 and t>=full_cached_input else None,
        'minimum_full_input_for_v2_not_more_expensive':max(full_cached_input,ceiling),
        'minimum_full_input_for_v2_strictly_cheaper':max(full_cached_input,t.numerator//t.denominator+1),
        'assumption':'Fixed V2 call sequence, Full output, cache counts and supplied pricing; not a quality guarantee'}


def usage(inp,out,*,cached=0,latency=None,request_sha=None):
    return {'input_tokens':inp,'output_tokens':out,'cached_input_tokens':cached,'latency_seconds':latency,'request_sha256':request_sha}


def calls_for(inputs,*,final_output,retrieval_output,cached=0):
    if not 1<=len(inputs)<=3:raise ValueError('Only zero/one/two retrieval rounds')
    for value in (final_output,retrieval_output):
        if tokens(value)>512:raise ValueError('Output beyond frozen bound')
    return [usage(tokens(n),final_output if i==len(inputs)-1 else retrieval_output,cached=cached) for i,n in enumerate(inputs)]


def neutral_scenarios(case):
    """Deterministic first-index requests, never golden/optimal reference choice."""
    p=bench.prepare(case);index=p['model_initial']['evidence_index']
    result=[]
    for rounds in (0,1,2):
        history=[];requests=[bench.model_request(p,'v2',[])];statuses=[];ids=[]
        if rounds and not index:
            result.append({'rounds':rounds,'status':'no_authorized_indexed_reference','requests':[]});continue
        for i in range(rounds):
            ref=index[min(i,len(index)-1)]['id']
            control={'type':'NeedContext','snapshot_id':p['snapshot_id'],'evidence_ids':[ref]}
            response=bench.lookup(p,control,reader=case['reader'],role=case['role'],rounds_used=i)
            history.append({'request':control,'result':response});statuses.append(response['status']);ids.append(ref)
            requests.append(bench.model_request(p,'v2',history))
        visible=bench.presentation(p,retrieved=[h['result'] for h in history])
        result.append({'rounds':rounds,'status':'projectable','requests':requests,'requested_ids_scripted':ids,
            'lookup_statuses':statuses,'visible_record_ids':sorted(visible),'repeated_reference':len(set(ids))!=len(ids),
            'coverage':{'required_ids_available_for_reviewed_task':set(case['rubric']['required_ids'])<=set(visible),
                'missing_required_ids':sorted(set(case['rubric']['required_ids'])-set(visible)),
                'expected_insufficient_from_rubric':case['rubric']['expected']['status']=='insufficient',
                'actual_model_correctness':None},'scripted_not_model_behavior':True})
    if len(index)>1:
        control={'type':'NeedContext','snapshot_id':p['snapshot_id'],'evidence_ids':[e['id'] for e in index[:2]]}
        response=bench.lookup(p,control,reader=case['reader'],role=case['role'],rounds_used=0)
        result.append({'rounds':1,'batch_ids':True,'status':'projectable','requests':[bench.model_request(p,'v2',[]),
            bench.model_request(p,'v2',[{'request':control,'result':response}])],
            'requested_ids_scripted':control['evidence_ids'],'lookup_statuses':[response['status']],
            'scripted_not_model_behavior':True,'coverage':{'actual_model_correctness':None}})
    return result


def select_candidates(rows,policy,observed_full_sizes,previous_ids):
    minimum=max(policy['minimum_full_input_tokens'],policy['minimum_multiple_of_observed_full']*max(observed_full_sizes))
    candidates=[];fallback=[];decisions=[]
    for row in rows:
        unseen=row['case_id'] not in previous_ids
        lookup=row['authorized_records']>0 and row['has_successful_lookup']
        within=row['full_input_tokens']+512+1024<=24576
        reasons=[]
        if not unseen:reasons.append('previously_live_case')
        if row['full_input_tokens']<minimum:reasons.append('not_substantially_larger')
        if row['authorized_records']<policy['minimum_authorized_records']:reasons.append('insufficient_records_for_large_selective_context')
        if not lookup:reasons.append('no_successful_authorized_lookup')
        if not within:reasons.append('outside_frozen_capacity')
        if not reasons:candidates.append(row['case_id'])
        if unseen and lookup and within:fallback.append(row)
        decisions.append({'case_id':row['case_id'],'eligible_large_context':not reasons,'reasons':reasons})
    fallback.sort(key=lambda r:(-r['full_input_tokens'],r['case_id']))
    return {'effective_minimum_full_input':minimum,'large_context_candidates':candidates,'decisions':decisions,
        'untouched_quality_diagnostic_fallback':fallback[0]['case_id'] if fallback else None,
        'fallback_is_not_a_large_context_or_savings_qualification':True}


def load_live(root):
    records=[];references={}
    expected=json.loads((root/'.local/neutral-v3-stale-note-calibration/verification.json').read_text())
    other=json.loads((root/'.local/neutral-v3-one-pair-calibration/verification.json').read_text())
    pins={**expected['evidence_sha256'],**other['evidence_sha256']}
    for path,h in pins.items():
        if hashlib.sha256((root/path).read_bytes()).hexdigest()!=h:raise ValueError('Live evidence changed')
        references[path]=h
    for run in LIVE_RUNS:
        path=root/'.local/neutral-quality-paired'/run/'result.json'
        data=json.loads(path.read_text())
        if data['plan']['version']!='neutral_quality_interface_v3':raise ValueError('Mixed interface condition')
        for p,h in data['plan']['source_sha256'].items():
            if hashlib.sha256((root/p).read_bytes()).hexdigest()!=h:raise ValueError('Frozen V3 changed')
        records.append(data)
    return records,references


def build_report(root,config,counter):
    if config['version']!=VERSION:raise ValueError('Wrong assumptions version')
    fixture=json.loads(bench.FIXTURE.read_text(encoding='utf-8'))
    if len(fixture['cases'])!=8 or bench.REVIEW_VERSION!='neutral_quality_interface_v3':raise ValueError('Frozen cohort changed')
    live,pins=load_live(root)
    historical=[];requests={};expected_counts={}
    for run in live:
        for call in run['calls']:
            h=tc.digest(call['request']);requests[h]=call['request'];expected_counts[h]=call['response']['prompt_eval_count']
    plans=[]
    for case in fixture['cases']:
        p=bench.prepare(case);full=bench.model_request(p,'full',[]);requests[tc.digest(full)]=full
        scenarios=neutral_scenarios(case)
        for s in scenarios:
            for request in s['requests']:requests[tc.digest(request)]=request
        plans.append((case,p,full,scenarios))
    rows=list(requests.values());counts=[]
    for offset in range(0,len(rows),tc.MAX_BATCH):counts.extend(counter(rows[offset:offset+tc.MAX_BATCH]))
    if len(counts)!=len(rows):raise ValueError('Incomplete count coverage')
    by_hash={}
    for request,c in zip(rows,counts,strict=True):
        n=c.get('input_tokens')
        if type(n) is not int or n<0 or any(c.get(k)!=v for k,v in tc.result(request,n).items()) or c.get('tensors_skipped') is not True:
            raise ValueError('Model/request/count identity mismatch')
        by_hash[tc.digest(request)]=n
    if any(by_hash[h]!=n for h,n in expected_counts.items()):raise ValueError('Historical prompt count mismatch')
    pricing=[Pricing.from_config(p) for p in config['pricing_scenarios']]
    base=pricing[0]
    for run in live:
        arms={}
        for mode in ('full','v2'):
            calls=[usage(c['response']['prompt_eval_count'],c['response']['eval_count'],latency=c['total_request_seconds'],
                         request_sha=tc.digest(c['request'])) for c in run['calls'] if c['mode']==mode]
            arms[mode]=sequence(calls,base)
            arms[mode]['complete_answer_correct']=next(a['score']['task_answer_correct'] for a in run['answers'] if a['mode']==mode)
        v2=[usage(c['response']['prompt_eval_count'],c['response']['eval_count']) for c in run['calls'] if c['mode']=='v2']
        full=next(c for c in run['calls'] if c['mode']=='full')
        historical.append({'case_id':run['plan']['selected_case'],'arms':arms,
            'fixed_sequence_break_even':threshold(full['response']['eval_count'],v2,base),
            'point_not_quality_equivalence':True})
    projections=[];selection_rows=[]
    for case,p,full,scenarios in plans:
        full_input=by_hash[tc.digest(full)]
        projected=[]
        for s in scenarios:
            info={k:v for k,v in s.items() if k!='requests'}
            if s['status']!='projectable':projected.append(info);continue
            inputs=[by_hash[tc.digest(r)] for r in s['requests']]
            info['input_per_request']=inputs;info['request_sha256']=[tc.digest(r) for r in s['requests']]
            info['peak_context_input_plus_reservations']=max(inputs)+512+1024
            info['cost_sensitivity']=[]
            for final,ret,price in itertools.product(config['final_output_sensitivity'],config['retrieval_output_sensitivity'],pricing):
                full_calls=[usage(full_input,final)];v2=calls_for(inputs,final_output=final,retrieval_output=ret)
                info['cost_sensitivity'].append({'final_output_assumed':final,'retrieval_output_assumed':ret,'pricing':price.label,
                    'full':sequence(full_calls,price),'v2':sequence(v2,price),'break_even':threshold(final,v2,price),
                    'v2_cheaper':sum(weight(c,price) for c in v2)<weight(full_calls[0],price),
                    'quality_measured':False})
            projected.append(info)
        lookup=any('available' in s.get('lookup_statuses',[]) for s in scenarios)
        selection_rows.append({'case_id':case['id'],'full_input_tokens':full_input,'authorized_records':len(p['authorized_records']),
                               'has_successful_lookup':lookup})
        projections.append({'case_id':case['id'],'full_input_tokens':full_input,'full_request_sha256':tc.digest(full),
            'initial_input_tokens':by_hash[tc.digest(bench.model_request(p,'v2',[]))],
            'authorized_records':len(p['authorized_records']),'scenarios':projected})
    grid=[]
    for rounds,increment,final,ret,price,cache in itertools.product(range(3),config['payload_input_increments'],
            config['final_output_sensitivity'],config['retrieval_output_sensitivity'],pricing,config['cache_sensitivity']):
        if cache['full_cached_input'] and price.cached_input_price is None:continue
        inputs=[config['compact_input_anchor']+i*increment for i in range(rounds+1)]
        calls=calls_for(inputs,final_output=final,retrieval_output=ret,cached=cache['v2_cached_per_request'])
        grid.append({'rounds':rounds,'input_increment_assumed':increment,'final_output_assumed':final,'retrieval_output_assumed':ret,
            'pricing':price.label,'cache_assumption':cache,'v2':sequence(calls,price),
            'break_even':threshold(final,calls,price,full_cached_input=cache['full_cached_input']),
            'full_size_sensitivity':[{'input':n,'full':sequence([usage(n,final,cached=cache['full_cached_input'])],price)} for n in config['full_input_grid']],
            'synthetic_scalar_model_not_padded_fixture':True})
    observed=[c['response']['prompt_eval_count'] for r in live for c in r['calls'] if c['mode']=='full']
    previous={r['plan']['selected_case'] for r in live}
    return {'version':VERSION,'interface':bench.REVIEW_VERSION,'live_calls_this_task':0,'config':config,
        'historical_actual':historical,'historical_input_matches':len(expected_counts),'historical_input_cases':len(expected_counts),
        'evidence_sha256':pins,'neutral_cases':projections,
        'selection':select_candidates(selection_rows,config['selection_policy'],observed,previous),
        'selection_inputs_without_answer_scores':selection_rows,'scalar_sensitivity':grid,
        'counter_scope':{'renderer':tc.RENDERER,'model':tc.MODEL,'model_digest':tc.MODEL_DIGEST,'manifest_sha256':tc.MANIFEST_DIGEST,
            'gguf_sha256':tc.GGUF_DIGEST,'dll_sha256':tc.DLL_DIGEST,'current_ollama_runtime_verified':False,
            'no_http':True,'vocabulary_only':True},
        'prior_context_measurement_sha256':hashlib.sha256((root/'.local/context-builder-v2/final-measurements.json').read_bytes()).hexdigest(),
        'quality_guardrail':'Cost saving without correct evidence-grounded answers is not qualified; projections are not model outcomes'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();target=args.output.resolve()
    if not target.is_relative_to((tc.ROOT/'.local').resolve()) or target.exists():raise ValueError('Select a NEW ignored .local output')
    config=json.loads(args.config.read_text(encoding='utf-8'))
    from tests.research.context_experiments.offline_vocab import count
    report=build_report(tc.ROOT,config,count)
    report['implementation_sha256']={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in ('break_even.py','offline_vocab.py')}
    report['config_sha256']=hashlib.sha256(args.config.read_bytes()).hexdigest()
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('x',encoding='utf-8') as f:json.dump(report,f,sort_keys=True,ensure_ascii=False,indent=2)
    print(json.dumps({'output':str(target),'matches':report['historical_input_matches'],'cases':len(report['neutral_cases']),'selection':report['selection'],'live_calls':0},indent=2))


if __name__=='__main__':main()
