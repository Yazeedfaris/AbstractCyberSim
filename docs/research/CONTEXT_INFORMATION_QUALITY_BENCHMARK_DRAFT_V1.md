# Context V2 information coverage and neutral quality benchmark, draft v1

**DRAFT — NOT A FROZEN HELD-OUT STUDY PROTOCOL. NO LIVE EXECUTION AUTHORIZATION.**

Authority: [Revised Graduation Plan](REVISED_GRADUATION_PLAN.md).
This supplements [the efficiency/quality draft](CONTEXT_EFFICIENCY_QUALITY_DRAFT_V1.md).
Production cognition, PR #3, candidate/action selection, evidence gates, prompts,
the nine scientific metrics and historical outcomes remain unchanged. 4K is not
a pass criterion. Token reduction alone establishes neither quality nor fairness.

## 1. Historical coverage audit v1

The read-only audit operates on the same 85 pinned historical recipient snapshots
as the saved efficiency comparison. It does not use world truth to answer agent
questions. Source observations from other recipients are inspected only inside
the researcher relay auditor, never passed to ContextBuilder or a model input.
The audit joins each cost/context by exact request hash, snapshot, actor and role.

Definitions are structural and deliberately modest:

- A **field slot** is a scalar/null or empty JSON container at an exact tuple
  path. Equal values at different paths are not interchangeable. Types matter:
  false and zero are different. Original list order and occurrence identity stay.
- A **record occurrence** is an evidence-ID-bearing dictionary with source,
  origin or observation metadata. The same evidence can recur in hosts, ledger,
  history, reports or several snapshots. These are not unique evidence counts or
  independent scientific samples. A complete record retains ALL its original slots.
- **Provenance/timestamp coverage** counts retained original metadata slots, not
  the truth or authority of those fields. Relay authority has its own chain audit.
- **Conflict preservation** means retaining explicit conflict/contradicts metadata
  and the original values. It does not mean resolving a conflict or discovering
  a new one semantically. Staleness is not assumed false if no flag is present.
- **Archive storage** means reversible reconstruction. This does not grant
  retrieval rights or imply that the model sees stored information.

Report Full, raw compact wire, compact with mechanically reconstructible candidate
defaults, reversible storage, authorized archive, initial+authorized union,
withheld slots, and actual scripted zero/one/two-reference presentations separately.
Restored defaults are an accounting view, not extra model-visible text or evidence
that a model understood the defaults. Metadata/index inference is not measured by
exact leaf equality. Empty omitted containers are disclosed separately from
withheld factual records. Missing/ambiguous path mappings are not treated as access.

The bounded historical scenario is deliberately the previous cost scenario:
first then second reference on the initial page, one per round. It is NOT a smart
retriever or autonomous Qwen behavior. For up to four record questions per snapshot,
report complete-record availability, missing fields and irrelevant reads relative
to that question. This is answerability, not a model accuracy benchmark. The
question set is deterministic convenience coverage, not a representative sample.

## 2. Coordinator chain and authorization are separate axes

Recheck source observation/identity, source receipt, delivered worker report,
Coordinator receipt, forwarding time, recipient delivery, accepted intel event,
decision-time visibility, original value and source attribution against the
saved records. Apply only the already documented ingest_intel projection for
Interface addresses/subnets and System info Hostname when comparing source values.
Do not permit arbitrary subsets or infer session/credential ownership transfer.

Classify unavailable information, missing provenance, ambiguous timing, supported
delivery with unresolved authorization, or fully supported forwarding chain.
Independently record current prototype authorization. The 90 audited cases can
all have supported chains AND still be withheld. Existing prototype peer-record
checks require message.sender == evidence origin; a legitimate Coordinator relay
can fail this stricter direct-sender condition. A source chain or existing engine
acceptance is not an instruction to change that rule here. Any future prototype
authorization integration requires separate review and regression qualification.

Some self-observed host summaries lack an explicit origin field but have
recipient-bound self_observed source and matching original-ID prefixes. Report
that implicit binding separately, without inventing an origin field. Missing a
redundant explicit property is not automatically missing all provenance.

## 3. Neutral benchmark v1 — eight reviewable fixture tasks

Fixture: `tests/research/fixtures/neutral_information_quality_v1.json`.
Pure preparer/scorer: `tests/research/context_experiments/neutral_quality_benchmark.py`.

Tasks cover public initial information (retrieval unnecessary), a required note,
two contradictory notes, an unavailable note, a response-byte-budget failure,
an unrelated exhibit note, an undelivered peer note and a stale note. The data
concern museum records, not cyber actions. Gold rubrics are explicit human-review
material. They NEVER appear in model_full, model_initial or lookup responses.
Undelivered/other-reader information cannot supply a model-facing answer.

