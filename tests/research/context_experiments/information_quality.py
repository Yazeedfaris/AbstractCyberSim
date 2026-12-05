"""Offline, researcher-only coverage audit. No inference, engine, or permissions.

Coverage is exact JSON leaf-slot retention, not semantic decision sufficiency.
Records are evidence-bearing dictionary OCCURRENCES, not unique observations.
Private values stay out of reports: paths, counts and fingerprints only.
"""
import argparse
import copy
import json
from collections import Counter, defaultdict
from pathlib import Path

from backend.app import token_counting as tc
from tests.research.context_experiments.context_archive import Scope, pack, restore
from tests.research.context_experiments.context_builder_v2 import ContextBuilder, AccessDenied
from tests.research.context_experiments.efficiency import QUALIFIED_PATH, QUALIFIED_HASH, file_hash
from tests.research.context_experiments.relay_audit import verify_chain, matches_disclosed_field

VERSION = "context_information_quality_v1"
PROVENANCE = {"evidence_id", "evidence_ids", "origin", "origins", "source", "confirmation"}
TIMES = {"tick", "observed_tick", "received_tick", "last_tick", "created_tick", "due_tick", "resolved_tick"}


def pointer(path):
    return "/" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in path)


def nodes(value, path=()):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from nodes(child, (*path, key))
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from nodes(child, (*path, i))


def leaves(value, path=()):
    return {p: tc.digest(v) for p, v in nodes(value, path) if not isinstance(v, (dict, list)) or not v}


def initial_slots(view, builder):
    core = builder.initial()
    # Restore ONLY the existing reversible candidate-default projection for the
    # semantic accounting view. This never changes core/model-facing data.
    semantic = copy.deepcopy(core)
    for path, candidates in (builder.candidate_projection or {}).get("canonical_candidates", {}).items():
        parts = path.split("/")[1:]
        current = semantic
        for part in parts[:-1]:
            current = current[int(part)] if isinstance(current, list) else current[part]
        current[parts[-1]] = copy.deepcopy(candidates)
    def mapped(document):
        result = leaves(document)
        # Filtering messages can move list indices. Bind by unambiguous ID,
        # retaining each original path, rather than calling a shifted row lost.
        for name in ("inbox", "delivered_reports"):
            if name not in view:
                continue
            result = {p: h for p, h in result.items() if not p or p[0] != name}
            if view[name] == [] and document.get(name) == []:
                result[(name,)] = tc.digest([])
            for i, original in enumerate(view[name]):
                matches = [m for m in document.get(name, []) if original.get("id") is not None and m.get("id") == original["id"]]
                if len(matches) == 1:
                    result.update(leaves(matches[0], (name, i)))
        return result
    return mapped(core), mapped(semantic)


def record_nodes(view):
    return [(path, value) for path, value in nodes(view) if isinstance(value, dict)
            and (isinstance(value.get("evidence_id"), str) or bool(value.get("evidence_ids")))
            and any(k in value for k in ("origin", "origins", "source", "observed_tick", "last_tick"))]


def measure_slots(original, available, records):
    retained = {p for p, h in original.items() if available.get(p) == h}
    metadata = {p for p in original if any(part in PROVENANCE for part in p)}
    timestamps = {p for p in original if any(part in TIMES for part in p)}
    complete = []
    for path, record in records:
        required = set(leaves(record, path))
        if required <= retained:
            complete.append((path, record))
    return {"field_slots": len(retained), "field_slots_total": len(original),
            "evidence_record_occurrences_complete": len(complete), "evidence_record_occurrences_total": len(records),
            "provenance_slots": len(retained & metadata), "provenance_slots_total": len(metadata),
            "timestamp_slots": len(retained & timestamps), "timestamp_slots_total": len(timestamps),
            "conflict_or_contradiction_records_complete": sum(r.get("conflict") is True or bool(r.get("contradicts")) for _, r in complete),
            "conflict_or_contradiction_records_total": sum(r.get("conflict") is True or bool(r.get("contradicts")) for _, r in records),
            "explicitly_stale_records_complete": sum(r.get("stale") is True for _, r in complete),
            "explicitly_stale_records_total": sum(r.get("stale") is True for _, r in records)}


