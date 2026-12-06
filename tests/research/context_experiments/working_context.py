"""Offline neutral adapter over existing benchmark/archive/NeedContext. No dispatch."""
import argparse
import copy
import hashlib
import json
import re
from pathlib import Path

from backend.app import token_counting as tc
from tests.research.context_experiments import neutral_quality_benchmark as bench
from tests.research.context_experiments import large_neutral_benchmark as large
from tests.research.context_experiments import efficiency
from tests.research.context_experiments.context_archive import Scope,pack,restore,text

VERSION='neutral_working_context_v1'
INSTRUCTION=bench.INSTRUCTION+(
    ' In v2 mode context.records contains already-visible complete records. The evidence_index identifies '
    'which other authorized details are deferred and retrievable; metadata is not the condition itself. '
    'Displayed records are the latest observed group for explicitly named subjects, not resolved current truth. '
    'A question about an older observation or comparison may require earlier indexed records. '
    'Preserve all sources and times; do not substitute the latest record for a requested older one.')


def latest_record_groups(records, subjects):
    """Existing latest-observation rule; never resolves same-time conflicts.

    Callers supply authorized records and public task subjects, never an oracle.
    Returning complete copies keeps distinct IDs, sources and receipts intact.
    """
    latest={subject:max(r['observed_tick'] for r in records.values() if r['subject']==subject)
            for subject in subjects if any(r['subject']==subject for r in records.values())}
    return [copy.deepcopy(r) for r in records.values()
            if r['subject'] in latest and r['observed_tick']==latest[r['subject']]]


def initial(prepared):
    """Uses question text and authorized records only; never receives a rubric."""
    view=copy.deepcopy(prepared['model_initial']);records=prepared['authorized_records']
    subjects=set(re.findall(r'\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b',view['question']))
    retained=latest_record_groups(records, subjects)
    ids={r['id'] for r in retained}
    view['records']=retained
    view['evidence_index']=[dict(**{k:r[k] for k in ('id','subject','source','observed_tick','received_tick','stale')},
                                  details='present' if r['id'] in ids else 'deferred') for r in records.values()]
    return view


def prepare(case):
    # Existing filter owns recipient, source/delivery, forwarding and time checks.
    p=bench.prepare(case)
    if len(p['authorized_records'])>256:raise ValueError('Existing neutral snapshot record bound exceeded')
    scope=Scope(case['reader'],'worker',case['tick'],VERSION)
    originals=[]
    for record in case['records']:
        one=bench.prepare(dict(case,records=[record]))['authorized_records']
        if record['id'] in one and one[record['id']]==p['authorized_records'].get(record['id']):
            originals.append(copy.deepcopy(record))
    archive=pack(dict(actor=case['reader'],tick=case['tick'],model_full=p['model_full'],original_records=originals),scope)
    return dict(version=VERSION,prepared=p,prepared_sha256=tc.digest(p),scope=scope,archive=archive,
        original_records_sha256=tc.digest(originals),initial=initial(p),history=[])


def validate(state):
    p=state['prepared'];scope=state['scope']
    if state['version']!=VERSION or tc.digest(p)!=state['prepared_sha256'] or state['initial']!=initial(p):
        raise ValueError('Working context identity or content changed')
    original=restore(state['archive'],scope)
    if (original['actor']!=p['identity']['reader'] or original['tick']!=p['identity']['tick']
            or original['model_full']!=p['model_full'] or tc.digest(original['original_records'])!=state['original_records_sha256']):
        raise ValueError('Working archive identity or source mismatch')
    if len(state['history'])>2:raise ValueError('Existing retrieval round bound exceeded')
    for round_index,entry in enumerate(state['history']):
        expected=bench.lookup(p,entry['request'],reader=entry['reader'],role=entry['role'],rounds_used=round_index)
        if expected!=entry['result']:raise ValueError('Unverified retrieval content or receipt')


def retrieve(state,control,*,reader,role):
    validate(state)
    response=bench.lookup(state['prepared'],control,reader=reader,role=role,rounds_used=len(state['history']))
    # Failed lookups consume rounds too. No retry, widening or fallback.
    if len(state['history'])<2:
        state['history'].append(dict(request=copy.deepcopy(control),result=copy.deepcopy(response),reader=reader,role=role))
    return response


