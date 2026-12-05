"""Public neutral data, mock HTTP/clocks. No model, native episode or private files."""
import asyncio
import copy
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import httpx
import pytest

from backend.app import token_counting as tc
from tests.research.context_experiments import local_qwen_compatibility as w
from tests.research.context_experiments import neutral_4k_compatibility as shared
from tests.research.context_experiments.context_archive import restore,text,Scope


def counter(requests):
    return [tc.result(r,3965 if r['messages'][0]['content']!=w.INSTRUCTION else
        1200 if json.loads(r['messages'][1]['content'])['encoding']=='full' else 800,tensors_skipped=True) for r in requests]


def plan(mode='compare'):return w.prepare(counter,mode)


def answer():
    case,_,_=w.fixture();r=case['records'][2]
    return dict(type='FinalAnswer',status='supported',answer=r['condition'],citations=[r['id']],
        sources={r['id']:r['source']},observation_ticks={r['id']:r['observed_tick']},
        receipt_ticks={r['id']:r['received_tick']},stale=False)


def process_row(pid,parent=1,command='python local_qwen_compatibility',*,executable=None,created=None):
    return dict(ProcessId=pid,ParentProcessId=parent,Name='python.exe',
        ExecutablePath=executable or sys._base_executable,CommandLine=command,
        CreatedUtc=created or '2026-12-05T12:00:01.0000000Z')


def test_fixture_reuses_real_memory_materialization_without_padding_or_loss():
    c,v,scope=w.fixture();original=copy.deepcopy(v)
    assert [r['id'] for r in c['records']]==['entry_v13','entry_k72','entry_f61']
    assert all(r['source']=='reader_a' and r['observed_tick']==r['received_tick'] for r in c['records'])
    full=w.presentation(v,scope);archive=w.presentation(v,scope,'interned_v1')
    assert full==original==v and text(restore(archive,scope))==text(v)
    assert len(archive['references'])==6
    assert all(p[0] in ('beliefs',) for p,_ in archive['references'])
    assert len(text(archive).encode())<len(text(full).encode())
    assert archive['scope']['actor']=='reader_a' and archive['scope']['tick']==3
    assert restore(archive,scope)['native']['sessions']==v['native']['sessions']==[]