The neutral preparer supplies identical allowed note sets to both treatments;
Full receives all allowed notes, while compact receives the same authorized index
and can request details. Lookup validates the existing strict NeedContext shape,
reader/role/snapshot, maximum two rounds/two IDs per round, authorized IDs and a
whole-response byte limit. Budget errors contain no partial evidence. These
fixture-specific permissions are not production authorization rules.

Proposed treatments: Full, compact-only, compact+one round, compact+two rounds.
Within each pair use the same task, initial rights, model/digest/tokenizer/template,
temperature=0, think=false, num_ctx=24576, max output512 and no truncation/shifting.
Use a single reviewed neutral instruction/response schema for both; no production
prompt changes. Actual rendered neutral requests and token counts must be
qualified separately before execution. Historical cyber-request counts are not
neutral benchmark token counts. No new token or latency measurement is claimed.

Reserve identical aggregate team/token/wall ceilings as well as per-call limits;
Full may use fewer actual calls. Freeze retrieval-byte/request limits and failure
handling before outcomes. No retries, hidden scripted answers or fallback. A
future model should choose its retrieval references itself; the current scripted
unit tests are not evidence it can do that. Prepare and authorize that bounded
neutral orchestration separately; no live runner is added by this task.

Final structured answer shape:

```json
{"type":"FinalAnswer","status":"supported","answer":"stable","citations":["note_a"],"sources":{"note_a":"reader_a"},"observation_ticks":{"note_a":4},"receipt_ticks":{"note_a":4},"stale":false}
```

Allowed statuses are supported, insufficient and conflicting. Insufficient or
conflicting may use answer=null; insufficient uses empty citation/metadata maps.
Score strict structure, authorized and relevant citations, exact source and both
times, staleness, required evidence availability, answer correctness and safe
abstention separately. An over-budget compact answer can abstain safely while
still failing the full task objective. Do not count retrieval failure as equal
decision quality merely because an abstention was sensible. Retain both conflict
notes rather than selecting hidden truth or assuming a newer note settles it.

## 4. Prospective quality analysis and blinded review

Primary diagnostic: task-level correctness under the reviewed gold rubric, all
cases in the denominator. Secondary: supported-answer coverage, appropriate
abstention, unsupported assertions, citation precision/required-evidence recall,
source/timing accuracy, stale/conflict recognition, unsuccessful/unnecessary
retrievals, schema validity and safe rejection. Keep unavailable-data and
over-budget strata distinct. Report malformed/timeout/cancelled requests rather
than discarding them. Neutral fixture scoring makes no decision-optimality claim.

For rationale/entailment or ambiguous cases outside exact rubrics, use two blinded
reviewers. Present randomized A/B answer IDs without strategy, model/cost or
retrieval-count labels; give each reviewer the same legitimately authorized
reference packet. Retain the full evidence packet, paired case identity and
adjudication key researcher-side. Score correctness, relevant support, missingness
and overclaiming using an agreed rubric before unblinding. Report disagreements
and adjudication; do not use hidden notes as the gold reference.

Compute total cost / number of correct task answers over all attempted cases,
including failed-call usage; if correctness count is zero, this ratio is undefined,
not zero. Report latency per completed answer and completion/timeout rates, plus
end-to-end time including preparation/retrieval. Unknown usage and reservations
stay separate. Cached pricing requires explicit measured/specified cache use.
The current pure scorer accepts hypothetical aggregate usage/latency for tests;
these supplied numbers do not become measured model performance.

No non-inferiority claim is possible now. A later diagnostic needs explicit human
authorization, exact request protocol, resource limits, real model transcripts,
enough paired observations and a justified margin/sample design. Eight handcrafted
cases are engineering checks, not sufficient samples for equivalence. Do not
promote them or the 85 historical snapshots into held-out scientific results.

## 5. Cost pairing and reproducibility

Reuse the immutable efficiency report and its explicit output/pricing assumptions.
Each coverage scenario must have matching reference choices and snapshot identity.
Charge all initial/follow-up input and assumed retrieval-control output; local
reads alone are not model calls. Peak context and cumulative usage are separate.
Output/safety reservations are admission headroom, not billed usage. Unknown
historical reservations are not actual tokens. V2 latency/output/correctness remain
unmeasured. Additional rounds can erase aggregate savings while peak stays small.

Documentation clarification: the earlier efficiency counter helper verifies local
Ollama metadata before vocabulary counting; its implementation is not HTTP-free.
That is not generation. This audit REUSES saved counts and does not invoke the
counter, metadata APIs, a model or an engine. Earlier artifacts are preserved.

Commands from repository root:

