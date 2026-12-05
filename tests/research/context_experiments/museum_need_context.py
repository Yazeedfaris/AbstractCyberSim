"""Offline NeedContext demonstration for museum catalog notes.

There is no model, engine, runtime API, or production importer. The fixture
author is responsible for supplying authentic observations and delivery receipts.
"""

import asyncio
from collections import defaultdict
from dataclasses import asdict, dataclass
import hashlib
from typing import Annotated, Awaitable, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from tests.research.context_experiments.context_archive import text


VERSION = "museum_need_context_v1"
OUTPUT = 512
SAFETY = 1024
MAX_ROUNDS = 2
MAX_REQUESTS = 3
MAX_EVIDENCE_TOKENS = 1024
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_:\-]{0,63}$")]
Count = Callable[[str], Awaitable[int]]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class NeedContext(StrictModel):
    type: Literal["NeedContext"]
    snapshot_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    evidence_ids: list[Identifier] = Field(min_length=1, max_length=2)

    @field_validator("evidence_ids")
    @classmethod
    def unique(cls, ids):
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate evidence IDs")
        return ids


class CatalogNote(StrictModel):
    type: Literal["CatalogNote"]
    exhibit: Identifier
    status: Literal["consistent", "needs_review"]
    basis: list[Identifier] = Field(min_length=1, max_length=2)


@dataclass(frozen=True)
class Scope:
    collection: str
    reader: str
    tick: int


@dataclass(frozen=True)
class Observation:
    evidence_id: str
    source: str
    exhibit: str
    observed_tick: int
    note: str


@dataclass(frozen=True)
class Receipt:
    collection: str
    recipient: str
    observation: Observation
    delivered_tick: int
    received_tick: int


class ProtocolError(ValueError):
    pass


class Snapshot:
    """Fixed view for one reader. The model has no reader or receipt argument."""

    def __init__(self, scope, exhibits, own, receipts):
        self.scope = scope
        self.exhibits = tuple(exhibits)
        if len(own) + len(receipts) > 256 or len(self.exhibits) > 64:
            raise ProtocolError("snapshot_record_limit")
        visible = defaultdict(list)
        for row in own:
            if row.source == scope.reader and 0 <= row.observed_tick <= scope.tick:
                visible[row.evidence_id].append((row, row.observed_tick, row.observed_tick))
        for receipt in receipts:
            row = receipt.observation
            if (receipt.collection == scope.collection and receipt.recipient == scope.reader
                    and 0 <= row.observed_tick <= receipt.delivered_tick <= receipt.received_tick <= scope.tick):
                visible[row.evidence_id].append((row, receipt.delivered_tick, receipt.received_tick))
        # Keep each observation, even when another disagrees about the same exhibit.
        self._index = {key: tuple(sorted(rows, key=lambda r: (r[2], text(asdict(r[0])), r[1])))
                       for key, rows in sorted(visible.items())}
        identity = [VERSION, asdict(scope), list(self.exhibits),
                    [(key, [(asdict(row), delivery, receipt) for row, delivery, receipt in rows])
                     for key, rows in self._index.items()]]
        self.snapshot_id = hashlib.sha256(text(identity).encode()).hexdigest()

    def initial(self):
        return {"protocol": VERSION, "reader": self.scope.reader, "tick": self.scope.tick,
                "objective": "Review a museum catalog entry using visible observations.",
                "exhibits": list(self.exhibits), "snapshot_id": self.snapshot_id,
                "evidence_ids": list(self._index),
                "limits": "Only indexed observations are available. Old or conflicting notes may require review."}

    def lookup(self, request):
        if request.snapshot_id != self.snapshot_id or any(i not in self._index for i in request.evidence_ids):
            return {"status": "not_available"}
        return {"status": "available", "records": [
            dict(asdict(row), delivered_tick=delivery, received_tick=receipt,
                 stale=self.scope.tick - row.observed_tick >= 5)
            for evidence_id in request.evidence_ids for row, delivery, receipt in self._index[evidence_id]]}

    def full_fixture_context(self):
        full = self.initial()
        if self._index:
            # Flatten the already-visible records for the non-retrieval comparison.
            full["records"] = [record for key in self._index for record in self.lookup(
                NeedContext(type="NeedContext", snapshot_id=self.snapshot_id, evidence_ids=[key]))["records"]]
        return full


