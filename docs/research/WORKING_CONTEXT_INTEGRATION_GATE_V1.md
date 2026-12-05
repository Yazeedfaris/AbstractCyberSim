# Working Context V1 — redundant retrieval and integration review gate

Targeted offline review, 2026-12-06, `review/context-full-guardrails`.
No inference, native episode, runtime activation or new execution plan.

## What the saved run proves

Run `.local/neutral-quality-paired/9791abf403fe46beaa60756606d3e6f0` contains
the initial Working request, actual NeedContext output, authorized lookup result,
follow-up request and actual final answer. The first Working packet already has
`entry_j31` at `context.records[0]`, not just in `context.evidence_index`.

All seven canonical fields are present: id, subject, complete condition text,
source `mechanic_b`, observed_tick 14, received_tick 15, stale false. Its index
entry says `details: present`. The returned record equals that complete inline
record exactly, including provenance and timing. The lookup adds zero newly
visible records and consumes one permitted retrieval round and a generation.
Both final answers are identical and pass the unchanged strict scorer.

The existing instruction explicitly says that context.records holds complete
already-visible records and NeedContext is available for missing details. The
information contract permits reading actually present records. There is no
instruction requiring every citation to be fetched first. The lookup contract
nevertheless allows an authorized present ID; it does not enforce a novelty
restriction. Therefore the lookup is allowed AND informationally redundant.

No serialization omission, permission leak or confirmed instruction contradiction
was found. Why Qwen requested it is unknown. There is no recorded explanation
and no causal no-retrieval counterfactual. Do not infer a reasoning cause or
fabricate the answer/cost of a generation that never happened. No prompt change,
lookup suppression, automatic cache response or final-answer synthesis is justified
by this one run.

## Observed cost, unchanged historical accounting

| Arm/request | Actual input | Actual output | Actual total | HTTP seconds |
|---|---:|---:|---:|---:|
| Full final answer | 4048 | 166 | 4214 | 115.34 |
| Working NeedContext | 1810 | 98 | 1908 | 48.26 |
| Working final answer | 1990 | 166 | 2156 | 44.70 |

Working total is 4064 vs Full 4214: 150 tokens / 3.56% net savings after all
requests. Pair usage is 8278, no unknown usage. Request times including counting
and preparation are 121.00s Full vs 104.30s Working; overall 235.68s. Full incurred
9.44s cold loading and Working was warm. Timing is not causal evidence of a
representation benefit. Safety reservations are not consumed usage or a bill.

## Smallest justified improvement: separate read-only novelty diagnostic

`working_retrieval_audit.visibility_audit` validates and replays the existing
authorized trace on a copy, using current canonical records and existing scope/
snapshot/round/response checks. It never builds a model request, calls a provider,
changes original state, suppresses lookup or alters an answer. It is not imported
by the neutral runner or production. No existing request or plan fingerprint
changes because of this reporting-only addition.

Diagnostic version `working_retrieval_visibility_audit_v1` separates:

- complete record already visible before lookup;
- indexed but deferred details newly made visible;
- mixed old/new records in one response;
- failed lookup with no information grant;
- repeat retrieval after an earlier successful retrieval.

Identity plus complete content/provenance/times must match. Similar text, the
same subject, or mere index membership is insufficient. Missing or forged
content fails closed. Distinct IDs/sources/observation times are not merged.

This is NOT a redefinition of existing metrics. In particular, the neutral
scorer's `unnecessary_retrieved_record_occurrences` tests task irrelevance,
not prior complete visibility. A relevant record like entry_j31 can be
informationally redundant. Do not retrofit the new diagnostic into historical
metrics or reinterpret zero irrelevant lookups as zero redundant lookups.

## GO for limited neutral opt-in review; NO-GO for production activation

A limited review of the isolated neutral adapter is justified. Existing Full
stays the default and all original rights remain unchanged. The review gates are:

1. Exact plan/model/generation/source identities and common settings, fresh
   resources and exclusivity; no silent truncation or budget extensions.
2. Complete strict answer, relevant authorized citations, correct source/time/
   staleness and appropriate abstention under the original task contract.
3. Same initial information rights; old/conflicting details legitimately
   retrieved within existing limits, no hidden truth or cross-reader visibility.
4. Every generation, failed attempt and retrieval continuation counted. Unknown
   usage prevents a complete efficiency verdict. Cost efficiency requires lower
   total actual Working usage, not just a smaller initial prompt. A quality pass
   with higher cost remains a cost failure. Do not invent a post-hoc margin to
   make 3.56% a general effectiveness claim.
5. Answer-quality failures remain distinct from runtime/safety failure. Full
   baseline bytes and admission behavior must remain unchanged; no fallback
   generations or model substitutions are added automatically.

This one development case clears its own quality and net-token comparison; it
does not establish general non-inferiority, robust cost advantage or cyber-agent
qualification. Older/multiple/conflicting evidence and retrieval exhaustion are
covered structurally by mocks, not newly qualified with real Qwen here.

Concrete production blockers remain: `ContextManager` accepts only full/observe
and explicitly blocks experimental_compact; `Cognition.worker` validates
ActionProposal and the coordinator validates assignment proposals. The neutral
FinalAnswer/NeedContext workflow is not that contract. There is no qualified
Working production hook. A separate compatibility/permission/quality/cost review
would be needed before any such opt-in runtime connection; this task implements
none and creates no new architecture or research phase.

## Team reproduction

Public offline checks require project dependencies/pytest, no Ollama or private
historical files:

```powershell
python -B -m pytest tests/research/test_working_retrieval_audit.py tests/research/test_working_context.py tests/research/test_working_context_runner.py tests/research/test_neutral_quality_benchmark.py -q -p no:cacheprovider
```

The diagnostic has no live CLI or production flag. No new authorization is
issued. The previous one-pair authorization was consumed; unchanged source
fingerprints do not authorize another run. Original result and transcripts
remain untouched. No commit, push, activation or automatic merge is part of
this review.

Final offline regressions: 690 passed, zero failed, 36 optional historical/native
count checks deselected. The 19 new public diagnostic tests cover complete vs
indexed-only visibility, mixed/repeated/failed lookups, distinct provenance and
time, corruption rejection, no network use and unchanged Full requests.
