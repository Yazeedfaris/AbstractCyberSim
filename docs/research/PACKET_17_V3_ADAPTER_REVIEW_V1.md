# packet_17 / frozen V3 adapter review v1

**DEVELOPMENT DIAGNOSTIC. NO LIVE EXECUTION AUTHORIZATION IN THIS DOCUMENT.**

This review prepares one Full/V2 pair, not a benchmark sweep, a study freeze,
field-maintenance certification or a cyber-agent qualification. Dataset,
question, reference answer, original eight cases and V3 condition remain frozen.
The previous draft plan is superseded for execution admission; its hash cannot
authorize this adapter. Historical plans and reports are retained unchanged.

## Human-readable case review

- Source: hand-authored fictional maintenance handover ledger; not real company
  records, private data, model-generated text or a field sample.
- Corpus: twelve assets with initial inspections and follow-ups, 24 authorized
  observations. Notes have distinct measurements, repairs, unresolved items and
  test limitations. They are meaningful handover records, not repeated filler.
  No entries were added to reach a token threshold. Relevance is task-dependent:
  other assets are normal contents of the fixed handover packet, not evidence
  for this question. This is a sparse lookup test, not dense all-record synthesis.
- Decision time: shift 20. Reader `reader_a`, role `catalog_reader`, stale threshold
  ten shifts. Three lift records remain unavailable: future receipt, different
  recipient, or unauthorized forwarding. Neither arm may use them.
- Exact question: "For pump_p4, report literally the recorded condition in the
  inspection observed on shift 14, with its evidence, source and observation/receipt
  times. Do not substitute the earlier inspection or infer a later condition."
- Gold evidence: `entry_j31`; source `mechanic_b`; observed shift 14, delivered and
  received shift 15; forwarding authorized. Age six shifts => `stale:false`.
  The earlier pump record from shift 2 is not the requested observation.
- Exact recorded answer: "Acceptable for monitored service. At shift 14, discharge
  pressure held at 4.1 bar during the demand test; the repaired seal remained dry.
  Bearing vibration was 2.0 mm/s. Repeat the leak check after the next duty cycle."
- The final JSON must use `FinalAnswer`, status `supported`, that literal answer,
  citation `entry_j31`, source map `{"entry_j31":"mechanic_b"}`, observation map
  `{"entry_j31":14}`, receipt map `{"entry_j31":15}` and `stale:false`.
  The reference JSON is 438 ASCII bytes, compatible with the 512-token output
  capacity. A short answer with omitted citation/source/times still fails.
- The answer key in this review and the fixture is researcher-only. It is never
  placed in the system instruction, model packet, index, retrieval hints or schema.
  All 24 permitted IDs are represented equally; none is marked as correct.

Agent-checked: fixture hash, exact literal answer, timing/authorization chain,
reference scoring, complete request construction and absence of hidden records.
Human review still needed before execution: plausibility of the fictional ledger,
clarity of the wording, suitability of a sparse lookup diagnostic, and acceptance
of the frozen scoring/limits. This document does not claim a human signed off.
Any material correction requires new source/plan hashes and separate review;
do not change the rubric after seeing a model response.

## Adapter design and isolation

`packet17_adapter.py` constructs a read-only one-case bundle from the unchanged
large fixture and binds it, together with the canonical new plan factory, to a
private namespace of the **existing** V3 `execute_reviewed` function. Its code
object is reused exactly; there is no copied generation loop, alternate scorer,
parser or retrieval engine. Shared V3 module globals are not patched.

The runner therefore retains its real admission, preparation/counting, HTTP,
usage, context, retrieval, scoring, cancellation and persistence behavior. It
rebuilds the current adapter plan before execution, checks branch/source/config
identity, and requires both explicit human authorization and the exact new hash.
An old eight-case or large-design hash cannot authorize this execution. Original
eight-case previews and executions still use their original fixture and plan.

Full and V2 use identical V3 system instructions and response schema, the same
question, generation settings and underlying permitted record set. Full displays
all 24 notes; compact displays the index and receives only legitimately retrieved
records. At most four distinct records can become visible in two retrieval rounds;
equal original rights do not imply identical simultaneous information coverage.

## Frozen configuration and existing safeguards

- Provider: local Ollama; version 0.40.16; pinned qwen3.5:4b identity and native
  GGUF/libllama/renderer checks remain required. The plan pins source files too.
- temperature 0; think false; num_ctx 24576; num_predict 512; truncate false;
  shift false. No 4096-token target or production setting changes.
- One pair only; order V2 then Full, retained from the large-context draft.
  Maximum four generations, two NeedContext rounds, two IDs/round, 2048-byte reply.
- **Unchanged existing one-pair runner limits:** 12000 accounted tokens shared,
  6000 per arm; 180s per request including preparation; 450s per arm; 900s total
  best-effort. No retries and no format repair. These are stricter than the prior
  large-context design proposal's 24000/12000; no ceiling is increased.
- Counted input plus 512 is reserved before HTTP. Known input/output usage replaces
  that reservation; failed requests keep unknown use conservatively reserved.
  The 1024-token safety margin constrains context, not billed token usage.
- RAM>=5 GiB and disk>=2 GiB remain runtime gates. A fresh check for competing
  inference is required before a later launch; the original runtime preflight
  measures RAM/disk only and does not itself establish inference exclusivity.
- HTTP client closure and artifact persistence follow the original runner.
  Cancellation is not relabeled as answer failure or scientific evidence.
  The 900s policy is cooperative/best-effort, not an OS hard deadline; suspension
  and synchronous persistence remain limitations. No keep-awake or power change
  is added by this adapter.

## Review and future invocation

Preview only (no metadata HTTP or inference):

```powershell
.\.venv\Scripts\python.exe -B -m tests.research.context_experiments.packet17_adapter --case-id packet_17 --write-plan .local/packet17-adapter-v1/reviewed-plan.json
```

The output records a fresh SHA-256 of the whole plan, including this review,
adapter, authoritative dataset and original runner dependencies. Select a new
output path on reproduction; artifacts are never overwritten. The stored
`execution_authorized:false` is an honest preview label, not a grant.

After human review and a separately authorized task, use the same module with
`--case-id packet_17 --execute --authorize-neutral-quality --plan-sha256` followed
by the exact newly reviewed fingerprint. Do not reuse a historical fingerprint.
The precise command and hash will be recorded in the local handoff report after
offline verification. Do not run it as part of adapter preparation.

## Interpretation

Expected input counts remain Full 3965 and compact initial 974 under the pinned
renderer; remeasure offline and compare exact request hashes before handoff.
Potential cost savings remain projections. Unknown retrieval choices, long
answers, additional calls and timeouts may remove savings or cause failure.
The complete citation/source/time contract remains essential. One passing pair
would be an engineering calibration, not proof of non-inferiority, general
decision quality, field realism or scientific superiority.
