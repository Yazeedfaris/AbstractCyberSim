import copy
import asyncio
import json
from decimal import Decimal

import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments.context_archive import Scope
from tests.research.context_experiments.context_builder_v2 import AccessDenied, ContextBuilder
from tests.research.context_experiments.cost_accounting import Pricing, quote
from tests.research.context_experiments.efficiency import (
    ledger_record, summarize, plan_context, model_scenario, compare, cohort_totals,
    scaling_inputs, scaling_report,
)


def test_public_scaling_reuses_real_memory_and_qualified_medium_input_exactly():
    from tests.research.context_experiments import local_qwen_compatibility as local
    rows=scaling_inputs();assert len(rows)==7
    medium=rows[1]
    assert medium['record_ids']==['entry_v13','entry_k72','entry_f61']
    assert medium['view']==local.fixture()[1]
    for mode,request in zip(('full','interned_v1'),medium['requests'],strict=True):
        assert request==local.dev.reference_request(local.request(mode))
    assert len(rows[0]['record_ids'])==1 and len(rows[2]['record_ids'])==12


def test_public_scaling_preserves_every_value_without_inventing_permissions_or_repetition():
    from tests.research.context_experiments.context_archive import restore,text
    from tests.research.context_experiments import large_neutral_benchmark as large
    from tests.research.context_experiments import neutral_quality_benchmark as bench
    c=large.cases(large.dataset())[0]
    for row in scaling_inputs():
        scope=Scope('reader_a','worker',row['tick'],'neutral-local-smoke')
        assert text(restore(row['archive'],scope))==text(row['view'])
        assert row['information_omitted_from_authorized_snapshot']==0
        assert row['view'].get('native',{}).get('sessions',[])==[]
        if row['level']==4:
            c['tick']=row['tick'];p=bench.prepare(c)
            assert row['view']['ledger']==p['model_full']
            assert set(row['record_ids'])==set(p['authorized_records'])
            assert all(r['received_tick']<=row['tick'] for r in row['source_observation_receipt'])
    latest=scaling_inputs()[-1]
    assert len(latest['record_ids'])==24 and latest['records_outside_snapshot_scope']==3
    records={r['id']:r for r in latest['view']['ledger']['records']}
    assert records['entry_f61']['condition']!=records['entry_j31']['condition']
    assert records['entry_f61']['source']!=records['entry_j31']['source']
    assert records['entry_f61']['stale'] and not records['entry_j31']['stale']


def test_public_scaling_counts_complete_requests_separates_peak_aggregate_and_unknown_outputs(monkeypatch):
    import httpx
    def denied(*a,**k):pytest.fail('Public sizing must not make HTTP or inference calls')
    monkeypatch.setattr(httpx,'Client',denied);monkeypatch.setattr(httpx,'AsyncClient',denied)
    def mocked_counter(requests):
        return [dict(tc.result(r,len(tc.render(r))),tensors_skipped=True) for r in requests]
    report=scaling_report(mocked_counter)
    assert report==scaling_report(mocked_counter)
    growth=[r for r in report['rows'] if r['level']==4]
    assert report['growth']['full_aggregate_input']==sum(r['full_input_tokens'] for r in growth)
    assert report['growth']['full_peak_input']==max(r['full_input_tokens'] for r in growth)
    assert report['growth']['full_aggregate_input']>report['growth']['full_peak_input']
    assert report['growth']['actual_model_requests']==report['live_calls']==0
    assert not report['production_changes'] and not report['reservations_are_usage']
    assert all(r['correctness'] is r['output_tokens'] is r['latency_seconds'] is None for r in report['rows'])
    assert any(not r['capacities']['4096']['full']['fits'] for r in report['rows'])
    previous=set()
    for row in growth:
        ids=set(row['record_ids']);assert previous<=ids
        assert set(row['new_record_ids'])==ids-previous
        assert set(row['retained_record_ids'])==previous
        previous=ids


@pytest.mark.parametrize('defect',['incomplete','fingerprint'])
def test_public_scaling_rejects_untrusted_counter_results(defect):
    def mocked_counter(requests):
        rows=[dict(tc.result(r,100),tensors_skipped=True) for r in requests]
        if defect=='incomplete':return rows[:-1]
        rows[0]['gguf_sha256']='wrong';return rows
    with pytest.raises(tc.TokenCountingError):scaling_report(mocked_counter)


