"""Bind Working Context to the existing neutral paired loop; default preview only."""
import argparse
import asyncio
import copy
import hashlib
import itertools
import json
from pathlib import Path
from types import FunctionType

from backend.app import token_counting as tc
from tests.research.context_experiments import neutral_quality_benchmark as bench
from tests.research.context_experiments import packet17_adapter as packet
from tests.research.context_experiments import local_qwen_compatibility as local
from tests.research.context_experiments import working_context as working
from tests.research.context_experiments.context_archive import text

VERSION='working_context_runner_v1'
BRANCH='review/context-full-guardrails'
REVIEW=tc.ROOT/'docs/research/WORKING_CONTEXT_RUNNER_V1.md'
LOCK_ROOT=tc.ROOT/'.local/working-context-paired'


def model_request(state,mode,history):
    mirrored=[{k:e[k] for k in ('request','result')} for e in state['history']]
    if history!=mirrored or mode=='full' and history:raise ValueError('Working retrieval history differs')
    return working.request(state,'full' if mode=='full' else 'working')


def lookup(state,control,*,reader,role,rounds_used):
    if rounds_used!=len(state['history']):raise ValueError('Working round accounting differs')
    return working.retrieve(state,control,reader=reader,role=role)


def score(case,state,answer,*,full=False,retrieved=()):
    if full:return bench.score(case,state['prepared'],answer,full=True)
    if list(retrieved)!=[e['result'] for e in state['history']]:raise ValueError('Working score visibility differs')
    result=working.quality(case,state,answer)
    return dict(result['strict_quality'],version=bench.VERSION,review_version=working.VERSION,
        case_id=case['id'],retrieval_rounds=result['retrieval_rounds'],
        model_requests_scenario=result['model_requests_scenario'],visibility_adapter_not_a_lookup=True)


def runtime_preflight():
    # Shared memory/disk, exact assets/version, two process identities, idle
    # residency and client-connection checks. No generation endpoint is touched.
    result=local.preflight()
    result.update(num_ctx_requested=24576,condition=working.VERSION,ollama_version=tc.OLLAMA_VERSION)
    return result


