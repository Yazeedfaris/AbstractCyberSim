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
    parser.add_argument("--output", type=Path,
                        default=ROOT / ".local/context-engineering-v1/archive-measurements.json")
    args = parser.parse_args()
    if not args.count_offline:
        print(json.dumps({"status": "preview_only", "model_calls": 0,
                          "note": "--count-offline loads pinned vocabulary only; no generation"}))
        return
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / ".local").resolve()):
        raise ValueError("Private measurement output must stay inside ignored .local")
    if output.exists():
        raise FileExistsError("Preserve earlier measurement evidence; select a new local output filename")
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
