"""Opt-in offline codec/lookup checks, no generation or native episodes."""
import copy
import asyncio
import json

import pytest

from backend.app.policies import Organization, key
from backend.app.providers import project_candidate_input
from backend.app.transport import MessageBus
from packages.contracts.models import ActionProposal, EpisodeConfig
from tests.research.helpers import config
from tests.research.test_evidence_citation_contract import memory, report
from tests.research.context_experiments.context_archive import ArchiveError, Scope, ReadOnlySnapshot, pack, restore, text


def fixture_view():
    proposal = ActionProposal(action="AttemptAccess", session=0, source_host="owned",
        target="10.0.0.2", method="credential_login", token_ref="opaque-credential",
        basis_evidence_ids=["Red_1:1:3"]).model_dump()
    common = {"source": "Red_1", "observed_tick": 1, "received_tick": 2,
              "evidence_id": "Red_1:1:3", "facts": ["address only, not service evidence"] * 8}
    return {"actor": "Red_0", "native": {"sessions": [{"id": 0, "hostname": "owned"}],
            "possessed_tokens": ["opaque-credential"], "pending_action": None},
            "eligible_candidates": [proposal, copy.deepcopy(proposal)],
            "suggested_action": proposal, "history": [common, copy.deepcopy(common)],
            "research_evidence": [dict(common, stale=True), dict(common, stale=False)],
            "inbox": [], "mission": {"targets": ["10.0.0.2"], "deadline_tick": 40}}


def test_exact_roundtrip_determinism_copy_and_unchanged_candidate_identity():
    view = fixture_view()
    original = copy.deepcopy(view)
    scope = Scope("Red_0", "worker", 2)
    archive = pack(view, scope)
    assert archive == pack(view, scope)
    assert archive["references"]
    restored = restore(archive, scope)
    assert text(restored) == text(view) == text(original)
    assert [key(p) for p in restored["eligible_candidates"]] == [key(p) for p in view["eligible_candidates"]]
    restored["native"]["sessions"].clear()
    assert restore(archive, scope) == original
    assert view == original
    # Only the EXISTING defaults projection is supplied to the LLM; no archive.
    assert text(project_candidate_input(restore(archive, scope))[0]) == text(project_candidate_input(view)[0])


def test_nested_references_restore_in_order_without_interpreting_literal_markers():
    leaf = {"$ref": "a literal, not executable", "references": ["x"] * 35}
    branch = {"first": leaf, "second": copy.deepcopy(leaf)}
    view = {"actor": "Red_0", "one": branch, "two": copy.deepcopy(branch),
            "null": None, "types": [True, 1, 1.0, -0.0, "  keep whitespace\n", "عربي"]}
    scope = Scope("Red_0", "worker", 0)
    archive = pack(view, scope)
    assert len(archive["references"]) >= 2
    assert text(restore(archive, scope)) == text(view)
    assert len(text(archive).encode()) < len(text(view).encode())


@pytest.mark.parametrize("changed", [Scope("Red_1", "worker", 2), Scope("Red_0", "worker", 3),
                                      Scope("Coordinator", "coordinator", 2),
                                      Scope("Red_0", "worker", 2, episode_id="another-episode")])
def test_cross_recipient_role_or_snapshot_time_is_rejected(changed):
    scope = Scope("Red_0", "worker", 2)
    archive = pack(fixture_view(), scope)
    with pytest.raises(ArchiveError):
        restore(archive, changed)
    snapshot = ReadOnlySnapshot(archive, scope)
    with pytest.raises(ArchiveError):
        snapshot.read("s0", scope=changed, snapshot_id=snapshot.snapshot_id)


