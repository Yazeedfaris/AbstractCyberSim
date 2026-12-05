# Context efficiency and decision quality: diagnostic protocol draft v1

**DRAFT — NOT A FROZEN HELD-OUT STUDY PROTOCOL.**

This document authorizes no inference, native execution, scientific evaluation,
study freeze or changes to production. Authority remains
[REVISED_GRADUATION_PLAN.md](REVISED_GRADUATION_PLAN.md), and the primary treatment
remains [Qwen with Organizational Guidance](COGNITION_RESEARCH_NOTE_V1.md).
Production/PR #3 behavior is unchanged. A 4096 context is no longer a success
criterion. The question is end-to-end resource reduction without loss of
decision quality, information rights or research comparability.

## 1. Current evidence and limits

Full-context Independent, Hierarchy and Swarm bounded technical qualifications
do not establish mission success, scientific superiority or V2 quality. V2 is
an isolated saved-context representation. Its retrieval choices are currently
scripted. Reversible archiving restored before inference saves no model input.

Ninety coordinator-relayed sections have researcher-audited source/delivery
chains, but remain withheld by the unchanged V2 prototype. Therefore equal
information availability between Full Context and V2 is NOT established. An
apparent saving due to withholding is not an admissible efficiency result.
Resolving this requires a separately reviewed authorization implementation,
not granting access based on this document or widening production gateway rules.

## 2. Offline measurement v1

Run from the repository root, using an existing appropriate environment:

```powershell
.\.venv\Scripts\python.exe -B -m tests.research.context_experiments.efficiency --assumptions tests/research/fixtures/context_efficiency_assumptions_v1.json --output .local/context-efficiency-v1/NEW-report.json
.\.venv\Scripts\python.exe -B -m pytest tests/research/test_context_efficiency.py -q -p no:cacheprovider
```

The measurement command requires the explicitly pinned private historical corpus
and reviewed saved measurements. It fails when required evidence/identity is
missing or changed. It uses the existing pinned vocabulary-only helper, without
HTTP, model tensors, generation or engine execution. It writes a NEW ignored
local report; it never overwrites an existing report. It requires the existing
Windows/local tokenizer assets, not just portable test fixtures. Unit tests use
neutral fixtures and mocked counts; teammates do not need private pilot files.

The manifest fixes 85 snapshots. Wire transcript records, pre-dispatch rejections
and reconstructed frame contexts are separate populations. Summing snapshots
does not estimate a new episode: some are alternate/overlapping views of the
same recorded moment. Historical episodes also differ in source, prompts,
configuration and interruption history. They are not a paired treatment sample.

Each historical request retains actor/role/episode/index, request hash, persisted
versus reconstructed identity, measured input/output when present, format repair,
dispatch status, latency and conservative unknown reservations. Coordinator
calls are included. Legacy dispatch inferred from provider accounting/latency
fields is labelled. An identical request body can legitimately be sent twice;
episode/index identity, not body deduplication, controls request accounting.
Provider transcript JSON validity does not itself prove historical Pydantic,
admission or native success; recorded aggregate outcomes remain separately tagged.

## 3. Complete cost model

For R scripted retrieval rounds, R in {0,1,2}, the modeled sequence is:

1. Initial complete system/user/schema request.
2. A model retrieval-control output (assumed token count, not a real decision).
3. A local read of only that actor/role/snapshot's eligible indexed reference.
4. A new complete request containing the core and cumulative retrieved results.

Repeat steps 2–4 at most once more. No retrieval reference is chosen autonomously
in these measurements. Each local read itself makes zero model requests. Its
contents are charged as input only when resent in a follow-up. Report control
bytes, result bytes, incremental input and request hashes separately. Historical
system/schema are retained as counting proxies; this is NOT a qualified new
generation/tool-use protocol. No production prompt is rewritten.

Aggregate input = sum of ALL complete requests, including repeated system/core
and earlier retrieval results. Peak context = largest single input plus the
preserved 512 output reservation and 1024 safety reservation. Safety/capacity
headroom is never billed input/output. Context-capacity qualification is distinct
from efficiency, and the production 24576 profile remains unchanged.