def audit_context(view, scope):
    archive = pack(view, scope)
    stored = restore(archive, scope)
    builder = ContextBuilder(view, scope)
    if tc.digest(stored) != tc.digest(view) or tc.digest(builder.reconstruct()) != tc.digest(view):
        raise ValueError("Storage integrity mismatch")
    original = leaves(view)
    raw, initial = initial_slots(view, builder)
    records = record_nodes(view)
    # The prototype's path strings are not RFC6901 pointers. Bind them to
    # original tuples; ambiguous slash-containing keys never imply permission.
    path_index = defaultdict(list)
    for path, value in nodes(view):
        path_index["/" + "/".join(map(str, path))].append((path, value))
    authorized, withheld, empty = {}, {}, set()
    classes, ambiguous = builder.classifications(), []
    by_reference = {}
    for row in classes:
        if row["class"] not in ("retrievable", "prohibited", "excluded_empty"):
            continue
        matches = path_index[row["path"]]
        if len(matches) != 1:
            ambiguous.append(row["path"])
            continue
        path, value = matches[0]
        subset = leaves(value, path)
        if row["class"] == "excluded_empty":
            empty.update(subset)
        elif row["class"] == "retrievable":
            authorized.update(subset)
            by_reference[row["reference"]] = (path, value)
        else:
            withheld.update(subset)
    stages = {"full": original, "initial_wire": raw, "initial_semantic_defaults": initial,
              "stored_reversible_archive": leaves(stored), "authorized_archive_only": authorized,
              "initial_plus_authorized_archive": {**initial, **authorized}, "withheld_only": withheld}
    pages = builder.initial()["evidence_index"]["entries"]
    scenarios, retrieved, retrieval_rows = [], {}, []
    for rounds in (0, 1, 2):
        if rounds:
            if len(pages) < rounds:
                scenarios.append({"rounds": rounds, "status": "reference_unavailable"})
                continue
            reference = pages[rounds-1]["ref"]
            try:
                result = builder.read([reference], caller=scope, snapshot_id=builder.snapshot_id)
            except AccessDenied as exc:
                scenarios.append({"rounds": rounds, "status": str(exc)})
                continue
            path_value = by_reference.get(reference)
            if path_value is None:
                scenarios.append({"rounds": rounds, "status": "ambiguous_source_path"})
                continue
            path, value = path_value
            if len(result) != 1 or tc.digest(result[0]["value"]) != tc.digest(value):
                raise ValueError("Retrieved record differs from source")
            subset = leaves(result[0]["value"], path)
            retrieved.update(subset)
            retrieval_rows.append({"reference": reference, "path": pointer(path), "value_sha256": tc.digest(value), "field_slots": len(subset)})
        available = {**initial, **retrieved}
        scenarios.append({"rounds": rounds, "status": "available", "scripted": True,
            "retrieved_records": copy.deepcopy(retrieval_rows),
            "actually_retrieved": measure_slots(original, retrieved, records),
            "presentation": measure_slots(original, available, records)})
        stages[f"scenario_{rounds}"] = available
    queries = []
    # Bounded researcher-side record questions. No candidate/action evaluation.
    selected = records[:3] + ([records[-1]] if len(records) > 3 else [])
    for path, record in selected:
        required = leaves(record, path)
        query = {"question": "Return this record's stored fields, original source and observation/receipt times, or report insufficient information",
                 "record_path": pointer(path), "expected_record_sha256": tc.digest(record),
                 "source_metadata_present": bool(record.get("origin") or record.get("origins")),
                 "observation_time_present": type(record.get("observed_tick", record.get("last_tick"))) is int,
                 "receipt_time_present": type(record.get("received_tick")) is int,
                 "explicit_stale": record.get("stale"), "conflict_or_contradiction": bool(record.get("conflict") or record.get("contradicts")),
                 "representations": {}}
        for name in ("full", "scenario_0", "scenario_1", "scenario_2"):
            available = stages.get(name)
            matched = {p for p, h in required.items() if available is not None and available.get(p) == h}
            rounds = int(name[-1]) if name.startswith("scenario_") else 0
            used = scenarios[rounds].get("retrieved_records", []) if name.startswith("scenario_") else []
            unnecessary = sum(not any(p == path_value or p[:len(path_value)] == path_value for p in required)
                              for path_value in [by_reference[r["reference"]][0] for r in used])
            query["representations"][name] = {"field_slots_found": len(matched), "field_slots_required": len(required),
                "record_complete": available is not None and len(matched) == len(required),
                "missing_required_fields": [pointer(p) for p in required if p not in matched],
                "unnecessary_retrievals_for_this_question": unnecessary,
                "model_answer_correctness": None}
        queries.append(query)
    partitions = Counter()
    for p, h in original.items():
        category = ("initial" if initial.get(p) == h else "authorized_archive_not_initial" if authorized.get(p) == h
            else "withheld" if withheld.get(p) == h else "excluded_empty_container" if p in empty else "unmapped_or_unrepresented")
        partitions[category] += 1
    def implicit_own_source(record):
        ids = [record["evidence_id"]] if "evidence_id" in record else record.get("evidence_ids", [])
        return record.get("source") == "self_observed" and bool(ids) and all(eid.split(":",1)[0] == scope.actor for eid in ids)
    metadata_profile = {"records": len(records),
        "origin_not_explicit_in_record": sum(not (r.get("origin") or r.get("origins")) for _, r in records),
        "own_source_bound_by_recipient_and_ids": sum(not (r.get("origin") or r.get("origins")) and implicit_own_source(r) for _, r in records),
        "missing_observation_time": sum(type(r.get("observed_tick", r.get("last_tick"))) is not int for _, r in records),
        "missing_receipt_time": sum(type(r.get("received_tick")) is not int for _, r in records),
        "staleness_flag_unavailable": sum(type(r.get("stale")) is not bool for _, r in records)}
    return {"snapshot_id": builder.snapshot_id, "source_sha256": tc.digest(view),
        "coverage": {name: measure_slots(original, slots, records) for name, slots in stages.items()},
        "archive_records_authorized": len(by_reference), "withheld_sections": sum(c["class"] == "prohibited" for c in classes),
        "withheld_reasons": dict(Counter(c["reason"] for c in classes if c["class"] == "prohibited")),
        "field_partition": dict(partitions), "original_record_metadata": metadata_profile,
        "ambiguous_source_paths": sorted(set(ambiguous)), "retrieval_scenarios": scenarios,
        "questions": queries, "storage_implies_information_equivalence": False}


