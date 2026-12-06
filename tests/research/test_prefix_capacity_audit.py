"""Public mocked prefix/ABI-tap/capacity checks. No model assets or HTTP."""
import copy
import json

import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import prefix_capacity_audit as p
from tests.research.test_working_context_shadow import record


def test_tap_preserves_native_signature_and_captures_only_filled_buffers():
    class Fake:
        def __call__(self,*args):
            if args[3] is None:return -2
            args[3][0]=11;args[3][1]=29;return 2
    fn=Fake();captured=[];tap=p.TokenizeTap(fn,captured)
    tap.argtypes=['audited'];tap.restype='audited-return'
    assert fn.argtypes==['audited'] and fn.restype=='audited-return'
    assert tap(None,b'raw',3,None,0,True,True)==-2 and not captured
    output=[0,0];assert tap(None,b'raw',3,output,2,True,True)==2
    assert captured==[[11,29]]


def item(seq,*,actor='Red_0',episode='run',schema=False):
    request=record()['request'];view=json.loads(request['messages'][1]['content'])
    view['actor']=actor;view['native']['actor']=actor
    request['messages'][1]['content']=json.dumps(view,ensure_ascii=False,separators=(',',':'))
    if schema:request['format']['description']='Different grammar identity'
    return dict(label=f'public/{episode}/frame-{seq}-{actor}',role='worker',source='mocked_reconstructed_frame',
                request=request,expected_input_tokens=4)


def tokenize(requests):
    return dict(counts=[tc.result(r,4,tensors_skipped=True) for r in requests],
                tokens=[[1,2,3,10+i] for i in range(len(requests))])


def test_exact_prefix_statistics_are_not_reported_as_actual_cached_usage():
    items=[item(0),item(1),item(2)];before=copy.deepcopy(items)
    result=p.prefix_report(items,tokenizer=tokenize)
    assert items==before and result['summary']['worker']['eligible_pairs']==2
    assert result['summary']['worker']['weighted_percent']==75
    assert all(r['first_nonshared_token_position_1_based']==4 for r in result['pairs'])
    assert result['actual_cache_hits'] is None and not result['prompt_token_consumption_reduced']
    assert not result['token_ids_persisted'] and result['latency_savings'] is None


@pytest.mark.parametrize('difference',['actor','episode','schema'])
def test_no_assumed_reuse_across_actors_episodes_or_grammar(difference):
    kwargs={'actor':'Red_1'} if difference=='actor' else {'episode':'other'} if difference=='episode' else {'schema':True}
    result=p.prefix_report([item(0),item(1,**kwargs)],tokenizer=tokenize)
    assert not result['pairs']


def test_ambiguous_order_and_wrong_token_identity_fail_closed():
    with pytest.raises(ValueError):p.prefix_report([item(0),item(0)],tokenizer=tokenize)
    def wrong(requests):
        data=tokenize(requests);data['tokens'][0].append(1);return data
    with pytest.raises(ValueError):p.prefix_report([item(0)],tokenizer=wrong)
    def bad_id(requests):
        data=tokenize(requests);data['tokens'][0][0]=True;return data
    with pytest.raises(ValueError):p.prefix_report([item(0)],tokenizer=bad_id)


def test_text_section_attribution_is_separate_and_does_not_expose_values():
    left=record('coordinator')['request'];right=copy.deepcopy(left)
    view=json.loads(right['messages'][1]['content']);view['tick']+=1
    right['messages'][1]['content']=json.dumps(view,ensure_ascii=False,separators=(',',':'))
    r=p.first_text_change(left,right)
    assert r['root_field']=='tick' and r['catalog_after_change']
    assert 'UNKNOWN' in r['attribution']


@pytest.mark.parametrize('capacity,passes',[(4096,False),(8192,False),(10240,True),(12288,True),(24576,True)])
def test_observed_peak_capacity_and_reservations_are_not_runtime_qualification(capacity,passes):
    r=p.capacity(7457,capacity)
    assert r['required_tokens']==8993 and r['status'].startswith('PASS') is passes
    assert r['live_readiness']=='NOT_CHECKED' and r['configured_request_changed'] is False
    assert r['capacity_profile']=='candidate_arithmetic_only_unqualified' if capacity!=24576 else r['capacity_profile']=='existing_pinned_24576'


def test_unsupported_shape_cannot_launch_token_helper(monkeypatch):
    def forbidden(*a,**kw):pytest.fail('Unsupported tokenizer shape launched a subprocess')
    monkeypatch.setattr(p.subprocess,'run',forbidden)
    request=record()['request'];request['options']['num_ctx']=12288
    with pytest.raises(tc.TokenCountingError):p.native_token_ids([request])


def test_cli_preview_and_request_failure_are_explicit(monkeypatch,tmp_path,capsys):
    import sys
    monkeypatch.setattr(sys,'argv',['audit']);p.main()
    assert json.loads(capsys.readouterr().out)['generation_requests']==0
    monkeypatch.setattr(sys,'argv',['audit','--request-file',str(tmp_path/'missing.json')]);p.main()
    assert json.loads(capsys.readouterr().out)['status']=='BLOCKED'


def test_child_module_identity_is_stable_when_parent_is_main(monkeypatch):
    from types import SimpleNamespace
    request=record()['request'];calls=[]
    def run(argv,**kw):
        calls.append(argv)
        return SimpleNamespace(stdout=json.dumps(dict(counts=[tc.result(request,2,tensors_skipped=True)],tokens=[[1,2]])).encode())
    monkeypatch.setattr(p,'__name__','__main__');monkeypatch.setattr(p.subprocess,'run',run)
    assert p.native_token_ids([request])['tokens']==[[1,2]]
    assert calls[0][3]==p.MODULE and '__main__' not in calls[0]


def test_supplied_count_capacity_cli_is_explicitly_arithmetic_only(monkeypatch,capsys):
    import sys
    monkeypatch.setattr(sys,'argv',['audit','--input-tokens','7457','--capacity','12288'])
    p.main();result=json.loads(capsys.readouterr().out)
    assert result['required_tokens']==8993 and result['status']=='PASS_CALCULATED_ONLY'
    assert result['token_count_origin']=='supplied_not_recounted'
