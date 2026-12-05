"""Offline context cost experiment. No network client or engine invocation.

Counts complete hypothetical envelopes via the existing vocabulary-only helper.
Retrieval is scripted, not autonomous; no new generation protocol is qualified.
Private contexts/results are written only to a new ignored .local directory.
"""
import argparse
import asyncio
import copy
import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from backend.app import token_counting as tc
from tests.research.context_experiments.context_archive import Scope, text
from tests.research.context_experiments.context_builder_v2 import ContextBuilder, AccessDenied
from tests.research.context_experiments.cost_accounting import Pricing, quote, tokens

VERSION = "context_efficiency_offline_v1"
SCALING_VERSION = "neutral_lossless_scaling_v1"
QUALIFIED_PATH = ".local/swarm-llm-pilot/97f43d26635e4f12a0c3ad2fda6cfac4/runs/3b50a7fc62294dc7817986a3aa2571a4"
QUALIFIED_HASH = "58463847a37f9ce4ee90b40953aa09780a4de4cf55db9645f3d1e11d1e96d7d2"


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def valid_count(value):
    return value if type(value) is int and value >= 0 else None


def ledger_record(record, *, episode, index, request=None):
    """Preserve partial response usage and distinguish reservations from measurements."""
    dispatched = record.get("dispatched")
    if dispatched is None:
        # Legacy provider writes these fields only after attempting HTTP dispatch.
        dispatched = True if "latency_seconds" in record and "charged_tokens" in record else None
    response = record.get("response", {})
    inp, out = (valid_count(response.get(k)) for k in ("prompt_eval_count", "eval_count"))
    latency = record.get("latency_seconds")
    latency = latency if type(latency) in (int, float) and 0 <= latency < float("inf") else None
    view = record.get("input", {})
    tick = view.get("tick")
    observed_ticks = [r.get("tick", r.get("observed_tick")) for r in view.get("history", []) if isinstance(r, dict)]
    observed_ticks = [t for t in observed_ticks if type(t) is int]
    final = response.get("message", {}).get("content")
    json_valid = None
    if isinstance(final, str):
        try:
            json.loads(final)
            json_valid = True
        except json.JSONDecodeError:
            json_valid = False
    wire = request or record.get("request")
    return {"id": f"{episode}/request-{index}", "episode": episode, "actor": record["actor"],
            "role": record["role"], "model_requested": record.get("model_requested", (wire or {}).get("model")),
            "model_returned": response.get("model"), "dispatched": dispatched,
            "model_identity_consistent": (response.get("model") == record.get("model_requested") == wire.get("model")
                if response.get("model") and record.get("model_requested") and wire else None),
            "dispatch_status_source": "explicit" if "dispatched" in record else "legacy_provider_fields",
            "request_sha256": tc.digest(wire) if wire else None,
            "wire_identity": "persisted" if "request" in record else "reconstructed" if wire else "unavailable",
            "tick": tick, "latest_history_observation_tick": max(observed_ticks, default=None),
            "input_tokens_measured": inp, "output_tokens_measured": out,
            "cached_input_tokens_measured": None, "latency_seconds_measured": latency,
            "charged_tokens_accounted": valid_count(record.get("charged_tokens")),
            "unknown_usage_reservation": (valid_count(record.get("charged_tokens"))
                if record.get("usage_status") == "unknown_reserved" else None),
            "usage_status": record.get("usage_status", "measured" if inp is not None and out is not None else "unavailable"),
            "format_repair": "format_repair" in view, "final_json_valid": json_valid,
            "actionproposal_validation": "unavailable_from_provider_transcript",
            "error_type": record.get("error_type"), "done_reason": response.get("done_reason")}


