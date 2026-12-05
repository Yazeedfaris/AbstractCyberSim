"""Opt-in, counting-only 4K profile. No provider integration or HTTP dispatch.

num_ctx is an eligibility check in the pinned renderer, not part of its rendered
text. Count that text through a byte-identical 24576 reference request. Report
both identities explicitly. Runtime behavior of a 4096 request is unqualified.
"""
import copy
import hashlib

from backend.app import token_counting as tc

VERSION = "qwen35_readonly_4k_counting_dev_v1"
CAPACITY = 4096


def reference_request(request):
    if (type(request) is not dict or type(request.get("options")) is not dict
            or type(request["options"].get("num_ctx")) is not int
            or request["options"]["num_ctx"] != CAPACITY):
        raise tc.TokenCountingError("Expected explicit development num_ctx=4096")
    reference = copy.deepcopy(request)
    reference["options"]["num_ctx"] = 24576
    tc.render(reference)  # All existing model/options/message/schema restrictions.
    return reference


def render(request):
    return tc.render(reference_request(request))


def require_capacity(count):
    if (count.get("development_profile") != VERSION or count.get("configured_capacity") != CAPACITY
            or type(count.get("input_tokens")) is not int or count["input_tokens"] < 0
            or count.get("required_tokens") != count["input_tokens"] + 512 + tc.SAFETY_TOKENS):
        raise tc.TokenCountingError("Invalid development count")
    if count["required_tokens"] > CAPACITY:
        raise tc.TokenCountingError("Development request exceeds 4096 before admission")


async def count_requests(requests):
    if not 1 <= len(requests) <= tc.MAX_BATCH:
        raise tc.TokenCountingError("Development batch must contain 1..128 requests")
    references = [reference_request(r) for r in requests]
    counts = await tc.count_requests(references)
    if len(counts) != len(requests):
        raise tc.TokenCountingError("Missing development count results")
    result = []
    for request, reference, counted in zip(requests, references, counts, strict=True):
        n = counted.get("input_tokens")
        if type(n) is not int or n < 0:
            raise tc.TokenCountingError("Invalid native input count")
        expected = tc.result(reference, n)
        if any(counted.get(k) != v for k, v in expected.items()) or counted.get("tensors_skipped") is not True:
            raise tc.TokenCountingError("Unverified native count identity")
        result.append({**counted, "development_profile": VERSION, "configured_capacity": CAPACITY,
            "development_request_sha256": tc.digest(request),
            "reference_request_sha256": tc.digest(reference), "count_basis_num_ctx": 24576,
            "rendered_utf8_sha256": hashlib.sha256(render(request).encode()).hexdigest(),
            "fits_capacity": counted["required_tokens"] <= CAPACITY,
            "wire_runtime_qualified": False})
    return result
