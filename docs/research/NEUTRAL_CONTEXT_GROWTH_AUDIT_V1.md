# Neutral context growth audit V1

Bounded offline increment, 2026-12-05, branch `review/context-full-guardrails`.
No model generation, engine episode, production change or new context builder.
The existing `efficiency.scaling_inputs`, `context_archive.pack/restore`, pinned
renderer/tokenizer and neutral `interned_v1` instructions are reused unchanged.

## Scope and reproducibility

Three existing own-memory sizing snapshots contain 1, 3 and 12 maintenance
records; the four existing ledger snapshots contain 4, 12, 16 and 24 authorized
records at ticks 3, 9, 15 and 20. The own-memory sequence is a size comparison,
not a newly executed episode. Ledger views come from the existing benchmark
recipient/delivery/forwarding filter. Foreign-recipient, undelivered and
nonforwardable records remain unavailable. No private historical file is
required for public tests or this public fixture measurement.

Both forms retain all underlying authorized records. Only exactly equal
containers use the existing literal path references; surrounding source,
origin, evidence IDs, time, actor, ownership and stale/conflict metadata are
not silently merged. Restoration must reproduce the complete original JSON.
Neutral ledger views are checked against their actual existing preparation
filter, rather than exempting unknown private-memory fields from validation.

Previously saved sizing results were reproduced for all 7 snapshots. Existing
historical usage summaries were inspected separately: 42 dispatched requests,
111821 known input and 5231 known output tokens, five incomplete-usage requests
and 66745 unknown accounted reservations. This mixed historical cohort is not
a paired treatment comparison. Reservations are not actual consumption.

## Complete rendered input measurements

| Existing snapshot | Records | Full | interned_v1 | Full minus interned | Recommendation |
|---|---:|---:|---:|---:|---|
| small_own_note | 1 | 949 | 868 | 81 | Neutral experiment only |
| medium_own_notes | 3 | 2042 | 1551 | 491 | Neutral experiment only |
| large_own_notes | 12 | 7042 | 4723 | 2319 | Neutral experiment only |
| ledger_step_3 | 4 | 998 | 1100 | -102 | Keep Full |
| ledger_step_9 | 12 | 2102 | 2207 | -105 | Keep Full |
| ledger_step_15 | 16 | 2644 | 2748 | -104 | Keep Full |
| ledger_step_20 | 24 | 3776 | 3883 | -107 | Keep Full |

Own-memory aggregate input: 10033 vs 7142, saving 2891 tokens (28.81%).
Peak input: 7042 vs 4723. There are 2, 6 and 24 exact value-container
references in these snapshots, notably maintenance notes repeated in hosts,
belief records and belief history. No record is discarded.

Ledger aggregate input: 9520 vs 9938, an increase of 418 (4.39%). Peak input:
3776 vs 3883. It has zero eligible exact container references: distinct
records/updates and an evidence index are not redundant copies of whole
containers. The archive's scope/hash/reference framing adds cost. Rejected
rows remain Full; the report does NOT install an automatic model-input router.

These totals include complete per-call inputs, including reference protocol
overhead. They assume one request per snapshot for aggregation, not free
cross-request caching. Output tokens, latency, total generation usage and
quality were not measured. No projected API prices are supplied.

## Growth attribution: conditional value deltas, not intrinsic token costs

BPE token costs cannot be uniquely split by semantic category. The audit
keeps the full JSON keys, container structure and request envelope in a base
measurement, null-masks scalar values for analysis only, then restores groups
in this fixed order: static metadata, history, new, updated, conflicting,
exact duplicates. Signed token deltas plus the base telescope exactly to Full.
They depend on this order and adjacent tokens; they are not additive standalone
field costs. Diagnostic masks are never sent to a model or used for admission.

| Snapshot | Base | Static | History | New/current state | Updated | Conflicting | Exact duplicate values | Full |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| small_own_note | 644 | 7 | 12 | 114 | 0 | 0 | 172 | 949 |
| medium_own_notes | 1093 | 7 | 142 | 246 | 0 | 0 | 554 | 2042 |
| large_own_notes | 3117 | 7 | 500 | 1138 | 0 | 0 | 2280 | 7042 |
| ledger_step_3 | 489 | 68 | 0 | 441 | 0 | 0 | 0 | 998 |
| ledger_step_9 | 809 | 71 | 385 | 837 | 0 | 0 | 0 | 2102 |
| ledger_step_15 | 970 | 70 | 1168 | 62 | 374 | 0 | 0 | 2644 |
| ledger_step_20 | 1290 | 68 | 1542 | 59 | 817 | 0 | 0 | 3776 |

New means first visible in this snapshot sequence (plus uncategorized current
state). Updated means a distinct later observation of an already represented
subject. Retained record IDs and belief history are history, including updated
derived age/stale labels. Stable facts, source, rights or times changing under
an existing ID fail explicitly. Same-subject/same-observation-time unequal
recorded conditions are labeled record-value conflicts; this is not proof of
factual contradiction or current world truth. No such conflicts occur in the
seven sizing snapshots; deterministic tests cover them without fabricating
conflicts in the measured dataset. Different times or sources alone do not
establish a conflict, and distinct provenance never licenses deduplication.

Static fixture constraints/public metadata recur across calls; the audit does
not remove them or merge sessions. Exact duplicate value deltas are not the
same as net archive savings: all JSON/reference framing and token interactions
are included in the latter. Classification does not affect representation.

## Capacity and quality restrictions

Output reservation remains 512 and safety reservation 1024; neither is measured
generation usage. At 4096, both representations of ledger steps 15/20 and the
large own-memory snapshot remain over budget including these reservations.
For example, large memory requires 8578 Full or 6259 interned; ledger step 20
requires 5312 or 5419. Nothing is truncated or dispatched, and 4K is not solved.
Counting uses the existing 24576 reference renderer, not a new runtime context
setting or independent qualification of the alternate request on a live model.

Full remains the production default byte-for-byte. NeedContext, Catalog-Once
and cyber action selection are untouched. Previous Catalog-Once source
attribution FAIL is preserved. Structural losslessness is not proof of model
comprehension: existing limited neutral interning success does not qualify
these larger contexts. Further separately authorized quality testing could
target a useful repeated-memory case; unique-ledger interning is not supported
by these cost results. No live plan or execution authorization is created here.

## Team commands

Public deterministic/mocked checks (no Ollama assets or private evidence):

```powershell
python -B -m pytest tests/research/test_context_growth.py tests/research/test_context_efficiency.py tests/research/test_context_archive.py tests/research/test_context_builder_v2.py tests/research/test_local_qwen_compatibility.py -q -p no:cacheprovider
```

With the existing pinned local vocabulary/GGUF/libllama assets, an opt-in,
filesystem-only measurement, HTTP disabled in the vocabulary worker:

```powershell
python -B -m tests.research.context_experiments.efficiency --public-growth-audit --output .local/team-growth-audit-01.json
```

Use a new ignored output path; existing evidence is never overwritten. No live
CLI flag exists in this measurement path. The original `--public-scaling`
behavior is preserved. New deterministic tests cover complete reconstruction,
source/identity stability, authorization, conditional token sums, count identity,
cost regressions, no private-file dependency and no evidence overwrite.
