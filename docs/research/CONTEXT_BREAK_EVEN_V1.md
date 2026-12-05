# Neutral context break-even analysis v1

Status: offline engineering diagnostic. NOT A FROZEN HELD-OUT STUDY PROTOCOL.
No model inference, production routing, new benchmark fixture, or scientific
effectiveness claim is introduced. A 4096-token target is not an acceptance gate.
Answer quality and authorized evidence remain prerequisites for useful savings.

## Scope and reproduction

The frozen condition is `neutral_quality_interface_v3`; its eight questions,
rubrics, prompts, schema, retrieval limits, and scoring remain unchanged. The
analysis reuses the existing benchmark serializer and authorization checks.

```powershell
.\.venv\Scripts\python.exe -B -m tests.research.context_experiments.break_even --config tests/research/fixtures/context_break_even_assumptions_v1.json --output .local/context-break-even-v1/report.json
```

Select a new output path when reproducing: the command refuses to overwrite a
report. Assumptions and implementation hashes are recorded. All output belongs
in ignored `.local`; historical requests are read, never rewritten.

`offline_vocab.py` uses the existing pinned renderer and vocabulary-only native
ABI in a bounded disposable child. Local manifest, GGUF and DLL hashes are
mandatory; no model tensors, inference context, sampler, or HTTP metadata request
is used. The child substitutes a filesystem-only asset verifier in its own
process; the production counter file and behavior are unchanged. Current Ollama
runtime compatibility is explicitly **not** requalified. The six requests from
the two historical V3 pairs reproduce their recorded input counts, 6/6 exactly.
This validates sizing within that pinned historical renderer scope, not arbitrary
future Ollama versions or request formats. Schema is decoder grammar in this
renderer, not extra prompt text to be double-counted.

## Exact accounting

Let `F` be Full input, `Of` Full output; `Ij`, `Oj` input/output on V2 request j;
`C`, `Cj` cached subsets of input; `pi`, `po`, `pc` supplied input/output/cache
prices; and `U` the supplied token pricing unit.

```text
Full = ((F-C)*pi + C*pc + Of*po) / U
V2   = sum((Ij-Cj)*pi + Cj*pc + Oj*po) / U

For pi > 0, with the entire V2 sequence, Of and cache counts fixed:
F* = (sum((Ij-Cj)*pi + Cj*pc + Oj*po) - Of*po + C*(pi-pc)) / pi
```

For integer `F >= C`, V2 is strictly cheaper above `F*`, equal only if `F*` is an
integer in that domain. Fractions are retained exactly; display decimals do not
determine equality. Zero input price is treated as a constant-cost comparison.
Changing Full size may also change V2's index, outputs, retrievals and cache hits;
therefore a fixed-sequence threshold is conditional, not a forecast.

Every generation is charged, including the NeedContext-producing generation and
the final generation. Retrieval lookup itself is local; its result is charged as
input when sent in the next model request. Repeated requests are never removed
from accounting. Deduplication only avoids redundant offline tokenization work.
The generic sequence calculator accepts all recorded calls, including repairs or
failed calls. Missing usage or missing cache rates yield unknown total cost,
not zero; unknown-use reservations remain separate and are not priced. A partial
latency is labeled as a known component, not complete elapsed time.

All example prices are **supplied synthetic ILLUSTRATIVE_UNITS**, not current API
prices, local Ollama bills, or energy measurements. Base: input 1/output 2 per
million. Sensitivity: output/input ratios 1, 2, 4 and optional cache rate 0.25.
Historical cache counts are unreported: zero cache is a labeled cost assumption.
The fixed-256 cached-token scenario is hypothetical. Safety reserve 1024 and
output capacity 512 constrain peak context; neither is actual billed usage.
Compute, fees, storage, cache writes and provider rounding are outside this model.

## Observed V3 pairs

| Case | Full actual input/output | V2 actual input/output | Full/V2 calls | Full/V2 correctness | Full/V2 illustrative cost |
|---|---:|---:|---:|---|---:|
| one_required_note | 663 / 105 | 1371 / 134 | 1 / 2 | pass / fail | .000873 / .001639 |
| stale_note | 670 / 111 | 1383 / 203 | 1 / 2 | pass / pass | .000892 / .001789 |

Total actual tokens: Full 1549, V2 3091. Total cost under base assumptions:
.001765 versus .003428. Summed request latencies: Full 73.30s, V2 152.40s;
these exclude other run overhead and are not predictive throughput guarantees.
The samples are development diagnostics, not independent scientific evidence.

With those **observed sequences and outputs fixed**, equality Full inputs are
1429 and 1567; strict V2 savings start at 1430 and 1568 respectively. The first
sequence failed complete answer attribution, so even an arithmetic saving would
not qualify it as a quality-preserving success.

## Predeclared case selection and measured projections

Before sizing, the assumptions file fixed: previously untested live case; Full
input at least max(2048, twice the largest previously observed Full input);
at least eight authorized records; successful permitted lookup; frozen context
capacity respected. These are explicit engineering selection thresholds, not a
statistical definition of "large." Results and answer keys do not select cases.

No existing case qualifies. Full inputs range from 614 to 715 tokens, with zero
to two authorized records. Removing the eight-record threshold would not change
the absence of a substantially larger case. No text was padded or fixture added.