@pytest.mark.parametrize("change", ["checksum", "document", "destination", "source", "version", "scope"])
def test_tampered_or_unresolvable_archives_fail_closed(change):
    scope = Scope("Red_0", "worker", 2)
    archive = pack(fixture_view(), scope)
    if change == "checksum": archive["source_sha256"] = "bad"
    if change == "document": archive["document"]["actor"] = "Red_1"
    if change == "destination": archive["references"][0][0] = ["missing"]
    if change == "source": archive["references"][0][1] = ["missing"]
    if change == "version": archive["version"] = "future"
    if change == "scope": archive["scope"]["actor"] = "Red_1"
    with pytest.raises(ArchiveError):
        restore(archive, scope)


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), {0: "non-string key"}, {1, 2}, "x" * 128001],
                         ids=["nan", "infinity", "key-type", "set", "over-byte-limit"])
def test_non_json_and_oversized_sources_are_not_silently_truncated(invalid):
    with pytest.raises(ArchiveError):
        pack({"actor": "Red_0", "value": invalid}, Scope("Red_0", "worker", 0))


def test_cyclic_input_and_expansion_attack_have_structure_limits():
    cyclic = {"actor": "Red_0"}
    cyclic["self"] = cyclic
    with pytest.raises(ArchiveError, match="bounds"):
        pack(cyclic, Scope("Red_0", "worker", 0))
    scope = Scope("Red_0", "worker", 0)
    archive = pack({"actor": "Red_0", "large": ["x" * 1000] * 80, "other": None}, scope)
    archive["references"] = [[["other"], ["large"]]]
    with pytest.raises(ArchiveError, match="byte bound"):
        restore(archive, scope)


def test_read_is_bounded_copy_only_and_cannot_follow_files_or_unknown_ids(monkeypatch):
    scope = Scope("Red_0", "worker", 2)
    snapshot = ReadOnlySnapshot(pack(fixture_view(), scope), scope)
    fields = {r["field"]: r["section_id"] for r in snapshot.index()}
    before = snapshot.index()
    value = snapshot.read(fields["native"], scope=scope, snapshot_id=snapshot.snapshot_id)
    value["sessions"].clear()
    assert snapshot.read(fields["native"], scope=scope, snapshot_id=snapshot.snapshot_id)["sessions"]
    assert before == snapshot.index()
    for section, sid, size in [("../../world.json", snapshot.snapshot_id, 4096),
            (fields["native"], "other-snapshot", 4096), (fields["native"], snapshot.snapshot_id, 1)]:
        with pytest.raises(ArchiveError):
            snapshot.read(section, scope=scope, snapshot_id=sid, max_bytes=size)


def test_private_memory_boundary_preserves_sources_staleness_and_no_session_transfer():
    mem = memory("Red_1")
    native = copy.deepcopy(mem.view)
    hidden_neighbor = memory("Red_2")
    hidden_neighbor.view["private_secret"] = "NEVER_VISIBLE"
    report(mem, fields={"Interface": [{"IP Address": "10.0.0.2"}],
        "Sessions": [{"id": 9, "controller": True}], "token_ref": "reported-not-owned",
        "Research evidence": [{"kind": "address_lead", "lead": {"address": "10.0.0.2"}}]})
    mem.advance_clock(12)
    # The existing provider JSON roundtrip stringifies controller-map keys.
    view = json.loads(text(mem.public_view({"targets": []}, {})))
    scope = Scope(mem.actor, "worker", 12)
    snapshot = ReadOnlySnapshot(pack(view, scope), scope)
    restored = restore(pack(view, scope), scope)
    assert restored == view and "NEVER_VISIBLE" not in text(restored)
    assert mem.view == native  # Read-only reporting did not transfer access.
    assert restored["native"]["sessions"] == native["sessions"]
    assert restored["research_evidence"][0]["observed_tick"] == 1
    assert restored["research_evidence"][0]["received_tick"] == 2
    assert restored["research_evidence"][0]["stale"] is True
    assert "not-delivered:1:1" not in text(restored)
    assert not any(r["field"] == "private_secret" for r in snapshot.index())


