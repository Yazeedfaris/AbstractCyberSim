import asyncio
import copy

import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import development_4k_counter as dev
from tests.research.test_native_token_counting import request


def development_request():
    r = request({"note": "Read-only museum example"})
    r["options"]["num_ctx"] = 4096
    return r


def test_render_identity_without_mutation_or_production_scope_extension():
    r = development_request()
    original = copy.deepcopy(r)
    reference = dev.reference_request(r)
    assert r == original
    assert reference["options"]["num_ctx"] == 24576
    assert dev.render(r).encode() == tc.render(reference).encode()
    with pytest.raises(tc.TokenCountingError):
        tc.render(r)


def test_independent_expected_render_and_two_reference_neutral_read():
    from tests.research.context_experiments.museum_need_context import (
        Observation, Scope, Snapshot, TeamBudget, run_script,
    )
    r = development_request()
    r["messages"] = [{"role": "system", "content": "  museum rules\n"},
                     {"role": "user", "content": "  catalog data  "}]
    expected = ("<|im_start|>system\nmuseum rules<|im_end|>\n"
                "<|im_start|>user\ncatalog data<|im_end|>\n"
                "<|im_start|>assistant\n<think>\n\n</think>\n\n")
    assert dev.render(r) == expected
    snapshot = Snapshot(Scope("collection", "reader-a", 3), ("vase",), [
        Observation("label", "reader-a", "vase", 1, "blue"),
        Observation("photo", "reader-a", "vase", 2, "green")], [])
    async def mock_count(_): return 20
    choices = ({"type": "NeedContext", "snapshot_id": snapshot.snapshot_id,
                "evidence_ids": ["label", "photo"]},
               {"type": "CatalogNote", "exhibit": "vase", "status": "needs_review", "basis": ["label", "photo"]})
    result = asyncio.run(run_script(snapshot, choices, mock_count, TeamBudget(10000, 3)))
    assert len(result["retrievals"][0]["result"]["records"]) == 2
    assert result["note"]["basis"] == ["label", "photo"]


@pytest.mark.parametrize("field", ["model", "think", "stream", "truncate", "shift", "temperature", "output", "context", "extra", "messages"])
def test_unreviewed_shapes_fail_before_native_helper(field):
    r = development_request()
    if field == "model": r["model"] = "other"
    elif field in ("think", "stream", "truncate", "shift"): r[field] = True
    elif field == "temperature": r["options"]["temperature"] = 1
    elif field == "output": r["options"]["num_predict"] = 256
    elif field == "context": r["options"]["num_ctx"] = 8192
    elif field == "extra": r["tools"] = []
    else: r["messages"].append({"role": "assistant", "content": "prefix"})
    with pytest.raises(tc.TokenCountingError):
        dev.reference_request(r)


@pytest.mark.parametrize("tokens,fits", [(2560, True), (2561, False)])
def test_counts_bind_both_requests_and_capacity_boundary(monkeypatch, tokens, fits):
    async def counted(requests):
        assert all(r["options"]["num_ctx"] == 24576 for r in requests)
        return [tc.result(r, tokens, tensors_skipped=True) for r in requests]
    monkeypatch.setattr(tc, "count_requests", counted)
    row = asyncio.run(dev.count_requests([development_request()]))[0]
    assert row["fits_capacity"] is fits and row["wire_runtime_qualified"] is False
    assert row["required_tokens"] == tokens + 512 + 1024
    assert row["development_request_sha256"] != row["reference_request_sha256"]
    if fits: dev.require_capacity(row)
    else:
        with pytest.raises(tc.TokenCountingError, match="exceeds"):
            dev.require_capacity(row)


@pytest.mark.parametrize("identity", ["model_digest", "dll_sha256", "renderer", "gguf_sha256", "counter_version", "tensors_skipped"])
def test_identity_mismatch_is_explicit(monkeypatch, identity):
    async def wrong(requests):
        r=tc.result(requests[0],10,tensors_skipped=True)
        r[identity]="unverified"
        return [r]
    monkeypatch.setattr(tc,"count_requests",wrong)
    with pytest.raises(tc.TokenCountingError):
        asyncio.run(dev.count_requests([development_request()]))
