"""Bind packet_17 to the existing V3 execution function, never copy its loop.

Only two dependencies of an isolated function namespace change: the read-only
case bundle and its canonical plan factory. Original V3 globals/files, original
eight cases, prompts, schemas, lookup, scoring and all execution gates remain.
Default CLI is preview-only; inference needs separate explicit authorization.
"""
import argparse
import asyncio
import copy
import hashlib
import json
from pathlib import Path
from types import FunctionType

from backend.app import token_counting as tc
from tests.research.context_experiments import large_neutral_benchmark as large
from tests.research.context_experiments import neutral_quality_benchmark as bench

VERSION = 'packet17_v3_adapter_v1'
CASE_ID = 'packet_17'
DATASET_SHA256 = 'bbba393013b2be20e385e74fbfc8388e215f4a7a3b6a06ef99ed380f5f350bd7'
REVIEW = tc.ROOT / 'docs/research/PACKET_17_V3_ADAPTER_REVIEW_V1.md'


def case_bundle():
    if hashlib.sha256(large.FIXTURE.read_bytes()).hexdigest() != DATASET_SHA256:
        raise ValueError('Reviewed large-neutral dataset changed; stop for review')
    case = next(c for c in large.cases(large.dataset()) if c['id'] == CASE_ID)
    return dict(version=VERSION,cases=[case])


class ReadOnlyCaseBundle:
    """Only the interface used by the existing loop: json.loads(FIXTURE.read_text())."""
    def read_text(self, *, encoding='utf-8'):
        if encoding != 'utf-8':raise ValueError('Unsupported case encoding')
        return json.dumps(case_bundle(),ensure_ascii=False,sort_keys=True)


def review_plan(pricing_path=None, *, case_id=CASE_ID):
    if case_id != CASE_ID:
        raise ValueError('This isolated adapter admits packet_17 only')
    pricing_path = Path(pricing_path or large.ASSUMPTIONS).resolve()
    # Reuse current one-pair limits/configuration, never alter bench.LIMITS.
    plan = bench.review_plan(pricing_path,case_id='one_required_note')
    case = case_bundle()['cases'][0]; prepared = bench.prepare(case)
    requests = {mode:bench.model_request(prepared,mode,[]) for mode in ('full','v2')}
    plan.update(adapter_version=VERSION,selected_case=CASE_ID,
        case_order=[dict(case_id=CASE_ID,modes=['v2','full'],
            information_rights_sha256=tc.digest(prepared['authorized_records']))],
        case_bundle_sha256=tc.digest(case_bundle()),dataset_sha256=DATASET_SHA256,
        initial_request_sha256={mode:tc.digest(request) for mode,request in requests.items()},
        human_review_document=str(REVIEW.relative_to(tc.ROOT)),
        single_pair_only=True)
    dependencies=[Path(__file__),Path(large.__file__),large.FIXTURE,REVIEW,
                  Path(__file__).with_name('context_archive.py')]
    plan['source_sha256'].update({str(p.relative_to(tc.ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in dependencies})
    return plan


def bound_runner():
    """Exact existing bytecode with private dependency bindings; no global patch."""
    original = bench.execute_reviewed
    namespace = dict(original.__globals__)
    namespace.update(FIXTURE=ReadOnlyCaseBundle(),review_plan=review_plan)
    runner = FunctionType(original.__code__,namespace,original.__name__,original.__defaults__,original.__closure__)
    runner.__kwdefaults__ = copy.copy(original.__kwdefaults__)
    return runner


async def execute_reviewed(plan, *, authorization=False, approved_sha256=None, _mocked=False):
    # The bound existing function recomputes review_plan and enforces both the
    # human flag and exact fingerprint before any preflight/counter/HTTP work.
    return await bound_runner()(plan,authorization=authorization,
        approved_sha256=approved_sha256,_mocked=_mocked)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case-id',choices=[CASE_ID],default=CASE_ID)
    parser.add_argument('--pricing-config',type=Path,default=large.ASSUMPTIONS)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--authorize-neutral-quality',action='store_true')
    parser.add_argument('--plan-sha256')
    parser.add_argument('--write-plan',type=Path,help='Preview only: new ignored .local JSON artifact')
    args = parser.parse_args()
    if args.execute != args.authorize_neutral_quality or (args.execute and not args.plan_sha256):
        parser.error('Live execution requires --execute --authorize-neutral-quality --plan-sha256')
    if args.execute and args.write_plan:
        parser.error('--write-plan is preview only')
    plan = review_plan(args.pricing_config,case_id=args.case_id)
    if not args.execute:
        packet = dict(mode='preview_only',execution_authorized=False,plan_sha256=tc.digest(plan),plan=plan)
        if args.write_plan:
            target=args.write_plan.resolve()
            if not target.is_relative_to((tc.ROOT/'.local').resolve()) or target.exists():
                parser.error('Select a NEW ignored .local path')
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('x',encoding='utf-8') as f:json.dump(packet,f,sort_keys=True,indent=2,ensure_ascii=False)
        print(json.dumps(packet,sort_keys=True,indent=2,ensure_ascii=False))
        return
    result=asyncio.run(execute_reviewed(plan,authorization=True,approved_sha256=args.plan_sha256))
    print(json.dumps(dict(classification=result['classification'],evidence_directory=result['evidence_directory'])))


if __name__ == '__main__':main()
