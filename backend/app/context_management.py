"""Opt-in diagnostics; the dispatched Full request is never replaced."""
import copy
import hashlib
import json
import os
import warnings
from pathlib import Path

from backend.app.context_accounting import as_record, from_ollama

VERSION = 'context_management_v1'


class ExperimentalContextBlocked(ValueError):
    pass


def text(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'))


def digest(value):
    return hashlib.sha256(text(value).encode()).hexdigest()


def inspect_request(request):
    """Exact bytes and verified equal serialization; never claim semantic redundancy."""
    content=request['messages'][1]['content'];view=json.loads(content)
    sections={key:dict(serialized_value_bytes=len(text(value).encode()),input_tokens=None,
                       token_status='not_available_without_separate_counter') for key,value in view.items()}
    seen={};nodes=0
    def walk(value,path):
        nonlocal nodes
        nodes+=1
        if nodes>10000:return
        if isinstance(value,(dict,list,str)):
            raw=text(value)
            if len(raw.encode())>=128:seen.setdefault(raw,[]).append(path)
        if isinstance(value,dict):
            for key,child in value.items():walk(child,path+'/'+str(key))
        elif isinstance(value,list):
            for i,child in enumerate(value):walk(child,path+'/'+str(i))
    walk(view,'')
    repeated=[dict(sha256=hashlib.sha256(raw.encode()).hexdigest(),serialized_value_bytes=len(raw.encode()),paths=paths)
              for raw,paths in seen.items() if len(paths)>1]
    return dict(version=VERSION,request_sha256=digest(request),executed_request_unchanged=True,
        user_message_bytes=len(content.encode()),sections=sections,duplicate_serializations=repeated[:64],
        duplicate_scan_complete=nodes<=10000 and len(repeated)<=64,
        potential_single_duplicate_value_bytes=max((r['serialized_value_bytes'] for r in repeated),default=0),
        duplicate_savings_are_not_qualified=True,actual_input_tokens_saved=0,
        note='Equal bytes at different paths do not prove safe removal; overlapping groups are not additive.')


async def section_tokens(request,counter):
    """Read-only counter analysis, NOT a generation path. Marginals are non-additive.

    Caller supplies an explicit verified tokenizer; nothing invokes one inline.
    Unsupported shapes/identities fail, rather than relabeling bytes as tokens.
    """
    from backend.app import token_counting as tc
    tc.render(request)
    view=json.loads(request['messages'][1]['content'])
    if type(view) is not dict or len(view)>32:raise ValueError('Section analysis supports at most 32 object fields')
    base=copy.deepcopy(request);base['messages'][0]['content']='';base['messages'][1]['content']=''
    system=copy.deepcopy(base);system['messages'][0]=copy.deepcopy(request['messages'][0])
    variants=[copy.deepcopy(request),base,system]
    for key in view:
        changed=copy.deepcopy(request);changed['messages'][1]['content']=text({k:v for k,v in view.items() if k!=key})
        variants.append(changed)
    counts=await counter(variants)
    if len(counts)!=len(variants):raise ValueError('Incomplete section token counts')
    for r,c in zip(variants,counts,strict=True):
        n=c.get('input_tokens')
        if type(n) is not int or n<0 or any(c.get(k)!=v for k,v in tc.result(r,n).items()) or c.get('tensors_skipped') is not True:
            raise ValueError('Unverified section tokenizer identity')
    whole,template,system_and_template=[c['input_tokens'] for c in counts[:3]]
    return dict(request_sha256=digest(request),whole_input_tokens=whole,template_tokens=template,
        system_tokens=system_and_template-template,user_tokens=whole-system_and_template,
        section_removal_marginals={key:whole-c['input_tokens'] for key,c in zip(view,counts[3:],strict=True)},
        section_marginals_are_non_additive=True,rendered_requests_dispatched=False)


class ContextManager:
    def __init__(self, mode='full', *, shadow_counter=None, shadow_catalog_once=False):
        if mode=='experimental_compact':
            raise ExperimentalContextBlocked('experimental_compact is not qualified for cyber-agent decisions; use the isolated read-only experiments')
        if mode not in ('full','observe','working_shadow'):raise ValueError('Unknown context management mode')
        if type(shadow_catalog_once) is not bool or shadow_catalog_once and mode!='working_shadow':
            raise ValueError('Catalog shadow is boolean and requires working_shadow')
        self.mode=mode
        self.last_error=None
        self.shadow_counter=shadow_counter
        self.shadow_catalog_once=shadow_catalog_once

    @classmethod
    def from_environment(cls):
        mode=os.environ.get('ABSTRACTCYBERSIM_CONTEXT_MODE','full')
        if mode=='working_shadow':
            catalog=os.environ.get('ABSTRACTCYBERSIM_SHADOW_CATALOG_ONCE','0')
            if catalog not in ('0','1'):raise ValueError('Shadow catalog flag must be 0 or 1')
            return cls(mode,shadow_catalog_once=catalog=='1')
        return None if mode=='full' else cls(mode)

    def record(self, record, path, *, tick=None):
        if self.mode=='full':return
        # Optional diagnostics must not mask a qualified provider result/error.
        try:
            item=dict(version=VERSION,mode='observe',treatment='full_context_unchanged',actor=record['actor'],
                role=record['role'],tick=tick,observation=inspect_request(record['request']),
                usage=as_record(from_ollama(record,tick=tick)))
            with Path(path).open('a',encoding='utf-8') as f:f.write(json.dumps(item,ensure_ascii=False)+'\n')
            if self.mode=='working_shadow':
                # Development/source-checkout adapter only. It receives a copy
                # at the existing post-transcript hook, never memory or truth.
                # Default full/observe does not import or run experimental code.
                try:
                    from tests.research.context_experiments.working_context_shadow import capture
                    shadow=capture(copy.deepcopy(record),tick=tick,counter=self.shadow_counter,
                                   namespace=hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest(),
                                   catalog_once=self.shadow_catalog_once)
                except Exception as exc:
                    shadow=dict(version='working_context_shadow_v1',status='BLOCKED',
                        actor=record['actor'],role=record['role'],tick=tick,shadow_dispatched=False,
                        token_comparison=None,blockers=['shadow_adapter_unavailable',type(exc).__name__])
                with Path(path).with_name('working-shadow.jsonl').open('a',encoding='utf-8') as f:
                    f.write(json.dumps(shadow,ensure_ascii=False)+'\n')
        except Exception as exc:
            self.last_error=type(exc).__name__
            try:
                warnings.warn('Context diagnostics unavailable: '+self.last_error,RuntimeWarning)
            except RuntimeWarning:
                pass  # warnings-as-errors must not change the provider result.
