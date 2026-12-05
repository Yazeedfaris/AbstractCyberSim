import copy
import json
from dataclasses import replace

import pytest

from tests.research.context_experiments.context_archive import Scope, text
from tests.research.context_experiments.context_builder_v2 import AccessDenied, ContextBuilder


def fixture():
    scope = Scope("Red_0", "worker", 3, "test-episode")
    record = {"host": "test-host", "evidence_id": "Red_0:0:1", "origin": "Red_0",
              "source": "self_observed", "observed_tick": 0, "received_tick": 0,
              "stale": True, "conflict": True, "value": {"label": "old"}}
    return scope, {"actor": "Red_0", "mission": {"targets": ["test-host"]},
        "native": {"actor": "Red_0", "sessions": [{"id": 0, "hostname": "own", "active": True}],
                   "known": {"hostname": ["own"]}, "possessed_tokens": ["own-token"], "pending_action": {"remaining_ticks": 1}},
        "eligible_candidates": [], "inbox": [], "beliefs": {"records": [record]},
        "research_evidence": [dict(record, host="test-host-2")], "history": [],
        "coordination": {"assignment": {"source_host": "own", "session": 0, "token_ref": "own-token"}}}


def pages(builder, scope):
    result, offset = [], 0
    while offset is not None:
        page = builder.page(caller=scope, snapshot_id=builder.snapshot_id, offset=offset)
        assert len(page["entries"]) <= 4
        result += page["entries"]
        offset = page["next_offset"]
    return result


def read_path(builder, scope, path):
    entry = next(e for e in pages(builder, scope) if e["path"] == path)
    return builder.read([entry["ref"]], caller=scope, snapshot_id=builder.snapshot_id)[0]["value"]


def test_core_and_backing_are_copies_with_explicit_omission_classification():
    scope, view = fixture()
    original = copy.deepcopy(view)
    b = ContextBuilder(view, scope)
    core = b.initial()
    assert core["actor"] == "Red_0" and core["tick"] == 3
    assert core["native"] == original["native"]
    assert core["coordination"] == original["coordination"]
    assert "beliefs" not in core and "research_evidence" not in core
    assert "old" not in text(core)
    assert text(b.reconstruct()) == text(original)
    core["native"]["sessions"].clear()
    view["mission"].clear()
    assert b.initial()["native"]["sessions"] and b.reconstruct() == original
    assert b.classifications() == ContextBuilder(original, scope).classifications()


@pytest.mark.parametrize("edit", [{"role": "coordinator"}, {"tick": 9}, {"native": None}])
def test_source_identity_cannot_override_host_scope(edit):
    scope, view = fixture()
    with pytest.raises(AccessDenied):
        ContextBuilder(dict(view, **edit), scope)


def test_read_preserves_age_conflict_multi_host_and_does_not_transfer_access():
    scope, view = fixture()
    b = ContextBuilder(view, scope)
    first = read_path(b, scope, "/beliefs/records/0")
    second = read_path(b, scope, "/research_evidence/0")
    assert first["stale"] and first["conflict"]
    assert first["host"] != second["host"] and first["evidence_id"] == second["evidence_id"]
    assert first["observed_tick"] == first["received_tick"] == 0
    assert b.initial()["native"] == view["native"]


@pytest.mark.parametrize("mode", ["wrong_actor", "wrong_role", "future_tick", "other_episode", "snapshot"])
def test_wrong_principal_and_snapshot_rejected(mode):
    scope, view = fixture()
    b = ContextBuilder(view, scope)
    caller = {"wrong_actor": replace(scope, actor="Red_1"), "wrong_role": Scope("Coordinator", "coordinator", 3),
              "future_tick": replace(scope, tick=4), "other_episode": replace(scope, episode_id="other"), "snapshot": scope}[mode]
    with pytest.raises(AccessDenied):
        b.page(caller=caller, snapshot_id="wrong" if mode == "snapshot" else b.snapshot_id)
    with pytest.raises(AccessDenied):
        b.read(["r0"], caller=caller, snapshot_id="wrong" if mode == "snapshot" else b.snapshot_id)


def test_invalid_evidence_times_and_cross_actor_records_are_classified_prohibited():
    scope, view = fixture()
    view["beliefs"]["records"] += [dict(view["beliefs"]["records"][0], received_tick=9),
                                   dict(view["beliefs"]["records"][0], origin="Red_1")]
    view["world_truth"] = {"secret": "hidden"}
    view["native"]["foreign_sessions"] = [{"id": 9}]
    b = ContextBuilder(view, scope)
    assert "world_truth" not in text(b.initial()) and "foreign_sessions" not in text(b.initial())
    denied = {r["path"] for r in b.classifications() if r["class"] == "prohibited"}
    assert {"/beliefs/records/1", "/beliefs/records/2", "/world_truth", "/native/foreign_sessions"} <= denied
    assert not any(e["path"] in denied for e in pages(b, scope))
    with pytest.raises(AccessDenied):
        b.read(["/world_truth"], caller=scope, snapshot_id=b.snapshot_id)


