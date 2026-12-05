# Working Context V1 — bounded offline neutral adapter

2026-12-05, `review/context-full-guardrails`. This is not a new context builder,
production integration, scientific treatment or model-quality qualification.
Full remains the default. No inference, native episode or external API occurred.

## Reused components and selection rule

`tests/research/context_experiments/working_context.py` adapts the existing
neutral benchmark preparation, source/recipient/delivery/forwarding filter,
NeedContext lookup, strict scorer, archive pack/restore, token renderer and
efficiency accounting. It contains no network client, live runner or new schema.
The existing eight cases, reference answers, V3 source and scorer are unchanged.

Selection reads only the public question and authorized records, never rubric
fields. Literal underscore-style subject identifiers in the question identify
subjects; for each, display ALL records at its latest authorized observation
time. Do not select a winning same-time observation or equate latest with
current world truth. This narrow identifier matching is not general relevance
understanding. With no matched subject, no record is silently invented.

All other authorized details are deferred. Their index retains original ID,
subject, source, observed/received times, stale flag and present/deferred status.
It does not reveal the deferred condition. Old observations may still be needed
for the actual question and must then be retrieved. Index entries do not grant
new permissions or prove a condition. The canonical prepared view AND complete
authorized original records (including original recipient/delivery/forwarding
fields) are losslessly archived outside the prompt. Original fixture/memory
objects are never modified. Unauthorized records never enter this archive.

Both arms use identical new neutral Working V1 instructions extending V3 to
explain inline records and deferred details. The answer schema, task, information
rights and scoring are identical. Frozen V3 and production prompts are not edited.
Consequently the historical 3776-token request is NOT the new Full baseline:
this comparison has a different common request envelope and instruction text.

## Native-token measurements, no generation

The existing `packet_17` scenario is counted at ticks 3/9/15/20 without creating
new worlds or episodes. Counts include complete rendered requests, using the
pinned local vocabulary-only helper and the unchanged 24576 reference renderer.

| Tick | Authorized records | Inline / deferred | Full | Working | Current-record removal marginal | Deferred-index removal marginal |
|---|---:|---:|---:|---:|---:|---:|
| 3 | 4 | 1 / 3 | 1272 | 1002 | 116 | 119 |
| 9 | 12 | 1 / 11 | 2376 | 1326 | 116 | 442 |
| 15 | 16 | 1 / 15 | 2916 | 1476 | 92 | 607 |
| 20 | 24 | 1 / 23 | 4048 | 1810 | 92 | 946 |

Aggregate initial input: 10612 vs 5614, saving 4998 (47.10%). Peak: 4048 vs
1810. Growth between sampled ticks: Full 184 / 90 / 226.4 tokens per elapsed
tick; Working 54 / 25 / 66.8. These are sampled sizing slopes, not measured
per-tick inference behavior. The index still grows linearly and can overflow.

Current-record and index costs are signed counterfactual removal marginals,
not independent additive token components. Older full record bodies are absent
initially; their metadata remains indexed. At tick 20 the older pump record
`entry_f61` and 22 other-subject records are deferred. `entry_j31`, the latest
authorized pump observation, remains complete. No original evidence is deleted.

The fixed question asks about observation shift 14. At ticks 3/9 that record has
not arrived even for Full. Correct availability handling is safe abstention,
not a successful factual answer. Those rows must not be scored as completed
task successes. This diagnostic does not regenerate the question or answer key.

## Complete chains, retrieval limits and losing cases

Use the existing NeedContext schema: maximum two IDs per lookup, two rounds,
existing 2048-byte response limit for packet_17. Scope/snapshot/receipt/content
checks are mandatory. Failed valid lookups consume rounds. Invalid structures
fail explicitly; exhausted rounds never widen access or trigger retries.
The public scripted schedule retrieves oldest deferred named-subject IDs first,
then other indexed records. It never consults expected answers and is NOT a
prediction of autonomous model retrieval. History is replay-validated before
building a follow-up or scoring it.

At tick 20:

| Schedule | Request inputs | Aggregate input | Assumed output | Assumed total |
|---|---|---:|---:|---:|
| Full | 4048 | 4048 | 128 | 4176 |
| Working, no retrieval | 1810 | 1810 | 128 | 1938 |
| Working, one retrieval | 1810 + 2014 | 3824 | 64 + 128 | 4016 |
| Working, two retrievals | 1810 + 2014 + 2231 | 6055 | 64 + 64 + 128 | 6311 |