def request(state,mode):
    validate(state)
    if mode not in ('full','working'):raise ValueError('Unknown neutral representation')
    history=[] if mode=='full' else [{k:copy.deepcopy(e[k]) for k in ('request','result')} for e in state['history']]
    result=bench.model_request(state['prepared'],'full' if mode=='full' else 'v2',history)
    result['messages'][0]['content']=INSTRUCTION  # Identical new neutral condition in both arms.
    if mode=='working':
        packet=json.loads(result['messages'][1]['content']);packet['context']=copy.deepcopy(state['initial'])
        result['messages'][1]['content']=text(packet)
    return result


def visible(state):
    validate(state)
    records={r['id']:copy.deepcopy(r) for r in state['initial']['records']}
    records.update(bench.presentation(state['prepared'],retrieved=[e['result'] for e in state['history']]))
    return records


def quality(case,state,answer):
    """Keep existing strict scoring; visibility adapter is NOT a retrieval event."""
    records=visible(state)
    scored=bench.score(case,state['prepared'],answer,retrieved=[dict(status='available',records=list(records.values()))])
    # The scorer's proxy-derived retrieval metrics would be misleading. Return
    # its unchanged quality flags only, and count actual trace events separately.
    flags={k:scored[k] for k in ('structured_answer_valid','authorized_citations','relevant_citations',
        'source_attribution_correct','observation_receipt_timing_correct','staleness_correct',
        'task_answer_correct','appropriate_abstention','required_evidence_visible','missing_required_ids')}
    return dict(strict_quality=flags,retrieval_rounds=len(state['history']),model_requests_scenario=1+len(state['history']),
                live_model_quality_measured=False,visibility_adapter_not_a_lookup=True)


def scripted_chain(state,rounds):
    """Oldest deferred named-subject IDs first, then others; never reads gold."""
    if type(rounds) is not int or not 0<=rounds<=2:raise ValueError('Only zero/one/two rounds')
    if state['history']:raise ValueError('Use a fresh snapshot; no implicit episode retries')
    p=state['prepared'];packet=state['initial'];subjects=set(re.findall(r'\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b',packet['question']))
    candidates=sorted([r for r in packet['evidence_index'] if r['details']=='deferred'],
        key=lambda r:(r['subject'] not in subjects,r['observed_tick'],r['received_tick'],r['id']))
    requests=[request(state,'working')];ids=[]
    for entry in candidates[:rounds]:
        control=dict(type='NeedContext',snapshot_id=p['snapshot_id'],evidence_ids=[entry['id']])
        retrieve(state,control,reader=p['identity']['reader'],role=p['identity']['role'])
        ids.append(entry['id']);requests.append(request(state,'working'))
    return requests,ids


