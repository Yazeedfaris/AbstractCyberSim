# Large neutral maintenance-ledger benchmark, draft v1

**DRAFT FOR REVIEW. NOT A FROZEN HELD-OUT STUDY PROTOCOL. NO LIVE AUTHORIZATION.**

This is an offline fixture extension, not another Context Builder or inference
framework. The qualified production path, PR #3, Context Builder V2, eight
original cases, V3 instruction/schema/scorer and historical evidence are unchanged.
4096 is not a mandatory target. Useful task content, quality and end-to-end cost
take precedence over any particular context size.

## 1. Corpus, provenance and scope

`tests/research/fixtures/large_neutral_records_v1.json` contains a hand-authored,
fictional facilities-maintenance handover ledger. It is not sampled from real
maintenance logs, externally sourced documentation or private organizational data.
No external API, model generation or web retrieval supplied its content. Its
realism is a reviewable design claim, not an empirically validated field sample.
Do not use the notes as actual maintenance instructions.

The workflow fixes twelve assets with an inspection and a follow-up each: pump,
air handler, loading door, UPS, compressor, chiller, generator, conveyor, fire
panel, humidifier, drain and press. The 24 distinct authorized notes include
measurements, test conditions, repairs, unresolved work items and limitations of
what was tested. Three additional lift notes are withheld: future delivery,
another recipient and explicitly unauthorized forwarding. Record counts were
fixed before sizing. No filler or repeated parameterized paragraphs were added
to hit a size target; none were added after seeing token measurements.

The fictional ledger uses integer shifts as its clock. Decision shift is 20;
an observation at least ten shifts old is stale, not automatically false. Both
arms have the same permitted record set. Source, observation and receipt times
remain model-visible; recipient/delivery/forwarding fields are checked by the
unchanged preparer. Full sees all 24 notes. V2 sees the same authorized index and
may retrieve at most two IDs per round for two rounds, with a 2048-byte reply
limit. All 300 possible single-ID/two-ID authorized lookups fit that reply limit.
Equal original rights do **not** imply simultaneous information availability:
V2 can fetch at most four distinct notes within these rounds, whereas Full sees
24. Do not describe that finite coverage as complete information equivalence.

The existing V3 adapter carries a complete work-note description as `condition`,
rather than silently dropping newly invented fields. Final supported answers
quote the requested recorded condition literally, as the frozen instruction
requires. Both arms retain that potentially longer output burden. The neutral
interface's catalog terminology is retained, without a maintenance prompt rewrite.

## 2. Three cases and objective quality review

| Researcher case | Question scope | Exact reference outcome | Main risk/control |
|---|---|---|---|
| packet_17 | pump_p4 inspection observed on shift 14 | literal note, its one original citation, mechanic_b, observation 14, receipt 15, stale=false | older inspection is not a substitute; wrong retrieval may look plausible |
| packet_42 | whether the two air_handler_h2 records agree | conflicting, null answer, both original citations/sources/times, stale=true | preserve low-flow and satisfactory-flow history; do not invent a present fault |
| packet_68 | available lift_l3 condition at shift 20 | insufficient, null answer/stale, empty citations and maps | other-recipient, undelivered and non-forwardable evidence remains unavailable |

Names and evidence IDs are opaque and do not encode an answer, status, age or
relevance. The preparer replaces researcher case names with its existing neutral
hash identity. The answer key and human-review notes never enter requests,
retrieval replies, the evidence index or the future execution plan. All authorized
IDs appear uniformly in the common schema; no preferred ID is marked.

The unchanged scorer checks exact factual answer, evidence relevance, source maps,
observation/receipt maps, stale flag and structure. Supported answers with missing
citations or sources fail. Safe abstention when necessary detail was not retrieved
is distinct from completing an answerable task. The three complete reference
answers pass that scorer. Their ASCII JSON representations are 438/295/158 bytes,
so the 512-output-token capacity does not make the reference contract impossible.

Blinded human review must still assess realism, question clarity and whether
historical updates are appropriately described as different recorded conditions.
In packet_42, "conflicting" is the existing benchmark status for different notes;
it is not evidence that two observations made at different times logically
contradict each other, or that a repair failed. No subjective judgment changes
the objective score after seeing an arm's output.

These are three questions over one ledger, not three independent corpus samples.
Sparse lookup and provenance tasks suit the existing two-citation contract. A
dense synthesis requiring more citations cannot honestly be represented by that
contract; it has not been disguised as a solvable control. This restricts the
population of any future conclusion. This corpus cannot establish general V2
superiority on long documents or dense multi-record reasoning.

## 3. Predeclared selection and measured request sizes

The fixture fixes candidate order packet_17, packet_42, packet_68, independent of
model results or projected savings. Select the first case passing integrity,
authorization, objective answerability, at most two required citations, at least
eight permitted records, Full input at least 2048, and frozen capacity. This is an
engineering size criterion, not a statistical sampling rule. All three pass;
therefore recommend **packet_17** without ranking their costs.

Filesystem-only pinned GGUF/libllama vocabulary counting and the unchanged
Ollama 0.40.16 Qwen renderer produced:

| Case | Full input tokens | V2 initial input | Full input + 512 output + 1024 safety |
|---|---:|---:|---:|
| packet_17 | 3965 | 974 | 5501 |
| packet_42 | 3963 | 972 | 5499 |
| packet_68 | 3959 | 968 | 5495 |

These are complete serialized model-facing requests, including the system/user
template, not raw record sizes. Structured-output schema is decoder grammar,
not appended prompt text in this pinned renderer. The six saved V3 requests
again match historical prompt_eval_count, 6/6 exactly. No HTTP request or inference
was used. Actual current Ollama behavior and larger grammar behavior have not
been newly qualified; frozen renderer/ABI scope and local fingerprints apply.