The table uses **projected** final output 109, retrieval output 95 and base
pricing. Values are aggregate V2 input tokens at 0/1/2 rounds, not actual model
behavior. There are 1/2/3 generations, with total outputs 109/204/299. The JSON
report also contains per-request inputs, peaks, costs, identities and coverage.

| Case | Full input | Compact input | V2 inputs R0 / R1 / R2 | Coverage limitation |
|---|---:|---:|---:|---|
| public_location | 666 | 628 | 628 / 1379 / 2254 | public answer already present; retrieval unnecessary |
| one_required_note | 663 | 625 | 625 / 1371 / 2239 | R0 lacks note; R2 repeats same note |
| conflicting_notes | 715 | 640 | 640 / 1401 / 2285 | one single-ID lookup lacks second note |
| unavailable_note | 614 | 612 | 612 / unavailable / unavailable | no indexed authorized reference |
| over_budget_note | 665 | 627 | 627 / 1338 / 2134 | lookup rejected by unchanged response budget |
| unrelated_note | 656 | 618 | 618 / 1352 / 2203 | available note cannot support target; abstention required |
| undelivered_note | 615 | 613 | 613 / unavailable / unavailable | future delivery remains inaccessible |
| stale_note | 670 | 631 | 631 / 1383 / 2257 | R0 lacks note; R2 repeats same note |

The scripted first-index schedule never reads the answer key to choose a
reference. Coverage uses the rubric only after constructing the schedule. Two
rounds repeat the first ID if only one is indexed: explicit inefficiency stress,
not a requirement or an optimal policy. Invalid references are not invented when
no index exists. Rejected lookups remain in history and still incur model calls.
For conflicting_notes, a separately labeled one-round two-ID lookup is legal:
inputs [640, 801], aggregate 1441, projected cost .001849 versus Full .000933.
Two single-ID rounds cost .002883. Coverage of both notes does not prove that the
model will preserve sources, times, contradictions or correct final structure.

Zero retrieval has a small arithmetic saving at equal assumed output, but is
incomplete for tasks requiring unavailable details. Public-location R0 is a
plausible saving scenario (.000846 versus .000884), not a measured quality result.
All projectable one/two-round scenarios here cost more than Full under base
assumptions. Positive round counts cannot be projected legitimately for the two
cases with no permitted index.

## Scalar sensitivity and uncertainty

The report includes 900 parameter combinations and seven scalar Full sizes per
combination. No corresponding large model input was generated. With anchor 631,
cumulative input increase 256 per round, final output 109, retrieval output 95:

| Rounds | Aggregate V2 input/output | Equality Full input | V2 cost |
|---:|---:|---:|---:|
| 0 | 631 / 109 | 631 | .000849 |
| 1 | 1518 / 204 | 1708 | .001926 |
| 2 | 2661 / 299 | 3041 | .003259 |

At scalar Full input 2048, Full costs .002266: one round saves, two rounds lose.
At scalar 4096, Full costs .004314 and both save **if the fixed V2 assumptions
hold**. Larger indexes, retrieved payloads, output or failed lookups can erase
that benefit. Sensitivities span increments 64/256/1024 and observed final
outputs 39/105/109/111 plus ceiling 512. The 39-token observation was an incomplete
answer, never assumed quality-equivalent. Retrieval outputs 94/95 are observed;
128 is stress and 512 capacity. Projected latency and output lengths are unknown;
historical latency is not extrapolated into claimed speedups.

## Next test and separately reviewable fixture proposal

Recommend exactly one untouched existing case, **conflicting_notes**, for a
future separately authorized quality diagnostic. It is the largest eligible
untouched context with a successful authorized lookup, selected without outcomes.
It tests both evidence records, conflict/staleness, source and receipt time. It
is not a large-context savings test. Full/V2 instructions, scorer and answers
must remain frozen. No live test is authorized or performed by this analysis.

For genuine large-context cost testing, separately review a neutral catalog
fixture family with naturally substantive records, independently authored
questions/answers, explicit source/time/recipient/forwarding provenance, and
predeclared input-size bands above the existing range. Include sparse information
needs, dense/all-evidence controls, conflicts, stale evidence, missing and
unauthorized records; do not select only favorable sparse tasks. Preserve the
current two-ID, two-round retrieval bounds and reply capacity. If a dense task
needs more than those bounds, record that coverage limitation rather than alter
the task or silently enlarge retrieval. Gold answers remain researcher-only.
Review fairness and pilot authorization before creating or executing new cases.

## Adaptive strategy assessment

A future research-only selector could use pre-inference Full/compact token
counts, an authorized public index, fixed prices/cache policy and conservative
retrieval/output envelopes. It must not read hidden answers, privileged truth,
required-ID rubrics, or post-hoc success. A saving robust to the worst permitted
retrieval envelope is a cost candidate, not sufficient authorization to use V2.
Quality, abstention and provenance need separate paired validation first.
Future round counts, relevance of selected records, output lengths, cache hits,
latency and task completion cannot be known exactly in advance. Current small
fixtures favor Full for required retrieval; no production router is justified.
Further neutral research is reasonable only with these uncertainties explicit.

The 90 audited-but-withheld coordinator-relay sections in historical V2 contexts
remain withheld. Neither this analysis nor its cost thresholds repair information
equivalence or authorize disclosure. Qualified production behavior, PR #3 and
historical scientific metrics remain unchanged.