def report(counter):
    from tests.research.context_experiments import offline_vocab
    case=large.cases(large.dataset())[0];specs=[];unique={}
    for tick in (3,9,15,20):
        c=copy.deepcopy(case);c['tick']=tick;state=prepare(c)
        full=request(state,'full');work=request(state,'working')
        component=[]
        for field in ('records','evidence_index'):
            masked=copy.deepcopy(work);packet=json.loads(masked['messages'][1]['content'])
            packet['context'][field]=[];masked['messages'][1]['content']=text(packet);component.append(masked)
        deferred=copy.deepcopy(work);packet=json.loads(deferred['messages'][1]['content'])
        packet['context']['evidence_index']=[r for r in packet['context']['evidence_index'] if r['details']=='present']
        deferred['messages'][1]['content']=text(packet);component.append(deferred)
        chains=[]
        for rounds in (0,1,2):
            s=prepare(c);requests,ids=scripted_chain(s,rounds)
            chains.append((s,requests,ids))
        specs.append((c,state,full,work,component,chains))
        for r in [full,work,*component,*[r for _,chain,_ in chains for r in chain]]:unique[tc.digest(r)]=r
    quality_specs=[]
    public_cases=[*json.loads(bench.FIXTURE.read_text(encoding='utf-8'))['cases'],*large.cases(large.dataset())]
    for c in public_cases:
        full_state=prepare(c);full_request=request(full_state,'full');unique[tc.digest(full_request)]=full_request
        schedules=[]
        for rounds in (0,1,2):
            state=prepare(c);chain,ids=scripted_chain(state,rounds)
            # Oracle is consulted AFTER the public selection/retrieval schedule.
            answer=large.reference_answer(c,state['prepared'])
            schedules.append((state,chain,ids,quality(c,state,answer)))
            for r in chain:unique[tc.digest(r)]=r
        quality_specs.append((c,full_state,full_request,schedules))
    requests=list(unique.values());counts=[]
    for offset in range(0,len(requests),tc.MAX_BATCH):counts.extend(counter(requests[offset:offset+tc.MAX_BATCH]))
    offline_vocab.validate(requests,counts);measured={tc.digest(r):n for r,n in zip(requests,counts,strict=True)}
    def tokens(r):return measured[tc.digest(r)]['input_tokens']
    rows=[]
    for c,s,full,work,components,chains in specs:
        available=s['prepared']['authorized_records'];retained={r['id'] for r in s['initial']['records']}
        schedules=[]
        for end,requests,ids in chains:
            inputs=[tokens(r) for r in requests]
            schedules.append(dict(requested_ids=ids,lookup_statuses=[e['result']['status'] for e in end['history']],
                input_tokens_per_request=inputs,aggregate_input_tokens=sum(inputs),request_count=len(requests),
                peak_input_tokens=max(inputs),peak_context_with_reservations=max(inputs)+1536,
                accounting=efficiency.model_scenario(inputs,rounds=len(ids),final_output=128,retrieval_output=64),
                worst_case_output_reservation=512*len(requests),visible_ids=sorted(visible(end)),
                fits_configured_context=all(measured[tc.digest(r)]['required_tokens']<=r['options']['num_ctx'] for r in requests),
                required_ids_visible_for_researcher_review=set(c['rubric']['required_ids'])<=set(visible(end)),
                scripted_not_autonomous=True,actual_model_quality=None))
        rows.append(dict(tick=c['tick'],full_input_tokens=tokens(full),working_input_tokens=tokens(work),
            retained_ids=sorted(retained),deferred_ids=sorted(set(available)-retained),
            deferred_index_metadata=[r for r in s['initial']['evidence_index'] if r['details']=='deferred'],
            current_record_removal_marginal=tokens(work)-tokens(components[0]),
            index_removal_marginal=tokens(work)-tokens(components[1]),component_marginals_non_additive=True,
            deferred_metadata_removal_marginal=tokens(work)-tokens(components[2]),older_record_details_initially_present=0,
            full_required_tokens=tokens(full)+1536,working_required_tokens=tokens(work)+1536,
            fits_configured_context=dict(full=tokens(full)+1536<=full['options']['num_ctx'],working=tokens(work)+1536<=work['options']['num_ctx']),
            information_deleted=0,original_records_reconstructible=True,chains=schedules,
            source_snapshot_sha256=s['prepared_sha256'],archive_sha256=tc.digest(s['archive']),
            full_request_sha256=tc.digest(full),working_request_sha256=tc.digest(work)))
    for previous,current in zip(rows,rows[1:]):
        elapsed=current['tick']-previous['tick']
        current['full_tokens_per_elapsed_tick']=(current['full_input_tokens']-previous['full_input_tokens'])/elapsed
        current['working_tokens_per_elapsed_tick']=(current['working_input_tokens']-previous['working_input_tokens'])/elapsed
    quality_rows=[]
    for c,s,full,schedules in quality_specs:
        answer=large.reference_answer(c,s['prepared'])
        quality_rows.append(dict(case_id=c['id'],full_reference_score=bench.score(c,s['prepared'],answer,full=True),
            full_input_tokens=tokens(full),working_schedules=[dict(requested_ids=ids,lookup_statuses=[e['result']['status'] for e in state['history']],
                input_tokens_per_request=[tokens(r) for r in chain],aggregate_input_tokens=sum(tokens(r) for r in chain),
                scripted_reference_score=scored) for state,chain,ids,scored in schedules],
            scripted_reference_answers_not_model_outputs=True))
    return dict(version=VERSION,rows=rows,scripted_quality_checks=quality_rows,live_calls=0,production_changes=False,
        full_aggregate_input=sum(r['full_input_tokens'] for r in rows),working_aggregate_input=sum(r['working_input_tokens'] for r in rows),
        full_peak_input=max(r['full_input_tokens'] for r in rows),working_peak_input=max(r['working_input_tokens'] for r in rows),
        comparison_contract='Same new neutral instructions and unchanged benchmark answer schema/scorer in both arms',
        historical_3776_is_a_different_request_envelope=True,hidden_rubric_used_for_selection=False,
        output_assumptions=dict(final=128,need_context=64,maximum_per_call=512),safety_reservation_not_usage=True,
        quality_qualified=False,counter_identity={k:counts[0][k] for k in ('counter_version','renderer','model','model_digest','gguf_sha256','dll_sha256','tokenizer')},
        limitations=['Sizing and scripted retrieval are not autonomous model behavior or answer quality.',
            'Early snapshots precede the fixed question observation; missing evidence cannot be called task success.',
            'Index growth remains linear. Capacity must fail closed, never truncate.',
            'Current means latest authorized recorded observation, not verified current world truth.'])