def test_public_scaling_requires_no_private_historical_files(monkeypatch):
    from pathlib import Path
    original=Path.read_bytes;original_text=Path.read_text
    def public_only(path):
        if '.local' in path.parts:pytest.fail('Public sizing attempted a private historical read')
        return original(path)
    monkeypatch.setattr(Path,'read_bytes',public_only)
    def public_text(path,*args,**kwargs):
        if '.local' in path.parts:pytest.fail('Public sizing attempted a private historical read')
        return original_text(path,*args,**kwargs)
    monkeypatch.setattr(Path,'read_text',public_text)
    def mocked_counter(requests):
        return [dict(tc.result(r,100),tensors_skipped=True) for r in requests]
    assert len(scaling_report(mocked_counter)['rows'])==7


def prices(**changes):
    return Pricing.from_config(dict(label="SYNTHETIC", currency="TEST", per_tokens=1000,
                                   input_price="1", output_price="2", **changes))


def assumptions():
    return {"final_output_tokens": [64, 128], "retrieval_output_tokens": 32,
            "format_repair_sensitivity": [0, 1], "cached_input_tokens_assumed": 0,
            "pricing_scenarios": [dict(label="synthetic", currency="TEST", per_tokens=1000,
                                      input_price="1", output_price="2")]}


def fixture():
    view = {"actor": "Red_0", "tick": 0, "history": [],
            "hosts": {"own-1": {"address": "LOCAL_ONLY_1"}, "own-2": {"address": "LOCAL_ONLY_2"}},
            "inbox": [{"sender": "Red_1", "recipient": "Red_0", "status": "pending",
                       "created_tick": 0, "due_tick": 1, "resolved_tick": None,
                       "payload": {"secret": "UNDELIVERED_MUST_NOT_APPEAR"}}]}
    request = {"model": tc.MODEL, "messages": [{"role": "system", "content": "neutral fixture"},
                {"role": "user", "content": json.dumps(view)}], "format": {"type": "object"},
               "stream": False, "think": False, "truncate": False, "shift": False,
               "options": {"temperature": 0, "num_predict": 512, "num_ctx": 24576}}
    scope = Scope("Red_0", "worker", 0, "episode")
    saved = {"label": "neutral/episode/request-0-worker", "actor": "Red_0", "role": "worker", "tick": 0,
             "snapshot_id": ContextBuilder(view, scope).snapshot_id, "frame": False,
             "original_request_hash": tc.digest(request), "tokens": {"original": 1000}}
    return {"request": request}, saved


def test_exact_decimal_pricing_and_cache_are_explicit():
    assert Decimal(quote(prices(), input_tokens=100, output_tokens=10)["total_cost"]) == Decimal(".12")
    p = prices(cached_input_price=".25")
    assert Decimal(quote(p, input_tokens=100, output_tokens=10, cached_input_tokens=40)["total_cost"]) == Decimal(".09")
    assert quote(prices(), input_tokens=100, output_tokens=10, cached_input_tokens=40)["total_cost"] is None
    assert quote(p, input_tokens=100, output_tokens=10, cached_input_tokens=None)["total_cost"] is None


@pytest.mark.parametrize("field,value", [("input_tokens", -1), ("output_tokens", True), ("input_tokens", 1.5),
                                         ("cached_input_tokens", 101)])
def test_invalid_usage_rejected(field, value):
    data = dict(input_tokens=100, output_tokens=10, cached_input_tokens=0)
    data[field] = value
    with pytest.raises(ValueError):
        quote(prices(), **data)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-1", True])
def test_invalid_prices_rejected(value):
    with pytest.raises(ValueError):
        Pricing.from_config(dict(label="x", currency="TEST", per_tokens=1000, input_price=value, output_price="1"))


def test_missing_usage_partial_components_not_free_or_reserved_billing():
    q = quote(prices(), input_tokens=100, output_tokens=None)
    assert q["total_cost"] is None and not q["complete"] and Decimal(q["known_component_cost"]) == Decimal(".1")
    q = quote(prices(), input_tokens=None, output_tokens=None)
    assert q["total_cost"] is None


def test_coordinator_repairs_unknown_reservations_and_blocked_calls():
    worker = {"actor": "Red_0", "role": "worker", "input": {"format_repair": {}},
              "dispatched": True, "response": {"prompt_eval_count": 100, "eval_count": 10},
              "latency_seconds": 2, "charged_tokens": 110}
    coordinator = {"actor": "Coordinator", "role": "coordinator", "input": {}, "dispatched": True,
                   "usage_status": "unknown_reserved", "charged_tokens": 2000, "latency_seconds": 5}
    blocked = {"actor": "Red_0", "role": "worker", "input": {}, "dispatched": False}
    records = [ledger_record(r, episode="one", index=i) for i, r in enumerate([worker, coordinator, blocked])]
    s = summarize(records)
    assert s["http_requests"] == 2 and s["blocked_before_dispatch"] == 1
    assert s["known_input_tokens"] == 100 and s["known_output_tokens"] == 10
    assert s["unknown_reserved_tokens_accounted"] == 2000 and s["charged_tokens_accounted"] == 2110
    assert s["format_repair_requests"] == 1 and s["missing_input_requests"] == 1
    assert s["http_latency_seconds_sum"] == 7


