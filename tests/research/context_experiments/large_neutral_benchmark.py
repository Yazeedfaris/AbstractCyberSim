"""Offline-only maintenance-ledger extension of the frozen neutral V3 interface.

No execution path, live runner patch, provider dispatch, or production import hook.
Gold-dependent coverage projections are researcher diagnostics, never a retrieval
policy or model input. Cases and selection order are fixed before token sizing.
"""
import argparse
import copy
import hashlib
import itertools
import json
from pathlib import Path

from backend.app import token_counting as tc
from tests.research.context_experiments import break_even as be
from tests.research.context_experiments import neutral_quality_benchmark as bench
from tests.research.context_experiments.cost_accounting import Pricing

VERSION = 'neutral_large_context_v1'
FIXTURE = Path(__file__).resolve().parents[1] / 'fixtures/large_neutral_records_v1.json'
ASSUMPTIONS = FIXTURE.with_name('context_break_even_assumptions_v1.json')


def dataset():
    data = json.loads(FIXTURE.read_text(encoding='utf-8'))
    if (data['version'] != 'large_neutral_records_v1' or len(data['records']) != 27
            or len(data['cases']) != 3 or data['generation_settings'] != {
                'model':tc.MODEL,'temperature':0,'think':False,'num_ctx':24576,
                'num_predict':512,'truncate':False,'shift':False}):
        raise ValueError('Unreviewed dataset or generation condition')
    ids = [r['id'] for r in data['records']]
    if len(ids) != len(set(ids)) or len({r['condition'] for r in data['records']}) != 27:
        raise ValueError('Duplicate record identity/content')
    if [c['id'] for c in data['cases']] != data['selection_policy']['candidate_order']:
        raise ValueError('Predeclared case order changed')
    return data


def cases(data):
    """Adapt only the new fixture into the EXISTING preparer/scorer contract."""
    result = []
    for spec in data['cases']:
        c = copy.deepcopy(spec)
        c.update(copy.deepcopy(data['scope']), records=copy.deepcopy(data['records']))
        expected = c['rubric']['expected']
        reference = expected.pop('answer_record_id', None)
        if reference is not None:
            expected['answer'] = next(r['condition'] for r in c['records'] if r['id'] == reference)
        p = bench.prepare(c)
        if len(p['authorized_records']) != 24:
            raise ValueError('Reviewed authorization set changed')
        if len(expected['citations']) > 2 or not set(expected['citations']) <= set(p['authorized_records']):
            raise ValueError('Unrepresentable or unauthorized answer key')
        result.append(c)
    return result


def reference_answer(case, prepared):
    """Researcher-only objective oracle. Never sent to the model or pilot plan."""
    gold = case['rubric']['expected']; ids = gold['citations']
    records = prepared['authorized_records']
    return dict(type='FinalAnswer',status=gold['status'],answer=gold['answer'],citations=copy.deepcopy(ids),
        sources={i:records[i]['source'] for i in ids},
        observation_ticks={i:records[i]['observed_tick'] for i in ids},
        receipt_ticks={i:records[i]['received_tick'] for i in ids},
        stale=any(records[i]['stale'] for i in ids) if ids else None)


def lookup(prepared, ids, rounds=0):
    control = dict(type='NeedContext',snapshot_id=prepared['snapshot_id'],evidence_ids=ids)
    value = bench.lookup(prepared,control,reader=prepared['identity']['reader'],
                         role=prepared['identity']['role'],rounds_used=rounds)
    return dict(request=control,result=value)


def projections(case):
    p = bench.prepare(case)
    # Predeclared first-index schedule: do not infer relevant IDs from the rubric.
    rows = be.neutral_scenarios(case)
    for row in rows:
        row['schedule'] = 'first_index_ids_not_autonomous'
    # Separate best-available coverage path; this is explicitly NOT a policy.
    ids = case['rubric']['expected']['citations']
    if ids:
        response = lookup(p, ids)
        if response['result']['status'] != 'available':
            raise ValueError('Required reference answer cannot be legally retrieved')
        rows.append(dict(rounds=1,status='projectable',schedule='researcher_oracle_one_round_not_autonomous',
            requests=[bench.model_request(p,'v2',[]),bench.model_request(p,'v2',[response])],
            lookup_statuses=[response['result']['status']],scripted_not_model_behavior=True,
            coverage={'required_ids_available_for_reviewed_task':True,'actual_model_correctness':None}))
        if len(ids) == 2:
            history = [lookup(p,[ids[0]]),lookup(p,[ids[1]],1)]
            rows.append(dict(rounds=2,status='projectable',schedule='researcher_oracle_two_rounds_not_autonomous',
                requests=[bench.model_request(p,'v2',[]),bench.model_request(p,'v2',history[:1]),
                          bench.model_request(p,'v2',history)],lookup_statuses=['available','available'],
                scripted_not_model_behavior=True,
                coverage={'required_ids_available_for_reviewed_task':True,'actual_model_correctness':None}))
    return rows


