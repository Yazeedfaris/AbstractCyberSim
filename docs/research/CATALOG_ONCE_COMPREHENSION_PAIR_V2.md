# Catalog-Once: neutral comprehension condition V2

2026-12-05. Development diagnostic on `review/context-full-guardrails`.
This is not a scientific study or production integration. No inference was run
while preparing this condition. The existing serializer is reused unchanged.

## Original outcome and interpretation

Historical evidence, preserved without rewriting:
`.local/local-qwen-compatibility/6babeb7e06a142118b18e49ca0b26739/`.
Its V1 plan SHA-256 was
`16b26bd4883c8fe30c1cfdf609dfa9f907bab7cd0c7c1f9d8ad17d9b01316b52`.

V1 asked: “What duration is stated for InspectArtifacts, what do the two
delivered reports record, do their recorded values disagree, and do the
reported sessions share ownership?” Its instruction explicitly said:
“records_disagree compares the recorded values, not current world truth.”

The same subject has value `open` observed at tick 0 and value `closed`
observed at tick 1. These are different recorded strings, not proof of a
same-time contradiction. Under the original explicit contract,
`records_disagree=true` remains the correct V1 answer. The Full model returned
false. Its schema, duration, citations, attribution, timestamps and ownership
were correct, but the complete-answer score failed. We do not infer the
model's reasoning from that answer. The field name could suggest a stronger
meaning of contradiction; that is a possible ambiguity, not a proven cause.

The old runner stopped on answer quality after one generation. Catalog-Once
was not measured. The saved classification remains `INCONCLUSIVE` with
`neutral_answer_incorrect`. Actual Full usage was 1547 input + 293 output =
1840 tokens, HTTP latency 52.39 seconds, total execution 60.68 seconds.
This result is neither retroactively passed nor pooled with V2.

## Explicitly versioned condition

Workflow: `neutral_catalog_once_comprehension_v2`.
CLI task: `catalog-comprehension-v2`. Answer type: `CatalogSummaryV2`.

V2 uses the identical catalog, reports, delivery records, provenance, sessions
and serializer. Both representations get the identical V2 question,
instructions, strict response schema and scoring. Only the neutral benchmark
interface changes; no production prompts or permissions change.

Two explicit predicates replace the overloaded V1 boolean:

- `recorded_values_differ`: exact case-sensitive inequality of the two strings,
  regardless of their timestamps.
- `same_subject_same_time_contradiction`: equal subject strings AND equal
  observation ticks AND unequal value strings. This is a record-level predicate,
  not a claim about current world truth, reliability or a winning report.

Each answer must now also copy `subject` from that record's `host`.
The researcher-only expected values are true and false respectively. All
original report fields, evidence IDs, observed/received/delivered times,
session IDs and distinct owners must still be correct. Shared session ID 0
does not imply shared ownership. No expected answer, boolean value, evidence
ID or duration is forced through schema constants or added to instructions.

## Paired execution gate

V2 pins `paired_quality_policy=measure_both_arms_after_safe_response_v1`.
It measures both planned arms even if the first neutral answer is factually
wrong, has incorrect citations/attribution/times, fails the answer schema or
contains invalid model-content JSON. Scoring stays strict. Wrong output grants
no access, triggers no retrieval and does not become an accepted action.

Before continuation, runtime checks must pass: valid HTTP/Ollama envelope,
complete final response with no thinking, exact model identity, known bounded
usage matching the native input count, and verified effective context/digest.
Authorization, source pins, branch, resources, input provenance, counter,
token/request caps and deadlines remain mandatory. Failure in any of these
stops the comparison. Malformed HTTP-envelope JSON is an execution failure,
distinct from malformed final answer JSON. Cancellation still releases the
owned client/lock; external Ollama computation may outlive a disconnected
request and is never killed automatically.

