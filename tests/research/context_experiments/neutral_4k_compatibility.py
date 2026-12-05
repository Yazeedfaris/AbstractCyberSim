"""Separately authorized neutral compatibility check, maximum two chat calls.

Default is preview. --prepare-offline counts vocabulary and reads local metadata
only. Live execution requires BOTH explicit authorization flags. Never imports
an engine, agent policy or action contract. Never stores model thinking text.
"""
import argparse
import asyncio
import json
import time
from pathlib import Path
from uuid import uuid4

import httpx

from backend.app import token_counting as tc
from tests.research.context_experiments import development_4k_counter as dev

URL = "http://127.0.0.1:11434"
VERSION = "neutral_4k_compatibility_v1"
EXPECTED = {"status": "ok", "item": "ceramic"}


def request(filler=0):
    return {"model": tc.MODEL, "think": False, "stream": False, "truncate": False, "shift": False,
        "options": {"temperature": 0, "num_predict": 512, "num_ctx": 4096},
        "format": {"type": "object", "properties": {"status": {"const": "ok"}, "item": {"const": "ceramic"}},
                   "required": ["status", "item"], "additionalProperties": False},
        "messages": [{"role": "system", "content": "Read neutral catalog data. Reply only with the JSON object {\"status\":\"ok\",\"item\":\"ceramic\"}."},
                     {"role": "user", "content": json.dumps({"item": "ceramic", "annotations": "item " * filler}, separators=(",", ":"))}]}


async def prepare():
    candidates = [request(n) for n in (0, 1000, 1500, 2000, 2400, 2600, 3000)]
    counts = await dev.count_requests(candidates)
    eligible = [i for i, count in enumerate(counts) if count["fits_capacity"] and count["input_tokens"] >= 2000]
    oversized = [i for i, count in enumerate(counts) if not count["fits_capacity"]]
    if not eligible or not oversized:
        raise ValueError("Neutral fixtures did not establish a boundary and an overflow")
    boundary = max(eligible, key=lambda i: counts[i]["input_tokens"])
    overflow = min(oversized, key=lambda i: counts[i]["input_tokens"])
    return {"version": VERSION, "counter_profile": dev.VERSION,
            "calls": [{"request": candidates[i], "count": counts[i]} for i in (0, boundary)],
            "local_overflow": {"request": candidates[overflow], "count": counts[overflow]}}


def validate_plan(plan):
    workflow = plan.get('workflow') == 'neutral_memory_interning_4k_v1'
    expected_calls = (1 if plan.get('mode') == 'full' else 2) if workflow else 2
    if workflow and plan.get('limits') != dict(maximum_chat_calls=expected_calls,per_request_seconds=180,total_seconds=420,accounted_tokens=6144):
        raise ValueError('Unreviewed neutral workflow limits')
    if plan.get("version") != VERSION or plan.get("counter_profile") != dev.VERSION or len(plan.get("calls", [])) != expected_calls:
        raise ValueError("Unexpected compatibility plan")
    for item in [*plan["calls"], plan["local_overflow"]]:
        actual = item["request"]
        dev.reference_request(actual)
        if item["count"].get("development_request_sha256") != tc.digest(actual):
            raise ValueError("Plan request fingerprint changed")
    for item in plan["calls"]:
        dev.require_capacity(item["count"])
    try:
        dev.require_capacity(plan["local_overflow"]["count"])
    except tc.TokenCountingError:
        if plan["local_overflow"]["count"].get("required_tokens", 0) <= 4096:
            raise ValueError("Invalid local overflow result")
    else:
        raise ValueError("Missing local over-budget rejection")


