"""Conservative, shared cost guard for this research session.

Tracks gross published token prices, without cache discounts. The $5 starting
allowance is a conservative aggregate for earlier work in this conversation;
it is not a statement of the account's actual prior balance. On 2026-11-27 the
user explicitly set both the overall limit and protective ceiling to $50.00.
Unobserved usage outside this ledger is not included. No keys,
inputs, responses or account data are written to the ledger.
"""
from __future__ import annotations

import fcntl
import json
import os
import time
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parent
STATE=ROOT/'budget_state.json'
LOCK=ROOT/'budget.lock'
RATES={'gpt-4.1-mini':(0.40,1.60),'gpt-4o-mini':(0.15,0.60),'gpt-4.1':(2.00,8.00),'text-embedding-3-small':(0.02,0.0)}
CEILING=50.00

class BudgetStop(BaseException):
    """Hard stop which FinBot's generic Exception handlers cannot swallow."""

def update(callback):
    with LOCK.open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            if STATE.exists(): data=json.loads(STATE.read_text())
            else: data={'assumed_previous_usd':5.0,'confirmed_gross_usd':0.0,'uncertain_reserve_usd':0.0,'active':{},'events':[],'user_cap_usd':50.0,'soft_ceiling_usd':CEILING}
            result=callback(data)
            temp=ROOT/('budget-state-'+str(os.getpid())+'.tmp')
            temp.write_text(json.dumps(data,ensure_ascii=False,indent=2))
            os.replace(temp,STATE)
            return result
        finally: fcntl.flock(lock,fcntl.LOCK_UN)

def reserve(model,kwargs):
    if model not in RATES: raise BudgetStop('Unknown model price; stopping before request')
    inp,out=RATES[model]
    # One token cannot contain fewer than one encoded UTF-8 byte for normal text.
    # Add framing margin because exact server tokenisation is not locally available.
    serialized=json.dumps({k:v for k,v in kwargs.items() if k not in ('timeout','api_key')},ensure_ascii=False,default=str)
    bound_tokens=int(len(serialized.encode('utf-8'))*1.25)+3000
    output_limit=int(kwargs.get('max_output_tokens',kwargs.get('max_tokens',5000)) or 5000)
    estimate=(bound_tokens*inp+output_limit*out)/1_000_000
    rid=uuid.uuid4().hex
    def add(d):
        projected=d['assumed_previous_usd']+d['confirmed_gross_usd']+d['uncertain_reserve_usd']+sum(d['active'].values())+estimate
        if projected>CEILING: raise BudgetStop(f'Budget stop before request: projected ${projected:.2f}')
        d['active'][rid]=estimate
        d['events'].append({'event':'reserved','id':rid,'model':model,'max_estimate_usd':round(estimate,6),'time':time.time()})
    update(add)
    return rid

def complete(rid,model,usage):
    inp=getattr(usage,'input_tokens',None)
    if inp is None: inp=getattr(usage,'prompt_tokens',0)
    out=getattr(usage,'output_tokens',None)
    if out is None: out=getattr(usage,'completion_tokens',0)
    a,b=RATES[model]; cost=(int(inp or 0)*a+int(out or 0)*b)/1_000_000
    def apply(d):
        reserved=d['active'].pop(rid,0.0)
        if usage is None:
            d['uncertain_reserve_usd']+=reserved
        else:
            d['confirmed_gross_usd']+=cost
        d['events'].append({'event':'completed','id':rid,'model':model,'input_tokens':inp,'output_tokens':out,'gross_cost_usd':round(cost,8),'time':time.time()})
    update(apply)

def uncertain(rid,model,exc):
    def apply(d):
        reserved=d['active'].pop(rid,0.0)
        d['uncertain_reserve_usd']+=reserved
        d['events'].append({'event':'uncertain','id':rid,'model':model,'reserved_usd':round(reserved,6),'error_type':type(exc).__name__,'time':time.time()})
    update(apply)

def sync_call(fn,model,**kwargs):
    rid=reserve(model,kwargs)
    try:
        response=fn(model=model,**kwargs)
    except BaseException as exc:
        uncertain(rid,model,exc);raise
    complete(rid,model,getattr(response,'usage',None));return response

async def async_call(fn,model,**kwargs):
    rid=reserve(model,kwargs)
    try:
        response=await fn(model=model,**kwargs)
    except BaseException as exc:
        uncertain(rid,model,exc);raise
    complete(rid,model,getattr(response,'usage',None));return response
