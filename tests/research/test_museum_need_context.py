import asyncio
import json

import pytest
from pydantic import ValidationError

from tests.research.context_experiments.museum_need_context import (
    CatalogNote, Limits, NeedContext, Observation, ProtocolError, Receipt, Scope,
    Snapshot, TeamBudget, run_script,
)


@pytest.fixture
def catalog():
    scope = Scope("gallery", "reader-a", 8)
    own = Observation("tag", "reader-a", "vase", 2, "Blue glaze per the label.")
    peer = Observation("photo", "reader-b", "vase", 6, "Photo shows green.")
    another = Observation("photo", "reader-b", "tile", 6, "Photo shows a tile too.")
    deliveries = [Receipt("gallery", "reader-a", r, 7, 8) for r in (peer, another)]
    return Snapshot(scope, ("vase", "tile"), [own], deliveries)


def lookup(snapshot, *ids, snapshot_id=None):
    return {"type": "NeedContext", "snapshot_id": snapshot_id or snapshot.snapshot_id, "evidence_ids": list(ids)}


def note(*ids, exhibit="vase"):
    return {"type": "CatalogNote", "exhibit": exhibit, "status": "needs_review", "basis": list(ids)}


async def count(_):
    return 20  # Mock only. Vocabulary measurements run separately.


def test_initial_index_contains_ids_without_the_underlying_fact_values(catalog):
    initial = catalog.initial()
    assert initial["reader"] == "reader-a" and initial["tick"] == 8
    assert initial["exhibits"] == ["vase", "tile"]
    assert initial["evidence_ids"] == ["photo", "tag"]
    assert "glaze" not in json.dumps(initial) and "reader-b" not in json.dumps(initial)
    assert catalog.initial() == initial


def test_successful_two_round_exchange_preserves_disagreement_age_source_and_exhibit(catalog):
    budget = TeamBudget(10000, 3)
    script = (lookup(catalog, "tag"), lookup(catalog, "photo"), note("tag", "photo"))
    seen = []

    async def capture(encoded):
        seen.append(json.loads(encoded))
        return await count(encoded)

    result = asyncio.run(run_script(catalog, script, capture, budget))
    assert result["note"] == note("tag", "photo")
    assert result["input_tokens"] == [20, 20, 20] and result["aggregate_input_tokens"] == 60
    assert budget.requests == 3 and budget.reserved_tokens == 3 * (20 + 512 + 1024)
    old = result["retrievals"][0]["result"]["records"][0]
    newer = result["retrievals"][1]["result"]["records"]
    assert (old["stale"], old["source"], old["received_tick"], old["note"]) == (
        True, "reader-a", 2, "Blue glaze per the label.")
    assert {r["exhibit"] for r in newer} == {"vase", "tile"}
    assert all(r["source"] == "reader-b" and not r["stale"] for r in newer)
    assert (newer[1]["observed_tick"], newer[1]["delivered_tick"], newer[1]["received_tick"]) == (6, 7, 8)
    assert newer[1]["note"] == "Photo shows green."
    packets = [p for p in seen if "initial" in p]
    assert [len(p["retrievals"]) for p in packets] == [0, 1, 2]
    assert packets[-1]["retrievals"] == result["retrievals"]
    other = asyncio.run(run_script(catalog, script, count, TeamBudget(10000, 3)))
    assert other == result


@pytest.mark.parametrize("bad", ["missing", "wrong_recipient", "other_collection", "future", "not_received", "out_of_order", "foreign_self"])
def test_invisible_evidence_is_not_even_indexed_and_has_uniform_denial(bad):
    scope = Scope("collection-a", "reader-a", 4)
    foreign = Observation("hidden", "reader-b", "vase", 2, "private writing")
    possible = {"missing": [], "wrong_recipient": [Receipt("collection-a", "reader-c", foreign, 3, 4)],
        "other_collection": [Receipt("collection-b", "reader-a", foreign, 3, 4)],
        "future": [Receipt("collection-a", "reader-a", foreign, 5, 6)],
        "not_received": [Receipt("collection-a", "reader-a", foreign, 3, 5)],
        "out_of_order": [Receipt("collection-a", "reader-a", foreign, 4, 3)], "foreign_self": []}
    snapshot = Snapshot(scope, ("vase",), [foreign] if bad == "foreign_self" else [], possible[bad])
    request = NeedContext.model_validate(lookup(snapshot, "hidden"))
    assert snapshot.initial()["evidence_ids"] == []
    assert snapshot.lookup(request) == {"status": "not_available"}


def test_missing_and_cross_snapshot_results_are_atomic_and_do_not_leak(catalog):
    other = Snapshot(Scope("gallery", "reader-b", 8), ("vase",), [], [])
    for raw in (lookup(catalog, "tag", "made-up"), lookup(catalog, "tag", snapshot_id=other.snapshot_id)):
        assert catalog.lookup(NeedContext.model_validate(raw)) == {"status": "not_available"}


@pytest.mark.parametrize("edit", [{"reader": "reader-b"}, {"recipient": "reader-b"},
                                  {"evidence_ids": ["tag", "tag"]}, {"evidence_ids": ["tag", "photo", "extra"]},
                                  {"evidence_ids": ["../../data"]}])