def test_windows_checkout_line_endings_do_not_change_model_input(monkeypatch,tmp_path):
    expected=w.request()
    copy_path=tmp_path/'fixture.json'
    copy_path.write_bytes(w.FIXTURE.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
    monkeypatch.setattr(w,'FIXTURE',copy_path)
    assert w.request()==expected


@pytest.mark.parametrize('change',['actor','future','hidden','foreign_session','undelivered','relay'])
def test_unsupported_or_unauthorized_projection_rejects_without_authorizing_sections(change):
    _,v,s=w.fixture()
    if change=='actor':s=Scope('reader_b','worker',3,'neutral-local-smoke')
    elif change=='future':v['beliefs']['records'][0]['received_tick']=99
    elif change=='hidden':v['world_truth']={'unknown':'must not appear'}
    elif change=='foreign_session':v['native']['foreign_sessions']=[{'id':8}]
    elif change=='undelivered':v['inbox']=[dict(recipient='reader_a',status='pending',created_tick=1,due_tick=2)]
    else:
        v['research_evidence']=[dict(source='verified_peer_report',origin='reader_b',evidence_id='reader_b:0:0',observed_tick=0,received_tick=1)]
    with pytest.raises(ValueError):w.presentation(v,s,'interned_v1')


def test_common_instruction_schema_no_answer_hint_and_neutral_validation():
    full=w.request();intern=w.request('interned_v1');case,_,_=w.fixture()
    assert full['messages'][0]==intern['messages'][0] and full['format']==intern['format']
    assert full['format']['properties']['type']=={'const':'FinalAnswer'}
    assert 'NeedContext' not in json.dumps(full['format'])
    assert 'entry_f61' not in w.INSTRUCTION and case['rubric']['expected']['answer'] not in w.INSTRUCTION
    assert full['options']==intern['options']==dict(temperature=0,num_predict=512,num_ctx=4096)
    assert full['truncate'] is intern['shift'] is False
    assert 'rubric' not in full['messages'][1]['content']
    assert w.validate_final(answer())['task_answer_correct']
    wrong=answer();wrong['receipt_ticks']['entry_f61']=3
    assert not w.validate_final(wrong)['task_answer_correct']


@pytest.mark.parametrize('change',['count','request','source','scope','limits','overflow'])
def test_plan_identity_capacity_limits_and_source_fail_closed(change):
    p=plan()
    if change=='count':p['calls'][0]['count']['input_tokens']=3000
    elif change=='request':p['calls'][1]['request']['shift']=True
    elif change=='source':p['source_sha256']['unreviewed.py']='x'
    elif change=='scope':p['calls'][0]['count']['dll_sha256']='changed'
    elif change=='limits':p['limits']['accounted_tokens']=6145
    else:p['local_overflow']=copy.deepcopy(p['calls'][0])
    with pytest.raises((ValueError,tc.TokenCountingError)):w.validate_plan(p)


def test_plans_are_reproducible_full_is_default_and_overflow_is_real_fixture():
    assert plan()==plan() and len(plan('full')['calls'])==1
    assert plan()['calls'][0]['representation']=='full'
    assert plan()['calls'][1]['representation']=='interned_v1'
    assert plan()['local_overflow']['count']['required_tokens']>4096
    assert 'annotations' not in json.loads(w.overflow_request()['messages'][1]['content'])
    assert plan()['information_omitted']==0


@pytest.mark.parametrize('missing',['authorization','hash','exclusive'])
def test_no_authorization_never_enters_preflight_or_counts(monkeypatch,missing):
    p=plan();kwargs=dict(authorization=True,approved_sha256=tc.digest(p),exclusive_confirmed=True)
    kwargs[{'authorization':'authorization','hash':'approved_sha256','exclusive':'exclusive_confirmed'}[missing]]=False
    monkeypatch.setattr(w,'preflight',lambda:pytest.fail('Unauthorized execution entered preflight'))
    with pytest.raises(PermissionError):asyncio.run(w.execute_reviewed(p,**kwargs))


@pytest.mark.parametrize('behavior',['success','wrong_answer','source_error','timeout','cancel','unknown_usage',
    'context','truncation','thinking','http_error','count_drift','preflight','overreported'])
def test_shared_4k_execution_mocked_usage_validation_no_retry_and_cleanup(monkeypatch,tmp_path,behavior):
    p=plan();posted=[];closed=[]
    monkeypatch.setattr(w,'OUTPUT_ROOT',tmp_path/'evidence')
    def preflight():
        if behavior=='preflight':raise RuntimeError('mock resource failure')
        return {'available_ram_gib':6,'free_disk_gib':10,'resident_models_before':[]}
    monkeypatch.setattr(w,'preflight',preflight)
    async def fresh(requests):
        rows=w.validated_development_counts(requests,counter([w.dev.reference_request(r) for r in requests]))
        if behavior=='count_drift':rows[0]['input_tokens']+=1
        return rows
    monkeypatch.setattr(w.dev,'count_requests',fresh)
    original=httpx.AsyncClient
    async def respond(request):
        if request.method=='GET':
            return httpx.Response(200,json={'models':[dict(name=tc.MODEL,digest=tc.MODEL_DIGEST,
                context_length=8192 if behavior=='context' else 4096)]})
        posted.append(json.loads(request.content))
        if behavior=='timeout':raise httpx.ReadTimeout('mock only')
        if behavior=='cancel':await asyncio.sleep(1)
        if behavior=='http_error':return httpx.Response(400,json={'error':'context limit exceeded'})
        final=answer()
        if behavior=='wrong_answer':final['answer']='not the recorded condition'
        if behavior=='source_error':final['sources']={}
        predicted=p['calls'][len(posted)-1]['count']['input_tokens']
        data=dict(model=tc.MODEL,done=True,done_reason='stop',prompt_eval_count=predicted,eval_count=60,
            message=dict(content=json.dumps(final),thinking='SECRET THINKING NEVER SAVED' if behavior=='thinking' else ''))
        if behavior=='unknown_usage':data.pop('eval_count')
        if behavior=='truncation':data['prompt_eval_count']-=1
        if behavior=='overreported':data['eval_count']=513
        return httpx.Response(200,json=data)
    class Client(original):
        async def __aexit__(self,*args):closed.append(True);return await super().__aexit__(*args)
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:Client(transport=httpx.MockTransport(respond),**kwargs))
    async def run():
        task=asyncio.create_task(w.execute_reviewed(p,authorization=True,approved_sha256=tc.digest(p),exclusive_confirmed=True,_mocked=True))
        if behavior=='cancel':
            while not posted:await asyncio.sleep(.001)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):await task
            return json.loads(next((tmp_path/'evidence').glob('*/result.json')).read_text())
        return await asyncio.wait_for(task,5)
    result=asyncio.run(run())
    assert len(posted)==result['provider_calls']<=2
    assert not (tmp_path/'evidence/active.lock').exists()
    assert result['execution_mode']=='mocked'
    assert 'SECRET THINKING NEVER SAVED' not in json.dumps(result)
    if behavior not in ('count_drift','preflight'):assert closed
    if behavior=='success':
        assert result['classification']=='MOCK_CONTROL_FLOW_CONFIRMED_NOT_LIVE'
        assert result['actual_total_tokens']==2120 and result['usage']['model_calls']==2
        assert result['usage']['retrieval_rounds']==0 and result['information_omitted']==0
        assert all(r['validation']['task_answer_correct'] for r in result['calls'])
        assert result['owned_lock_released'] is True
    else:
        assert result['classification'] in ('INCONCLUSIVE','CANCELLED')
        assert len(posted)==(0 if behavior in ('count_drift','preflight') else 1)
        if behavior in ('timeout','cancel','unknown_usage','http_error','overreported'):
            assert result['unknown_reserved_tokens']==1712 and result['actual_total_tokens'] is None