@dataclass
class TeamBudget:
    token_limit: int
    request_limit: int
    reserved_tokens: int = 0
    requests: int = 0

    def reserve(self, input_tokens, context_limit):
        required = input_tokens + OUTPUT + SAFETY
        if required > context_limit:
            raise ProtocolError("context_budget")
        if self.requests >= self.request_limit:
            raise ProtocolError("team_request_limit")
        if self.reserved_tokens + required > self.token_limit:
            raise ProtocolError("team_token_limit")
        self.requests += 1
        self.reserved_tokens += required


@dataclass(frozen=True)
class Limits:
    context: int = 4096
    evidence: int = MAX_EVIDENCE_TOKENS
    seconds: float = 5


def packet(initial, history):
    return text({"initial": initial, "retrievals": history})


async def run_script(snapshot, choices, count: Count, budget, *, limits=Limits(), deadline=None):
    """Interpret a finite tuple of scripted choices. Only the counter is async.

    Count the exact continuation packet before each simulated request. Retain
    conservative reservations since no real model supplies settled usage.
    """
    async def measured(encoded):
        tokens = await count(encoded)
        if type(tokens) is not int or tokens < 0:
            raise ProtocolError("invalid_count")
        return tokens

    if (type(choices) is not tuple or not 1 <= len(choices) <= MAX_REQUESTS
            or not 0 < limits.evidence <= MAX_EVIDENCE_TOKENS or not 0 < limits.seconds <= 300
            or not OUTPUT + SAFETY < limits.context <= 24576):
        raise ProtocolError("invalid_script_or_limits")
    loop = asyncio.get_running_loop()
    expires = loop.time() + limits.seconds
    if deadline is not None:
        expires = min(expires, deadline)
    initial = snapshot.initial()
    history, requests, outputs, retrieved = [], [], [], defaultdict(set)

    def check_deadline():
        if loop.time() >= expires:
            raise TimeoutError

    async with asyncio.timeout_at(expires):
        for choice in choices:
            check_deadline()
            encoded = packet(initial, history)
            input_tokens = await measured(encoded)
            check_deadline()
            budget.reserve(input_tokens, limits.context)
            requests.append(input_tokens)
            if type(choice) is not dict:
                raise ProtocolError("invalid_scripted_response")
            outputs.append(await measured(text(choice)))
            check_deadline()
            if outputs[-1] > OUTPUT:
                raise ProtocolError("scripted_response_budget")
            if choice.get("type") == "NeedContext":
                if len(history) >= MAX_ROUNDS:
                    raise ProtocolError("retrieval_round_limit")
                request = NeedContext.model_validate(choice)
                result = snapshot.lookup(request)
                if result["status"] == "available":
                    result_tokens = await measured(text(result))
                    check_deadline()
                    if result_tokens > limits.evidence:
                        result = {"status": "evidence_budget"}
                    else:
                        for record in result["records"]:
                            retrieved[record["evidence_id"]].add(record["exhibit"])
                history.append({"request": request.model_dump(), "result": result})
                continue
            note = CatalogNote.model_validate(choice)
            if note.exhibit not in snapshot.exhibits or any(note.exhibit not in retrieved[i] for i in note.basis):
                raise ProtocolError("unsupported_catalog_note")
            return {"note": note.model_dump(), "retrievals": history,
                    "input_tokens": requests, "peak_input_tokens": max(requests),
                    "aggregate_input_tokens": sum(requests), "wrapped_response_counts": outputs}
    raise ProtocolError("script_ended_without_catalog_note")