def test_identity_not_request_body_deduplication():
    row = {"actor": "Red_0", "role": "worker", "input": {}, "dispatched": True}
    a = ledger_record(row, episode="one", index=0, request={"same": "body"})
    b = ledger_record(row, episode="one", index=1, request={"same": "body"})
    assert a["request_sha256"] == b["request_sha256"] and summarize([a, b])["http_requests"] == 2
    with pytest.raises(ValueError, match="Duplicate"):
        summarize([a, a])


def test_legacy_dispatch_and_partial_usage_preserved():
    row = dict(actor="Red_0", role="worker", input={}, latency_seconds=1, charged_tokens=1000,
               usage_status="unknown_reserved", response={"prompt_eval_count": 25})
    r = ledger_record(row, episode="one", index=0)
    assert r["dispatched"] is True and r["input_tokens_measured"] == 25 and r["output_tokens_measured"] is None
    del row["latency_seconds"]
    assert ledger_record(row, episode="one", index=0)["dispatched"] is None


def test_two_retrievals_count_all_calls_and_no_safety_as_usage():
    s = model_scenario([100, 200, 300], rounds=2, final_output=64, retrieval_output=32)
    assert s["model_requests_assumed"] == 3 and s["aggregate_input_tokens_offline"] == 600
    assert s["aggregate_output_tokens_assumed"] == 128 and s["aggregate_tokens_estimated"] == 728
    assert s["peak_required_capacity"] == 1836 and not s["safety_reservation_billed"]
    assert s["extra_input_from_retrieval"] == 500 and s["retrieved_results_incremental_input"] == [100, 100]
    repaired = model_scenario([100, 200], rounds=1, final_output=64, retrieval_output=32, repairs=1)
    assert repaired["model_requests_assumed"] == 3 and repaired["repair_input_is_proxy"]


@pytest.mark.parametrize("changes", [dict(rounds=3), dict(rounds=2), dict(repairs=2), dict(final_output=513)])
def test_bounded_assumptions(changes):
    args = dict(rounds=1, final_output=64, retrieval_output=32, repairs=0)
    args.update(changes)
    with pytest.raises(ValueError):
        model_scenario([100, 200], **args)


def test_two_round_envelopes_are_cumulative_scoped_and_leave_source_unchanged():
    source, saved = fixture()
    before = copy.deepcopy(source)
    p = plan_context(source, saved)
    assert source == before and len(p["requests"]) == 3
    first = json.loads(p["requests"][1]["messages"][1]["content"])
    second = json.loads(p["requests"][2]["messages"][1]["content"])
    assert len(first["retrieved_records"]) == 1 and len(second["retrieved_records"]) == 2
    assert "UNDELIVERED_MUST_NOT_APPEAR" not in json.dumps(p["requests"])
    assert p["withheld_sections"] == 1 and p["information_equivalence"] == "not_established"
    for r in p["requests"]:
        assert r["messages"][0] == source["request"]["messages"][0]
        assert r["format"] == source["request"]["format"] and r["options"]["num_ctx"] == 24576


@pytest.mark.parametrize("mutation", ["actor", "role", "snapshot", "hash"])
def test_wrong_actor_role_snapshot_or_request_rejects(mutation):
    source, saved = fixture()
    if mutation == "actor": saved["actor"] = "Red_1"
    if mutation == "role": saved["role"] = "coordinator"
    if mutation == "snapshot": saved["snapshot_id"] = "wrong"
    if mutation == "hash": saved["original_request_hash"] = "wrong"
    with pytest.raises((ValueError, AccessDenied)):
        plan_context(source, saved)


def test_comparison_reproducible_and_counts_bound_to_requests():
    source, saved = fixture()
    p = plan_context(source, saved)
    counts = [tc.result(r, n, tensors_skipped=True) for r, n in zip(p["requests"], [100, 200, 300])]
    a = compare(p, counts, assumptions())
    assert json.dumps(a, sort_keys=True) == json.dumps(compare(p, counts, assumptions()), sort_keys=True)
    assert len(a["scenarios"]) == 12
    a["retrieval_output_tokens_assumed"] = 32
    total = cohort_totals([a], final_output=64, rounds=2)
    assert total["v2_input_offline"] == 600 and total["v2_output_assumed"] == 128
    counts[1]["request_sha256"] = "other-actor-request"
    with pytest.raises(ValueError, match="identity"):
        compare(p, counts, assumptions())


