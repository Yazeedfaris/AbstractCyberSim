"""Deterministic public offline tests; no private data, model, or simulator."""
import copy
import json

import pytest

from backend.app.beliefs import BeliefLedger
from tests.research.context_experiments import final_context_efficiency as f
from tests.research.context_experiments.context_archive import Scope, text


def values():
    return dict(actor='reader',native=dict(actor='reader',sessions=[dict(id=0,owner='reader')]),
        notes=[dict(id='a',owner='reader',value=None,source='own',observed_tick=1,received_tick=2),
               dict(id='b',owner='other',value='',source='delivered',observed_tick=1,received_tick=3)],
        literal=dict(columns=['id'],rows=[['not a reference']]),
        different=[dict(id='x',value=None),dict(id='y')])


def test_tables_roundtrip_every_field_type_order_and_distinct_missing_values():
    original=values();before=copy.deepcopy(original);packet,audit=f.tabulate(original)
    restored=f.untabulate(packet,encoded=bool(audit['table_paths']))
    assert restored==original==before and text(restored)==text(original)
    assert ['different'] in audit['incompatible_record_lists']
    assert 'value' in restored['different'][0] and 'value' not in restored['different'][1]
    assert restored['notes'][0]['value'] is None and restored['notes'][1]['value']==''
    assert restored['literal']==original['literal']


@pytest.mark.parametrize('value',[None,False,0,0.0,'',[],{},'unknown'])
def test_table_cell_json_types_are_never_coerced(value):
    original=dict(items=[dict(long_column_name=value,second_column_name='x') for _ in range(6)])
    packet,audit=f.tabulate(original);restored=f.untabulate(packet,encoded=bool(audit['table_paths']))
    assert text(restored)==text(original)
    assert type(restored['items'][0]['long_column_name']) is type(value)


@pytest.mark.parametrize('tamper',['guide','columns','row_length','duplicate_path','overlap'])
def test_ambiguous_tables_fail_closed(tamper):
    packet,audit=f.tabulate(dict(items=[dict(long_column_name=i,second_column_name='x') for i in range(6)]))
    assert audit['table_paths']
    if tamper=='guide':packet['guide']='changed'
    elif tamper=='columns':packet['context']['items']['columns']=['same','same']
    elif tamper=='row_length':packet['context']['items']['rows'][0].pop()
    elif tamper=='duplicate_path':packet['table_paths']*=2
    else:packet['table_paths'].append(['items',0])
    with pytest.raises(ValueError):f.untabulate(packet,encoded=True)


def history(count=5):
    ledger=BeliefLedger(10)
    for tick in range(count):ledger.add('record_room',{'status':f'version {tick}'},f'reader:{tick}:0','reader',tick,tick,'self_observed')
    return dict(actor='reader',native=dict(actor='reader',sessions=[]),beliefs=ledger.snapshot(count),
                history=[dict(action='retained event')],mission={'objective':'read records'},eligible_candidates=[])


def test_declared_loss_keeps_current_and_last_two_changes_and_all_metadata():
    original=history();before=copy.deepcopy(original)
    result,audit=f.version_history(original,Scope('reader','worker',5,'public'))
    assert original==before and audit['N']==2 and audit['actual_omitted_values']==2
    assert result['beliefs']['records']==original['beliefs']['records']
    assert result['beliefs']['history']==original['beliefs']['history'][-3:]
    meta=result['_declared_history_v1']['groups'][0]
    assert meta['first_seen_observed_tick']==0 and meta['verified_change_count']==4
    for old,declared in zip(original['beliefs']['history'][:2],meta['omitted_records'],strict=True):
        assert declared['metadata']=={k:v for k,v in old.items() if k!='value'}
        assert 'value' not in declared['metadata']
    assert all(e['not_model_visible_value']==e['record']['value'] for e in audit['omissions'])
    assert result['native']==original['native'] and result['history']==original['history']
    assert meta['omitted_values_available'] is False and not audit['archived_values_model_available']


@pytest.mark.parametrize('issue',['peer','actor','receipt','concurrent','chain','conflict','confirmation','ownership','foreign_owner','candidate'])
def test_uncertain_or_required_history_is_not_collapsed(issue):
    v=history()
    if issue=='peer':
        for r in v['beliefs']['history']:r['source']='verified_peer_report'
    elif issue=='actor':v['native']['actor']='other'
    elif issue=='receipt':v['beliefs']['history'][0]['received_tick']=9
    elif issue=='concurrent':v['beliefs']['history'][1]['observed_tick']=0
    elif issue=='chain':v['beliefs']['history'][2]['contradicts']='forged'
    elif issue=='conflict':v['beliefs']['records'][0]['conflict']=True
    elif issue=='confirmation':v['beliefs']['records'][0]['confirmation']='unconfirmed_report'
    elif issue=='ownership':
        for i,r in enumerate(v['beliefs']['history']):r['owner']='reader' if i<2 else 'other'
    elif issue=='foreign_owner':
        for r in v['beliefs']['history']:r['owner']='other'
    else:v['eligible_candidates']=[dict(basis_evidence_ids=['reader:0:0'])]
    result,audit=f.version_history(v,Scope('reader','worker',5,'public'))
    assert result==v and audit['actual_omitted_values']==0