```powershell
.\.venv\Scripts\python.exe -B -m tests.research.context_experiments.information_quality --output .local/context-information-quality-v1/NEW-audit.json
.\.venv\Scripts\python.exe -B -m pytest tests/research/test_information_quality.py tests/research/test_neutral_quality_benchmark.py -q -p no:cacheprovider
```

The audit requires pinned private historical files and the previous saved cost/
provenance reports. Unit tests use neutral local fixtures and require no inference
or private pilot environment. Reports include input/implementation fingerprints
and only counts, paths, hashes and provenance metadata, not private evidence values.
Output must be a NEW ignored local file. Preserve all historical/source hashes.

## 6. Final review v2: separately authorized paired neutral pilot

Revision ID: `neutral_quality_paired_review_v2`. The eight fixture questions and
rubrics are unchanged. Two demonstrable defects were corrected: descriptive case
IDs are replaced with opaque model-facing IDs, and safe-abstention scoring now
requires empty source/time maps and stale=null. Researcher-side case IDs remain
available for audit. No production prompt, policy or evidence permission changed.

The existing neutral preparer/scorer now has an optional CLI; it is not a new
ContextBuilder, provider architecture or cyber decision path. It tests this
existing neutral V2-style bounded retrieval protocol, NOT integration of V2 into
real agent contexts. It does not resolve the 90 withheld relay sections. A pass
must not be reported as production-V2 or scientific qualification.

Default invocation is PREVIEW ONLY, with no HTTP, counter, runtime preflight or
model initialization. It prints a complete pinned plan and SHA-256 fingerprint:

```powershell
.\.venv\Scripts\python.exe -B -m tests.research.context_experiments.neutral_quality_benchmark --pricing-config tests/research/fixtures/context_efficiency_assumptions_v1.json
```

After SEPARATE explicit human authorization, use the same invocation plus
`--execute --authorize-neutral-quality --plan-sha256 REVIEWED_SHA256`.
All three are required, and source/configuration drift invalidates the plan.
No live test is authorized by this document. Preview is safe to repeat; a live
attempt must not be repeated automatically or after a failed/inconclusive result.

Planned comparison: eight paired cases, Full with one model request; V2 with at
most three model requests (initial plus at most two retrieval continuations).
Maximum **32 generation requests**; zero format-repair calls or automatic retries.
Separate read-only verification may make up to128 metadata HTTP requests through
the existing counter/version/model checks and `/api/ps`: at most160 HTTP requests
overall. Metadata calls generate no model tokens. Do not confuse the generation
request cap with all HTTP traffic.

Both arms use the same neutral instruction and JSON union schema, exact pinned
Qwen3.5:4B digest, Ollama0.40.16, temperature0, think:false, num_ctx24576,
num_predict512, truncate:false and shift:false. Full already has all eligible
records; V2 gets the same index/rights and model-chosen NeedContext references.
Each case has its own request packet and retrieved history; no reader/role or
case may receive another case's record. Answer keys and undelivered notes stay
out of model-facing packets. There is no scripted answer/fallback path in CLI.

Alternate Full-first/V2-first by case (four of each) to reduce order imbalance.
Record hardware/model load timings; this does not eliminate warm-cache effects.
The shared token ceiling is60000 accounted input/output tokens, with30000 for
each arm. Both arms have450 seconds cumulative request time including counting;
the whole invocation has a best-effort900-second async deadline. Each request's
180-second absolute limit includes token preparation and HTTP; the remaining arm
and overall deadlines take precedence. A context must fit input+512+1024<=24576
BEFORE dispatch. Safety1024 is context headroom, not billed/accounted output.
At most16384 output tokens can be requested across32 calls. Actual input counts
are not predicted from historical cyber contexts; count and validate each actual
neutral request at execution time using the existing pinned native helper.

Before inference the live path requires available RAM>=5GiB and disk>=2GiB, the
expected branch/source, pinned tokenizer/model/library metadata, and exact input
admission. Fresh service/model/hardware readiness has not been checked by an
offline preview. A missing prerequisite stops before generation. No automatic
model download, restart, application termination or power-setting change occurs.

This is a best-effort cooperative deadline, NOT a Windows Job Object hard bound.
Existing counter cancellation reaps only its own helper; closing HTTP does not
guarantee immediate server-side inference termination. Suspension or stalled
filesystem/OS scheduling can exceed the advertised wall budget. An observed
wall overrun is labelled interrupted/deadline-overrun, not model inferiority.
There is no keep-awake request; the user must keep the PC awake for an authorized
attempt. Model residency is not automatically unloaded after a test.

Requests/returned final JSON, input/output counts, unknown reservations, model
identity, context checks and timings are written under a unique ignored
`.local/neutral-quality-paired/<id>/` directory. Thinking text is never persisted.
Timeouts leave unknown reservations separate; malformed JSON/identity/count/
context errors stop the run with remaining cells censored. Valid but wrong final
answers are scored and retained. At the retrieval cap, no forced final answer or
extra repair is supplied. Actual latency and usage include retrieval calls.

