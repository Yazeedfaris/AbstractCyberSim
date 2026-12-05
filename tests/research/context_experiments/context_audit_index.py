"""Read-only researcher index of saved context measurements.

The index never reads transcripts, private snapshots, evidence values or model
inputs. Its row identifiers cannot resolve to a source record through this API.
"""

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re


VERSION = "context_audit_index_v1"
MAX_PAGE = 16
MAX_ROWS = 512
MAX_FILE_BYTES = 2_000_000
INPUT_LIMIT = 2560  # Hypothetical 4096 capacity minus 512 and 1024 reserves.
ROOT = Path(__file__).resolve().parents[3]
MEASUREMENTS = ROOT / ".local/context4k-audit/measurements.json"


@dataclass(frozen=True, slots=True)
class Measurement:
    label: str
    role: str
    actor: str
    tick: int
    cohort: str
    request_sha256: str
    original_input_tokens: int
    baseline_input_tokens: int
    input_and_reservations: int
    observed_input_tokens: int | None
    fits_hypothetical_4k: bool


def _integer(row, field):
    value = row.get(field)
    if type(value) is not int or value < 0:
        raise ValueError(f"Invalid measurement field: {field}")
    return value


def _measurement(row):
    label, role, actor, sha = (row.get(key) for key in ("label", "role", "actor", "request_sha256"))
    if (not isinstance(label, str) or not re.fullmatch(
            r"(?:(?:llm-e2e-acceptance|hierarchy-llm-pilot|swarm-llm-pilot)/[0-9a-f]{32}|swarm-qualified)"
            r"/(?:request-[0-9]+-(?:worker|coordinator|Red_[0-9]+)|frame-[0-9]+-Red_[0-9]+)", label)
            or role not in ("worker", "coordinator") or not isinstance(actor, str)
            or (actor != "Coordinator" if role == "coordinator" else not re.fullmatch(r"Red_[0-9]+", actor))
            or not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha)
            or type(row.get("frame")) is not bool):
        raise ValueError("Invalid context identity")
    tick = _integer(row, "tick")
    label_kind = label.rsplit("/", 1)[1]
    if label_kind.startswith("frame-") != row["frame"]:
        raise ValueError("Inconsistent measurement kind")
    if row["frame"] and (role != "worker" or label_kind != f"frame-{tick}-{actor}"):
        raise ValueError("Inconsistent frame identity")
    if not row["frame"] and not label_kind.endswith((f"-{role}", f"-{actor}")):
        raise ValueError("Inconsistent request identity")
    original, baseline, required = (_integer(row, key) for key in ("before_tokens", "after_tokens", "required_tokens"))
    observed = row.get("actual_historical_prompt_eval_count")
    if observed is not None and (type(observed) is not int or observed != original or row["frame"]):
        raise ValueError("Inconsistent historical count")
    fits = baseline <= INPUT_LIMIT
    if required != baseline + 1536 or row.get("fits_4096") is not fits:
        raise ValueError("Inconsistent hypothetical capacity")
    if row["frame"]:
        cohort = "reconstructed_frames"
    elif label.startswith("swarm"):
        cohort = "swarm_initial" if tick == 1 else "swarm_later"
    elif label.startswith("hierarchy"):
        cohort = f"hierarchy_{role}"
    else:
        cohort = "independent"
    return Measurement(label, role, actor, tick, cohort, sha, original, baseline, required, observed, fits)


@dataclass(frozen=True, slots=True)
class AuditIndex:
    rows: tuple[Measurement, ...]

    @classmethod
    def load(cls, path=MEASUREMENTS):
        with path.open("rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError("Measurement file exceeds byte limit")
        payload = json.loads(raw)
        rows = payload.get("measurements") if isinstance(payload, dict) else None
        if (not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS
                or payload.get("contexts") != len(rows) or any(not isinstance(r, dict) for r in rows)):
            raise ValueError("Invalid or oversized measurement collection")
        records = tuple(sorted(map(_measurement, rows), key=lambda row: row.label))
        if len({row.label for row in records}) != len(records):
            raise ValueError("Duplicate context label")
        return cls(records)

    def page(self, offset=0, size=MAX_PAGE):
        if (type(offset) is not int or not 0 <= offset <= len(self.rows)
                or type(size) is not int or not 1 <= size <= MAX_PAGE):
            raise ValueError("Invalid page bounds")
        stop = offset + size
        return {"rows": [asdict(row) for row in self.rows[offset:stop]],
                "next_offset": stop if stop < len(self.rows) else None}

    def summary(self):
        cohorts = {}
        for row in self.rows:
            group = cohorts.setdefault(row.cohort, {"rows": 0, "fits": 0, "largest_reservation": 0})
            group["rows"] += 1
            group["fits"] += row.fits_hypothetical_4k
            group["largest_reservation"] = max(group["largest_reservation"], row.input_and_reservations)
        return {"version": VERSION, "rows": len(self.rows), "fit": sum(r.fits_hypothetical_4k for r in self.rows),
                "input_token_limit_projection": INPUT_LIMIT, "cohorts": cohorts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offset", type=int)
    parser.add_argument("--size", type=int, default=MAX_PAGE)
    args = parser.parse_args()
    index = AuditIndex.load()
    report = index.summary() if args.offset is None else index.page(args.offset, args.size)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