def test_existing_lock_or_persistence_error_cannot_orphan_owned_lock(tmp_path):
    lock=tmp_path/'active.lock';lock.write_text('another run')
    with pytest.raises(FileExistsError):
        with w.owned_lock(lock):pass
    assert lock.read_text()=='another run'
    lock.unlink()
    with pytest.raises(OSError):
        with w.owned_lock(lock):raise OSError('mock persistence failure')
    assert not lock.exists()


@pytest.mark.parametrize('behavior',['normal','resources','process','unknown_process','resident_model','connection','bad_connections'])
def test_read_only_preflight_uses_existing_gates_and_never_stops_apps(monkeypatch,behavior):
    def resources():
        if behavior=='resources':raise RuntimeError('RAM below threshold')
        return {'available_ram_gib':6,'free_disk_gib':10}
    monkeypatch.setattr(w.bench,'runtime_preflight',resources)
    monkeypatch.setattr(tc,'verify_assets',lambda:('verified.dll','verified.gguf'))
    rows=[process_row(os.getpid(),command='this tool')]
    if behavior=='process':rows.append(process_row(9876,command='python run_swarm_llm_pilot.py --execute'))
    if behavior=='unknown_process':rows.append(process_row(9876,command=None))
    replies='invalid' if behavior=='bad_connections' else json.dumps([{'OwningProcess':9876}] if behavior=='connection' else [])
    module=SimpleNamespace(powershell_executable=lambda:'pwsh.exe',
        read_command=lambda cmd:json.dumps(rows) if 'Win32_Process' in cmd[-1] else replies)
    monkeypatch.setitem(sys.modules,'tools.run_swarm_llm_pilot',module)
    original=httpx.Client
    def respond(request):
        assert request.method=='GET' and request.url.path=='/api/ps'
        return httpx.Response(200,json={'models':[{'name':tc.MODEL}] if behavior=='resident_model' else []})
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(respond),**kwargs))
    if behavior=='normal':assert w.preflight()['known_competing_processes']==[]
    else:
        with pytest.raises((RuntimeError,ValueError)):w.preflight()


@pytest.mark.parametrize('behavior',['launcher','same_command_other_process','changed_launcher','reused_pid',
    'vanished','new_competitor','current_changed','unrelated_parent','competing_sibling'])
