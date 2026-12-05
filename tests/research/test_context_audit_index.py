from dataclasses import FrozenInstanceError
import hashlib
import json

import pytest

from tests.research.context_experiments.context_audit_index import AuditIndex, MAX_PAGE, MEASUREMENTS


def row(index, count=2560):
    return {"label": f"swarm-qualified/request-{index}-Red_0", "role": "worker", "actor": "Red_0",
            "tick": 1 if index == 0 else 2, "frame": False, "request_sha256": "a" * 64,
            "before_tokens": count, "after_tokens": count, "required_tokens": count + 1536,
            "actual_historical_prompt_eval_count": count, "fits_4096": count <= 2560,
            "data": {"arbitrary_extra_field": "never returned"}, "source_path": "never opened"}


def write(path, rows, **extra):
    path.write_text(json.dumps({"contexts": len(rows), "measurements": rows, **extra}), encoding="utf-8")
    return path


def test_historical_index_is_read_only_and_reports_categories_separately():
    if not MEASUREMENTS.is_file():
        pytest.skip("Optional local historical measurements unavailable")
    before = hashlib.sha256(MEASUREMENTS.read_bytes()).hexdigest()
    index = AuditIndex.load()
    summary = index.summary()
    assert (summary["rows"], summary["fit"]) == (85, 47)
    assert {k: (g["rows"], g["fits"]) for k, g in summary["cohorts"].items()} == {
        "hierarchy_coordinator": (8, 4), "hierarchy_worker": (18, 12), "independent": (2, 2),
        "reconstructed_frames": (42, 21), "swarm_initial": (8, 8), "swarm_later": (7, 0),
    }
    cursor, seen = 0, []
    while cursor is not None:
        page = index.page(cursor)
        assert len(page["rows"]) <= MAX_PAGE
        seen.extend(r["label"] for r in page["rows"])
        cursor = page["next_offset"]
    assert seen == sorted(set(seen)) and len(seen) == 85
    assert hashlib.sha256(MEASUREMENTS.read_bytes()).hexdigest() == before


def test_pages_exclude_extra_data_and_do_not_mutate_the_index(tmp_path):
    path = write(tmp_path / "measurements.json", [row(1, 2561), row(0)], unrelated="ignore")
    index = AuditIndex.load(path)
    page = index.page(0, 1)
    assert page["next_offset"] == 1 and page["rows"][0]["fits_hypothetical_4k"] is True
    assert index.page(1, 1)["rows"][0]["fits_hypothetical_4k"] is False
    assert index.page(2) == {"rows": [], "next_offset": None}
    assert "data" not in page["rows"][0] and "source_path" not in page["rows"][0]
    page["rows"][0]["actor"] = "injected"
    assert index.page(0, 1)["rows"][0]["actor"] == "Red_0"
    with pytest.raises(FrozenInstanceError):
        index.rows[0].actor = "injected"


@pytest.mark.parametrize("offset,size", [(-1, 1), (2, 1), (0, MAX_PAGE + 1), (0, 0), (True, 1), (0, False)])
def test_rejects_invalid_or_unbounded_pages(tmp_path, offset, size):
    index = AuditIndex.load(write(tmp_path / "measurements.json", [row(0)]))
    with pytest.raises(ValueError, match="page bounds"):
        index.page(offset, size)


@pytest.mark.parametrize("edit", [{"role": "coordinator"}, {"actor": "Red_1"}, {"request_sha256": "x"},
                                  {"label": "../transcript.jsonl"}, {"tick": True}, {"frame": True},
                                  {"required_tokens": 0}, {"fits_4096": False},
                                  {"actual_historical_prompt_eval_count": 999}])
def test_rejects_conflicting_measurement_metadata(tmp_path, edit):
    with pytest.raises(ValueError):
        AuditIndex.load(write(tmp_path / "measurements.json", [dict(row(0), **edit)]))


def test_duplicate_and_oversized_sources_fail(tmp_path):
    path = tmp_path / "measurements.json"
    with pytest.raises(ValueError, match="Duplicate"):
        AuditIndex.load(write(path, [row(0), row(0)]))
    with pytest.raises(ValueError, match="oversized"):
        AuditIndex.load(write(path, [row(i) for i in range(513)]))
    path.write_bytes(b" " * 2_000_001)
    with pytest.raises(ValueError, match="byte limit"):
        AuditIndex.load(path)