def message(status="delivered", recipient="Red_0", resolved=3):
    return {"id": "m1", "sender": "Red_1", "recipient": recipient, "kind": "assignment",
            "status": status, "created_tick": 1, "due_tick": 2, "resolved_tick": resolved,
            "evidence_ids": ["Red_1:1:3"], "payload": {"proposal": {"action": "Sleep", "session": 0,
                "source_host": "own", "target": None, "token_ref": "reported-token", "basis_evidence_ids": ["Red_1:1:3"]}}}


@pytest.mark.parametrize("invalid", ["pending", "future", "recipient", "missing_receipt"])
def test_undelivered_peer_records_and_assignments_never_enter_core_or_index(invalid):
    scope, view = fixture()
    m = message()
    if invalid == "pending": m["status"] = "pending"
    if invalid == "future": m["resolved_tick"] = 4
    if invalid == "recipient": m["recipient"] = "Red_1"
    if invalid == "missing_receipt": del m["resolved_tick"]
    view["inbox"] = [m]
    view["research_evidence"] = [{"source": "verified_peer_report", "evidence_id": "Red_1:1:3",
                                 "observed_tick": 1, "received_tick": 3, "host": "peer"}]
    b = ContextBuilder(view, scope)
    assert b.initial()["inbox"] == []
    assert not any(e["path"] == "/research_evidence/0" for e in pages(b, scope))


def test_delivered_assignment_identity_and_peer_source_remain_exact():
    scope, view = fixture()
    view["inbox"] = [message()]
    view["research_evidence"] = [{"source": "verified_peer_report", "origin": "Red_1", "evidence_id": "Red_1:1:3",
                                 "observed_tick": 1, "received_tick": 3, "host": "peer"}]
    b = ContextBuilder(view, scope)
    assert b.initial()["inbox"] == view["inbox"]
    assert read_path(b, scope, "/research_evidence/0") == view["research_evidence"][0]
    assert b.initial()["native"]["possessed_tokens"] == ["own-token"]


def test_coordinator_records_require_delivered_reports():
    scope = Scope("Coordinator", "coordinator", 3)
    m = message(recipient="Coordinator")
    m["kind"] = "report"
    record = {"source": "self_observed", "origin": "Red_1", "observed_tick": 0, "received_tick": 1,
              "evidence_id": "Red_1:0:1", "host": "observed"}
    m["payload"] = {"candidates": [], "research_evidence": [record]}
    m["payload"]["recent_actions"] = [{"actor": "Red_1", "observed_tick": 1, "outcome": "UNKNOWN"}]
    view = {"role": "coordinator", "tick": 3, "workers": ["Red_1"], "delivered_reports": [m]}
    b = ContextBuilder(view, scope)
    assert read_path(b, scope, "/delivered_reports/0/payload/research_evidence/0") == record
    assert "research_evidence" not in b.initial()["delivered_reports"][0]["payload"]
    assert read_path(b, scope, "/delivered_reports/0/payload/recent_actions/0") == m["payload"]["recent_actions"][0]


def test_paging_unknown_refs_and_response_read_limits():
    scope, view = fixture()
    view["history"] = [{"note": str(i)} for i in range(50)]
    b = ContextBuilder(view, scope)
    assert len(pages(b, scope)) >= 50
    with pytest.raises(AccessDenied): b.page(caller=scope, snapshot_id=b.snapshot_id, size=5)
    with pytest.raises(AccessDenied): b.read(["forged"], caller=scope, snapshot_id=b.snapshot_id)
    with pytest.raises(AccessDenied): b.read(["r0"], caller=scope, snapshot_id=b.snapshot_id, max_bytes=1)
    b.read(["r0"], caller=scope, snapshot_id=b.snapshot_id)
    with pytest.raises(AccessDenied): b.read(["r0"], caller=scope, snapshot_id=b.snapshot_id)


def test_saved_contexts_exact_reconstruction_without_mutation():
    from tests.research.test_native_token_counting import CORPUS, MISSING_HISTORY
    if MISSING_HISTORY: pytest.skip("Private historical contexts missing")
    for row in CORPUS:
        view = json.loads(row["request"]["messages"][1]["content"])
        scope = Scope("Coordinator", "coordinator", view["tick"]) if view.get("role") == "coordinator" else Scope(view["actor"], "worker", 100)
        b = ContextBuilder(view, scope)
        assert text(b.reconstruct()) == text(view)
        assert len(b.initial()["evidence_index"]["entries"]) <= 4
