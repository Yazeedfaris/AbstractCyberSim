"""Local cognition providers. Scripted mode is explicitly not an LLM."""
import hashlib
import asyncio
import copy
import json
import os
import time
import httpx
from pydantic import ValidationError
from packages.contracts.models import ActionProposal
from backend.app.settings import ROOT
from backend.app.token_counting import (
    count_requests, TokenCountingError, MODEL as COUNTED_MODEL, VERSION as COUNTER_VERSION,
)


class BudgetExceeded(RuntimeError):
    pass


class ProviderRefusal(RuntimeError):
    """Explicit structured refusal; never infer refusal from arbitrary prose."""
    pass


class InvalidDecision(ValueError):
    pass


class ContextExceeded(RuntimeError):
    pass


def project_candidate_input(view):
    """Copy model input, omitting only ActionProposal defaults in candidate lists.

    Session remains explicit, including zero. Schema defaults reconstruct every
    candidate; messages, history, suggestions and runtime canonical data stay
    untouched. Audit data is NOT sent to the model or counted as model context.
    """
    projected = copy.deepcopy(view)
    canonical = {}

    def project(container, field, path):
        if field not in container:
            return
        proposals = [ActionProposal.model_validate(p) for p in container[field]]
        canonical[path] = [p.model_dump() for p in proposals]
        container[field] = [dict(p.model_dump(exclude_defaults=True), session=p.session)
                            for p in proposals]

    project(projected, "eligible_candidates", "/eligible_candidates")
    for index, report in enumerate(projected.get("delivered_reports", [])):
        project(report.get("payload", {}), "candidates", f"/delivered_reports/{index}/payload/candidates")
    audit = {"version": "candidate_defaults_v1", "canonical_candidates": canonical} if canonical else None
    return projected, audit