Output lengths and repair frequency are unmeasured for V2. The supplied example
configuration explicitly assumes 64/128/512 final output tokens, 32 per retrieval
control, zero cache hits, and zero or one repair. A repair uses final-input replay
as a sensitivity proxy: actual repair instructions/error text may cost more.
Do not present this proxy as exact repair cost or a bound. Full Context's matched
token comparison uses the SAME final-output assumption; its observed repairs
are reported separately. One extra V2 repair is an asymmetric sensitivity, not
a scientific treatment estimate. Latency for V2 stays unavailable.

The provider-neutral calculator supports explicit input/output and optional
cached-input prices. Input includes cached tokens; cached <= input. Cache use
must be supplied explicitly. Missing usage is not zero, and a missing cached
rate cannot silently price cached tokens at the ordinary rate. No provider
prices are built in. The example uses **ILLUSTRATIVE_UNITS**, input=1 and output=2
per million, NOT market rates or actual Ollama charges. Electricity, CPU time,
minimum fees, storage, cache writes and provider-specific billing are excluded.
Unknown-usage reservations stay resource accounting, not an API invoice.

## 4. Separately authorized quality comparison

Before any model-based diagnostic, review and authorize the exact neutral or
agent-context fixture scope, call/token/wall limits, resource preflight, model
fingerprints, complete protocol, termination rules and evidence destination.
This task grants none of that execution authorization. Native/scientific
episodes additionally require their existing admission and human authorization.

First qualify a neutral structured retrieval protocol. Then a bounded diagnostic
may compare Full Context and V2 at identical recipient snapshots, with the same
model/tokenizer/renderer/schema, temperature, output limits, suggestion treatment
and logically available information. Both must retain stale/conflicting evidence,
source/receipt timing, delivery rights and owned-session restrictions. Never
substitute hidden researcher truth for missing model-visible evidence. Failure
to retrieve available evidence is an outcome, not permission to leak it.

Use paired scenario/configuration/world/seed/initial resources and transport
settings. Keep Hierarchy and Swarm as separate strata; count coordinator input,
output, latency, repairs and all retrievals. Freeze total team resource ceilings
as well as per-call limits. Do not infer faster end-to-end performance from a
smaller peak request. Record warm/cold state, caching, counter/retrieval overhead,
hardware and scheduling; historical request latency alone omits pre-dispatch
preparation and includes some interrupted requests.

Predeclare quality outcomes:

- Structured output/schema validity before and after bounded repair; no fallback.
- Citation visibility, origin, delivery timing, target/source/method relevance,
  insufficiency, stale/conflicting evidence, and unauthorized reference attempts,
  using the separately versioned citation diagnostics where applicable.
- For an independently authorized native evaluation: legal admission, mission
  progress/success, censored completion, wasted/duplicate attempts, investigation
  and coordination behavior under the existing metric definitions/versions.
- End-to-end input/output tokens, unknown usage, actual requests by role,
  retrieval/control/repair costs, wall latency, preparation time and failure rate.

Identical actions are not required for equal quality; agreement with a suggestion
does not prove copying. Visible peer information does not prove causal influence.
No decision optimality is assumed from compactness, schema validity or citations.

Classify context rejection, missing/unauthorized reference, invalid JSON/schema,
admission rejection, native FALSE outcome, provider failure, timeout, cancellation
and suspended/interrupted execution separately. Preserve partial usage and
censoring. Do not retry inconvenient outcomes or remove them after seeing results.
Predeclare denominators and any missingness/exclusion rules before execution.

There is currently NO justified non-inferiority margin, sample size or evidence
that V2 preserves decision quality. These require substantive outcome-specific
justification and a prospective analysis plan. Neither this diagnostic nor
historical snapshots can enter held-out/final analysis silently. Original nine
evaluation metrics and historical outcomes are unchanged.

## 5. Acceptance for this offline stage

Required: deterministic accounting/report hashes; bounded cumulative retrieval;
explicit missing usage/prices; role isolation; preserved evidence hashes and
production source; measured versus assumed fields labelled; scenarios in which
V2 loses tokens/cost explicitly disclosed. Passing these checks establishes
measurement readiness only. It does not qualify V2 for production or science.