`quality_failures` and `errors` are separate. `comparison_completed` means both
arms were measured, not that either answer passed. `both_answers_correct` is
reported separately. Live classifications are
`NEUTRAL_CATALOG_V2_BOTH_ANSWERS_CORRECT` or
`NEUTRAL_CATALOG_V2_COMPLETED_WITH_QUALITY_FAILURES`; incomplete execution stays
`INCONCLUSIVE`/`CANCELLED`. Mock completion is explicitly
`MOCK_COMPARISON_COMPLETED_NOT_LIVE`. V1 and the default memory workflow retain
their old stop-on-quality-failure behavior; they cannot opt into the new policy
without a new reviewed condition.

## Reviewed offline plan, not execution authorization

Plan: `.local/catalog-comprehension-v2/offline-20261205/reviewed-plan.json`.
Canonical plan SHA-256:

```text
0ce640f9102a0e5948ba8bca7ce0277f13da5363c76ced02f6a465a8169e6b80
```

| Representation | Native-counted input | Output reservation | Safety | Required context |
|---|---:|---:|---:|---:|
| Full | 1600 | 512 | 1024 | 3136 |
| Catalog-Once | 972 | 512 | 1024 | 2508 |

The same renderer/tokenizer predicts 628 fewer input tokens (39.25%). This is
not actual generation usage or evidence of equivalent comprehension. Total
input is 2572; maximum pair usage including both 512-token outputs is 3596,
within 6144 accounted tokens. Safety reservation is not consumed usage.
The existing oversized fixture is rejected locally and never dispatched.

Configuration remains pinned Ollama 0.40.16 / qwen3.5:4b, temperature 0,
think:false, num_ctx=4096, num_predict=512, truncate:false, shift:false.
Maximum two generations, Full then Catalog-Once, no repairs or retries;
180 seconds per request including recount/preparation and validation,
420 seconds total best-effort including readiness/persistence. No hard OS
deadline is claimed. Unknown usage remains conservatively reserved.
Fresh execution preflight requires >=5 GiB RAM, >=2 GiB disk, matching assets,
no competing inference/connections or preloaded models, and exclusive-use
confirmation. Those runtime conditions are not established by this offline task.

Source changes invalidate this plan. Never reuse V1 authorization. Separate
explicit human authorization of this exact V2 plan is required before execution.

## Reproducible public checks

From the repository root, with project dependencies and pytest installed:

```powershell
python -B -m pytest tests/research/test_catalog_once_v2.py tests/research/test_catalog_once_compatibility.py tests/research/test_local_qwen_compatibility.py tests/research/test_neutral_4k_compatibility.py -q -p no:cacheprovider
python -B -m tests.research.context_experiments.local_qwen_compatibility --task catalog-comprehension-v2 --mode compare
```

These are mocked tests/preview, without private evidence or model assets.
To prepare a NEW local plan using matching installed counting assets, no inference:

```powershell
python -B -m tests.research.context_experiments.local_qwen_compatibility --task catalog-comprehension-v2 --mode compare --prepare-offline --output .local/catalog-v2-team-plan-01.json
```

After separate authorization and successful fresh preflight only:

```powershell
python -B -m tests.research.context_experiments.local_qwen_compatibility --task catalog-comprehension-v2 --mode compare --execute --authorize-local-qwen --confirm-exclusive-local-inference --plan .local/catalog-comprehension-v2/offline-20261205/reviewed-plan.json --plan-sha256 0ce640f9102a0e5948ba8bca7ce0277f13da5363c76ced02f6a465a8169e6b80
```

That execution command has not been run. Do not assume another machine has the
same plan fingerprint. No new production context mode is activated.

## Offline verification and remaining limitation

Focused tests: 171 passed, zero failures. Broader related regression: 553 passed,
36 optional historical counting tests deselected, zero failures; these totals
overlap. No native engine episodes or model inference were executed.
Tests cover the predicate truth table, strict scores, reversible catalog data,
old-condition isolation, source/auth/policy drift, both-arm quality failures,
malformed answers versus envelopes, identity/context/usage failures, token and
time budgets, cancellation, unknown reservations and owned cleanup.

V1 requests still match the saved requests exactly. Historical evidence and
production source hashes are checked against the task-start manifest.
This condition is ready for separately authorized bounded neutral measurement;
model comprehension, total-token savings and production suitability remain
unqualified. No commit, publication or modification of PR #3 is part of this task.
