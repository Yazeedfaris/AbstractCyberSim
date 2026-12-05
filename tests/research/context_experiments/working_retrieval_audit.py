"""Read-only neutral retrieval visibility diagnostic. Never imported by a runner.

Relevance and novelty are different: a relevant record can already be completely
visible. This diagnostic does not suppress lookup, settle usage or create answers.
"""
import copy

from backend.app.token_counting import digest
from tests.research.context_experiments import working_context as working

VERSION='working_retrieval_visibility_audit_v1'


def visibility_audit(state):
    """Replay the existing authorized trace on a copy; keep the original intact.

    Complete availability requires original ID AND all canonical record content,
    including provenance/time/stale fields. Index membership or equal condition
    text alone is never enough. This adds no knowledge to an agent prompt.
    """
    working.validate(state)
    replay=copy.deepcopy(state);replay['history']=[]
    canonical=replay['prepared']['authorized_records'];events=[]
    for i,entry in enumerate(state['history']):
        before=working.visible(replay)
        requested=entry['request']['evidence_ids']
        complete=[eid for eid in requested if eid in canonical and before.get(eid)==canonical[eid]]
        response=working.retrieve(replay,copy.deepcopy(entry['request']),reader=entry['reader'],role=entry['role'])
        if response!=entry['result']:raise ValueError('Recorded lookup differs from authorized replay')
        after=working.visible(replay)
        returned=response.get('records',[]) if response['status']=='available' else []
        returned_ids=[r['id'] for r in returned]
        existing=[r['id'] for r in returned if before.get(r['id'])==r]
        added=sorted(set(after)-set(before))
        redundant=bool(returned) and len(existing)==len(returned)
        category=('rejected' if response['status']!='available' else 'fully_redundant' if redundant
                  else 'mixed_existing_and_new' if existing else 'new_information')
        events.append(dict(round=i+1,status=response['status'],classification=category,
            requested_ids=list(requested),already_visible_complete_ids=complete,returned_ids=returned_ids,
            returned_already_visible_ids=existing,newly_visible_ids=added,
            successful_fully_redundant=redundant,record_sha256={r['id']:digest(r) for r in returned}))
    return dict(version=VERSION,events=events,attempted_rounds=len(events),
        successful_fully_redundant_rounds=sum(e['successful_fully_redundant'] for e in events),
        returned_already_visible_record_occurrences=sum(len(e['returned_already_visible_ids']) for e in events),
        newly_visible_record_occurrences=sum(len(e['newly_visible_ids']) for e in events),
        existing_metrics_redefined=False,model_behavior_changed=False,original_state_changed=False,
        limitations='Content novelty only; does not reveal why the model retrieved or prove it could answer without that generation.')