def test_process_identity_recheck_only_exempts_verified_direct_launcher(monkeypatch,behavior):
    me=process_row(100,parent=200)
    launcher=process_row(200,executable=sys.executable,created='2026-12-05T12:00:00.0000000Z')
    first=[me,launcher];second=copy.deepcopy(first)
    monkeypatch.setattr(w.os,'getpid',lambda:100)
    monkeypatch.setattr(w.os,'getppid',lambda:200)
    if behavior=='same_command_other_process':second.append(process_row(300))
    elif behavior=='changed_launcher':second[1]['CreatedUtc']='2026-12-05T12:00:00.5000000Z'
    elif behavior=='reused_pid':
        first.append(process_row(300,command='python unrelated.py'))
        second.append(process_row(300,created='2026-12-05T12:00:02.0000000Z'))
    elif behavior=='vanished':first.append(process_row(300))
    elif behavior=='new_competitor':second.append(process_row(300))
    elif behavior=='current_changed':second[0]['CreatedUtc']='2026-12-05T12:00:02.0000000Z'
    elif behavior=='unrelated_parent':
        first[1]['ExecutablePath']=second[1]['ExecutablePath']=str(Path(sys.executable).with_name('python-other.exe'))
    elif behavior=='competing_sibling':second.append(process_row(300,parent=200))
    snapshots=iter([first,second]);monkeypatch.setattr(w,'process_snapshot',lambda:next(snapshots))
    if behavior in ('launcher','vanished'):
        report=w.check_process_safety()
        assert report['owned_launcher_pids']==[200] and report['competing_pids']==[]
        assert report['disappeared_pids']==([300] if behavior=='vanished' else [])
        assert 'CommandLine' not in json.dumps(report)
    else:
        with pytest.raises(w.ProcessSafetyError) as caught:w.check_process_safety()
        report=caught.value.process_check
        if behavior=='reused_pid':assert report['changed_or_reused_pids']==[300] and report['competing_pids']==[300]
        if behavior=='changed_launcher':assert report['owned_launcher_pids']==[] and report['competing_pids']==[200]


@pytest.mark.parametrize('behavior',['empty','valid','failure','malformed','nonarray','unknown_command',
    'unknown_creation','unknown_path','duplicate','bad_time','bad_pid'])
def test_process_snapshot_fails_closed_on_unknown_identity_or_query_error(monkeypatch,behavior):
    rows=[process_row(100)]
    if behavior=='empty':rows=[]
    if behavior=='unknown_command':rows[0]['CommandLine']=None
    if behavior=='unknown_creation':rows[0]['CreatedUtc']=None
    if behavior=='unknown_path':rows[0]['ExecutablePath']=None
    if behavior=='duplicate':rows*=2
    if behavior=='bad_time':rows[0]['CreatedUtc']='unknown'
    if behavior=='bad_pid':rows[0]['ProcessId']=True
    def read(args):
        assert isinstance(args,list) and args[0]=='verified-pwsh.exe'
        assert 'CreationDate' in args[-1] and '-ErrorAction Stop' in args[-1]
        assert 'Stop-Process' not in args[-1]
        if behavior=='failure':raise OSError('mock process query failed')
        if behavior=='malformed':return 'invalid'
        return json.dumps({} if behavior=='nonarray' else rows)
    monkeypatch.setitem(sys.modules,'tools.run_swarm_llm_pilot',SimpleNamespace(
        powershell_executable=lambda:'verified-pwsh.exe',read_command=read))
    if behavior in ('empty','valid'):assert w.process_snapshot()==rows
    else:
        with pytest.raises(RuntimeError,match='exclusivity is unverified'):w.process_snapshot()


def test_process_failure_saves_identity_receipt_without_any_generation(monkeypatch,tmp_path):
    p=plan();report={'version':'neutral_process_identity_v1','competing_pids':[9876]}
    monkeypatch.setattr(w,'OUTPUT_ROOT',tmp_path/'evidence')
    def fail():raise w.ProcessSafetyError('confirmed competing process',report)
    monkeypatch.setattr(w,'preflight',fail)
    monkeypatch.setattr(w.harness,'execute',lambda *a,**k:pytest.fail('Blocked preflight dispatched inference'))
    result=asyncio.run(w.execute_reviewed(p,authorization=True,approved_sha256=tc.digest(p),exclusive_confirmed=True,_mocked=True))
    assert result['provider_calls']==0 and result['process_check']==report
    assert result['owned_lock_released'] is True
    saved=json.loads(next((tmp_path/'evidence').glob('*/result.json')).read_text())
    assert saved['process_check']==report and saved['provider_calls']==0


def test_cli_default_preview_and_invalid_live_flags_do_not_count_or_dispatch(monkeypatch,capsys):
    monkeypatch.setattr(w,'prepare',lambda *a,**k:pytest.fail('Preview counted assets'))
    monkeypatch.setattr(w,'execute_reviewed',lambda *a,**k:pytest.fail('Invalid authorization executed'))
    monkeypatch.setattr('sys.argv',['smoke'])
    w.main();result=json.loads(capsys.readouterr().out)
    assert result['representation']=='full' and not result['live_authorized']
    for args in (['--execute'],['--authorize-local-qwen'],['--execute','--authorize-local-qwen'],
                 ['--prepare-offline','--mode','unknown']):
        monkeypatch.setattr('sys.argv',['smoke',*args])
        with pytest.raises(SystemExit):w.main()