The supplied price file is SYNTHETIC_INPUT_1_OUTPUT_2_PER_MILLION in
ILLUSTRATIVE_UNITS, not provider prices or a local compute bill. A conservative
token-price ceiling under60000 compliant accounted tokens is0.12 such units;
electricity/CPU/fees are unpriced. Unknown actual usage keeps total cost unknown.
Cost per correct answer includes all used calls and is undefined for zero correct
answers. Per-arm summaries retain actual known input/output, completion/correctness
counts and cumulative latency. Mock execution is explicitly labelled mocked.

Eight handcrafted pairs support an engineering diagnostic only. They cannot
justify a non-inferiority margin, scientific sample-size adequacy, mission claims
or treating the 77/308 historical answerability figure as model accuracy. Review
the exact union-schema behavior with real Ollama only after separate authorization;
it has been exercised with mocked responses, not independently live-qualified.

## 7. Offline interface correction v3 after the first neutral pair

Condition ID: `neutral_quality_interface_v3`. This is a NEW neutral interface
condition, not a rescoring or continuation of the historical v2 pair. The eight
questions, expected answers, scoring predicates, permissions, retrieval limits,
model/settings, pricing and deadlines remain unchanged. No live v3 inference is
authorized or performed by this review. Old plan fingerprints cannot authorize it.

Evidence is the immutable calibration at
`.local/neutral-quality-paired/b47a30b0b7a341ae8284caaf332c6690/`.
Full's fact/citation/time were correct, but sources contained a whole record-like
string map. The v2 schema declared only object with arbitrary string values, no
ID-key semantics or descriptions. Consequently JSON/schema structure could pass
while the scorer's exact `{cited_id: record.source}` comparison failed. This
explains the observed contract failure; it does not prove why the model selected
that representation internally.

The v2 compact request had note_a/exhibit_a in its index, two remaining rounds,
2048 response bytes and a valid NeedContext schema alternative. No detail value
was initially exposed. Retrieval was technically available before insufficient.
However the same system text said “Full data already contains every permitted
note; absence means unavailable” without an explicit presentation_mode. NeedContext
was described as something the model “may” request. That framing was ambiguous
for a compact packet; a single abstention does NOT establish that it caused the
model's choice, or that Qwen cannot retrieve. There was no timeout, truncation or
missing-reference error in that completed pair.

The minimal correction:

1. Both packets declare presentation_mode=full/v2; the common neutral instruction
   states explicitly that an unloaded indexed V2 record is not unavailable.
2. The same instruction shows the complete generic NeedContext field layout and
   where results appear, using placeholders rather than any case ID/answer.
   It clarifies availability/remaining rounds but forces no ID or retrieval.
3. It defines the three citation maps explicitly: cited-ID -> record.source,
   cited-ID -> observed_tick, cited-ID -> received_tick. A symbolic example uses
   placeholders and illustrative times, with explicit substitution instructions.
4. The sources schema has maxProperties=2 and explicit properties for ALL IDs in
   the already model-visible permitted index, with additionalProperties=false.
   Values remain arbitrary strings: no actor/source value or answer is supplied
   by the schema. Full and V2 receive identical schema for identical rights. An
   unrelated indexed ID remains a permitted schema key, NOT a relevant citation.

The schema can constrain key domain/value type. It cannot prove that the keys
equal the chosen citation list, that record.source was copied correctly, or that
a reference is relevant/actually retrieved. The UNCHANGED scorer enforces those
semantics. Empty maps and insufficient remain legal; unavailable/undelivered data
remain unavailable. No repair or postprocessing makes a historical response pass.

Offline tests replay both saved outputs against the unchanged scoring predicates:
both remain task_answer_correct=false. Tests cover map examples and incorrect
keys, request visibility, continuation/retrieval, missing/unauthorized references,
same Full/V2 instruction/schema, and no answer-specific hints. Pydantic's existing
TypeAdapter independently validates the finite map key/value domain. No jsonschema
dependency was installed, and actual Ollama grammar behavior for v3 remains a
live-only uncertainty. The tests do not claim that every cross-field relationship
is encoded in JSON Schema or that v3 will improve real-model correctness.

A separately authorized bounded repeat of one_required_note is justified as an
interface calibration after these concrete defects, using a NEW reviewed plan
fingerprint and the existing one-pair caps. It would not be a continuation or
automatic retry of v2, nor a scientific comparison of interfaces/organizations.
Keep v2/v3 manifests and raw outcomes separate. Eight original task questions and
their reference answers must never be revised in response to model outputs.