async def execute(plan, *, authorization=False, validate_final=None, on_update=None):
    if authorization is not True:
        raise PermissionError("Separate explicit neutral live authorization required")
    validate_plan(plan)
    workflow = plan.get('workflow') == 'neutral_memory_interning_4k_v1'
    if workflow and not callable(validate_final):
        raise ValueError('Neutral memory workflow requires its reviewed output validator')
    per_request = 180 if workflow else 60
    total_seconds = 420 if workflow else 180
    started = time.monotonic()
    # Recount in the invoking runtime. A saved plan alone cannot authorize stale counts/assets.
    current = await dev.count_requests([item["request"] for item in plan["calls"]])
    for item, count in zip(plan["calls"], current, strict=True):
        dev.require_capacity(count)
        if (count["development_request_sha256"] != item["count"]["development_request_sha256"]
                or count["input_tokens"] != item["count"]["input_tokens"]):
            raise ValueError("Plan count changed")
    result = {"version": VERSION, "classification": "INCONCLUSIVE", "provider_calls": 0,
              "local_overflow_rejected": True, "calls": [], "errors": [],
              "known_input_tokens": 0, "known_output_tokens": 0,
              "accounted_tokens": 0, "unknown_reserved_tokens": 0}
    try:
        async with asyncio.timeout(total_seconds):
            async with httpx.AsyncClient(timeout=per_request, trust_env=False) as client:
                for item in plan["calls"]:
                    dev.require_capacity(item["count"])
                    reserve = item['count']['input_tokens'] + 512
                    if result['provider_calls'] >= len(plan['calls']) or result['accounted_tokens'] + reserve > 6144:
                        raise RuntimeError('Shared request/token budget exhausted before HTTP')
                    row = dict(representation=item.get('representation','legacy'),predicted_input=item['count']['input_tokens'],
                               reserved_tokens=reserve,usage_status='unknown_reserved')
                    result['calls'].append(row)
                    result["provider_calls"] += 1
                    result['accounted_tokens'] += reserve
                    result['unknown_reserved_tokens'] += reserve
                    if on_update:on_update(result)
                    call_started = started if workflow and result['provider_calls']==1 else time.monotonic()
                    http_started = time.monotonic()
                    try:
                        async with asyncio.timeout(max(0,per_request-(time.monotonic()-call_started))):
                            response = await client.post(URL + "/api/chat", json=item["request"])
                    finally:
                        row['http_seconds'] = time.monotonic() - http_started
                        row['request_elapsed_seconds'] = time.monotonic() - call_started
                    if response.status_code != 200:
                        result["errors"].append({"type": "http_error", "status": response.status_code,
                            "context_rejection": "context" in response.text.lower()})
                        return result
                    data = response.json()
                    # Persist final content/usage only, never thinking content.
                    message = data.get("message", {})
                    final = message.get("content", "")
                    row.update({"final_content": final, "thinking_present": bool(message.get("thinking")),
                           "model": data.get("model"), "done": data.get("done"),
                           "done_reason": data.get("done_reason"), "prompt_eval_count": data.get("prompt_eval_count"),
                           "eval_count": data.get("eval_count"), "predicted_input": item["count"]["input_tokens"]})
                    inp,out = row['prompt_eval_count'],row['eval_count']
                    if type(inp) is int and inp>=0 and type(out) is int and 0<=out<=512:
                        result['known_input_tokens'] += inp; result['known_output_tokens'] += out
                        result['unknown_reserved_tokens'] -= reserve
                        result['accounted_tokens'] += inp+out-reserve
                        row['usage_status'] = 'measured'
                    if (row["model"] != tc.MODEL or row["done"] is not True or row["done_reason"] != "stop" or row["thinking_present"]
                            or type(row["prompt_eval_count"]) is not int or row["prompt_eval_count"] != row["predicted_input"]
                            or type(out) is not int or not 0<=out<=512):
                        result["errors"].append({"type": "response_validation"})
                        return result
                    parsed = json.loads(final)
                    if workflow:
                        row['validation'] = validate_final(parsed)
                        valid = row['validation']['task_answer_correct']
                    else:
                        valid = parsed == EXPECTED
                    if not valid:
                        result['errors'].append({'type':'neutral_answer_incorrect'})
                        return result
                    async with asyncio.timeout(max(0,per_request-(time.monotonic()-call_started))):
                        state = await client.get(URL + "/api/ps")
                    state.raise_for_status()
                    matched = [m for m in state.json().get("models", [])
                               if m.get("name") == tc.MODEL and m.get("digest") == tc.MODEL_DIGEST]
                    row["effective_context_verified"] = any(m.get("context_length") == 4096 for m in matched)
                    if not row["effective_context_verified"]:
                        result["errors"].append({"type": "effective_context_unverified"})
                        return result
                    row['request_elapsed_seconds'] = time.monotonic() - call_started
                    if on_update:on_update(result)
    except asyncio.CancelledError:
        result['classification']='CANCELLED'
        result['errors'].append({'type':'CancelledError'})
        raise
    except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        result["errors"].append({"type": type(exc).__name__})
        return result
    finally:
        result['elapsed_seconds']=time.monotonic()-started
        if on_update:on_update(result)
    result["classification"] = "NEUTRAL_MEMORY_4K_COMPATIBILITY_CONFIRMED" if workflow else "NEUTRAL_4K_COMPATIBILITY_CONFIRMED"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-offline", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--authorize-neutral-4k", action="store_true")
    args = parser.parse_args()
    if args.execute != args.authorize_neutral_4k:
        parser.error("Live execution requires both --execute and --authorize-neutral-4k")
    if not args.prepare_offline and not args.execute:
        print(json.dumps({"version": VERSION, "mode": "preview", "maximum_chat_calls": 2}))
        return
    async def run():
        plan = await prepare()
        validate_plan(plan)
        folder = tc.ROOT / ".local/neutral-4k-compatibility" / uuid4().hex
        folder.mkdir(parents=True, exist_ok=False)
        (folder / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
        if args.execute:
            result = await execute(plan, authorization=True)
            (folder / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(folder)
    asyncio.run(run())


if __name__ == "__main__":
    main()