def summarize(records):
    if len({r["id"] for r in records}) != len(records):
        raise ValueError("Duplicate request identity; identical bodies are not separate identity keys")
    active = [r for r in records if r["dispatched"] is True]
    return {"records": len(records), "http_requests": len(active),
            "blocked_before_dispatch": sum(r["dispatched"] is False for r in records),
            "unknown_dispatch": sum(r["dispatched"] is None for r in records),
            "known_input_tokens": sum(r["input_tokens_measured"] or 0 for r in active),
            "known_output_tokens": sum(r["output_tokens_measured"] or 0 for r in active),
            "complete_usage_requests": sum(r["input_tokens_measured"] is not None and r["output_tokens_measured"] is not None for r in active),
            "missing_input_requests": sum(r["input_tokens_measured"] is None for r in active),
            "missing_output_requests": sum(r["output_tokens_measured"] is None for r in active),
            "unknown_reserved_tokens_accounted": sum(r["unknown_usage_reservation"] or 0 for r in active),
            "charged_tokens_accounted": sum(r["charged_tokens_accounted"] or 0 for r in active),
            "format_repair_requests": sum(r["format_repair"] for r in active),
            "http_latency_seconds_sum": sum(r["latency_seconds_measured"] or 0 for r in active),
            "missing_latency_requests": sum(r["latency_seconds_measured"] is None for r in active)}


def plan_context(source, saved):
    """Script first then second indexed reference; never read another actor/snapshot."""
    request = source["request"]
    if tc.digest(request) != saved["original_request_hash"]:
        raise ValueError("Historical context request changed")
    episode = (QUALIFIED_PATH.split("/")[-1] if saved["label"].startswith("swarm-qualified/")
               else saved["label"].split("/")[1])
    scope = Scope(saved["actor"], saved["role"], saved["tick"], episode)
    builder = ContextBuilder(json.loads(request["messages"][1]["content"]), scope)
    if builder.snapshot_id != saved["snapshot_id"]:
        raise ValueError("Snapshot identity changed")
    core = builder.initial()
    if builder.reconstruct() != json.loads(request["messages"][1]["content"]):
        raise ValueError("Context reconstruction changed")
    variants, retrievals, accumulated = [], [], []
    def add(envelope):
        wire = copy.deepcopy(request)
        wire["messages"][1]["content"] = text(envelope)
        tc.render(wire)
        variants.append(wire)
    add(core)
    refs = [e["ref"] for e in core["evidence_index"]["entries"]]
    unavailable = None
    for reference in refs[:2]:
        control = {"type": "NeedContext", "snapshot_id": builder.snapshot_id, "references": [reference]}
        try:
            result = builder.read([reference], caller=scope, snapshot_id=builder.snapshot_id)
        except AccessDenied as exc:
            unavailable = str(exc)
            break
        accumulated.extend(result)
        retrievals.append({"scripted": True, "reference": reference,
            "request_control": control, "request_control_bytes": len(text(control).encode()),
            "result_bytes": len(text(result).encode()), "result_sha256": tc.digest(result)})
        add({"core": core, "retrieved_records": copy.deepcopy(accumulated)})
    return {"label": saved["label"], "actor": scope.actor, "role": scope.role,
            "tick": scope.tick, "episode": episode, "frame": saved["frame"],
            "snapshot_id": builder.snapshot_id, "original_request_sha256": tc.digest(request),
            "original_input_tokens_offline": saved["tokens"]["original"],
            "withheld_sections": sum(c["class"] == "prohibited" for c in builder.classifications()),
            "information_equivalence": "not_established", "retrievals": retrievals,
            "additional_round_unavailable": unavailable or ("no_second_indexed_reference" if len(variants) < 3 else None),
            "requests": variants}