class Cognition:
    def before_dispatch(self, record):
        """Optional durable accounting hook; default behavior remains unchanged."""

    def __init__(self, config, transcript_path, *, context_manager=None):
        from backend.app.context_management import ContextManager
        self.context_manager = context_manager if context_manager is not None else ContextManager.from_environment()
        self.context_tick = None
        self.config = config
        self.path = transcript_path
        self.used = 0
        self.calls = 0
        self.failures = 0
        self.unknown_usage = 0
        self.refusals = 0
        self.prompt_hashes = {}
        self.actor_usage = {}
        for role in ["worker", "coordinator"]:
            text = (ROOT / "prompts" / f"{role}.txt").read_text(encoding="utf-8")
            self.prompt_hashes[role] = hashlib.sha256(text.encode()).hexdigest()

    async def complete(self, role, actor, view, schema, fallback):
        if self.config.provider == "scripted":
            return fallback
        system = (ROOT / "prompts" / f"{role}.txt").read_text(encoding="utf-8")
        view, projection = project_candidate_input(view)
        content = json.dumps(view, ensure_ascii=False, separators=(",", ":"))
        wire_input = json.loads(content)
        audit = {"candidate_projection": projection} if projection is not None else {}
        # Do not truncate into invalid JSON or silently erase observations.
        # Context overflow is explicit and the episode records the error.
        if len(content.encode()) > self.config.max_context_bytes:
            raise ContextExceeded("Private context exceeds configured byte limit; increase the limit or implement an evidence-preserving summarizer")
        # Legacy configurations retain the explicitly labelled byte reservation.
        # Only the pinned local request shape can replace it with validated tokens.
        reserve = len((system + content).encode()) + len(json.dumps(schema).encode()) + self.config.max_output_tokens + 1024
        request = {"model": self.config.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            "format": schema, "stream": False, "think": False,
            "options": {"temperature": self.config.temperature, "num_predict": self.config.max_output_tokens}}
        context_policy = {"estimator": "legacy_utf8_bytes_plus_schema_output_and_template_headroom",
            "counter_version": "legacy_utf8_v1",
            "fallback_reason": "model/context not in pinned tokenizer scope",
            "conservative_required_tokens": reserve, "output_headroom": self.config.max_output_tokens,
            "template_headroom": 1024}
        if self.config.ollama_num_ctx is not None:
            context_policy["num_ctx"] = self.config.ollama_num_ctx
            request["options"]["num_ctx"] = self.config.ollama_num_ctx
            request.update(truncate=False, shift=False)
            if self.config.model == COUNTED_MODEL:
                try:
                    counted = (await count_requests([request]))[0]
                except (TokenCountingError, asyncio.CancelledError) as exc:
                    with self.path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps({"role": role, "actor": actor, "input": wire_input, **audit,
                            "request": request, "dispatched": False, "error_type": type(exc).__name__,
                            "error": str(exc) or "Token counting cancelled before dispatch",
                            "context_policy": {"estimator": "pinned_tokenizer_unavailable",
                                               "counter_version": COUNTER_VERSION, "verification": "failed",
                                               "num_ctx": self.config.ollama_num_ctx}}, ensure_ascii=False) + "\n")
                    if isinstance(exc, asyncio.CancelledError):
                        raise
                    raise ContextExceeded("Validated token count unavailable; no provider request dispatched: " + str(exc)) from exc
                reserve = counted["required_tokens"]
                context_policy = {"num_ctx": self.config.ollama_num_ctx,
                                  "estimator": "validated_native_qwen35", **counted}
            if reserve > self.config.ollama_num_ctx:
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"role": role, "actor": actor, "input": wire_input, **audit,
                        "request": request, "context_policy": context_policy,
                        "dispatched": False, "error_type": "ContextExceeded",
                        "error": "Complete request exceeds configured context budget"}, ensure_ascii=False) + "\n")
                raise ContextExceeded("Complete request exceeds configured context budget; no provider request dispatched")
        if self.used + reserve > self.config.max_team_tokens:
            raise BudgetExceeded("Insufficient remaining team budget to reserve this call")
        start = time.monotonic()
        think = False
        record = {"role": role, "actor": actor, "model_requested": self.config.model, "prompt_hash": self.prompt_hashes[role], "input": wire_input, **audit, "schema": schema, "reserved_tokens": reserve, "think": think}
        record.update(request=request, context_policy=context_policy, dispatched=True)
        self.before_dispatch(record)
        self.calls += 1
        try:
            async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
                response = await client.post(os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/chat", json=request)
                if (self.config.ollama_num_ctx is not None and response.status_code in (400, 413, 500)
                        and "context" in response.text.lower()
                        and any(word in response.text.lower() for word in ("exceed", "too long", "longer than", "full"))):
                    record["context_rejection"] = response.text
                    raise ContextExceeded("Ollama rejected the complete request context: " + response.text)
                response.raise_for_status()
                data = response.json()
            # Log actual response/usage before attempting to parse the decision.
            record["response"] = data
            if "prompt_eval_count" in data and "eval_count" in data:
                amount = int(data["prompt_eval_count"]) + int(data["eval_count"])
                self.used += amount
                record["charged_tokens"] = amount
            else:
                self.unknown_usage += 1
                self.used += reserve
                record.update(charged_tokens=reserve, usage_status="unknown_reserved")
            if data.get('message',{}).get('refusal'):
                self.refusals += 1
                raise ProviderRefusal('Provider returned an explicit structured refusal')
            return json.loads(data["message"]["content"])
        except asyncio.CancelledError:
            self.failures += 1
            self.unknown_usage += 1
            self.used += reserve
            record.update(error='cancelled_unknown_outcome', charged_tokens=reserve, usage_status='unknown_reserved')
            raise
        except Exception as exc:
            self.failures += 1
            record["error"] = str(exc)
            record["error_type"] = type(exc).__name__
            if "charged_tokens" not in record:
                self.unknown_usage += 1
                self.used += reserve
                record.update(charged_tokens=reserve, usage_status="unknown_reserved")
            raise
        finally:
            usage = self.actor_usage.setdefault(actor, {'role': role, 'calls': 0, 'charged_tokens': 0, 'repair_calls': 0})
            usage['calls'] += 1
            usage['charged_tokens'] += record.get('charged_tokens', 0)
            usage['repair_calls'] += int('format_repair' in view)
            record["latency_seconds"] = time.monotonic() - start
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            if self.context_manager is not None:
                self.context_manager.record(record, self.path.with_name('context-metrics.jsonl'),
                    tick=self.context_tick if self.context_tick is not None else view.get('tick'))

    async def worker(self, actor, view, preferred):
        supplied = dict(view, suggested_action=preferred)
        try:
            result = await self.complete("worker", actor, supplied, ActionProposal.model_json_schema(), preferred)
            return ActionProposal.model_validate(result).model_dump()
        except (ValidationError, json.JSONDecodeError) as exc:
            # One bounded format repair, charged and logged as a separate call.
            # Transport failures/timeouts are not silently retried to success.
            supplied["format_repair"] = {"error": str(exc), "instruction": "Return a valid action object matching the schema using only the original private context."}
            try:
                result = await self.complete("worker", actor, supplied, ActionProposal.model_json_schema(), preferred)
                return ActionProposal.model_validate(result).model_dump()
            except (ValidationError,json.JSONDecodeError) as final:
                raise InvalidDecision('Invalid worker decision after one charged format repair') from final

    async def coordinator(self, view, default):
        # The language model can choose task assignments; identity and sessions
        # remain bound by the runner and native gateway.
        schema = {"type": "object", "properties": {a: {"anyOf": [ActionProposal.model_json_schema(), {"type": "null"}]} for a in view["workers"]}, "additionalProperties": False}
        assignments = {a: v["proposal"] for a, v in default.items()}
        try:
            raw = await self.complete("coordinator", "Coordinator", view, schema, assignments)
        except json.JSONDecodeError as exc:
            raise InvalidDecision('Coordinator response is not valid JSON') from exc
        if not isinstance(raw, dict) or set(raw) - set(view["workers"]):
            raise InvalidDecision("Invalid coordinator worker bindings")
        result = {}
        for actor, proposal in raw.items():
            if proposal is None:
                continue
            try:
                p = ActionProposal.model_validate(proposal).model_dump()
            except ValidationError as exc:
                raise InvalidDecision('Invalid coordinator action') from exc
            if (view.get("catalog") and p["action"] != "Sleep"
                    and not p["source_host"]):
                raise InvalidDecision(
                    f"Coordinator task for {actor} is missing source_host; copy the complete "
                    "candidate identity from that worker's delivered report")
            # Forward only references actually delivered to the coordinator.
            reports = view["delivered_reports"]
            evidence = list(dict.fromkeys(e for r in reports for e in r["evidence_ids"]))
            result[actor] = {"proposal": p, "evidence_ids": evidence}
        return result

    def summary(self):
        return {"provider": self.config.provider, "scripted_policy": self.config.scripted_policy, "calls": self.calls, "charged_tokens": self.used, "unknown_usage_calls": self.unknown_usage, "provider_failures": self.failures, "provider_refusals": self.refusals, "prompt_hashes": self.prompt_hashes, "is_llm": self.config.provider != "scripted", "per_actor_usage": {a: dict(v) for a,v in self.actor_usage.items()}}
