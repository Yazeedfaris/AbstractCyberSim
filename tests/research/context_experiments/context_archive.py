"""Test-only context storage experiment; NOT an LLM input format or runtime hook.

Only already-authorized recipient views belong here. A scope is a caller-side
binding, not authentication or proof that arbitrary supplied data is authorized.
Always reconstruct before supplying data to the existing cognition provider.
No source of world truth, filesystem lookup, network access or model calls.
"""
import copy
from dataclasses import asdict, dataclass
import hashlib
import json
import math

VERSION = "private_context_archive_v1"
MAX_BYTES = 128000
MAX_NODES = 20000
MAX_DEPTH = 64


class ArchiveError(ValueError):
    pass


@dataclass(frozen=True)
class Scope:
    actor: str
    role: str
    tick: int
    episode_id: str = "offline-experiment"

    def __post_init__(self):
        if (not isinstance(self.actor, str) or not 0 < len(self.actor) <= 120
                or self.role not in ("worker", "coordinator")
                or type(self.episode_id) is not str or not 0 < len(self.episode_id) <= 120
                or type(self.tick) is not int or self.tick < 0
                or (self.actor == "Coordinator") != (self.role == "coordinator")):
            raise ArchiveError("Invalid recipient scope")


def text(value):
    """Same compact UTF-8 JSON representation used for provider inputs."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _check(value):
    count = 0
    def walk(v, depth):
        nonlocal count
        count += 1
        if count > MAX_NODES or depth > MAX_DEPTH:
            raise ArchiveError("Context structure exceeds offline bounds")
        if type(v) is dict:
            for key, item in v.items():
                if type(key) is not str:
                    raise ArchiveError("JSON object keys must be strings")
                walk(item, depth + 1)
        elif type(v) is list:
            for item in v:
                walk(item, depth + 1)
        elif type(v) not in (str, int, float, bool, type(None)):
            raise ArchiveError("Only JSON values are supported")
        elif type(v) is float and not math.isfinite(v):
            raise ArchiveError("Non-finite JSON number")
    walk(value, 0)
    if len(text(value).encode()) > MAX_BYTES:
        raise ArchiveError("Context exceeds offline byte bound; nothing truncated")


def _hash(value):
    return hashlib.sha256(text(value).encode()).hexdigest()


def _at(root, path):
    current = root
    for part in path:
        if type(current) is dict and type(part) is str:
            current = current[part]
        elif type(current) is list and type(part) is int and 0 <= part < len(current):
            current = current[part]
        else:
            raise ArchiveError("Invalid reference path")
    return current


def pack(view, scope):
    """Intern repeated exact containers; preserve order, types and every value.

    Reference paths live OUTSIDE the user data, so strings/dicts resembling a
    reference are never interpreted. Each source precedes its destination in
    traversal order; nested references are restored before parent copies.
    """
    _check(view)
    if type(view) is not dict or not isinstance(scope, Scope):
        raise ArchiveError("Expected a recipient view and explicit scope")
    if scope.role == "worker" and view.get("actor") != scope.actor:
        raise ArchiveError("Worker view belongs to another recipient")
    if scope.role == "coordinator" and (view.get("role") != "coordinator" or view.get("tick") != scope.tick):
        raise ArchiveError("Coordinator view has a different role/tick")
    seen, references = {}, []
    def visit(value, path):
        if type(value) not in (dict, list):
            return value
        serialized = text(value)
        source = seen.get(serialized)
        if source is not None and len(serialized.encode()) > len(text([path, source]).encode()) + 5:
            references.append([path, source])
            return None
        seen.setdefault(serialized, path)
        if type(value) is dict:
            return {k: visit(v, path + [k]) for k, v in value.items()}
        return [visit(v, path + [i]) for i, v in enumerate(value)]
    document = visit(view, [])
    archive = {"version": VERSION, "scope": asdict(scope),
               "source_sha256": _hash(view), "document": document, "references": references}
    _check(archive)
    return archive


def restore(archive, scope):
    """Reject wrong recipients, corruption and expansion; return a fresh view."""
    _check(archive)
    if (not isinstance(scope, Scope) or type(archive) is not dict
            or set(archive) != {"version", "scope", "source_sha256", "document", "references"}
            or archive["version"] != VERSION or archive["scope"] != asdict(scope)):
        raise ArchiveError("Wrong archive version or recipient scope")
    result = copy.deepcopy(archive["document"])
    try:
        for entry in archive["references"]:
            if type(entry) is not list or len(entry) != 2:
                raise ArchiveError("Invalid reference entry")
            target, source = entry
            if type(target) is not list or not target or type(source) is not list or not source:
                raise ArchiveError("Invalid reference paths")
            if _at(result, target) is not None:
                raise ArchiveError("Reference destination is not an empty placeholder")
            value = _at(result, source)
            if type(value) not in (dict, list):
                raise ArchiveError("Reference source is not a container")
            _at(result, target[:-1])[target[-1]] = copy.deepcopy(value)
            _check(result)  # Fail closed on expansion bombs, including intermediate copies.
    except (KeyError, IndexError, TypeError) as exc:
        raise ArchiveError("Unresolvable reference") from exc
    _check(result)
    if type(result) is not dict or _hash(result) != archive["source_sha256"]:
        raise ArchiveError("Reconstruction fingerprint mismatch")
    if ((scope.role == "worker" and result.get("actor") != scope.actor)
            or (scope.role == "coordinator" and (result.get("role") != scope.role or result.get("tick") != scope.tick))):
        raise ArchiveError("Reconstructed view belongs to another recipient")
    return result


class ReadOnlySnapshot:
    """Offline section lookup, never a live tool or authorization service.

    The trusted caller must first obtain the view from public_view() or the
    delivered-only coordinator_view(). Scope checks cannot sanitize truth that
    a privileged caller deliberately injects. Section IDs are NOT evidence IDs,
    citation authorization, transferable credentials or native action rights.
    """
    def __init__(self, archive, scope):
        self._scope = scope
        self._view = restore(archive, scope)
        self.snapshot_id = _hash({"scope": asdict(scope), "view": self._view})
        self._fields = {f"s{i}": key for i, key in enumerate(self._view)}

    def index(self):
        return [{"section_id": sid, "field": key,
                 "bytes": len(text(self._view[key]).encode()), "sha256": _hash(self._view[key])}
                for sid, key in self._fields.items()]

    def read(self, section_id, *, scope, snapshot_id, max_bytes=4096):
        if scope != self._scope or snapshot_id != self.snapshot_id:
            raise ArchiveError("Lookup scope/snapshot mismatch")
        if type(max_bytes) is not int or not 0 < max_bytes <= MAX_BYTES:
            raise ArchiveError("Invalid lookup byte ceiling")
        if type(section_id) is not str or section_id not in self._fields:
            raise ArchiveError("Unknown section; no external lookup permitted")
        value = self._view[self._fields[section_id]]
        if len(text(value).encode()) > max_bytes:
            raise ArchiveError("Complete section exceeds lookup bound; nothing truncated")
        return copy.deepcopy(value)
