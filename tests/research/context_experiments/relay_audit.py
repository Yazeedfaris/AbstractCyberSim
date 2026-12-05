"""Researcher-side audit of recorded relay links. Does not grant read access."""


def matches_disclosed_field(field, received, source):
    if received == source:
        return True
    # Existing ingest_intel projects only addresses/subnets and hostname.
    # This recognizes that recorded projection without permitting arbitrary subsets.
    if field == "Interface" and isinstance(source, list):
        projection = [{k: v for k, v in item.items() if k in ("IP Address", "Subnet")}
                      for item in source if isinstance(item, dict)]
        return received == [item for item in projection if item]
    if field == "System info" and isinstance(source, dict) and source.get("Hostname"):
        return received == {"Hostname": source["Hostname"]}
    return False


def verify_chain(*, evidence_id, origin, recipient, decision_tick, observed_tick,
                 source_receipt_tick, reports, assignments, accepted_events):
    failures = []
    if (type(observed_tick) is not int or type(source_receipt_tick) is not int
            or type(decision_tick) is not int or not 0 <= observed_tick <= source_receipt_tick <= decision_tick):
        return {"confirmed": False, "reason": "source_time_unverified"}
    if evidence_id.split(":", 1)[0] != origin:
        return {"confirmed": False, "reason": "source_identity_mismatch"}
    for relay in assignments:
        times = [relay.get(k) for k in ("created_tick", "due_tick", "resolved_tick")]
        if (relay.get("sender") != "Coordinator" or relay.get("recipient") != recipient
                or relay.get("kind") != "assignment" or relay.get("status") != "delivered"
                or evidence_id not in relay.get("evidence_ids", [])
                or any(type(t) is not int for t in times)
                or not 0 <= times[0] < times[1] <= times[2] <= decision_tick):
            continue
        for report in reports:
            rt = [report.get(k) for k in ("created_tick", "due_tick", "resolved_tick")]
            if (report.get("sender") != origin or report.get("recipient") != "Coordinator"
                    or report.get("kind") != "report" or report.get("status") != "delivered"
                    or evidence_id not in report.get("evidence_ids", [])
                    or any(type(t) is not int for t in rt)
                    or not source_receipt_tick <= rt[0] < rt[1] <= rt[2] <= times[0]):
                continue
            accepted = any(e.get("type") == "intel_delivery" and e.get("message_id") == relay.get("id")
                and e.get("origin") == origin and e.get("recipient") == recipient
                and evidence_id in e.get("evidence_ids", []) and e.get("tick") == times[2]
                for e in accepted_events)
            if not accepted:
                failures.append("engine_acceptance_unverified")
                continue
            return {"confirmed": True, "origin": origin, "observed_tick": observed_tick,
                    "source_received_tick": source_receipt_tick, "report_id": report["id"],
                    "coordinator_received_tick": rt[2], "assignment_id": relay["id"],
                    "forwarded_tick": times[0], "recipient_received_tick": times[2], "decision_tick": decision_tick}
    return {"confirmed": False, "reason": failures[0] if failures else "relay_chain_unverified"}