def test_coordinator_and_worker_snapshots_respect_actual_message_bus_delivery():
    cfg = EpisodeConfig.model_validate(config(architecture="hierarchy"))
    cfg.communication.extra_delay = 1
    bus = MessageBus(cfg.communication, ["Red_0", "Red_1"], "hierarchy")
    organization = Organization(cfg, ["Red_0", "Red_1"])
    proposal = fixture_view()["eligible_candidates"][0]
    bus.enqueue("Red_0", ["Coordinator"], "report", {"candidates": [proposal],
        "research_evidence": [{"evidence_id": "Red_0:0:1", "observed_tick": 0}]}, ["Red_0:0:1"], 1)
    early, _ = bus.deliver(2)
    initial = organization.coordinator_view(early["Coordinator"], 2)
    assert restore(pack(initial, Scope("Coordinator", "coordinator", 2)), Scope("Coordinator", "coordinator", 2))["delivered_reports"] == []
    delivered, _ = bus.deliver(3)
    view = organization.coordinator_view(delivered["Coordinator"], 3)
    scope = Scope("Coordinator", "coordinator", 3)
    restored = restore(pack(view, scope), scope)
    assert restored == view and len(restored["delivered_reports"]) == 1
    assert restored["delivered_reports"][0]["payload"]["candidates"][0] == proposal
    assert restored["delivered_reports"][0]["resolved_tick"] == 3
    assert "Red_1:secret" not in text(restored)


def test_saved_contexts_roundtrip_with_identical_provider_projection():
    from tests.research.test_native_token_counting import CORPUS, MISSING_HISTORY
    if MISSING_HISTORY:
        pytest.skip("Optional private history unavailable")
    for row in CORPUS:
        view = json.loads(row["request"]["messages"][1]["content"])
        role = "coordinator" if "workers" in view and "delivered_reports" in view else "worker"
        scope = Scope("Coordinator" if role == "coordinator" else view["actor"], role, view.get("tick", 0))
        reconstructed = restore(pack(view, scope), scope)
        assert text(reconstructed) == text(view), row["label"]
        assert text(project_candidate_input(reconstructed)[0]) == text(project_candidate_input(view)[0]), row["label"]


@pytest.mark.parametrize("role", ["worker", "coordinator"])
def test_restore_then_existing_provider_uses_original_protocol_only(tmp_path, monkeypatch, role):
    from backend.app.providers import Cognition
    from packages.contracts.models import CognitionConfig
    from tests.research.test_ollama_context_policy import transport
    proposal = fixture_view()["eligible_candidates"][0]
    if role == "worker":
        view, scope, response = fixture_view(), Scope("Red_0", role, 2), proposal
    else:
        view = {"role": role, "tick": 2, "workers": ["Red_0"], "catalog": {"version": "fixture"},
                "delivered_reports": [{"sender": "Red_0", "evidence_ids": ["Red_1:1:3"],
                    "payload": {"candidates": [proposal]}}]}
        scope, response = Scope("Coordinator", role, 2), {"Red_0": proposal}
    captured = transport(monkeypatch, [json.dumps(response)])
    restored = restore(pack(view, scope), scope)
    cognition = Cognition(CognitionConfig(provider="ollama", model="qwen3.5:4b", ollama_num_ctx=24576,
                                         max_context_bytes=128000), tmp_path/"mocked.jsonl")
    if role == "worker":
        result = asyncio.run(cognition.worker("Red_0", restored, proposal))
        expected = dict(view, suggested_action=proposal)
    else:
        result = asyncio.run(cognition.coordinator(restored, {}))["Red_0"]["proposal"]
        expected = view
    assert result == proposal
    assert len(captured) == 1
    assert captured[0]["messages"][1]["content"] == text(project_candidate_input(expected)[0])
    assert captured[0]["options"]["num_ctx"] == 24576
    assert captured[0]["think"] is captured[0]["truncate"] is captured[0]["shift"] is False


@pytest.mark.parametrize("section_id", [["s0"], {"id": "s0"}, None, 0])
def test_invalid_lookup_id_is_an_explicit_error(section_id):
    scope = Scope("Red_0", "worker", 2)
    snapshot = ReadOnlySnapshot(pack(fixture_view(), scope), scope)
    with pytest.raises(ArchiveError):
        snapshot.read(section_id, scope=scope, snapshot_id=snapshot.snapshot_id)