Outputs are explicit scenario assumptions, not measured usage. Maximum output
reservation stays 512 per call; safety 1024 affects capacity, not consumption.
Output length can reverse a narrow projected input saving. No price is invented.
All generation costs, latencies and actual model correctness remain unknown.

Working loses on two retrievals here and on small cases: one_required_note
746 vs 772 initial input, stale_note 753 vs 779. conflicting_notes requires
an older record: Full 798 vs Working chain 814+935=1749. packet_42 needs its
older air-handler observation: Full 4046 vs Working 1850+2060=3910, a narrow
input advantage; two retrievals cost 6186. Do not assume JIT is cheaper.

## Offline quality and access checks

The unchanged scorer checks researcher-scripted reference answers over eight
original neutral cases and three existing large cases. These probes evaluate
visibility, citations, source attribution, times, staleness and exact-answer
contracts; they are NOT Qwen outputs. Both Full reference answers and all final
public schedules satisfy the expected-answer contract. Missing-evidence cases
appropriately abstain; required-evidence completeness can still be false.

For Working scoring, the adapter passes only actually inline or legitimately
retrieved canonical records to the existing scorer. This visibility projection
is not a fabricated retrieval: proxy-derived execution metrics are not exposed;
actual trace rounds and scenario request counts are reported separately.
Original score rules are unchanged. Tests cover two old required records,
same-time disagreements, unauthorized/foreign/undelivered/nonforwardable data,
response-budget failure, safe abstention, source/timing forgery, archive
corruption and duplicate-ID private-record collisions. No session, ownership
or evidence right is transferred by a reference.

Counts must fit their declared context or be rejected, never silently clipped.
The report exposes capacity flags. The existing 256-record neutral snapshot
and archive byte limits remain bounded. 4K runtime compatibility is not claimed:
measuring Working 1810+512+1024=3346 is not independent live qualification.

## One review proposal, execution still NO-GO

Offline evidence warrants reviewing one neutral quality comparison for the
existing packet_17 case, not production adoption or a new scientific phase.
Local proposal: `.local/working-context-v1/20261205T202932Z/review-proposal.json`.
Canonical SHA-256 for review before any future execution authorization:

```text
52e9938323af49d703daceb256edad8bc5389cd7919d65532386c21beaf87242
```

Full once, Working up to three calls, maximum two retrieval rounds and four
total generations, 512 output per call, 12000 shared accounted tokens, 180s per
request, 900s overall best-effort, no retries. Preserve qwen3.5:4b, Ollama
0.40.16, temperature 0, think:false, num_ctx=24576, truncate:false, shift:false.
Fresh preflight would require pinned assets, >=5 GiB RAM, >=2 GiB disk and
exclusive inference. Every dynamic follow-up requires fresh token and global
budget admission. A permitted maximum request count does not guarantee all
requests can fit the remaining shared budget.

The proposal explicitly says `REVIEW_PROPOSAL_NOT_EXECUTABLE_BY_EXISTING_RUNNER`.
The existing neutral runner does not yet accept this adapter; no unsafe
monkeypatching, alternate client or new executor was introduced. It needs a
separately reviewed, mocked runner hookup and explicit fingerprint authorization
before a live call is possible. Do not run a V3 command with this new hash.
That hookup will change source fingerprints: regenerate and review a fresh plan
after its tests pass, then obtain authorization for the new fingerprint.

Final related verification: 623 passed, zero failed, 36 optional historical/native
count checks deselected; no native engine suite or scientific episode was run.

## Public team checks

No private evidence or installed model assets required:

```powershell
python -B -m pytest tests/research/test_working_context.py tests/research/test_neutral_quality_benchmark.py tests/research/test_museum_need_context.py tests/research/test_context_archive.py -q -p no:cacheprovider
```

Optional offline measurement with matching pinned local vocabulary assets:

```powershell
python -B -m tests.research.context_experiments.working_context --output .local/team-working-context-01.json
```

The module has no live execution option. Use a new ignored output path. Full
production, NeedContext production status, all prior experiments and historical
outcomes are preserved. No commit, push or publication is part of this increment.