## 4. Conditional cost and coverage projections

The existing `break_even.py` calculator charges every generation. Local lookup
has no model charge itself; retrieved text is input to the next generation.
Known usage is separate from 512-output/1024-safety capacity reservations and
unknown-use accounting. Use the supplied synthetic input=1/output=2 per million
ILLUSTRATIVE_UNITS scenario below, not real provider prices or an Ollama invoice.
Cache hits are not measured; the base assumption is zero. Other supplied price
ratios and output-length sensitivity are retained in the machine report.

For illustration only, final output=109 and NeedContext output=95, taken from
earlier V3 observations. These lengths are not forecasts for longer work notes;
39/105/109/111/512 final and 94/95/128/512 retrieval sensitivities are included.
The 39-token historical answer was incomplete, not a quality-preserving example.

| packet_17 path | Input by request | Aggregate output assumed | Calls | V2 cost | Evidence coverage |
|---|---|---:|---:|---:|---|
| no retrieval | 974 | 109 | 1 | .001192 | required detail absent |
| first indexed ID | 974,1178 | 204 | 2 | .002560 | wrong/earlier detail; incomplete |
| first then second ID | 974,1178,1387 | 299 | 3 | .004137 | required detail still absent |
| one lookup of the required note, researcher oracle | 974,1154 | 204 | 2 | .002536 | correct note available, final quality unmeasured |

Corresponding Full cost is .004183 (3965 input, 109 output). An arithmetic saving
from an incomplete path is not a successful comparison. The researcher-oracle
path is a feasibility/cost bound only; it is not a retrieval strategy, a model
decision, a preselected live reference, or evidence of autonomous retrieval.
Its fixed-sequence break-even Full input is 2318: strict savings start at 2319,
conditional on those V2 inputs, outputs and prices remaining fixed.

Across the base-price output sensitivity, packet_17 oracle-one-round V2 costs
.002394–.004176; Full costs .004043–.004989. Compare matched output assumptions,
not unrelated endpoints. The first-index two-round V2 path costs
.003993–.006611 and can exceed Full while still lacking the answer. packet_42
can retrieve its two relevant notes in one round (.002701), or two separate
rounds (.004156), compared with Full .004181 under the illustration. The latter
margin is tiny and can reverse with output changes. None is a measured saving.

The report also gives a conservative worst-reply UTF-8 byte envelope, explicitly
not native token measurements. It enumerates all admitted one/two-ID lookup
replies, then bounds two rounds using the largest reply twice and equal-length
opaque IDs. Packet_17 input ceilings are 3945/5502/7060 byte-derived units;
with three maximum 512-token outputs this yields a deliberately loose V2 cost
ceiling .019579 before the proposed per-arm accounting cap. Some paths may be
stopped by the 12000-token arm cap; do not present the loose envelope as actual
usage or promise that all legal retrieval paths will complete. At all times the
configured context and shared resource gates must fail closed.

## 5. Bounded single-pair plan: review only

The generated plan identifies **packet_17**, frozen V3, Qwen3.5:4b and its pinned
GGUF/DLL/renderer, exact initial request and authorized-record-set hashes, source
fingerprints and supplied price scenarios. Arm order is determined mechanically
from the case identifier hash: V2 then Full, not chosen after measuring results.
No model-visible gold/reference selection is supplied.

Proposed limits: one pair; four generations total; two NeedContext rounds; two
IDs/round; 2048-byte reply; 180s per request including preparation; 450s per arm;
900s total best-effort; 24000 accounted tokens shared, 12000 per arm; 512 output
tokens/call; zero retries and zero format repairs. These are explicit new-plan
limits, not changes to the frozen eight-case runner or production defaults.
They remain below the old full-suite shared 60000-token ceiling. A deliberately
loose base-price whole-job ceiling is .048 if all 24000 accounted tokens were
charged at the larger rate; reservations are not actual billed tokens. Other
prices require their own ceiling calculation.

RAM>=5 GiB, disk>=2 GiB, no competing inference, pinned identity verification and
fresh source/plan checks are required before any later authorization. Local CPU
latency for this corpus is unknown; 180s or 450s may terminate an arm. A timeout
is not a wrong answer or success. Finishing before 900s is best-effort, especially
across suspension or evidence writes; do not claim an OS hard guarantee.

**Implementation blocker:** the frozen runner only admits its original eight
cases. This task prepares a hashed, unexecuted plan; it does not monkeypatch that
runner or grant it new cases. A separately reviewed bounded adapter must reuse
its gates and add source/plan identity, token/count, unknown-use, cancellation and
evidence-persistence tests before live authorization. This offline module has no
`--execute` option and performs no inference. Do not point the existing runner
at a new ID or reuse a previous authorization fingerprint.

Offline reproduction, choosing a fresh ignored output path:

```powershell
.\.venv\Scripts\python.exe -B -m tests.research.context_experiments.large_neutral_benchmark --output .local/large-neutral-v1/reviewed-measurements.json
```

## 6. Decision

**Limited GO for review of packet_17 as a large-context neutral lookup pilot.**
The corpus provides meaningful content at roughly six times the old examples'
input size, with a legally representable reference answer and measurable retrieval
overhead. Do not run it yet. Obtain human review of the synthetic corpus and
questions, qualify the isolated adapter offline, then request separate live
authorization for the exact new plan. Keep Full Context as the currently
qualified implementation. General decision-quality equivalence, field realism,
latency improvement and scientific cost superiority remain unestablished.