def test_short_history_and_same_time_competing_actor_are_preserved():
    v=history(3);result,audit=f.version_history(v,Scope('reader','worker',3,'public'))
    assert result==v and not audit['omissions']
    v=history();other=copy.deepcopy(v['beliefs']['history'][0]);other.update(origin='other',value='conflicting',source='verified_peer_report')
    v['beliefs']['history'].append(other)
    result,audit=f.version_history(v,Scope('reader','worker',5,'public'))
    assert result==v and not audit['omissions']


def test_scope_mismatch_cannot_grant_access():
    with pytest.raises(ValueError):f.version_history(history(),Scope('other','worker',5,'public'))


def test_full_wire_and_system_schema_are_unchanged_and_archives_not_in_prompt():
    request=dict(messages=[dict(role='system',content='unchanged'),dict(role='user',content=text(history()))],
                 options=dict(temperature=0),format={'type':'object'})
    item=dict(request=request,label='public',role='worker',tick=5);before=copy.deepcopy(item)
    variants,audit=f.requests_for(item)
    assert item==before and variants['full']==request
    for r in variants.values():
        assert r['messages'][0]==request['messages'][0] and r['format']==request['format'] and r['options']==request['options']
    assert 'original_archive' not in json.loads(variants['B']['messages'][1]['content'])
    assert audit['history']['actual_omitted_values']==2 and audit['NeedContext'] is False


@pytest.mark.parametrize('a,b,selected',[(86856,80000,'A'),(86857,86856,'B'),(86857,86857,None)])
def test_fixed_gate_threshold_and_A_priority(a,b,selected):
    summary={'worker':{'A':{'input_tokens':a},'B':{'input_tokens':b}}}
    assert f.gates(summary)['selected']==selected
    assert f.gates(summary,provenance=False)['selected'] is None
    assert f.gates(summary,tests=False)['selected'] is None


def test_cli_no_generation_and_no_output_overwrite(tmp_path,monkeypatch):
    import sys
    from backend.app import token_counting as tc
    monkeypatch.setattr(tc,'ROOT',tmp_path);target=tmp_path/'.local/old.json';target.parent.mkdir();target.write_text('preserve')
    monkeypatch.setattr(sys,'argv',['experiment','--baseline','missing','--output',str(target)])
    with pytest.raises(SystemExit):f.main()
    assert target.read_text()=='preserve'


def test_minification_preserves_whitespace_inside_values_and_unicode():
    item=dict(label='public',role='worker',tick=1,request=dict(messages=[
        dict(role='system',content='UNCHANGED'),dict(role='user',content=json.dumps(dict(actor='reader',note='  two  spaces\nالعربية  ',empty='',unknown='unknown'),indent=4,ensure_ascii=False))]))
    variants,_=f.requests_for(item)
    assert json.loads(variants['A1']['messages'][1]['content'])==json.loads(item['request']['messages'][1]['content'])
    assert variants['A1']['messages'][0]==item['request']['messages'][0]


def test_different_key_order_is_not_forced_into_shared_schema():
    original=dict(rows=[dict(first=1,second=2),dict(second=2,first=1)])
    packet,audit=f.tabulate(original)
    assert not audit['table_paths'] and ['rows'] in audit['incompatible_record_lists']
    assert text(packet)==text(original)


@pytest.mark.parametrize('bad',['cohort','request'])
def test_fixed_dataset_failures_happen_before_counter(bad):
    from backend.app import token_counting as tc
    def forbidden(*a,**kw):pytest.fail('Invalid fixed cohort reached tokenizer')
    rows=[dict(label=str(i),role='worker' if i<36 else 'coordinator',request={},original_request_sha256='bad') for i in range(44)]
    if bad=='cohort':rows.pop()
    with pytest.raises(ValueError):f.evaluate(dict(items=rows),forbidden)


def test_complete_mocked_measurement_and_regates_are_reproducible():
    from backend.app import token_counting as tc
    rows=[];full_counts={}
    for role,n in (('worker',36),('coordinator',8)):
        for i in range(n):
            view=history(3) if role=='worker' else dict(role='coordinator',tick=3,workers=['reader'],delivered_reports=[])
            view['public_fixture_sequence']=i
            r=dict(model=tc.MODEL,stream=False,think=False,truncate=False,shift=False,
                options=dict(temperature=0,num_predict=512,num_ctx=24576),format={'type':'object'},
                messages=[dict(role='system',content='Neutral test, mocked counts only.'),dict(role='user',content=text(view))])
            count=(3000 if i<35 else 10808) if role=='worker' else (2700 if i<7 else 2806)
            full_counts[tc.digest(r)]=count
            rows.append(dict(label=role+str(i),role=role,tick=3,source='mocked_only',request=r,
                             original_request_sha256=tc.digest(r),expected_input_tokens=count))
    def counter(requests):return [tc.result(r,full_counts.get(tc.digest(r),len(tc.render(r))),tensors_skipped=True) for r in requests]
    original=copy.deepcopy(rows);a=f.evaluate(dict(items=rows),counter);b=f.evaluate(dict(items=rows),counter)
    assert a==b and rows==original and len(a['rows'])==44
    assert a['summary']['worker']['full']['input_tokens']==115808
    assert a['summary']['coordinator']['full']['input_tokens']==21706
    assert a['model_inference_calls']==0 and a['test_gate_pending'] is True