def source_pins():
    from tests.research.context_experiments import context_archive, museum_need_context, offline_vocab
    return {str(p.relative_to(tc.ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in
        (Path(__file__),Path(bench.__file__),Path(large.__file__),Path(efficiency.__file__),Path(tc.__file__),
         Path(context_archive.__file__),Path(museum_need_context.__file__),Path(offline_vocab.__file__),large.FIXTURE,bench.FIXTURE)}


def comparison_plan(measured):
    """Review proposal only. No executable entrypoint or implicit authorization."""
    case=large.cases(large.dataset())[0];state=prepare(case)
    calls=[dict(representation=mode,request=request(state,mode)) for mode in ('full','working')]
    row=next(r for r in measured['rows'] if r['tick']==20)
    if measured['version']!=VERSION or measured.get('source_sha256')!=source_pins():raise ValueError('Unreviewed measurement source')
    for call,key in zip(calls,('full','working'),strict=True):
        if tc.digest(call['request'])!=row[key+'_request_sha256']:raise ValueError('Changed comparison request')
        n=row[key+'_input_tokens']
        if n+1536>call['request']['options']['num_ctx']:raise ValueError('Comparison context overflow')
        call['offline_input_tokens']=n
    return dict(version=VERSION,case_id=case['id'],purpose='DEVELOPMENT_NEUTRAL_QUALITY_ONLY',
        status='REVIEW_PROPOSAL_NOT_EXECUTABLE_BY_EXISTING_RUNNER',
        required_adapter_review='Existing neutral runner needs reviewed Working Context hooks before any live authorization can execute.',
        execution_authorized=False,explicit_human_authorization_required=True,calls=calls,
        provider='ollama',ollama_version=tc.OLLAMA_VERSION,model=tc.MODEL,model_digest=tc.MODEL_DIGEST,
        tokenizer=measured['counter_identity'],source_sha256=source_pins(),
        snapshot_sha256=state['prepared_sha256'],archive_sha256=tc.digest(state['archive']),
        limits=dict(pairs=1,maximum_generation_requests=4,full_requests=1,working_requests=3,
            retrieval_rounds=2,ids_per_retrieval=2,reply_bytes=state['prepared']['reply_bytes'],
            context=24576,output_per_call=512,safety_reservation=1024,accounted_tokens=12000,
            per_request_seconds=180,total_seconds_best_effort=900,automatic_retries=0),
        resource_preflight=dict(available_ram_gib=5,free_disk_gib=2,exclusive_inference=True,pinned_assets=True),
        quality_is_not_prequalified=True,initial_pair_max_accounting_without_retrieval=sum(c['offline_input_tokens']+512 for c in calls),
        counter_and_global_budgets_must_be_checked_before_every_future_dispatch=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();path=args.output.resolve()
    if not path.is_relative_to((tc.ROOT/'.local').resolve()) or path.exists():raise ValueError('Use a NEW ignored output path')
    from tests.research.context_experiments.offline_vocab import count
    result=report(count);result['source_sha256']=source_pins()
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(text(dict(output=str(path),live_calls=0,full_aggregate_input=result['full_aggregate_input'],working_aggregate_input=result['working_aggregate_input'])))


if __name__=='__main__':main()