def test_missing_second_round_not_invented():
    source, saved = fixture()
    p = plan_context(source, saved)
    p["requests"] = p["requests"][:1]
    row = compare(p, [tc.result(p["requests"][0], 100, tensors_skipped=True)], assumptions())
    row["retrieval_output_tokens_assumed"] = 32
    total = cohort_totals([row], final_output=64, rounds=2)
    assert total["contexts"] == 0 and total["unavailable_contexts"] == 1


def test_complete_report_no_http_and_deterministic(monkeypatch, tmp_path):
    """Synthetic 85-context cohort verifies aggregation without private evidence/ABI."""
    import httpx
    from tests.research.context_experiments import efficiency as ef
    import sys
    from types import SimpleNamespace
    source, saved = fixture()
    corpus, measurements, transcript = [], [], []
    for i in range(81):
        label = f"neutral/episode/request-{i}-worker"
        corpus.append({"label": label, "request": source["request"], "frame": False})
        measurements.append({**saved, "label": label})
        transcript.append(dict(actor="Red_0", role="worker", input={}, request=source["request"],
            dispatched=True, model_requested=tc.MODEL, charged_tokens=1100, latency_seconds=1,
            response=dict(model=tc.MODEL, prompt_eval_count=1000, eval_count=100)))
    qualified_path = tmp_path / ef.QUALIFIED_PATH
    qualified_path.mkdir(parents=True)
    wire_file = qualified_path / 'provider-transcripts.jsonl'
    wire_file.write_text('\n'.join(json.dumps(r) for r in transcript[:4]), encoding='utf-8')
    for i in range(4):
        label = f"swarm-qualified/request-{i}-Red_0"
        scope = Scope('Red_0', 'worker', 0, ef.QUALIFIED_PATH.split('/')[-1])
        view = json.loads(source['request']['messages'][1]['content'])
        measurements.append({**saved, 'label': label, 'snapshot_id': ContextBuilder(view, scope).snapshot_id})
    run = tmp_path / '.local/synthetic/runs/episode'
    run.mkdir(parents=True)
    (run / 'provider-transcripts.jsonl').write_text('\n'.join(json.dumps(r) for r in transcript), encoding='utf-8')
    for directory, filename in [(run, 'swarm-pilot-result.json'), (qualified_path, 'swarm-pilot-result.json')]:
        (directory / 'metadata.json').write_text(json.dumps({'tick': 0, 'metrics': {'success': False}}))
        (directory / filename).write_text(json.dumps({'assessment': 'SYNTHETIC_NOT_LIVE'}))
    measure = tmp_path / '.local/context-builder-v2/final-measurements.json'
    measure.parent.mkdir(parents=True)
    measure.write_text(json.dumps({'rows': measurements}))
    monkeypatch.setattr(ef, 'QUALIFIED_HASH', ef.file_hash(wire_file))
    # Avoid importing a history module that probes private artifacts at import
    # time. This unit test supplies its complete synthetic corpus explicitly.
    history=SimpleNamespace(historical_corpus=lambda root:copy.deepcopy(corpus),
        HISTORY_SPEC={'runs':[{'path':'.local/synthetic/runs/episode','kind':'neutral','run_id':'episode'}]})
    monkeypatch.setitem(sys.modules,'tests.research.test_native_token_counting',history)
    def forbidden(*a, **k):
        pytest.fail('Offline report attempted HTTP')
    monkeypatch.setattr(httpx, 'AsyncClient', forbidden)
    async def counter(requests):
        assert len(requests) <= tc.MAX_BATCH
        return [tc.result(r, 1000 if tc.digest(r) == saved['original_request_hash'] else 200,
                          tensors_skipped=True) for r in requests]
    monkeypatch.setattr(tc, 'count_requests', counter)
    first = asyncio.run(ef.build_report(tmp_path, assumptions()))
    second = asyncio.run(ef.build_report(tmp_path, assumptions()))
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
    assert first['live_calls'] == 0 and first['baseline_summary']['http_requests'] == 85
    assert all(row['full_context_count_reproduced'] for row in first['contexts'])
    assert len(first['sensitivity']) == 12
    assert first['sensitivity'][0]['all_snapshots']['cost_scenarios'][0]['v2']['complete']