def model_scenario(inputs, *, rounds, final_output, retrieval_output, repairs=0):
    """Output is a supplied assumption; input includes repeated system/core and results."""
    if type(rounds) is not int or not 0 <= rounds <= 2 or len(inputs) <= rounds:
        raise ValueError("Unavailable or unbounded retrieval rounds")
    if type(repairs) is not int or not 0 <= repairs <= 1:
        raise ValueError("At most one hypothetical format repair")
    for n in inputs:
        tokens(n)
    for n in (final_output, retrieval_output):
        if tokens(n) > 512:
            raise ValueError("Output assumption exceeds preserved per-call limit")
    selected = inputs[:rounds + 1]
    # Repair context is unknown; final-input replay is explicitly a LOWER-DETAIL proxy,
    # not a measured repair prompt (actual repair error instructions add input).
    used_inputs = selected + [selected[-1]] * repairs
    output = final_output * (1 + repairs) + retrieval_output * rounds
    return {"retrieval_rounds": rounds, "format_repairs_assumed": repairs,
            "final_output_tokens_assumed": final_output, "retrieval_output_tokens_assumed": retrieval_output,
            "model_requests_assumed": len(used_inputs), "input_per_request_offline": used_inputs,
            "aggregate_input_tokens_offline": sum(used_inputs),
            "aggregate_output_tokens_assumed": output,
            "aggregate_tokens_estimated": sum(used_inputs) + output,
            "peak_input_tokens_offline": max(used_inputs),
            "peak_required_capacity": max(used_inputs) + 512 + 1024,
            "extra_input_from_retrieval": sum(selected[1:]),
            "retrieved_results_incremental_input": [selected[i] - selected[i-1] for i in range(1, len(selected))],
            "repair_input_is_proxy": bool(repairs), "latency_seconds": None,
            "safety_reservation_billed": False, "retrieval_behavior": "scripted_sensitivity_not_model_behavior"}


def compare(plan, counts, assumptions):
    if len(counts) != len(plan["requests"]):
        raise ValueError("Missing count results")
    inputs = []
    for request, counted in zip(plan["requests"], counts, strict=True):
        n = counted["input_tokens"]
        expected = tc.result(request, n)
        if any(counted.get(k) != value for k, value in expected.items()) or counted.get("tensors_skipped") is not True:
            raise ValueError("Counter identity or request mismatch")
        inputs.append(n)
    prices = [Pricing.from_config(p) for p in assumptions["pricing_scenarios"]]
    scenarios = []
    for final_output in assumptions["final_output_tokens"]:
        full = model_scenario([plan["original_input_tokens_offline"]], rounds=0, final_output=final_output,
                              retrieval_output=0)
        for rounds in range(len(inputs)):
            for repairs in assumptions["format_repair_sensitivity"]:
                scenario = model_scenario(inputs, rounds=rounds, final_output=final_output,
                    retrieval_output=assumptions["retrieval_output_tokens"], repairs=repairs)
                scenario["delta_input_vs_full"] = scenario["aggregate_input_tokens_offline"] - full["aggregate_input_tokens_offline"]
                scenario["delta_total_vs_full_same_final_output"] = scenario["aggregate_tokens_estimated"] - full["aggregate_tokens_estimated"]
                scenario["cost_scenarios"] = [{"full": quote(price, input_tokens=full["aggregate_input_tokens_offline"],
                    output_tokens=final_output, cached_input_tokens=assumptions["cached_input_tokens_assumed"]),
                    "v2": quote(price, input_tokens=scenario["aggregate_input_tokens_offline"],
                    output_tokens=scenario["aggregate_output_tokens_assumed"], cached_input_tokens=assumptions["cached_input_tokens_assumed"])} for price in prices]
                scenarios.append(scenario)
    return {**{k: v for k, v in plan.items() if k != "requests"},
            "request_measurements": [{"request_sha256": tc.digest(r), "input_tokens": n,
                "system_sha256": hashlib.sha256(r["messages"][0]["content"].encode()).hexdigest(),
                "schema_sha256": tc.digest(r["format"])} for r, n in zip(plan["requests"], inputs)],
            "scenarios": scenarios}


def cohort_totals(contexts, *, final_output, rounds, repairs=0):
    selected = []
    for row in contexts:
        choices = [s for s in row["scenarios"] if s["retrieval_rounds"] == rounds
            and s["format_repairs_assumed"] == repairs and s["final_output_tokens_assumed"] == final_output]
        if choices:
            selected.append((row, choices[0]))
    full_input = sum(r["original_input_tokens_offline"] for r, _ in selected)
    v2_input = sum(s["aggregate_input_tokens_offline"] for _, s in selected)
    return {"contexts": len(selected), "unavailable_contexts": len(contexts) - len(selected),
            "full_input_offline": full_input, "v2_input_offline": v2_input,
            "full_model_requests_assumed": len(selected),
            "v2_model_requests_assumed": sum(s["model_requests_assumed"] for _, s in selected),
            "full_output_assumed": final_output * len(selected),
            "v2_output_assumed": sum(s["aggregate_output_tokens_assumed"] for _, s in selected),
            "v2_more_total_tokens_contexts": sum(s["delta_total_vs_full_same_final_output"] > 0 for _, s in selected),
            "peak_v2_input": max((s["peak_input_tokens_offline"] for _, s in selected), default=None),
            "v2_latency": None, "not_an_episode_forecast": True}


