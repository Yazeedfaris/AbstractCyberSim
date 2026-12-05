"""Bounded neutral growth sizing only; mock tokens are never model measurements."""
import copy
import json

import httpx
import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import efficiency as e
from tests.research.context_experiments.context_archive import Scope,pack,restore,text


def counter(requests):return [dict(tc.result(r,len(tc.render(r))),tensors_skipped=True) for r in requests]


def note(identity='a',subject='pump',tick=0,condition='open',source='reader_a'):
    return dict(id=identity,subject=subject,observed_tick=tick,received_tick=tick+1,condition=condition,source=source)


def test_growth_labels_do_not_confuse_updates_sources_and_simultaneous_conflicts():
    a=note();later=note('b',tick=1,condition='closed',source='technician')
    assert e.record_growth_classes([a,later])==dict(a='new_information',b='updated_information')
    peer=note('c',source='technician')
    assert e.record_growth_classes([a,peer])==dict(a='new_information',c='new_information')
    conflict=note('d',condition='closed')
    assert e.record_growth_classes([a,conflict])==dict(a='conflicting_information',d='conflicting_information')
    other=note('e',subject='door',condition='closed')
    assert e.record_growth_classes([a,other])==dict(a='new_information',e='new_information')
    stale=dict(a,stale=True,age=30)
    assert e.record_growth_classes([stale],[a])==dict(a='historical_information')
    with pytest.raises(ValueError):e.record_growth_classes([a,copy.deepcopy(a)])
    with pytest.raises(ValueError):e.record_growth_classes([dict(a,source='different-observer')],[a])


def test_existing_requests_and_archives_remain_exact_and_categories_account_for_all_leaves():
    previous={}
    for item in e.scaling_inputs():
        before=copy.deepcopy(item);cohort=item['level']==4
        variants,leaves,classes,records=e.growth_variants(item,previous.get(cohort,()))
        previous[cohort]=records
        assert item==before and variants[-1]==item['requests'][0]
        assert len(variants)==7 and len({tuple(l['path']) for l in leaves})==len(leaves)
        assert all(l['category'] in e.GROWTH_CATEGORIES for l in leaves)
        scope=Scope('reader_a','worker',item['tick'],'neutral-local-smoke')
        assert text(restore(item['archive'],scope))==text(item['view'])
        assert set(classes)==set(item['record_ids'])
        if not cohort:
            assert any(l['category']=='exact_duplicate_information' for l in leaves)
            assert all('source' in r and 'origin' in r and 'observed_tick' in r and 'received_tick' in r
                       for r in item['view']['beliefs']['records'])
        else:assert not item['archive']['references']


def rewrite_item(item):
    item['archive']=pack(item['view'],Scope('reader_a','worker',item['tick'],'neutral-local-smoke'))
    for request,payload in zip(item['requests'],(item['view'],item['archive']),strict=True):
        packet=json.loads(request['messages'][1]['content']);packet['payload']=payload
        request['messages'][1]['content']=text(packet)


@pytest.mark.parametrize('defect',['scope','view','request','unverified_private','foreign_ledger','undelivered_ledger'])
def test_scope_integrity_and_actual_authorization_filter_are_mandatory(defect):
    rows=e.scaling_inputs();item=copy.deepcopy(rows[3] if 'ledger' in defect else rows[0])
    if defect=='scope':item['tick']+=1
    elif defect=='view':item['view']['actor']='other'
    elif defect=='request':item['requests'][0]['messages'][1]['content']='{}'
    elif defect=='unverified_private':
        item['view']['hidden_world_truth']={'unowned':'must not become visible'};rewrite_item(item)
    else:
        r=item['view']['ledger']['records'][0]
        if defect=='foreign_ledger':r['recipient']='reader_b'
        else:r['received_tick']=item['tick']+1
        rewrite_item(item)
    with pytest.raises((ValueError,KeyError)):e.growth_variants(item)


def test_report_reproduces_complete_costs_rejects_cost_increases_and_never_infers_quality(monkeypatch):
    def denied(*args,**kwargs):pytest.fail('Growth audit attempted HTTP')
    monkeypatch.setattr(httpx,'Client',denied);monkeypatch.setattr(httpx,'AsyncClient',denied)
    report=e.growth_report(counter)
    assert report==e.growth_report(counter)
    assert report['live_calls']==0 and not report['production_changes'] and not report['quality_qualified']
    assert not report['analysis_masks_dispatchable'] and report['attribution_is_order_dependent']
    for row in report['rows']:
        assert row['base_structure_and_envelope_tokens']+sum(row['ordered_value_token_deltas'].values())==row['full_input_tokens']
        assert row['information_omitted']==0 and row['reconstructible']
        assert row['output_tokens'] is row['latency_seconds'] is row['correctness'] is None
        if row['cohort']=='ledger':
            assert row['neutral_candidate']=='full' and row['input_tokens_saved']<0
        else:assert row['neutral_candidate']=='interned_v1' and row['input_tokens_saved']>0
    for key,group in report['cohorts'].items():
        rows=[r for r in report['rows'] if r['cohort']==key]
        assert group['full_aggregate_input']==sum(r['full_input_tokens'] for r in rows)
        assert group['full_peak_input']==max(r['full_input_tokens'] for r in rows)
        assert group['actual_model_requests']==0


@pytest.mark.parametrize('defect',['incomplete','identity'])
def test_unverified_token_counts_cannot_be_reported_as_measurements(defect):
    def bad(requests):
        rows=counter(requests)
        if defect=='incomplete':return rows[:-1]
        rows[0]['gguf_sha256']='wrong';return rows
    with pytest.raises(tc.TokenCountingError):e.growth_report(bad)


def test_team_smoke_needs_no_private_evidence(monkeypatch):
    from pathlib import Path
    read_text=Path.read_text;read_bytes=Path.read_bytes
    def plain_text(path,*args,**kwargs):
        if '.local' in path.parts:pytest.fail('Public growth smoke read historical private evidence')
        return read_text(path,*args,**kwargs)
    def plain_bytes(path,*args,**kwargs):
        if '.local' in path.parts:pytest.fail('Public growth smoke read historical private evidence')
        return read_bytes(path,*args,**kwargs)
    monkeypatch.setattr(Path,'read_text',plain_text);monkeypatch.setattr(Path,'read_bytes',plain_bytes)
    assert len(e.growth_report(counter)['rows'])==7


def test_cli_is_opt_in_single_analysis_and_does_not_overwrite_evidence(tmp_path,monkeypatch,capsys):
    from tests.research.context_experiments import offline_vocab
    monkeypatch.setattr(tc,'ROOT',tmp_path)
    # Source hashing at the end reads the actual implementation, not historical files.
    monkeypatch.setattr(offline_vocab,'count',counter)
    output=tmp_path/'.local/new.json'
    monkeypatch.setattr('sys.argv',['efficiency','--public-growth-audit','--output',str(output)])
    e.main();assert json.loads(capsys.readouterr().out)['live_calls']==0
    assert json.loads(output.read_text())['version']==e.GROWTH_VERSION
    with pytest.raises(ValueError):e.main()
    monkeypatch.setattr('sys.argv',['efficiency','--public-growth-audit','--public-scaling','--output',str(tmp_path/'.local/other.json')])
    with pytest.raises(SystemExit):e.main()
