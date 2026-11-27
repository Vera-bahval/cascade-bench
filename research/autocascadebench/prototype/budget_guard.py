"""Conservative per-batch cap plus shared $30 conversation ledger."""
from __future__ import annotations
import fcntl,json,os,sys,time,uuid
from pathlib import Path
sys.path.insert(0,'/Users/abikineev/Desktop/work/tmp/cascade_sixhour_20261112')
import budget as shared
shared.RATES['gpt-4o']=(2.50,10.00)
BudgetStop=shared.BudgetStop

def edit(batch:Path,fn):
 with (batch/'budget.lock').open('a+') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  path=batch/'budget.json'; d=json.loads(path.read_text()) if path.exists() else {'cap':0.75,'confirmed':0.0,'uncertain':0.0,'active':{},'events':[]}
  result=fn(d);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(d,indent=2));os.replace(tmp,path);return result

def reserve(batch,phase,model,kwargs):
 if (phase,model) not in {('generation','gpt-4o'),('generation','gpt-4.1'),('critic','gpt-4o-mini'),('critic','gpt-4.1'),('embedding','text-embedding-3-small'),('run','gpt-4.1-mini')}:raise BudgetStop('Unapproved model or phase')
 a,b=shared.RATES[model];payload=json.dumps(kwargs,ensure_ascii=False,default=str)
 amount=(int(len(payload.encode())*1.25)+3000)*a/1e6+int(kwargs.get('max_output_tokens',kwargs.get('max_tokens',5000)) or 5000)*b/1e6
 token=uuid.uuid4().hex
 def f(d):
  if d['confirmed']+d['uncertain']+sum(d['active'].values())+amount>d['cap']:raise BudgetStop('Local batch cap reached')
  d['active'][token]=amount;d['events'].append({'type':'reserve','phase':phase,'model':model,'amount':amount,'time':time.time()})
 edit(batch,f);return token

def finish(batch,token,phase,model,response=None):
 def f(d):
  reserved=d['active'].pop(token,0.0);usage=getattr(response,'usage',None)
  if usage is None:
   d['uncertain']+=reserved;d['events'].append({'type':'uncertain','phase':phase,'model':model,'amount':reserved});return
  inp=getattr(usage,'input_tokens',None);inp=getattr(usage,'prompt_tokens',0) if inp is None else inp
  out=getattr(usage,'output_tokens',None);out=getattr(usage,'completion_tokens',0) if out is None else out
  a,b=shared.RATES[model];cost=(int(inp or 0)*a+int(out or 0)*b)/1e6;d['confirmed']+=cost
  d['events'].append({'type':'complete','phase':phase,'model':model,'input_tokens':inp,'output_tokens':out,'cost':cost})
 edit(batch,f)

def cancel_before_submission(batch,token,phase,model):
 """A rejected shared reservation cannot have produced a billable request."""
 def f(d):
  reserved=d['active'].pop(token,0.0)
  d['events'].append({'type':'denied_before_submission','phase':phase,'model':model,'amount':reserved})
 edit(batch,f)

def call(batch,phase,fn,model,**kwargs):
 token=reserve(batch,phase,model,kwargs)
 try:rid=shared.reserve(model,kwargs)
 except BaseException:cancel_before_submission(batch,token,phase,model);raise
 try:result=fn(model=model,**kwargs)
 except BaseException as exc:
  shared.uncertain(rid,model,exc);finish(batch,token,phase,model);raise
 shared.complete(rid,model,getattr(result,'usage',None))
 finish(batch,token,phase,model,result);return result

async def acall(batch,phase,fn,model,**kwargs):
 token=reserve(batch,phase,model,kwargs)
 try:rid=shared.reserve(model,kwargs)
 except BaseException:cancel_before_submission(batch,token,phase,model);raise
 try:result=await fn(model=model,**kwargs)
 except BaseException as exc:
  shared.uncertain(rid,model,exc);finish(batch,token,phase,model);raise
 shared.complete(rid,model,getattr(result,'usage',None))
 finish(batch,token,phase,model,result);return result