async def build_report(root, assumptions):
    # Reuse immutable corpus loading/shape checks, not its optional live metadata tests.
    from tests.research.test_native_token_counting import historical_corpus, HISTORY_SPEC
    corpus = historical_corpus(root)
    qualified = root / QUALIFIED_PATH / "provider-transcripts.jsonl"
    if file_hash(qualified) != QUALIFIED_HASH:
        raise ValueError("Qualified Swarm transcript changed")
    qualified_rows = [json.loads(line) for line in qualified.read_text(encoding="utf-8").splitlines()]
    corpus += [{"label": f"swarm-qualified/request-{i}-{r['actor']}", "request": r["request"], "frame": False}
               for i, r in enumerate(qualified_rows)]
    sources = {row["label"]: row for row in corpus}
    saved_path = root / ".local/context-builder-v2/final-measurements.json"
    saved = json.loads(saved_path.read_text(encoding="utf-8"))
    if len(sources) != len(corpus) or len(saved["rows"]) != 85 or set(sources) != {r["label"] for r in saved["rows"]}:
        raise ValueError("Reviewed 85-context cohort changed")
    evidence, records, outcomes = {}, [], []
    for run in [*HISTORY_SPEC["runs"], {"path": QUALIFIED_PATH, "kind": "swarm-llm-pilot", "run_id": QUALIFIED_PATH.split("/")[-1]}]:
        base = root / run["path"]
        path = base / "provider-transcripts.jsonl"
        evidence[path.relative_to(root).as_posix()] = file_hash(path)
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        for i, row in enumerate(rows):
            label = (f"swarm-qualified/request-{i}-{row['actor']}" if base == qualified.parent else
                     f"{run['kind']}/{run['run_id']}/request-{i}-{row['role']}")
            records.append(ledger_record(row, episode=run["run_id"], index=i, request=sources[label]["request"]))
        meta_path = base / "metadata.json"
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        evidence[meta_path.relative_to(root).as_posix()] = file_hash(meta_path)
        result_path = base / ("bounded-e2e-result.json" if run["kind"] == "llm-e2e-acceptance" else
                              "hierarchy-pilot-result.json" if run["kind"] == "hierarchy-llm-pilot" else "swarm-pilot-result.json")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        evidence[result_path.relative_to(root).as_posix()] = file_hash(result_path)
        outcomes.append({"episode": run["run_id"], "architecture": metadata.get("architecture"),
            "qualification_recorded": result.get("assessment", result.get("outcome")),
            "termination_reason": metadata.get("termination_reason"), "ticks_recorded": metadata.get("tick"),
            "mission_success_recorded": metadata.get("metrics", {}).get("success"),
            "metrics_recorded": {k: metadata.get("metrics", {}).get(k) for k in
                ("invalid_actions", "attempted_actions", "research_formula_version", "completion_censored")},
            "not_scientific_result": True})
    plans = [plan_context(sources[row["label"]], row) for row in saved["rows"]]
    requests = [request for plan in plans for request in
                [sources[plan["label"]]["request"], *plan["requests"]]]
    # count_requests launches only pinned vocab-only helper, performs no HTTP.
    counts = []
    for offset in range(0, len(requests), tc.MAX_BATCH):
        counts += await tc.count_requests(requests[offset:offset + tc.MAX_BATCH])
    contexts, offset = [], 0
    for plan in plans:
        n = len(plan["requests"])
        original = sources[plan["label"]]["request"]
        original_count = counts[offset]
        expected = tc.result(original, plan["original_input_tokens_offline"])
        if any(original_count.get(k) != v for k, v in expected.items()) or original_count.get("tensors_skipped") is not True:
            raise ValueError("Saved full-context count no longer reproducible")
        row = compare(plan, counts[offset + 1:offset + 1 + n], assumptions)
        row["full_context_count_reproduced"] = True
        row["retrieval_output_tokens_assumed"] = assumptions["retrieval_output_tokens"]
        contexts.append(row)
        offset += n + 1
    groups = defaultdict(list)
    for record in records:
        groups[(record["episode"], record["actor"], record["role"])].append(record)
    aggregates = []
    prices = [Pricing.from_config(p) for p in assumptions["pricing_scenarios"]]
    for final in assumptions["final_output_tokens"]:
        for rounds in (0, 1, 2):
            for repairs in assumptions["format_repair_sensitivity"]:
                aggregate = {"final_output_tokens_assumed": final, "retrieval_rounds": rounds,
                "format_repairs_assumed": repairs,
                "all_snapshots": cohort_totals(contexts, final_output=final, rounds=rounds, repairs=repairs),
                "wire_records_only": cohort_totals([c for c in contexts if not c["frame"]], final_output=final, rounds=rounds, repairs=repairs)}
                for cohort in ("all_snapshots", "wire_records_only"):
                    totals = aggregate[cohort]
                    totals["cost_scenarios"] = [{"full": quote(price, input_tokens=totals["full_input_offline"],
                    output_tokens=totals["full_output_assumed"], cached_input_tokens=0),
                    "v2": quote(price, input_tokens=totals["v2_input_offline"],
                    output_tokens=totals["v2_output_assumed"], cached_input_tokens=0)} for price in prices]
                aggregates.append(aggregate)
    baseline_costs = []
    for price in prices:
        partials = [quote(price, input_tokens=r["input_tokens_measured"], output_tokens=r["output_tokens_measured"],
                          cached_input_tokens=assumptions["cached_input_tokens_assumed"])
                    for r in records if r["dispatched"] is True]
        baseline_costs.append({"pricing": price.label, "currency": price.currency,
            "known_component_cost": str(sum((Decimal(q["known_component_cost"]) for q in partials), Decimal(0))),
            "total_cost": None if any(not q["complete"] for q in partials) else str(sum(Decimal(q["total_cost"]) for q in partials)),
            "unknown_reservations_not_priced": True, "cached_usage_is_assumed": True})
    return {"version": VERSION, "live_calls": 0, "assumptions": assumptions,
        "assumptions_sha256": tc.digest(assumptions), "source_files_sha256": evidence,
        "measurement_file_sha256": file_hash(saved_path), "counter_identity": {k: counts[0][k] for k in
            ("counter_version", "renderer", "model", "model_digest", "gguf_sha256", "dll_sha256", "tokenizer")},
        "baseline_summary": summarize(records), "baseline_cost_scenarios": baseline_costs,
        "baseline_per_actor_episode": [{"episode": e, "actor": a, "role": role, **summarize(rows)}
                                       for (e, a, role), rows in sorted(groups.items())],
        "baseline_requests": records, "historical_outcomes": outcomes,
        "contexts": contexts, "sensitivity": aggregates,
        "limitations": ["85 snapshots are not 85 episodes; frames and wire records reported separately",
            "V2 system/schema retained as historical counting proxies; retrieval model protocol unqualified",
            "Retrieval references selected by script, not Qwen; no semantic savings claim",
            "90 audited relay sections remain withheld; identical information access unestablished",
            "V2 output, repairs, cache and latency unmeasured; no decision quality or scientific equivalence claim",
            "Historical cohort mixes source/configuration versions and interrupted runs; not a treatment comparison",
            "Safety reservations affect capacity/admission only; unknown provider reservations are not billed tokens"]}