def test_contract_rejects_identity_override_and_unbounded_or_invalid_ids(catalog, edit):
    with pytest.raises(ValidationError):
        NeedContext.model_validate(dict(lookup(catalog, "photo"), **edit))


def test_explicit_relay_receipt_must_be_to_current_reader_and_preserves_original_source():
    scope = Scope("gallery", "reader-a", 8)
    row = Observation("tag", "reader-b", "vase", 1, "Original note.")
    intermediate = Receipt("gallery", "curator", row, 2, 3)
    relay = Receipt("gallery", "reader-a", row, 7, 8)
    for received, expected in (([intermediate], False), ([intermediate, relay], True)):
        snapshot = Snapshot(scope, ("vase",), [], received)
        result = snapshot.lookup(NeedContext.model_validate(lookup(snapshot, "tag")))
        assert (result["status"] == "available") is expected
        if expected:
            assert result["records"][0]["source"] == "reader-b"


@pytest.mark.parametrize("final", [note("photo", exhibit="unknown"), note("tag", exhibit="tile"),
                                  note("missing"), note("photo")])
def test_unretrieved_or_unrelated_evidence_cannot_support_final_note(catalog, final):
    with pytest.raises(ProtocolError, match="unsupported_catalog_note"):
        asyncio.run(run_script(catalog, (lookup(catalog, "tag"), final), count, TeamBudget(10000, 3)))


def test_final_schema_remains_a_separate_neutral_result(catalog):
    with pytest.raises(ValidationError):
        CatalogNote.model_validate(lookup(catalog, "tag"))
    with pytest.raises(ValidationError):
        CatalogNote.model_validate(dict(note("tag"), permission="edit"))


def test_third_retrieval_round_stops_without_releasing_more_records(catalog):
    budget = TeamBudget(10000, 12)
    with pytest.raises(ProtocolError, match="retrieval_round_limit"):
        asyncio.run(run_script(catalog, (lookup(catalog, "tag"),) * 3, count, budget))
    assert budget.requests == 3


def test_oversized_evidence_is_denied_whole_and_is_absent_from_next_packet(catalog):
    seen = []

    async def measured(encoded):
        payload = json.loads(encoded)
        if "initial" in payload:
            seen.append(payload)
        return 1025 if "records" in payload else 20

    with pytest.raises(ProtocolError, match="unsupported_catalog_note"):
        asyncio.run(run_script(catalog, (lookup(catalog, "tag"), note("tag")), measured, TeamBudget(10000, 3)))
    assert seen[1]["retrievals"][0]["result"] == {"status": "evidence_budget"}
    assert "Blue glaze" not in json.dumps(seen[1])


@pytest.mark.parametrize("where,limit,request_cap,reason,admitted", [
    ("initial", 10000, 3, "context_budget", 0), ("followup", 10000, 3, "context_budget", 1),
    ("neither", 2000, 3, "team_token_limit", 1), ("neither", 10000, 1, "team_request_limit", 1),
])
def test_caps_block_before_charging_the_refused_request(catalog, where, limit, request_cap, reason, admitted):
    async def measured(encoded):
        payload = json.loads(encoded)
        if "initial" in payload and where == ("followup" if payload["retrievals"] else "initial"):
            return 2561  # 4097 after reservations.
        return 20

    budget = TeamBudget(limit, request_cap)
    with pytest.raises(ProtocolError, match=reason):
        asyncio.run(run_script(catalog, (lookup(catalog, "tag"), note("tag")), measured, budget))
    assert budget.requests == admitted and budget.reserved_tokens == admitted * 1556


def test_team_reservations_apply_to_the_next_reader(catalog):
    budget = TeamBudget(8000, 2)
    other = Snapshot(Scope("gallery", "reader-b", 8), ("vase",), [], [])

    async def work():
        await run_script(catalog, (lookup(catalog, "tag"), note("tag")), count, budget)
        with pytest.raises(ProtocolError, match="team_request_limit"):
            await run_script(other, (lookup(other, "tag"), note("tag")), count, budget)

    asyncio.run(work())
    assert budget.requests == 2


def test_timeout_includes_counting_and_inherits_earlier_deadline(catalog):
    budget = TeamBudget(10000, 3)

    async def slow(_):
        await asyncio.sleep(20)

    async def work():
        deadline = asyncio.get_running_loop().time() + 0.02
        with pytest.raises(TimeoutError):
            await run_script(catalog, (lookup(catalog, "tag"), note("tag")), slow, budget,
                             limits=Limits(seconds=200), deadline=deadline)

    asyncio.run(work())
    assert budget.requests == 0


def test_cancellation_stops_followup_and_keeps_pending_charge(catalog):
    budget = TeamBudget(10000, 3)

    async def work():
        reached = asyncio.Event()

        async def pause(encoded):
            if "records" in json.loads(encoded):
                reached.set()
                await asyncio.Event().wait()
            return 20

        task = asyncio.create_task(run_script(catalog, (lookup(catalog, "tag"), note("tag")), pause, budget))
        await asyncio.wait_for(reached.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(work())
    assert budget.requests == 1 and budget.reserved_tokens == 1556