def byte_envelope(prepared):
    """Conservative bound, NOT a native token count or a predicted retrieval path.

    Enumerate <=300 permitted one/two-ID replies, retaining the largest serialized
    successful reply. Fixed equal-length IDs and the existing two-round packet
    make two repeats of this reply an upper byte envelope. UTF-8 byte BPE cannot
    exceed rendered bytes. Rejected replies are shorter and disclose no details.
    """
    ids = list(prepared['authorized_records'])
    if len({len(i.encode()) for i in ids}) != 1:
        raise ValueError('Byte envelope requires equal-length opaque IDs')
    replies = [lookup(prepared,list(pair)) for size in (1,2) for pair in itertools.combinations(ids,size)]
    successful = [x for x in replies if x['result']['status'] == 'available']
    largest = max(successful,key=lambda x:len(tc.render(bench.model_request(prepared,'v2',[x])).encode()))
    requests = [bench.model_request(prepared,'v2',[]),bench.model_request(prepared,'v2',[largest]),
                bench.model_request(prepared,'v2',[largest,largest])]
    return dict(input_token_upper_bounds_from_rendered_utf8_bytes=[len(tc.render(r).encode()) for r in requests],
        admitted_lookup_choices=len(successful),rejected_lookup_choices=len(replies)-len(successful),
        maximal_reply_repeated_for_bound_only=True,not_measured_model_tokens=True)