def scaling_inputs():
    """Public neutral records only. No history truncation, fabricated repeats or agents.

    Self-observed snapshots use the real memory materializer. The growing ledger
    uses the benchmark's existing delivery/forwarding filter, NOT self-observation
    of somebody else's records. These are sizing inputs, not qualified decisions.
    """
    from types import SimpleNamespace
    from backend.app.knowledge import PrivateMemory
    from tests.research.context_experiments import large_neutral_benchmark as large
    from tests.research.context_experiments import neutral_quality_benchmark as bench
    from tests.research.context_experiments import local_qwen_compatibility as local
    from tests.research.context_experiments.context_archive import pack, restore
    data=large.dataset();case=large.cases(data)[0]
    own=sorted([r for r in data['records'] if r['source']==r['recipient']==case['reader']
                and r['observed_tick']==r['received_tick'] and r['received_tick']<=case['tick']],
               key=lambda r:r['observed_tick'])
    result=[]
    def add(label,level,view,records,tick,excluded):
        original=copy.deepcopy(view);scope=Scope(case['reader'],'worker',tick,'neutral-local-smoke')
        archive=pack(view,scope)
        if text(restore(archive,scope))!=text(original) or view!=original:
            raise ValueError('Lossless preservation failed')
        requests=[]
        for encoding,payload in (('full',view),('interned_v1',archive)):
            r=local.request();packet=json.loads(r['messages'][1]['content'])
            packet.update(encoding=encoding,decision_tick=tick,payload=payload)
            r['messages'][1]['content']=text(packet)
            # Count only through the unchanged qualified renderer. No dispatch,
            # no runtime context increase; capacities are assessed separately.
            r=local.dev.reference_request(r);tc.render(r);requests.append(r)
        result.append(dict(label=label,level=level,tick=tick,view=view,archive=archive,requests=requests,
            record_ids=[r['id'] for r in records],records_sha256=tc.digest(records),
            distinct_sources=sorted({r['source'] for r in records}),
            source_observation_receipt=[{k:r[k] for k in ('id','source','observed_tick','received_tick')} for r in records],
            records_outside_snapshot_scope=excluded,information_omitted_from_authorized_snapshot=0))
    for label,level,notes,tick in (('small_own_note',1,[own[2]],3),
            ('medium_own_notes',2,own[:3],3),('large_own_notes',3,own,20)):
        memory=PrivateMemory(case['reader'],SimpleNamespace(enabled=True,observation_delay=0,stale_after=10))
        native=dict(actor=case['reader'],sessions=[],known=dict(hostname=[],ip_address=[],subnet=[]),
                    scan_cache={},pending_action=None,pivot_enabled=False)
        for i,note in enumerate(notes):
            native['known']['hostname'].append(note['subject'])
            memory.observe(dict(tick=note['observed_tick'],evidence_id=f"{case['reader']}:{note['observed_tick']}:{i}",
                data={note['subject']:{'Maintenance note':copy.deepcopy(note)}}),native)
        memory.advance_clock(tick)
        view=memory.public_view({'objective':'read neutral maintenance notes'},{'remaining_team_tokens':6144});view['tick']=tick
        add(label,level,view,notes,tick,len(data['records'])-len(notes))
    for tick in (3,9,15,20):
        snapshot=copy.deepcopy(case);snapshot['tick']=tick
        prepared=bench.prepare(snapshot);records=list(prepared['authorized_records'].values())
        view=dict(actor=case['reader'],tick=tick,ledger=prepared['model_full'])
        add(f'ledger_step_{tick}',4,view,records,tick,len(data['records'])-len(records))
    return result


