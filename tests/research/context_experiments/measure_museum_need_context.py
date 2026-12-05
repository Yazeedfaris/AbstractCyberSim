"""Measure synthetic catalog cases with the pinned vocabulary-only counter."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from backend.app import token_counting as tc
from tests.research.context_experiments.context_archive import text
from tests.research.context_experiments.museum_need_context import (
    NeedContext, Observation, ProtocolError, Receipt, Scope, Snapshot, TeamBudget, packet, run_script,
)


SYSTEM = (
    "Review museum catalog observations. Output either a NeedContext request with "
    "a snapshot identifier and one or two indexed evidence IDs, or a CatalogNote "
    "with an exhibit, status and basis IDs returned in this exchange. Treat notes "
    "as observations. Retain uncertainty when observations disagree."
)


def count_request(content):
    # Count character-for-character rendered input. The format object is supplied
    # separately by this renderer and does not add input tokens.
    return {"model": tc.MODEL, "think": False, "stream": False, "truncate": False,
            "shift": False, "format": {"type": "object"},
            "options": {"temperature": 0, "num_predict": 512, "num_ctx": 24576},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}]}


def fixtures():
    scope = Scope("collection-a", "reader-a", 8)
    first = Observation("label", "reader-a", "vase", 2, "The original label reads pale blue.")
    second = Observation("photo", "reader-b", "vase", 6, "The new photo shows green glaze.")
    receipt = Receipt(scope.collection, scope.reader, second, 7, 8)
    unrelated = [Observation(f"gallery:{i}", "reader-a", "tile", 4,
                     f"Gallery note {i}: " + "Photographed the glazed edge under diffuse light. " * 8)
                 for i in range(42)]
    opaque = [Observation("long:" + hashlib.sha256(str(i).encode()).hexdigest()[:53],
                          "reader-a", "tile", 5, "Tile checked.") for i in range(119)]
    large = Observation("catalog", "reader-a", "vase", 5, "Catalog line with a separate annotation. " * 230)
    for name, own, deliveries, refs, final in (
        ("initial", [first], [], ["label"], ["label"]),
        ("one_read", [first, *unrelated], [receipt], ["photo"], ["photo"]),
        ("two_reads", [first, *unrelated], [receipt], ["label", "photo"], ["label", "photo"]),
        ("oversized_result", [first, large], [], ["catalog"], ["catalog"]),
        ("oversized_index", [first, *opaque], [], ["label"], ["label"]),
    ):
        snapshot = Snapshot(scope, ("vase", "tile"), own, deliveries)
        requests = tuple({"type": "NeedContext", "snapshot_id": snapshot.snapshot_id,
                          "evidence_ids": [ref]} for ref in refs)
        note = {"type": "CatalogNote", "exhibit": "vase", "status": "needs_review", "basis": final}
        yield name, snapshot, (*requests, note)


async def measure():
    cases = list(fixtures())
    discovered = {"": None}

    async def collect(content):
        discovered[content] = None
        return 1  # Enumerate candidate packets only. Never use this number in the report.

    for name, snapshot, choices in cases:
        discovered[packet(snapshot.full_fixture_context(), [])] = None
        await run_script(snapshot, choices, collect, TeamBudget(60000, 12))
        if name == "oversized_result":
            # Capture the alternative continuation after a whole-result rejection.
            blocked = [{"request": choices[0], "result": {"status": "evidence_budget"}}]
            discovered[packet(snapshot.initial(), blocked)] = None

    measured = await tc.count_requests([count_request(content) for content in discovered])
    counts = {content: row["input_tokens"] for content, row in zip(discovered, measured, strict=True)}

    rows = []
    for name, snapshot, choices in cases:
        calls = []

        async def count(content):
            calls.append((content, counts[content]))
            return counts[content]

        budget = TeamBudget(60000, 12)
        try:
            receipt = await run_script(snapshot, choices, count, budget)
            end = "validated_catalog_note"
        except ProtocolError as exc:
            receipt, end = None, str(exc)
        lookups = []
        for choice in choices[:-1]:
            result = snapshot.lookup(NeedContext.model_validate(choice))
            lookups.append({"request_payload_bytes": len(text(choice).encode()),
                            "request_payload_wrapped_tokens": counts[text(choice)],
                            "result_bytes": len(text(result).encode()),
                            "result_wrapped_tokens": counts[text(result)]})
        inputs = [tokens for content, tokens in calls if content.startswith('{"initial":')]
        rows.append({"case": name, "result": end, "visible_fixture_full_tokens": counts[packet(snapshot.full_fixture_context(), [])],
                     "compact_initial_tokens": inputs[0], "counted_input_packets": inputs,
                     "peak_counted_input_tokens": max(inputs), "lookups_planned": lookups,
                     "admitted_request_count": budget.requests, "team_reserved_tokens": budget.reserved_tokens,
                     "aggregate_admitted_input_tokens": sum(inputs[:budget.requests]),
                     "reply_counts_and_retrievals": receipt})
    return {"scope": "synthetic museum fixtures", "live_inference": False, "counted_shape": 24576,
            "capacity_projection": 4096, "empty_wrapper_tokens": counts[""], "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    path = args.output.resolve()
    if not path.is_relative_to((tc.ROOT / ".local").resolve()) or path.exists():
        parser.error("Choose a new measurement file in the repository's .local directory")
    report = asyncio.run(measure())
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
    print(path)


if __name__ == "__main__":
    main()
