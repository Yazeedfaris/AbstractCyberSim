"""One fixed offline serialization/history experiment. No inference or retrieval.

Uses existing scope, archive, ledger, renderer and vocabulary-only counter.
Nothing imports this module from ContextManager, Cognition or a live launcher.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path

from backend.app import token_counting as tc
from backend.app.beliefs import BeliefLedger
from tests.research.context_experiments.context_archive import Scope, _at, _check, pack, restore, text

VERSION='final_context_efficiency_v1'
TABLE_VERSION='ordered_shared_fields_v1'
BASELINE_SHA256='1131f51630fe51038a39dbb9b4e30f6b960a44fa0df6df18171ca3abb3bfc44d'
N=2
GUIDE=('context retains the original field hierarchy. At each table_paths location, columns is the ordered '
       'field-name schema and each rows array is one original record: cell i belongs to columns[i]. '
       'JSON types, null, empty values, record order, sources, owners and times are unchanged. '
       'No column means missing; null is not missing. These tables grant no access or retrieval rights.')


def _put(root,path,value):
    if not path:raise ValueError('Root replacement unsupported')
    _at(root,path[:-1])[path[-1]]=value


def tabulate(view):
    """Fixed rule: identical ordered keys, >=2 rows, smaller table+path bytes.

    Tables never overlap; cell containers are retained verbatim. The manifest,
    not strings resembling markers in user data, defines which lists are tables.
    """
    _check(view);tables=[];incompatible=[]
    def visit(value,path):
        if isinstance(value,list) and len(value)>=2 and all(type(r) is dict for r in value):
            columns=list(value[0])
            if columns and all(list(r)==columns for r in value):
                table=dict(columns=columns,rows=[[copy.deepcopy(r[k]) for k in columns] for r in value])
                if len(text(table).encode())+len(text(path).encode())<len(text(value).encode()):
                    tables.append(list(path));return table
            else:incompatible.append(list(path))
        if isinstance(value,dict):return {k:visit(v,path+[k]) for k,v in value.items()}
        if isinstance(value,list):return [visit(v,path+[i]) for i,v in enumerate(value)]
        return copy.deepcopy(value)
    data=visit(view,[])
    envelope=dict(encoding=TABLE_VERSION,guide=GUIDE,table_paths=tables,context=data) if tables else data
    if untabulate(envelope,encoded=bool(tables))!=view:raise ValueError('Table round trip failed')
    return envelope,dict(table_paths=tables,incompatible_record_lists=incompatible,
                         structural_roundtrip=True,missing_fields=0,changed_values=0)


def untabulate(packet,*,encoded):
    if not encoded:return copy.deepcopy(packet)
    if (set(packet)!={'encoding','guide','table_paths','context'} or packet['encoding']!=TABLE_VERSION
            or packet['guide']!=GUIDE or not isinstance(packet['table_paths'],list)):
        raise ValueError('Unsupported table envelope')
    data=copy.deepcopy(packet['context']);seen=[]
    for path in packet['table_paths']:
        if (not isinstance(path,list) or not path or any(type(p) not in (str,int) for p in path)
                or any(path[:len(p)]==p or p[:len(path)]==path for p in seen)):
            raise ValueError('Ambiguous table paths')
        seen.append(path)
        table=_at(data,path)
        if type(table) is not dict or set(table)!={'columns','rows'}:raise ValueError('Invalid table fields')
        columns,rows=table['columns'],table['rows']
        if (not isinstance(columns,list) or not columns or any(type(k) is not str for k in columns)
                or len(columns)!=len(set(columns)) or not isinstance(rows,list)
                or any(type(r) is not list or len(r)!=len(columns) for r in rows)):
            raise ValueError('Ambiguous row/column association')
        _put(data,path,[dict(zip(columns,row,strict=True)) for row in rows])
    _check(data)
    return data


def version_history(view,scope):
    """Declared-loss B, N=2 changes plus current; uncertain groups stay intact.

    Only the existing own-observation BeliefLedger field history is considered.
    Actions, event logs, reports and non-superseded observations are not bounded.
    """
    if ((scope.role=='worker' and view.get('actor')!=scope.actor)
            or scope.role=='coordinator' and (view.get('role')!='coordinator' or view.get('tick')!=scope.tick)):
        raise ValueError('History scope mismatch')
    original=copy.deepcopy(view);result=copy.deepcopy(view);losses=[];groups=[]
    ledger=view.get('beliefs',{});history=ledger.get('history',[])
    if not isinstance(history,list):raise ValueError('Unsupported belief history')
    indexed={}
    for index,r in enumerate(history):
        required=('host','field','value','origin','source','evidence_id','observed_tick','received_tick','contradicts')
        if type(r) is not dict or any(k not in r for k in required):
            groups.append(dict(reason='incomplete_record_unchanged',indices=[index]));continue
        ownership=text({k:r[k] for k in ('actor','owner','session','session_id','source_host') if k in r})
        key=(r['host'],r['field'],r['origin'],r['source'],ownership)
        indexed.setdefault(key,[]).append((index,r))
    cited=set()
    def citations(value):
        if isinstance(value,dict):
            cited.update(value.get('basis_evidence_ids',[]))
            for child in value.values():citations(child)
        elif isinstance(value,list):
            for child in value:citations(child)
    citations(view)
    omitted=set();visible_meta=[]
    for key,entries in indexed.items():
        indices=[i for i,_ in entries];records=[r for _,r in entries]
        if len(records)<=N+1:
            groups.append(dict(indices=indices,reason='within_N2_changes_plus_current'));continue
        reason=None
        if (scope.role!='worker' or key[2]!=scope.actor or key[3]!='self_observed'
                or view.get('native',{}).get('actor')!=scope.actor):reason='authority_or_ownership_unverified'
        if any(r.get('actor',scope.actor)!=scope.actor or r.get('owner',scope.actor)!=scope.actor for r in records):
            reason='explicit_record_ownership_mismatch'
        if any(type(r[k]) is not int for r in records for k in ('observed_tick','received_tick')):
            reason='unknown_ordering'
        elif (any(not 0<=r['observed_tick']<=r['received_tick']<=scope.tick for r in records)
              or any(a['observed_tick']>=b['observed_tick'] or a['received_tick']>b['received_tick']
                     for a,b in zip(records,records[1:]))):reason='concurrent_or_out_of_order'
        if any(not isinstance(r['evidence_id'],str) or not r['evidence_id'].startswith(scope.actor+':') for r in records):
            reason='source_identity_unverified'
        if any(r['evidence_id'] in cited for r in records[:-(N+1)]):reason='active_candidate_evidence_binding'
        if any(other.get('host')==key[0] and other.get('field')==key[1]
               and other.get('observed_tick')==r['observed_tick'] and other.get('value')!=r['value']
               for other in history for r in records if isinstance(other,dict)):
            reason='historical_concurrent_conflict'
        # Replay the existing contract rather than inventing field authority.
        if reason is None:
            replay=BeliefLedger(ledger.get('stale_after',10))
            for r in records:
                replay.add(r['host'],{r['field']:r['value']},r['evidence_id'],r['origin'],
                           r['observed_tick'],r['received_tick'],r['source'])
            if any(any(r[k]!=p[k] for k in p) for r,p in zip(records,replay.history,strict=True)):
                reason='supersession_chain_unverified'
            current=[r for r in ledger.get('records',[]) if r.get('host')==key[0] and r.get('field')==key[1]]
            if (not current or any(r.get('conflict') is not False for r in current)
                    or any(r.get('value')!=records[-1]['value'] for r in current)
                    or not any(r.get('origin')==scope.actor and r.get('confirmation')=='self_observed'
                               and r.get('evidence_id')==records[-1]['evidence_id'] for r in current)):
                reason='current_authority_or_conflict_unverified'
            if any(a['value']==b['value'] for a,b in zip(records,records[1:])):
                reason='confirmation_not_a_verified_change'
        if reason:
            groups.append(dict(indices=indices,reason=reason));continue
        old=entries[:-(N+1)]
        for index,r in old:
            omitted.add(index)
            losses.append(dict(path=['beliefs','history',index],record_sha256=tc.digest(r),record=copy.deepcopy(r),
                entity=r['host'],field=r['field'],owner=scope.actor,reason='own_ledger_verified_newer_field_value',
                superseded_by=records[-1]['evidence_id'],not_model_visible_value=copy.deepcopy(r['value']),
                decision_relevance_risk='unknown; old value may affect a decision; NeedContext disabled'))
        visible_meta.append(dict(entity=key[0],field=key[1],owner=scope.actor,source=key[3],origin=key[2],
            first_seen_observed_tick=records[0]['observed_tick'],first_seen_received_tick=records[0]['received_tick'],
            verified_change_count=len(records)-1,history_limit=N,
            omitted_records=[dict(path=['beliefs','history',i],omitted_field='value',
                metadata={k:copy.deepcopy(v) for k,v in r.items() if k!='value'}) for i,r in old],
            omitted_values_available=False,retrieval_available=False))
        groups.append(dict(indices=indices,reason='declared_superseded_values',omitted=len(old)))
    if omitted:
        if '_declared_history_v1' in result:raise ValueError('History marker collision')
        result['beliefs']['history']=[copy.deepcopy(r) for i,r in enumerate(history) if i not in omitted]
        result['_declared_history_v1']=dict(policy='declared_loss_N2_v1',groups=visible_meta,
            notice='Only declared older field values are absent. Their complete metadata remains. Archives are not model-visible; no retrieval is available.')
    # Exact audit reconstruction: no undeclared removal or changed current state.
    restored=copy.deepcopy(result)
    if omitted:
        restored.pop('_declared_history_v1')
        for entry in sorted(losses,key=lambda e:e['path'][-1]):
            restored['beliefs']['history'].insert(entry['path'][-1],copy.deepcopy(entry['record']))
    if restored!=original:raise ValueError('Undeclared history loss')
    return result,dict(policy='declared_loss_N2_v1',N=N,groups=groups,omissions=losses,
                       actual_omitted_values=len(losses),archived_values_model_available=False)


def requests_for(item):
    full=copy.deepcopy(item['request']);view=json.loads(full['messages'][1]['content'])
    actor='Coordinator' if item['role']=='coordinator' else view['actor']
    scope=Scope(actor,item['role'],item['tick'],tc.digest(item['label']))
    archive=pack(view,scope)
    if restore(archive,scope)!=view:raise ValueError('Original archive mismatch')
    a,audit=tabulate(view);b_view,loss=version_history(view,scope);b,b_audit=tabulate(b_view)
    def wire(packet):
        r=copy.deepcopy(full);r['messages'][1]['content']=text(packet);return r
    variants=dict(full=full,A1=wire(view),A=wire(a),B=wire(b))
    # Removal costs are conditional diagnostics, never admitted representations.
    no_guide=copy.deepcopy(a)
    if audit['table_paths']:no_guide.pop('guide')
    variants['A_without_guide_cost_only']=wire(no_guide)
    no_history=copy.deepcopy(view)
    if 'history' in no_history:no_history['history']=[]
    if 'history' in no_history.get('beliefs',{}):no_history['beliefs']['history']=[]
    for report in no_history.get('delivered_reports',[]):
        if 'recent_actions' in report.get('payload',{}):report['payload']['recent_actions']=[]
    variants['without_history_cost_only']=wire(no_history)
    return variants,dict(scope=dict(actor=actor,role=scope.role,tick=scope.tick,episode_id=scope.episode_id),
        original_archive=archive,A=audit,B=b_audit,history=loss,
        original_information_preserved_A=True,production_path_changed=False,NeedContext=False)


def gates(summary,*,structural=True,provenance=True,permissions=True,full_unchanged=True,tests=True):
    common=all((structural,provenance,permissions,full_unchanged,tests))
    a=summary['worker']['A']['input_tokens']<=86856 and common
    b=summary['worker']['B']['input_tokens']<=86856 and common
    return dict(A='PASS' if a else 'FAIL',B='PASS' if b else 'FAIL',selected='A' if a else 'B' if b else None,
                decision='PREPARE_ONLY' if a or b else 'NO_GO_CLOSE_OPTIMIZATION_LINE_FOR_RELEASE',threshold=86856)


def evaluate(baseline,counter):
    from tests.research.context_experiments.offline_vocab import validate
    items=baseline['items']
    if (len(items)!=44 or len({r['label'] for r in items})!=44
            or sum(r['role']=='worker' for r in items)!=36 or sum(r['role']=='coordinator' for r in items)!=8):
        raise ValueError('Fixed cohort changed')
    prepared=[];unique={}
    for item in items:
        if tc.digest(item['request'])!=item['original_request_sha256']:raise ValueError('Source request changed')
        variants,audit=requests_for(item);prepared.append((item,variants,audit))
        for r in variants.values():unique[tc.digest(r)]=r
    requests=list(unique.values());counts=[]
    for offset in range(0,len(requests),tc.MAX_BATCH):
        batch=requests[offset:offset+tc.MAX_BATCH];counts.extend(validate(batch,counter(copy.deepcopy(batch))))
    measured={tc.digest(r):n for r,n in zip(requests,counts,strict=True)};rows=[]
    for item,variants,audit in prepared:
        n={name:measured[tc.digest(r)]['input_tokens'] for name,r in variants.items()}
        if n['full']!=item['expected_input_tokens']:raise ValueError('Baseline reproduction failed')
        rows.append(dict(label=item['label'],role=item['role'],source=item['source'],tokens=n,audit=audit,
            fixed_guide_marginal=n['A']-n['A_without_guide_cost_only'],formatting_delta=n['full']-n['A1'],
            table_structure_delta_excluding_guide=n['A1']-n['A_without_guide_cost_only'],
            history_removal_marginal_not_safe_savings=n['A1']-n['without_history_cost_only'],
            input_sha256={k:tc.digest(r) for k,r in variants.items()}))
    summary={}
    for role,expected in (('worker',115808),('coordinator',21706)):
        selected=[r for r in rows if r['role']==role];base=sum(r['tokens']['full'] for r in selected)
        if base!=expected:raise ValueError('Aggregate baseline mismatch')
        summary[role]={name:dict(input_tokens=sum(r['tokens'][name] for r in selected),
            peak_input_tokens=max(r['tokens'][name] for r in selected),
            peak_required_tokens=max(r['tokens'][name] for r in selected)+1536,
            savings=base-sum(r['tokens'][name] for r in selected),
            savings_percent=100*(base-sum(r['tokens'][name] for r in selected))/base) for name in ('full','A1','A','B')}
    return dict(version=VERSION,summary=summary,rows=rows,preliminary_gates=gates(summary,tests=False),
        test_gate_pending=True,counter_identity={k:counts[0][k] for k in ('counter_version','renderer','model_digest','gguf_sha256','dll_sha256')},
        model_inference_calls=0,production_changed=False,behavioral_quality_measured=False,
        headroom_not_billed=True,component_marginals_non_additive=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();output=args.output.resolve()
    if not output.is_relative_to((tc.ROOT/'.local').resolve()) or output.exists():parser.error('Use a NEW ignored output path')
    raw=args.baseline.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=BASELINE_SHA256:raise ValueError('Frozen baseline changed')
    from tests.research.context_experiments.offline_vocab import count
    result=evaluate(json.loads(raw),count)
    result['source_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(text(dict(output=str(output),summary=result['summary'],preliminary_gates=result['preliminary_gates'],model_calls=0)))


if __name__=='__main__':main()
