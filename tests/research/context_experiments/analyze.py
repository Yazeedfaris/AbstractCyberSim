"""Opt-in developer measurement, never an LLM or CybORG execution entrypoint.

Requires the repository test reference index and optional private historical
artifacts. --count-offline uses only the existing vocabulary-only helper and
Ollama metadata endpoints. Archive text is counted as a HYPOTHETICAL protocol;
it is not supplied to the model and must not be described as equivalent input.
"""
import argparse
import asyncio
import copy
import hashlib
import json
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import token_counting as tc
from backend.app.providers import project_candidate_input
from tests.research.context_experiments.context_archive import Scope, pack, restore, text

CATALOG_ONCE = 'coordinator_public_catalog_once_v1'
CATALOG_NOTE = {
    'public_definitions': 'Identical public definitions are shown in the top-level catalog.',
    'scope': 'This report only. Not evidence, observed capability, session ownership or permission transfer.',
}


def coordinator_catalog_view(view, scope, *, experimental=False):
    """Offline opt-in presentation, never imported by Cognition or Run.

    Scope is a trusted caller binding, not authentication. Only exact copies of
    the pinned PUBLIC_CATALOG can be replaced; every worker-specific field stays.
    """
    from dataclasses import asdict
    from packages.contracts.research_catalog import PUBLIC_CATALOG
    from tests.research.context_experiments.context_archive import _check, ArchiveError
    from tests.research.context_experiments.context_builder_v2 import ContextBuilder
    _check(view)
    original=copy.deepcopy(view);result=copy.deepcopy(view)
    audit=dict(version=CATALOG_ONCE,enabled=experimental,scope=asdict(scope),report_indices=[],
        full_sha256=hashlib.sha256(text(original).encode()).hexdigest(),fallback_reports=[])
    if experimental:
        if scope.role!='coordinator' or view.get('role')!='coordinator' or view.get('tick')!=scope.tick:
            raise ArchiveError('Coordinator role/time required; no projection')
        if text(view.get('catalog'))!=text(PUBLIC_CATALOG):
            audit['status']='full_fallback_unverified_public_catalog'
        else:
            workers=view.get('workers');reports=view.get('delivered_reports')
            if (not isinstance(workers,list) or not all(isinstance(a,str) for a in workers)
                    or len(workers)!=len(set(workers)) or not isinstance(reports,list)):
                raise ArchiveError('Invalid coordinator bindings')
            if not all(isinstance(r,dict) for r in reports):raise ArchiveError('Invalid report object')
            if any(c['class']=='prohibited' for c in ContextBuilder(view,scope).classifications()):
                raise ArchiveError('Unverified private provenance; no experimental projection')
            for i,report in enumerate(reports):
                times=[report.get(k) for k in ('created_tick','due_tick','resolved_tick')]
                if (report.get('kind')!='report' or report.get('sender') not in workers
                    or report.get('recipient')!='Coordinator' or report.get('status')!='delivered'
                    or any(type(t) is not int for t in times) or not 0<=times[0]<times[1]<=times[2]<=scope.tick
                    or not isinstance(report.get('payload'),dict)):
                    raise ArchiveError('Unverified report delivery/binding; no projection')
                if text(report['payload'].get('catalog'))==text(PUBLIC_CATALOG):
                    result['delivered_reports'][i]['payload']['catalog']=copy.deepcopy(CATALOG_NOTE)
                    audit['report_indices'].append(i)
                else:
                    audit['fallback_reports'].append(i)  # Distinct/absent catalog retained verbatim.
            audit['status']='catalog_once' if audit['report_indices'] else 'full_fallback_no_exact_copy'
    else:
        audit['status']='full_default'
    audit['projected_sha256']=hashlib.sha256(text(result).encode()).hexdigest()
    return result,audit