def review_plan(pricing_path=None,*,case_id='packet_17'):
    if case_id!='packet_17':raise ValueError('One reviewed neutral case only')
    plan=bench.review_plan(pricing_path,case_id='one_required_note')
    case=packet.case_bundle()['cases'][0];state=working.prepare(case)
    plan.update(version=working.VERSION,adapter_version=VERSION,selected_case=case_id,
        case_order=[dict(case_id=case_id,modes=['full','v2'],information_rights_sha256=tc.digest(state['prepared']['authorized_records']))],
        representation_names=dict(full='full',v2='working_context_v1'),
        initial_request_sha256={mode:tc.digest(model_request(state,mode,[])) for mode in ('full','v2')},
        case_bundle_sha256=tc.digest(packet.case_bundle()),dataset_sha256=packet.DATASET_SHA256,
        paired_quality_policy='measure_both_after_verified_execution_v1',exclusive_inference_confirmation_required=True,
        single_pair_only=True,neutral_working_context_only=True)
    # Same ceiling for both arms, still constrained by the unchanged shared
    # 12000-token cap. Do not let the legacy 6000 arm cap hide the third request.
    plan['limits'].update(accounted_tokens_per_arm=12000,metadata_http_requests_ceiling=20,all_http_requests_ceiling=24)
    plan['source_sha256'].update(working.source_pins())
    paths=[Path(__file__),Path(packet.__file__),Path(local.__file__),REVIEW,tc.ROOT/'tools/run_swarm_llm_pilot.py']
    plan['source_sha256'].update({str(p.relative_to(tc.ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    return plan


def bound_runner():
    original=bench.execute_reviewed
    namespace=dict(original.__globals__)
    namespace.update(FIXTURE=packet.ReadOnlyCaseBundle(),review_plan=review_plan,prepare=working.prepare,
        model_request=model_request,lookup=lookup,score=score,runtime_preflight=runtime_preflight,
        EXPECTED_EXECUTION_BRANCH=BRANCH,ANSWER_QUALITY_CONTINUATION=True,REVIEW_VERSION=working.VERSION)
    runner=FunctionType(original.__code__,namespace,original.__name__,original.__defaults__,original.__closure__)
    runner.__kwdefaults__=copy.copy(original.__kwdefaults__)
    return runner


async def execute_reviewed(plan,*,authorization=False,approved_sha256=None,exclusive_confirmed=False,_mocked=False):
    if authorization is not True or approved_sha256!=tc.digest(plan) or exclusive_confirmed is not True:
        raise PermissionError('Separate authorization, exact NEW fingerprint and exclusive inference confirmation required')
    if plan!=review_plan(plan['pricing_file'],case_id=plan['selected_case']) or plan['branch']!=BRANCH:
        raise ValueError('Source/configuration drift or wrong branch')
    root=LOCK_ROOT;root.mkdir(parents=True,exist_ok=True)
    with local.owned_lock(root/'active.lock'):
        return await bound_runner()(plan,authorization=True,approved_sha256=approved_sha256,_mocked=_mocked)


def capacity_review(counter):
    """Count initial calls exactly and bound any legal two-round continuation.

    Follow-up bounds use rendered UTF-8 bytes, NOT exact token counts. The
    existing byte-level tokenizer cannot emit more tokens than input bytes.
    All indexed IDs here have identical length; error controls are tested too.
    """
    from tests.research.context_experiments import offline_vocab
    case=packet.case_bundle()['cases'][0];state=working.prepare(case)
    requests=[model_request(state,mode,[]) for mode in ('full','v2')]
    counts=counter(requests);offline_vocab.validate(requests,counts)
    if any(c['required_tokens']>24576 for c in counts):raise ValueError('Initial context overflow')
    ids=list(state['prepared']['authorized_records'])
    if len({len(i.encode()) for i in ids})!=1:raise ValueError('Continuation bound requires reviewed fixed-length IDs')
    candidates=[]
    for n in (1,2):
        for pair in itertools.combinations(ids,n):
            s=copy.deepcopy(state);control=dict(type='NeedContext',snapshot_id=s['prepared']['snapshot_id'],evidence_ids=list(pair))
            working.retrieve(s,control,reader=case['reader'],role=case['role'])
            candidates.append((len(tc.render(working.request(s,'working')).encode()),control))
    # Long unindexed IDs yield explicit short rejection, not unknown records.
    for pair in (['z'*64],['y'*64,'z'*64]):
        for snapshot in (state['prepared']['snapshot_id'],'0'*64):
            s=copy.deepcopy(state);control=dict(type='NeedContext',snapshot_id=snapshot,evidence_ids=pair)
            working.retrieve(s,control,reader=case['reader'],role=case['role'])
            candidates.append((len(tc.render(working.request(s,'working')).encode()),control))
    _,largest=max(candidates,key=lambda x:x[0]);s=copy.deepcopy(state);bounds=[]
    for _ in range(2):
        working.retrieve(s,largest,reader=case['reader'],role=case['role'])
        bounds.append(len(tc.render(working.request(s,'working')).encode())+1536)
    if any(c['required_tokens']>24576 for c in counts) or max(bounds)>24576:
        raise ValueError('Common context capacity not safely established')
    return dict(initial={mode:dict(input_tokens=c['input_tokens'],output_reservation=512,safety_reservation=1024,
        required_tokens=c['required_tokens'],request_sha256=tc.digest(r)) for mode,c,r in zip(('full','v2'),counts,requests,strict=True)},
        configured_context=24576,followup_required_upper_bounds_from_utf8_bytes=bounds,
        followup_bounds_are_not_token_measurements=True,all_legal_followups_fit=True,
        shared_budget_may_stop_before_maximum_calls=True,information_rights_unchanged=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--authorize-neutral-quality',action='store_true')
    parser.add_argument('--confirm-exclusive-local-inference',action='store_true');parser.add_argument('--plan-sha256')
    parser.add_argument('--write-plan',type=Path);parser.add_argument('--prepare-plan',action='store_true')
    args=parser.parse_args()
    if args.execute!=args.authorize_neutral_quality or (args.execute and (not args.plan_sha256 or not args.confirm_exclusive_local_inference)):
        parser.error('Execution needs explicit authorization, exact plan SHA and exclusivity confirmation')
    if args.execute and (args.write_plan or args.prepare_plan):parser.error('Preparation and execution are separate steps')
    if args.prepare_plan and not args.write_plan:parser.error('Plan preparation needs a NEW ignored output path')
    plan=review_plan()
    if args.execute:
        result=asyncio.run(execute_reviewed(plan,authorization=True,approved_sha256=args.plan_sha256,exclusive_confirmed=True))
        print(text(dict(classification=result['classification'],evidence_directory=result['evidence_directory'])));return
    packet=dict(mode='preview_only',execution_authorized=False,ready_for_separate_authorization=False,plan_sha256=tc.digest(plan),plan=plan)
    if args.prepare_plan:
        try:
            packet['preflight']=runtime_preflight()
            from tests.research.context_experiments.offline_vocab import count
            packet['capacity_review']=capacity_review(count)
            packet.update(mode='prepared_after_preflight',ready_for_separate_authorization=True)
        except Exception as exc:
            print(text(dict(classification='BLOCKED',ready_for_separate_authorization=False,error=str(exc),live_calls=0)));return
    if args.write_plan:
        path=args.write_plan.resolve()
        if not path.is_relative_to((tc.ROOT/'.local').resolve()) or path.exists():parser.error('Use a NEW ignored output path')
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('x',encoding='utf-8') as f:json.dump(packet,f,sort_keys=True,indent=2)
    print(text(packet))


if __name__=='__main__':main()
