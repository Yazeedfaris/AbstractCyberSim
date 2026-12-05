"""Offline context projection over an already-authorized saved recipient view.

Scope equality is a host-side binding, not authentication. The caller must load
the view from a verified private-view/transcript boundary. No engine, filesystem,
model, action execution, or environment lookup exists in this module.
"""
import copy
from dataclasses import asdict
import hashlib
import json

from backend.app.providers import project_candidate_input
from tests.research.context_experiments.context_archive import Scope, _check, text

VERSION = "context_builder_v2_offline"
PAGE_SIZE = 4
MAX_READS = 2
MAX_REPLY_BYTES = 8192


class AccessDenied(ValueError):
    pass


class ContextBuilder:
    def __init__(self, view, scope):
        _check(view)
        if (not isinstance(scope, Scope) or type(view) is not dict
                or (scope.role == "worker" and view.get("actor") != scope.actor)
                or (scope.role == "coordinator" and (view.get("role") != "coordinator" or view.get("tick") != scope.tick))):
            raise AccessDenied("identity_mismatch")
        self._scope = scope
        if (view.get("role", scope.role) != scope.role or view.get("tick", scope.tick) != scope.tick
                or ("native" in view and not isinstance(view["native"], dict))):
            raise AccessDenied("snapshot_identity_or_shape_mismatch")
        if scope.role == "worker" and view.get("native", {}).get("actor", scope.actor) != scope.actor:
            raise AccessDenied("native_identity_mismatch")
        self._original = text(view)
        self.snapshot_id = hashlib.sha256(text([asdict(scope), view]).encode()).hexdigest()
        self._records = {}
        self._classes = []
        self._reads = 0
        messages = view.get("inbox", []) if scope.role == "worker" else view.get("delivered_reports", [])
        self._delivered = [m for m in messages if self._message_visible(m)]
        core = {"context_version": VERSION, "actor": scope.actor, "role": scope.role,
                "tick": scope.tick, "snapshot_id": self.snapshot_id}
        direct = {"actor", "role", "tick", "mission", "budget", "belief_epoch", "eligible_candidates",
                  "coordination", "suggested_action", "workers", "completed_action_keys", "format_repair"}
        archived = {"hosts", "reported_hosts", "history", "research_evidence", "beliefs", "local_state", "catalog"}
        for field, value in view.items():
            path = "/" + field
            if field in direct:
                core[field] = copy.deepcopy(value)
                self._classify(path, "initial")
            elif field == "native" and scope.role == "worker":
                core[field] = {}
                for name, data in value.items():
                    if name == "catalog":
                        self._archive(path + "/" + name, data)
                    elif name in {"actor", "known", "scan_cache", "sessions", "pending_action", "pivot_enabled", "access_resources", "possessed_tokens"}:
                        core[field][name] = copy.deepcopy(data)
                        self._classify(path + "/" + name, "initial")
                    else:
                        self._classify(path + "/" + name, "prohibited", "unrecognized_native_field")
            elif field in ("inbox", "delivered_reports"):
                core[field] = []
                for index, message in enumerate(value):
                    pointer = path + f"/{index}"
                    if not self._message_visible(message):
                        self._classify(pointer, "prohibited", "delivery_unverified")
                        continue
                    if field == "inbox":
                        core[field].append(copy.deepcopy(message))
                        self._classify(pointer, "initial")
                    else:
                        retained = copy.deepcopy(message)
                        for name in ("catalog", "recent_actions", "research_evidence"):
                            if name in retained.get("payload", {}):
                                self._archive_tree(pointer + "/payload/" + name, retained["payload"].pop(name))
                        core[field].append(retained)
                        self._classify(pointer, "initial_except_archived_children")
            elif field in archived:
                self._archive_tree(path, value)
            else:
                self._classify(path, "prohibited", "unrecognized_field")
        core, self.candidate_projection = project_candidate_input(core)
        core["information_limits"] = {
            "omitted_fields": "Detailed observations/history/catalog are paged read-only records.",
            "uncertainty": "An indexed reference does not establish target support, ownership or possession.",
            "missing_fields": sorted(({"mission", "native", "eligible_candidates"} if scope.role == "worker"
                                      else {"mission", "workers", "delivered_reports"}) - set(view)),
        }
        self._core = text(core)

    def _message_visible(self, message):
        if not isinstance(message, dict):
            return False
        times = [message.get(k) for k in ("created_tick", "due_tick", "resolved_tick")]
        return (message.get("recipient") == self._scope.actor and message.get("status") == "delivered"
                and all(type(t) is int for t in times) and 0 <= times[0] < times[1] <= times[2] <= self._scope.tick)

    def _record_visible(self, value):
        if not isinstance(value, dict):
            return True
        observed = value.get("observed_tick", value.get("last_tick", value.get("tick")))
        received = value.get("received_tick", observed)
        if observed is not None and (type(observed) is not int or type(received) is not int
                                    or not 0 <= observed <= received <= self._scope.tick):
            return False
        source = value.get("source")
        if value.get("actor", self._scope.actor) != self._scope.actor:
            return self._scope.role == "coordinator" and observed is not None and any(
                m.get("kind") == "report" and m.get("sender") == value["actor"]
                and value in m.get("payload", {}).get("recent_actions", [])
                and received <= m["created_tick"] for m in self._delivered)
        if source == "self_observed":
            origin = value.get("origin", self._scope.actor)
            return origin == self._scope.actor or (self._scope.role == "coordinator" and any(
                m.get("kind") == "report" and m.get("sender") == origin
                and value in m.get("payload", {}).get("research_evidence", [])
                and observed is not None and received <= m["created_tick"] for m in self._delivered))
        if source == "verified_peer_report":
            ids = [value["evidence_id"]] if "evidence_id" in value else value.get("evidence_ids", [])
            return bool(ids) and received is not None and all(any(
                eid in m.get("evidence_ids", []) and m.get("sender") == eid.split(":", 1)[0]
                and m["resolved_tick"] <= received and observed <= m["created_tick"]
                and value.get("origin", eid.split(":", 1)[0]) == eid.split(":", 1)[0]
                for m in self._delivered) for eid in ids)
        return source is None

    def _classify(self, path, category, reason=None, reference=None):
        self._classes.append({"path": path, "class": category, "reason": reason, "reference": reference})

    def _archive(self, path, value):
        if not self._record_visible(value):
            self._classify(path, "prohibited", "visibility_or_time_unverified")
            return
        reference = "r" + str(len(self._records))
        self._records[reference] = (path, text(value))
        self._classify(path, "retrievable", reference=reference)

    def _archive_tree(self, path, value):
        # Split observation collections without merging hosts, timestamps or conflicts.
        if isinstance(value, dict):
            for key, item in value.items():
                if isinstance(item, list):
                    self._archive_tree(path + "/" + str(key), item)
                else:
                    self._archive(path + "/" + str(key), item)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                self._archive(path + f"/{index}", item)
        else:
            self._archive(path, value)
        if value in ({}, []):
            self._classify(path, "excluded_empty")

    def reconstruct(self):
        return json.loads(self._original)

    def _authorize(self, caller, snapshot_id):
        if caller != self._scope or snapshot_id != self.snapshot_id:
            raise AccessDenied("scope_mismatch")

    def classifications(self):
        return copy.deepcopy(self._classes)

    def page(self, *, caller, snapshot_id, offset=0, size=PAGE_SIZE):
        self._authorize(caller, snapshot_id)
        if type(offset) is not int or not 0 <= offset <= len(self._records) or type(size) is not int or not 1 <= size <= PAGE_SIZE:
            raise AccessDenied("page_budget")
        records = list(self._records.items())
        return {"entries": [{"ref": ref, "path": path} for ref, (path, _) in records[offset:offset + size]],
                "next_offset": offset + size if offset + size < len(records) else None,
                "total_records": len(records)}

    def initial(self):
        core = json.loads(self._core)
        core["evidence_index"] = self.page(caller=self._scope, snapshot_id=self.snapshot_id)
        return core

    def read(self, references, *, caller, snapshot_id, max_bytes=MAX_REPLY_BYTES):
        self._authorize(caller, snapshot_id)
        if (type(references) is not list or not 1 <= len(references) <= 2 or any(type(r) is not str for r in references)
                or len(set(references)) != len(references) or any(r not in self._records for r in references)):
            raise AccessDenied("reference_unavailable")
        if self._reads >= MAX_READS or type(max_bytes) is not int or not 0 < max_bytes <= MAX_REPLY_BYTES:
            raise AccessDenied("retrieval_budget")
        self._reads += 1
        result = [{"ref": ref, "path": self._records[ref][0], "value": json.loads(self._records[ref][1])} for ref in references]
        if len(text(result).encode()) > max_bytes:
            raise AccessDenied("response_budget")
        return result