def relay_classification(proof):
    if not proof:
        return "unavailable_information"
    checks = proof.get("checks", [])
    if proof.get("fully_confirmed") and checks and all(c.get("confirmed") for c in checks):
        return "fully_supported_forwarding_chain"
    reasons = [c.get("reason", "") for c in checks]
    if not proof.get("record_timing_valid", False) or any("time" in r for r in reasons):
        return "ambiguous_timing"
    if checks and all(c.get("confirmed") for c in checks):
        return "supported_delivery_authorization_unresolved"
    return "missing_provenance"


def load_corpus(root):
    from tests.research.test_native_token_counting import historical_corpus, HISTORY_SPEC
    corpus = historical_corpus(root)
    qualified = root / QUALIFIED_PATH / "provider-transcripts.jsonl"
    if file_hash(qualified) != QUALIFIED_HASH:
        raise ValueError("Qualified transcript changed")
    corpus += [{"label": f"swarm-qualified/request-{i}-{row['actor']}", "request": row["request"]}
        for i, row in enumerate(map(json.loads, qualified.read_text(encoding="utf-8").splitlines()))]
    return {r["label"]: r for r in corpus}, HISTORY_SPEC


def recheck_relays(root, rows, corpus, spec, saved_proofs):
    """Source observations stay researcher-only; never passed to context retrieval."""
    original_proofs = {(r["context"], r["path"]): r for r in saved_proofs["relay_sections"]}
    results, cache = [], {}
    for row in rows:
        denied = [c for c in row["classifications"] if c["class"] == "prohibited"]
        if not denied:
            continue
        run_id = row["label"].split("/")[1]
        if run_id not in cache:
            matches = [run for run in spec["runs"] if run["run_id"] == run_id]
            if len(matches) != 1:
                raise ValueError("Missing explicit relay source run")
            base = root / matches[0]["path"]
            frames = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((base / "frames").glob("*.json"))]
            reports, observations, receipts = [], {}, {}
            for frame in frames:
                reports.extend(m for m in frame["messages"] if m["recipient"] == "Coordinator" and m["status"] == "delivered")
                for actor, obs in frame["observations"].items():
                    observations[(actor, obs["evidence_id"])] = obs
                for actor, view in frame["private_views"].items():
                    for r in view.get("beliefs", {}).get("history", []):
                        if r.get("source") == "self_observed" and r.get("origin") == actor:
                            key = actor, r["evidence_id"]
                            receipts[key] = min(receipts.get(key, r["received_tick"]), r["received_tick"])
            events = [json.loads(line) for line in (base / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            cache[run_id] = observations, receipts, reports, events
        observations, receipts, reports, events = cache[run_id]
        view = json.loads(corpus[row["label"]]["request"]["messages"][1]["content"])
        paths = defaultdict(list)
        for path, value in nodes(view):
            paths["/" + "/".join(map(str, path))].append(value)
        for denied_row in denied:
            path = denied_row["path"]
            values = paths[path]
            if len(values) != 1:
                raise ValueError("Ambiguous relay path")
            value = values[0]
            previous = original_proofs.get((row["label"], path))
            if not previous or previous["record_sha256"] != tc.digest(value):
                raise ValueError("Historical relay proof no longer binds original record")
            ids = [value["evidence_id"]] if "evidence_id" in value else value.get("evidence_ids", [])
            checks, original = [], []
            for eid in ids:
                actor = eid.split(":", 1)[0]
                obs = observations.get((actor, eid))
                if obs is None:
                    checks.append({"confirmed": False, "reason": "source_observation_missing"})
                    continue
                original.append(obs)
                checks.append(verify_chain(evidence_id=eid, origin=actor, recipient=row["actor"], decision_tick=row["tick"],
                    observed_tick=obs["tick"], source_receipt_tick=receipts.get((actor, eid)), reports=reports,
                    assignments=view.get("inbox", []), accepted_events=events))
            if "fields" in value:
                host = path.rsplit("/", 1)[1]
                match = all(any(matches_disclosed_field(field, data, o.get("data", {}).get(host, {}).get(field))
                    for o in original) for field, data in value["fields"].items())
            else:
                match = any(matches_disclosed_field(value.get("field"), value.get("value"),
                    o.get("data", {}).get(value.get("host"), {}).get(value.get("field"))) for o in original)
            observed = value.get("observed_tick", value.get("last_tick"))
            received = value.get("received_tick")
            timing = type(observed) is int and type(received) is int and 0 <= observed <= received <= row["tick"]
            origin = (value.get("origin") in [eid.split(":", 1)[0] for eid in ids] if value.get("origin") else
                      set(value.get("origins", [])) == {eid.split(":", 1)[0] for eid in ids})
            proof = {"checks": checks, "record_timing_valid": timing,
                "fully_confirmed": bool(checks) and all(c["confirmed"] for c in checks) and timing and match and origin}
            results.append({"context": row["label"], "path": path, "record_sha256": tc.digest(value),
                "chain_classification": relay_classification(proof), "chain_checks": checks,
                "source_values_verified": match, "origin_verified": origin,
                "prototype_authorization": "withheld", "permission_expanded": False})
    return results


def build_report(root):
    corpus, spec = load_corpus(root)
    measured_path = root / ".local/context-builder-v2/final-measurements.json"
    costs_path = root / ".local/context-efficiency-v1/final-report.json"
    proof_path = root / ".local/context-final-integrity/forensics-final.json"
    measured = json.loads(measured_path.read_text(encoding="utf-8"))
    costs = json.loads(costs_path.read_text(encoding="utf-8"))
    cost_integrity = json.loads((root / ".local/context-efficiency-v1/integrity.json").read_text(encoding="utf-8"))
    if file_hash(costs_path) != cost_integrity["report_sha256"] or costs["version"] != "context_efficiency_offline_v1":
        raise ValueError("Saved cost report integrity/version mismatch")
    saved_proofs = json.loads(proof_path.read_text(encoding="utf-8"))
    by_label = {r["label"]: r for r in costs["contexts"]}
    if len(corpus) != 85 or set(corpus) != set(by_label) or len(measured["rows"]) != 85:
        raise ValueError("Historical cohort changed")
    result = []
    for row in measured["rows"]:
        request = corpus[row["label"]]["request"]
        if tc.digest(request) != row["original_request_hash"] or tc.digest(request) != by_label[row["label"]]["original_request_sha256"]:
            raise ValueError("Coverage/cost input identity mismatch")
        episode = QUALIFIED_PATH.split("/")[-1] if row["label"].startswith("swarm-qualified/") else row["label"].split("/")[1]
        audit = audit_context(json.loads(request["messages"][1]["content"]), Scope(row["actor"], row["role"], row["tick"], episode))
        if audit["snapshot_id"] != row["snapshot_id"] or audit["snapshot_id"] != by_label[row["label"]]["snapshot_id"]:
            raise ValueError("Coverage/cost snapshot identity mismatch")
        comparisons = []
        for rounds in (0, 1, 2):
            choice = next((s for s in by_label[row["label"]]["scenarios"] if s["retrieval_rounds"] == rounds
                and s["format_repairs_assumed"] == 0 and s["final_output_tokens_assumed"] == 64), None)
            retrieved = next(s for s in audit["retrieval_scenarios"] if s["rounds"] == rounds)
            expected_refs = [r["reference"] for r in by_label[row["label"]]["retrievals"][:rounds]]
            if retrieved["status"] == "available" and [r["reference"] for r in retrieved["retrieved_records"]] != expected_refs:
                raise ValueError("Cost and retrieval scenarios differ")
            comparisons.append({"rounds": rounds, "cost_projection": choice,
                "information_coverage": retrieved.get("presentation"), "retrieval_status": retrieved["status"],
                "model_answer_accuracy": None, "cost_per_correct_model_answer": None, "latency_per_model_answer": None})
        result.append({"label": row["label"], "actor": row["actor"], "role": row["role"], "tick": row["tick"],
            "frame": row["frame"], **audit, "cost_information_comparison": comparisons})
    relays = recheck_relays(root, measured["rows"], corpus, spec, saved_proofs)
    totals = defaultdict(Counter)
    question_totals = defaultdict(Counter)
    for row in result:
        for stage, metrics in row["coverage"].items():
            totals[stage].update(metrics)
        for query in row["questions"]:
            for name, answer in query["representations"].items():
                question_totals[name].update({"questions": 1, "complete_record_available": int(answer["record_complete"]),
                    "missing_field_slots": len(answer["missing_required_fields"]),
                    "unnecessary_retrievals": answer["unnecessary_retrievals_for_this_question"]})
    return {"version": VERSION, "model_calls": 0, "native_episodes": 0,
        "measurement_scope": "leaf-slot equality and scripted record answerability, NOT model decision quality",
        "input_sha256": {str(p.relative_to(root)): file_hash(p) for p in (measured_path, costs_path, proof_path)},
        "historical_baseline_usage": costs["baseline_summary"], "pricing_assumptions": costs["assumptions"],
        "historical_cost_sensitivity": costs["sensitivity"], "contexts": result,
        "coverage_totals": {k: dict(v) for k, v in sorted(totals.items())},
        "question_answerability_totals": {k: dict(v) for k, v in sorted(question_totals.items())},
        "relay_sections": relays, "relay_classifications": dict(Counter(r["chain_classification"] for r in relays)),
        "permission_changes": False, "production_changes": False,
        "limitations": ["JSON field retention is not semantic sufficiency or model accuracy",
            "Counts are repeated field/record occurrences across snapshots, not independent samples",
            "All archived records classified eligible is not bounded two-round model visibility",
            "First-page references are scripted and may be irrelevant to an audit question",
            "Relay chain support and current prototype authorization are separate axes",
            "Costs reuse saved exact-envelope counts; no tokenizer or Ollama metadata API is called here"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to((tc.ROOT / ".local").resolve()) or output.exists():
        raise ValueError("Use a NEW ignored .local report; historical evidence cannot be overwritten")
    report = build_report(tc.ROOT)
    report["implementation_sha256"] = file_hash(Path(__file__))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, sort_keys=True, indent=2)
    print(json.dumps({"output": str(output), "contexts": len(report["contexts"]), "relays": report["relay_classifications"], "model_calls": 0}))


if __name__ == "__main__":
    main()