def restore_coordinator_catalog(view, audit, scope):
    """Host-side losslessness check; no other field is interpreted as a reference."""
    from dataclasses import asdict
    from tests.research.context_experiments.context_archive import _check, ArchiveError
    _check(view);_check(audit)
    if (audit.get('version')!=CATALOG_ONCE or audit.get('scope')!=asdict(scope)
            or audit.get('projected_sha256')!=hashlib.sha256(text(view).encode()).hexdigest()):
        raise ArchiveError('Catalog projection scope/content mismatch')
    result=copy.deepcopy(view);indices=audit.get('report_indices')
    if not isinstance(indices,list) or any(type(i) is not int or i<0 for i in indices) or len(indices)!=len(set(indices)):
        raise ArchiveError('Invalid catalog projection manifest')
    try:
        for i in indices:
            if result['delivered_reports'][i]['payload']['catalog']!=CATALOG_NOTE:
                raise ArchiveError('Unexpected catalog marker')
            result['delivered_reports'][i]['payload']['catalog']=copy.deepcopy(result['catalog'])
    except (KeyError,IndexError,TypeError) as exc:
        raise ArchiveError('Unresolvable catalog projection') from exc
    _check(result)
    if hashlib.sha256(text(result).encode()).hexdigest()!=audit.get('full_sha256'):
        raise ArchiveError('Catalog reconstruction mismatch')
    return result


def public_coordinator_fixture():
    """Public mock data for offline sizing. No native session or agent action."""
    from packages.contracts.research_catalog import PUBLIC_CATALOG
    from packages.contracts.models import ActionProposal
    reports=[dict(sender=a,recipient='Coordinator',kind='report',status='delivered',created_tick=0,due_tick=1,
        resolved_tick=1,evidence_ids=[a+':0:0'],payload=dict(catalog=copy.deepcopy(PUBLIC_CATALOG),
        candidates=[],recent_actions=[],sessions=[],known={})) for a in ('Red_0','Red_1')]
    view=dict(role='coordinator',tick=2,workers=['Red_0','Red_1'],delivered_reports=reports,
              completed_action_keys=[],catalog=copy.deepcopy(PUBLIC_CATALOG))
    schema={'type':'object','properties':{a:{'anyOf':[ActionProposal.model_json_schema(),{'type':'null'}]}
            for a in view['workers']},'additionalProperties':False}
    request=dict(model=tc.MODEL,think=False,stream=False,truncate=False,shift=False,format=schema,
        options=dict(temperature=0,num_predict=512,num_ctx=24576),
        messages=[dict(role='system',content=(ROOT/'prompts/coordinator.txt').read_text()),
                  dict(role='user',content=text(view))])
    return [dict(label='public/coordinator-catalog',request=request,frame=False)]


def measure_coordinator_catalog(rows, counter):
    from tests.research.context_experiments.offline_vocab import validate
    if not 1<=len(rows)<=16:raise ValueError('Expected 1..16 bounded coordinator records')
    pairs=[];requests=[]
    for row in rows:
        request=copy.deepcopy(row['request']);view=json.loads(request['messages'][1]['content'])
        scope=Scope('Coordinator','coordinator',view['tick'],row['label'].split('/')[1])
        projected,audit=coordinator_catalog_view(view,scope,experimental=True)
        if text(restore_coordinator_catalog(projected,audit,scope))!=request['messages'][1]['content']:
            raise ValueError('Original request bytes cannot be reconstructed')
        alternate=copy.deepcopy(request);alternate['messages'][1]['content']=text(projected)
        pairs.append((row,audit));requests.extend([request,alternate])
    counts=counter(requests);validate(requests,counts);results=[]
    for i,(row,audit) in enumerate(pairs):
        full,projected=counts[2*i:2*i+2]
        if row.get('actual') is not None and row['actual']!=full['input_tokens']:
            raise ValueError('Historical token alignment failed')
        results.append(dict(label=row['label'],full_input_tokens=full['input_tokens'],
            projected_input_tokens=projected['input_tokens'],input_saved=full['input_tokens']-projected['input_tokens'],
            full_required_tokens=full['required_tokens'],projected_required_tokens=projected['required_tokens'],
            full_fits_configured_context=full['required_tokens']<=requests[2*i]['options']['num_ctx'],
            projected_fits_configured_context=projected['required_tokens']<=requests[2*i+1]['options']['num_ctx'],
            full_user_bytes=len(requests[2*i]['messages'][1]['content'].encode()),
            projected_user_bytes=len(requests[2*i+1]['messages'][1]['content'].encode()),
            full_request_sha256=tc.digest(requests[2*i]),projected_request_sha256=tc.digest(requests[2*i+1]),
            system_prompt_unchanged=True,schema_unchanged=True,reconstructible=True,audit=audit))
    return dict(version=CATALOG_ONCE,rows=results,live_calls=0,production_wiring=False,actual_pipeline_savings=0,
        full_input_sum=sum(r['full_input_tokens'] for r in results),projected_input_sum=sum(r['projected_input_tokens'] for r in results),
        historical_actual_matches=sum(r.get('actual') is not None for r in rows),
        configured_capacity_satisfied=all(r['projected_fits_configured_context'] for r in results),
        output_tokens=None,latency_seconds=None,model_quality_qualified=False)