def build_report(counter):
    data = dataset(); cohort = cases(data)
    assumptions = json.loads(ASSUMPTIONS.read_text(encoding='utf-8'))
    prices = [Pricing.from_config(x) for x in assumptions['pricing_scenarios']]
    # Check alignment with actual saved Ollama counts, without requesting metadata.
    live, historical_pins = be.load_live(tc.ROOT)
    requests = {}; actual = {}
    for run in live:
        for call in run['calls']:
            h=tc.digest(call['request']);requests[h]=call['request'];actual[h]=call['response']['prompt_eval_count']
    specs=[]
    for c in cohort:
        p=bench.prepare(c); full=bench.model_request(p,'full',[]);requests[tc.digest(full)]=full
        variants=projections(c)
        for v in variants:
            for r in v['requests']:requests[tc.digest(r)]=r
        specs.append((c,p,full,variants))
    values=list(requests.values());counts=[]
    for i in range(0,len(values),tc.MAX_BATCH):counts.extend(counter(values[i:i+tc.MAX_BATCH]))
    from tests.research.context_experiments.offline_vocab import validate
    validate(values,counts)
    measured={tc.digest(r):n['input_tokens'] for r,n in zip(values,counts,strict=True)}
    if any(measured[h]!=n for h,n in actual.items()):raise ValueError('Historical count alignment failed')
    rows=[];qualifying=[]
    for c,p,full,variants in specs:
        full_input=measured[tc.digest(full)]; answer=reference_answer(c,p)
        check=bench.score(c,p,answer,full=True)
        if not check['task_answer_correct']:raise ValueError('Reference answer violates frozen scorer')
        compiled=[]
        for v in variants:
            inputs=[measured[tc.digest(r)] for r in v['requests']]
            if max(inputs)+1536>24576:raise ValueError('Explicit context capacity exceeded; no truncation')
            sensitivity=[]
            for final,ret,price in itertools.product(assumptions['final_output_sensitivity'],
                    assumptions['retrieval_output_sensitivity'],prices):
                v2=be.calls_for(inputs,final_output=final,retrieval_output=ret)
                sensitivity.append(dict(final_output_assumed=final,retrieval_output_assumed=ret,pricing=price.label,
                    full=be.sequence([be.usage(full_input,final)],price),v2=be.sequence(v2,price),
                    fixed_sequence_break_even=be.threshold(final,v2,price)))
            compiled.append({**{k:v for k,v in v.items() if k!='requests'},'input_per_request':inputs,
                'request_sha256':[tc.digest(r) for r in v['requests']],
                'peak_context_input_plus_reservations':max(inputs)+1536,'cost_sensitivity':sensitivity})
        envelope=byte_envelope(p)
        worst=be.calls_for(envelope['input_token_upper_bounds_from_rendered_utf8_bytes'],final_output=512,retrieval_output=512)
        capacity=full_input+1536<=24576 and max(envelope['input_token_upper_bounds_from_rendered_utf8_bytes'])+1536<=24576
        eligible=(full_input>=data['selection_policy']['minimum_full_input_tokens'] and capacity
            and len(p['authorized_records'])>=data['selection_policy']['minimum_authorized_records']
            and len(c['rubric']['required_ids'])<=data['selection_policy']['maximum_required_citations'])
        if eligible:qualifying.append(c['id'])
        rows.append(dict(case_id=c['id'],full_input_tokens=full_input,full_request_sha256=tc.digest(full),
            full_peak_context_input_plus_reservations=full_input+1536,authorized_records=len(p['authorized_records']),
            information_rights_sha256=tc.digest(p['authorized_records']),reference_answer_passes_frozen_scorer=True,
            full_reference_answer_ascii_bytes=len(json.dumps(answer,ensure_ascii=True).encode()),
            subjective_review_required=c['review']['blinded_human_review'],scenarios=compiled,
            byte_envelope=envelope,worst_two_round_byte_upper_cost=be.sequence(worst,prices[0]),
            worst_case_is_a_conservative_bound_not_measured_tokens=True,
            eligible_by_predeclared_selection=eligible,live_model_quality_measured=False))
    selected=next((x for x in data['selection_policy']['candidate_order'] if x in qualifying),None)
    source_paths=[Path(__file__),FIXTURE,ASSUMPTIONS,Path(bench.__file__),bench.FIXTURE,
        Path(be.__file__),Path(tc.__file__),Path(__file__).with_name('offline_vocab.py'),
        Path(__file__).with_name('museum_need_context.py'),Path(__file__).with_name('cost_accounting.py'),
        Path(__file__).with_name('context_archive.py')]
    pins={str(p.relative_to(tc.ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths}
    plan=None
    if selected:
        row=next(x for x in rows if x['case_id']==selected)
        plan=dict(version=VERSION,interface=bench.REVIEW_VERSION,case_id=selected,pairs=1,
            status='DRAFT_REQUIRES_HUMAN_REVIEW_AND_SEPARATE_LIVE_AUTHORIZATION',
            execution_authorized=False,executable_by_frozen_eight_case_runner=False,
            integration_blocker='A separately reviewed adapter is needed; this offline module has no inference entrypoint.',
            provider='ollama',ollama_version=tc.OLLAMA_VERSION,model=tc.MODEL,model_digest=tc.MODEL_DIGEST,
            endpoint='http://127.0.0.1:11434/api/chat',required_branch='experiment/context-builder-v2',
            gguf_sha256=tc.GGUF_DIGEST,dll_sha256=tc.DLL_DIGEST,renderer=tc.RENDERER,
            settings=data['generation_settings'],information_rights_sha256=row['information_rights_sha256'],
            arm_order=['full','v2'] if int(tc.digest(selected)[:2],16)%2==0 else ['v2','full'],
            full_initial_request_sha256=row['full_request_sha256'],
            v2_initial_request_sha256=row['scenarios'][0]['request_sha256'][0],
            limits=dict(model_requests=4,retrieval_rounds=2,ids_per_round=2,reply_bytes=2048,
                metadata_http_requests_ceiling=16,all_http_requests_ceiling=20,
                per_request_seconds=180,total_seconds_best_effort=900,seconds_per_arm=450,
                accounted_tokens=24000,accounted_tokens_per_arm=12000,output_tokens_per_call=512,
                available_ram_gib=5,free_disk_gib=2,automatic_retries=0,format_repairs=0),
            safety_reservations_not_billed=True,unknown_usage_conservatively_reserved=True,
            preflight=['Revalidate source/plan SHA-256 and separate human authorization.',
                'At least 5 GiB available RAM and 2 GiB free disk; no competing inference.',
                'Revalidate Ollama/model/GGUF/DLL/renderer identities before any dispatch.',
                'Review bounded adapter, cancellation, unknown usage and evidence persistence offline first.'],
            source_sha256=pins,pricing_scenarios=assumptions['pricing_scenarios'])
    return dict(version=VERSION,interface=bench.REVIEW_VERSION,dataset_source=data['source'],
        selection_policy=data['selection_policy'],selected_case=selected,cases=rows,
        historical_input_count_matches=len(actual),historical_evidence_sha256=historical_pins,
        source_sha256=pins,one_pair_plan=plan,one_pair_plan_sha256=tc.digest(plan) if plan else None,
        projection_defaults=assumptions['projection_defaults'],counter_runtime_requalified=False,
        live_calls=0,scoring='Unmodified frozen V3 scorer; gold never enters model requests',
        limitations=['Hand-authored convenience cases; not representative of all document tasks.',
            'At most two final citations cannot represent a dense all-record synthesis task.',
            'Coverage/oracle projections are scripted bounds, not autonomous retrieval success.',
            'No observed quality, latency, cached-input usage, monetary bill or scientific equivalence.'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();path=args.output.resolve()
    if not path.is_relative_to((tc.ROOT/'.local').resolve()) or path.exists():
        raise ValueError('Choose a new ignored .local output')
    from tests.research.context_experiments.offline_vocab import count
    report=build_report(count)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as f:json.dump(report,f,sort_keys=True,indent=2,ensure_ascii=False)
    print(json.dumps(dict(output=str(path),selected_case=report['selected_case'],plan_sha256=report['one_pair_plan_sha256'],
        inputs={c['case_id']:c['full_input_tokens'] for c in report['cases']},live_calls=0)))


if __name__=='__main__':main()
