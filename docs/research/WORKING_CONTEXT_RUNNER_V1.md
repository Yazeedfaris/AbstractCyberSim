# Working Context V1 — neutral runner adapter

This developer-only adapter reuses the exact `neutral_quality_benchmark`
execution function bytecode with isolated bindings, as the existing packet_17
adapter does. There is no second HTTP loop, provider, context builder or engine.
Production cognition, prompts, permissions and the default Full path are unchanged.

## Fixed comparison

One `packet_17` pair, Full then Working (`v2` is only the existing loop's arm
identifier). Both use Working V1's same neutral instructions, task, generation
settings, answer schema and underlying information rights. The frozen V3
instruction, schema and original benchmark case bundle are unchanged. Working
selection still sees no rubric; lookup still uses the existing scoped filter.
This is a development quality comparison, not a scientific result.

Two default-off shared-loop bindings allow the Working branch and classify
invalid final-answer JSON / invalid NeedContext structure as answer-quality
failures after valid transport/model/usage/context checks. They do not relax
scoring. Default V3 and packet_17 behavior remains unchanged. Wrong sources,
times, citations or factual answers fail strictly and the other neutral arm
can still be measured. HTTP/envelope/identity/count/capacity/deadline and
internal archive-integrity failures stop the comparison as execution failures.

## Bounds and accounting

- Pinned qwen3.5:4b, Ollama 0.40.16, temperature 0, think:false.
- Identical num_ctx=24576, max output 512, truncate:false, shift:false.
- Maximum four generations: Full once, Working at most three; two retrieval
  rounds, at most two IDs per lookup, existing 2048-byte reply bound; no repairs
  or retries. Rejected lookups consume a round without exposing records.
- Shared accounted budget remains 12000. Both arms receive the same 12000
  ceiling, constrained by that shared budget. The old default 6000-per-arm
  ceiling is unchanged for V3/packet_17. Working may need three calls; a hidden
  6000 cap must not defeat the new reviewed configuration. No permitted call
  count guarantees that all follow-ups fit the remaining shared budget.
- Existing 180-second request deadline covers token counting, HTTP and effective
  context verification. Existing 450 seconds per arm and 900 total best-effort
  are preserved. They do not guarantee OS-hard cancellation or synchronous I/O
  interruption. The overall deadline takes priority; request preparation and
  evidence persistence are also inside the overall execution structure.
- Each dynamic request is freshly counted and capacity/shared/request/arm
  admitted before HTTP. Unknown usage stays reserved; safety 1024 is capacity
  headroom, not consumed model usage. Actual counts and latencies remain unknown
  until an independently authorized execution.
- Known fixed code paths permit at most 20 metadata HTTP requests (four for
  preflight, four times three tokenizer metadata calls and effective-context
  checks), 24 including generations. This is a static upper bound, not a new
  HTTP metering client. There are no automatic metadata or generation retries.

Initial reference-rendered inputs are 4048 Full and 1810 Working; required
capacity including 512+1024 is 5584 / 3346. Full is not forced into 4096.
The adapter counts these again offline and computes a conservative UTF-8-byte
bound for any legal two-round continuation, including error controls. Bounds
are not exact token counts; actual follow-ups must still pass native admission.
The measured conservative required-context bounds are 10120 / 11678 for one /
two continuations, both below 24576. This does not guarantee shared-token-budget
completion. Full runs first and can incur cold loading; one pair cannot establish
a causal latency benefit from a representation.

## Authorization, readiness and cleanup

Default CLI is preview only. Explicit authorization, exact current canonical plan
SHA and exclusive-inference confirmation are mandatory before execution. Canonical
plan recomputation binds source, fixture, case, branch, HEAD, limits and settings.
Old Working proposal hashes cannot authorize this adapter.

The shared neutral readiness check requires >=5 GiB RAM and >=2 GiB disk,
the pinned service/model/GGUF/tokenizer/libllama, two stable process-identity
snapshots, no other established Ollama client and no loaded model assumed idle.
The competing-process detector now recognizes this runner. Nothing closes user
applications, stops services, unloads models or changes permanent settings.
Current resources must be checked again at every execution, even after preparing
a plan. A failed readiness check must not be described as ready for inference.
Initial implementation-time resource check found only 1.526 GiB available RAM
and 7.920 GiB free disk. The RAM gate blocked live readiness. Asset metadata and
local model/tokenizer fingerprints were independently verified without inference.

An existing owned-lock context prevents duplicate Working pairs. The existing
AsyncClient context closes on cancellation, and the existing native counting
helper kills/reaps only its own child. Existing result/requests artifacts remain
under `.local/neutral-quality-paired/<UUID>/`; lock under
`.local/working-context-paired/active.lock`. External Ollama work may outlive a
client disconnect; no process is automatically terminated to claim cleanup.

## Public checks and commands

No private evidence or installed model is required for mocked tests:

```powershell
python -B -m pytest tests/research/test_working_context_runner.py tests/research/test_working_context.py tests/research/test_neutral_quality_benchmark.py tests/research/test_packet17_adapter.py tests/research/test_local_qwen_compatibility.py -q -p no:cacheprovider
python -B -m tests.research.context_experiments.working_context_runner
```

To prepare a plan only after a fresh full readiness check and offline capacity
check, with matching local assets and no generation:

```powershell
python -B -m tests.research.context_experiments.working_context_runner --prepare-plan --write-plan .local/team-working-ready-01.json
```

On BLOCKED this writes no ready plan. A plain `--write-plan` without preparation
only saves a preview explicitly marked not ready. No live command was run in
this implementation task. After successful preparation, separate authorization
of its current SHA, and review only:

```powershell
python -B -m tests.research.context_experiments.working_context_runner --execute --authorize-neutral-quality --confirm-exclusive-local-inference --plan-sha256 <fresh-reviewed-SHA256>
```

Quality is still unmeasured. Full remains the default and Working remains neutral
and experimental. No CybORG episode, paid API, commit, push or merge is authorized.

Final related offline regressions: 671 passed, zero failed, 36 optional
historical/native-count checks deselected. This includes 48 new mocked adapter
checks; no real model response or native engine episode is part of that result.