def measure(rows, counts):
    """Pure report assembly; counts must come from the separately audited helper."""
    if len(counts) != 2 * len(rows):
        raise ValueError("Missing count results")
    results = []
    for row, baseline, encoded in zip(rows, counts[::2], counts[1::2]):
        results.append({**{k: row[k] for k in ("label", "actor", "role", "tick", "frame")},
            "current_input_tokens": baseline["input_tokens"],
            "restored_input_tokens": baseline["input_tokens"],
            "actual_default_token_saving": 0,
            "hypothetical_archive_input_tokens": encoded["input_tokens"],
            "hypothetical_token_saving": baseline["input_tokens"] - encoded["input_tokens"],
            "current_required_tokens": baseline["required_tokens"],
            "hypothetical_required_tokens": encoded["required_tokens"],
            "current_fits_4k": baseline["required_tokens"] <= 4096,
            "hypothetical_fits_4k": encoded["required_tokens"] <= 4096,
            "current_user_bytes": len(row["request"]["messages"][1]["content"].encode()),
            "archive_user_bytes": len(text(row["archive"]).encode()),
            "reference_count": len(row["archive"]["references"]),
            "current_request_sha256": tc.digest(row["request"]),
            "hypothetical_request_sha256": tc.digest(row["archive_request"]),
            "counter": baseline})
    return {"version": "context_archive_measurement_v1", "live_inference": False,
        "implementation_sha256": {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
            for name in ("tests/research/context_experiments/context_archive.py", "tests/research/context_experiments/analyze.py")},
        "production_wiring": False, "context_limit_changed": False,
        "archive_protocol_qualified": False, "actual_default_token_saving": 0,
        "qualification": "Archive is a different hypothetical representation, not a validated model protocol",
        "output_reservation": 512, "safety_reservation": 1024, "contexts": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count-offline", action="store_true")
    parser.add_argument('--experimental-coordinator-catalog',action='store_true',help='Offline public-catalog-only projection; no live wiring')
    parser.add_argument('--public-coordinator-fixture',action='store_true',help='Use public neutral sizing data, not private history')
    parser.add_argument("--output", type=Path,
                        default=ROOT / ".local/context-engineering-v1/archive-measurements.json")
    args = parser.parse_args()
    if args.public_coordinator_fixture and not args.experimental_coordinator_catalog:
        parser.error('--public-coordinator-fixture requires --experimental-coordinator-catalog')
    if not args.count_offline:
        print(json.dumps({"status": "preview_only", "model_calls": 0,
                          "note": "--count-offline loads pinned vocabulary only; no generation"}))
        return
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / ".local").resolve()):
        raise ValueError("Private measurement output must stay inside ignored .local")
    if output.exists():
        raise FileExistsError("Preserve earlier measurement evidence; select a new local output filename")
    if args.experimental_coordinator_catalog:
        if args.public_coordinator_fixture:
            rows=public_coordinator_fixture()
        else:
            from tests.research.test_native_token_counting import historical_corpus
            rows=[r for r in historical_corpus() if not r['frame']
                  and json.loads(r['request']['messages'][1]['content']).get('role')=='coordinator']
        from tests.research.context_experiments.offline_vocab import count
        report=measure_coordinator_catalog(rows,count)
        output.parent.mkdir(parents=True,exist_ok=True)
        with output.open('x',encoding='utf-8') as handle:json.dump(report,handle,indent=2)
        print(json.dumps(dict(output=str(output),records=len(rows),live_calls=0,
            full_input=report['full_input_sum'],projected_input=report['projected_input_sum'])));return
    # Test utilities supply the explicit immutable corpus, not discovery order.
    from tests.research.test_native_token_counting import historical_corpus, count_batches
    corpus = historical_corpus()
    qualified = ROOT / ".local/swarm-llm-pilot/97f43d26635e4f12a0c3ad2fda6cfac4/runs/3b50a7fc62294dc7817986a3aa2571a4/provider-transcripts.jsonl"
    # Optional additional cohort is read-only and its exact request hashes are
    # emitted below; absence is explicit instead of silently changing coverage.
    if not qualified.is_file():
        raise FileNotFoundError("The additional four qualified Swarm records are unavailable")
    tc._hash_file(qualified, "58463847a37f9ce4ee90b40953aa09780a4de4cf55db9645f3d1e11d1e96d7d2",
                  "additional historical Swarm transcript")
    for i, row in enumerate(map(json.loads, qualified.read_text(encoding="utf-8").splitlines())):
        corpus.append({"label": f"swarm-qualified/request-{i}-{row['actor']}",
                       "request": row["request"], "frame": False})
    if len(corpus) != 85:
        raise ValueError("Expected the reviewed 85-context corpus")
    rows, requests = [], []
    for row in corpus:
        request = copy.deepcopy(row["request"])
        view = json.loads(request["messages"][1]["content"])
        view = project_candidate_input(view)[0]
        role = "coordinator" if view.get("role") == "coordinator" else "worker"
        actor = "Coordinator" if role == "coordinator" else view["actor"]
        history_ticks = [h.get("observed_tick", h.get("tick", 0)) for h in view.get("history", [])]
        tick = view.get("tick", max(history_ticks, default=0) + int(not row["frame"]))
        if row["frame"]:
            tick = int(re.search(r"/frame-(\d+)-", row["label"]).group(1))
        episode = row["label"].split("/")[1] if not row["label"].startswith("swarm-qualified/") else "3b50a7fc62294dc7817986a3aa2571a4"
        scope = Scope(actor, role, tick, episode_id=episode)
        archive = pack(view, scope)
        restored = restore(archive, scope)
        assert text(restored) == text(view), row["label"]
        request["messages"][1]["content"] = text(view)
        restored_request = copy.deepcopy(request)
        restored_request["messages"][1]["content"] = text(restored)
        assert tc.digest(request) == tc.digest(restored_request), row["label"]
        hypothetical = copy.deepcopy(request)
        hypothetical["messages"][1]["content"] = text(archive)
        rows.append({**row, "request": request, "archive_request": hypothetical,
                     "archive": archive, "actor": actor, "role": role, "tick": tick})
        requests.extend([request, hypothetical])
    counted = asyncio.run(count_batches(requests))
    report = measure(rows, counted)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps({"output": str(output), "contexts": len(rows),
        "current_4k_overflows": sum(not c["current_fits_4k"] for c in report["contexts"]),
        "hypothetical_4k_overflows": sum(not c["hypothetical_fits_4k"] for c in report["contexts"]),
        "actual_default_token_saving": 0, "archive_protocol_qualified": False}))


if __name__ == "__main__":
    main()