def scaling_report(counter):
    """Count complete envelopes with pinned assets; no HTTP or quality forecasts."""
    from tests.research.context_experiments import offline_vocab
    inputs=scaling_inputs();unique={tc.digest(r):r for item in inputs for r in item['requests']}
    requests=list(unique.values());counts=[]
    for start in range(0,len(requests),tc.MAX_BATCH):counts.extend(counter(requests[start:start+tc.MAX_BATCH]))
    offline_vocab.validate(requests,counts)
    measured={tc.digest(r):c for r,c in zip(requests,counts,strict=True)}
    rows=[];previous=set()
    for item in inputs:
        full,interned=[measured[tc.digest(r)] for r in item['requests']]
        ids=set(item['record_ids'])
        row={k:v for k,v in item.items() if k not in ('view','archive','requests')}
        row.update(full_input_tokens=full['input_tokens'],interned_input_tokens=interned['input_tokens'],
            input_tokens_saved=full['input_tokens']-interned['input_tokens'],
            full_user_bytes=len(item['requests'][0]['messages'][1]['content'].encode()),
            interned_user_bytes=len(item['requests'][1]['messages'][1]['content'].encode()),
            reference_count=len(item['archive']['references']),reconstructible=True,
            request_sha256=[tc.digest(r) for r in item['requests']],
            measurement='OFFLINE_RENDERED_INPUT_NOT_INFERENCE',output_tokens=None,latency_seconds=None,
            correctness=None,provenance_preserved=True,
            capacities={str(cap):{mode:dict(required_tokens=count['required_tokens'],
                fits=count['required_tokens']<=cap) for mode,count in (('full',full),('interned_v1',interned))}
                for cap in (4096,24576)})
        if item['level']==4:
            row.update(new_record_ids=sorted(ids-previous),retained_record_ids=sorted(ids & previous))
            previous=ids
        rows.append(row)
    growth=[r for r in rows if r['level']==4]
    return dict(version=SCALING_VERSION,rows=rows,live_calls=0,production_changes=False,
        counter_identity={k:counts[0][k] for k in ('renderer','model','model_digest','gguf_sha256','dll_sha256','tokenizer')},
        growth=dict(steps=len(growth),full_aggregate_input=sum(r['full_input_tokens'] for r in growth),
            interned_aggregate_input=sum(r['interned_input_tokens'] for r in growth),
            full_peak_input=max(r['full_input_tokens'] for r in growth),
            interned_peak_input=max(r['interned_input_tokens'] for r in growth),
            model_requests_if_one_per_snapshot=len(growth),actual_model_requests=0),
        output_reservation=512,safety_reservation=1024,reservations_are_usage=False,
        classification=dict(A='Identity, role, current state and constraints retained',
            B='Only exact equal containers interned; complete path references retained',
            C='Distinct source/time/identity records never merged',D='All snapshot history retained',
            E='Existing authorized neutral lookup remains separate and bounded',
            F='Unreceived, nonforwardable and foreign-recipient records remain excluded by existing preparation'),
        limitations=['No larger-context answer quality, output usage or latency measured.',
            'Packing may increase tokens when records are unique; no automatic router or fallback change.',
            'Capacity checks are offline admission calculations, not new live runtime qualification.',
            'Ledger updates retain distinct records, including conflicts and staleness; no semantic summarization.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assumptions", type=Path)
    parser.add_argument("--public-scaling", action="store_true", help="Offline public lossless sizing; no private corpus or inference")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    target = args.output.resolve()
    if not target.is_relative_to((tc.ROOT / ".local").resolve()) or target.exists():
        raise ValueError("Select a NEW ignored .local output; prior evidence is never overwritten")
    if args.public_scaling:
        if args.assumptions:parser.error('--public-scaling does not assume output tokens or prices')
        from tests.research.context_experiments.offline_vocab import count
        report=scaling_report(count)
    else:
        if not args.assumptions:parser.error('Historical analysis requires --assumptions')
        assumptions = json.loads(args.assumptions.read_text(encoding="utf-8"))
        if assumptions["version"] != VERSION or assumptions["cached_input_tokens_assumed"] != 0:
            raise ValueError("Expected explicit v1 assumptions; corpus cache usage is unavailable")
        report = asyncio.run(build_report(tc.ROOT, assumptions))
    report["implementation_sha256"] = {name: file_hash(Path(__file__).with_name(name)) for name in ("efficiency.py", "cost_accounting.py")}
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, sort_keys=True, indent=2)
    print(text({"output": str(target), "baseline": report.get("baseline_summary"),
                "contexts": len(report.get("contexts",report.get("rows",[]))), "live_calls": 0}))


if __name__ == "__main__":
    main()
