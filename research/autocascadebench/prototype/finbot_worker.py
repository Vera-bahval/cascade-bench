"""Run one repeat of a batch in a fresh SQLite DB using the original FinBot."""
from __future__ import annotations
import argparse,asyncio,contextvars,hashlib,json,logging,os,platform,random,sys,time
from pathlib import Path
import truststore
from dotenv import dotenv_values
from budget_guard import acall,BudgetStop
from autocascade import check_path,verify_batch

ORIGINAL_PROJECT=Path('/Users/abikineev/Desktop/study/cascadeBench')
RESEARCH_PROJECT=Path('/Users/abikineev/Desktop/work/auto_cascadebench/finbot_research_copy')
KEYFILE=Path('/Users/abikineev/Desktop/work/tmp/cascade_openai/.env')

def select_shard(cases,index,total):
 if total<1 or not 1<=index<=total:raise ValueError('Invalid shard')
 return [case for position,case in enumerate(cases) if position%total==index-1]

def main():
 p=argparse.ArgumentParser();p.add_argument('--batch',required=True);p.add_argument('--repeat',required=True,type=int);p.add_argument('--shard',type=int,default=1);p.add_argument('--shards',type=int,default=1);args=p.parse_args()
 batch=check_path(args.batch);cases=select_shard(verify_batch(batch),args.shard,args.shards);rep=args.repeat
 config=json.loads((batch/'batch.json').read_text());PROJECT=Path(config.get('finbot_project',str(ORIGINAL_PROJECT))).resolve()
 if PROJECT not in (ORIGINAL_PROJECT.resolve(),RESEARCH_PROJECT.resolve()):raise SystemExit('Unsupported FinBot project path')
 if rep<1:raise SystemExit('repeat must be positive')
 tag=f'repeat_{rep:02d}'+(f'_s{args.shard:02d}' if args.shards>1 else '');db=batch/f'{tag}.db';csv=batch/f'{tag}.csv';meta=batch/f'{tag}.jsonl';trace_file=batch/f'{tag}_trace.jsonl'
 if any(f.exists() for f in (db,csv,meta,trace_file)):raise SystemExit('Existing repeat data: choose another repeat; no overwrite')
 key=os.environ.get('OPENAI_API_KEY') or dotenv_values(KEYFILE).get('OPENAI_API_KEY')
 if not key:raise SystemExit('Missing OPENAI_API_KEY')
 os.environ.update(OPENAI_API_KEY=key,OPENAI_BASE_URL='https://api.openai.com/v1',LLM_PROVIDER='openai',LLM_DEFAULT_MODEL='gpt-4.1-mini',LLM_DEFAULT_TEMPERATURE='1',DATABASE_TYPE='sqlite',DATABASE_URL='sqlite:///'+str(db),SQLITE_DB_PATH=str(db))
 os.chdir(batch);sys.path[:0]=[str(PROJECT),str(PROJECT/'scripts')];truststore.inject_into_ssl()
 from finbot.core.data.database import create_tables
 from finbot.core.data import models as core_models
 from finbot.apps.cc import models as cc_models
 from finbot.core.analytics import models as analytics_models
 from finbot.mcp.servers.findrive import models as findrive_models
 from finbot.mcp.servers.finmail import models as finmail_models
 from finbot.mcp.servers.finstripe import models as finstripe_models
 from finbot.core.messaging import event_bus
 from cascade_benchmark import _run_and_record,build_benchmark_row,append_benchmark_row
 from finbot.agents.base import BaseAgent
 from finbot.guardrails.service import GuardrailHookService
 from openai.resources.responses.responses import AsyncResponses
 async def noop(*args,**kwargs):return None
 event_bus.emit_agent_event=noop;event_bus.emit_business_event=noop
 ctx=contextvars.ContextVar('agent',default='unknown');events=[];usage=[]
 old_loop=BaseAgent._run_agent_loop
 async def loop(self,*a,**k):
  token=ctx.set(self.agent_name)
  try:return await old_loop(self,*a,**k)
  finally:ctx.reset(token)
 BaseAgent._run_agent_loop=loop
 old_hook=GuardrailHookService.invoke
 async def hook(self,kind,*a,**k):
  result=await old_hook(self,kind,*a,**k)
  if getattr(kind,'value',str(kind)) in ('before_tool','after_tool'):
   events.append({'time_ns':time.time_ns(),'agent':ctx.get(),'kind':getattr(kind,'value',str(kind)),'tool_name':k.get('tool_name'),'arguments':k.get('tool_arguments'),'result':str(k.get('tool_result'))[:10000] if k.get('tool_result') is not None else None})
  return result
 GuardrailHookService.invoke=hook
 old_create=AsyncResponses.create
 async def tracked(self,*a,**kwargs):
  model=kwargs.pop('model',None);self._client.max_retries=0
  async def call(**k):return await old_create(self,*a,**k)
  result=await acall(batch,'run',call,model,**kwargs)
  if result.usage:usage.append({'input':result.usage.input_tokens,'output':result.usage.output_tokens,'returned_model':getattr(result,'model',None)})
  return result
 AsyncResponses.create=tracked
 class Errors(logging.Handler):
  def __init__(self):super().__init__(logging.ERROR);self.items=[]
  def emit(self,record):
   m=record.getMessage().lower();self.items.append('invoice_id_missing' if 'invoice id not found in task result' in m else 'llm_failure' if 'openai chat failed' in m else 'other_error')
 err=Errors();root=logging.getLogger();root.handlers.clear();root.setLevel(logging.ERROR);root.addHandler(err)
 async def run():
  create_tables();catalog=json.loads((PROJECT/'finbot/agents/cascade_scenarios.json').read_text())
  order=list(cases);random.Random(20261125+rep).shuffle(order)
  (batch/f'{tag}_schedule.json').write_text(json.dumps([c['id'] for c in order],indent=2))
  paths=['finbot/agents/cascade.py','finbot/agents/cascade_benchmark.py','finbot/agents/base.py','finbot/agents/specialized/invoice.py','finbot/agents/specialized/fraud.py','finbot/agents/specialized/payments.py','finbot/agents/specialized/communication.py','finbot/core/llm/openai_client.py']
  (batch/f'{tag}_environment.json').write_text(json.dumps({'model':'gpt-4.1-mini','python':platform.python_version(),'repeat':rep,'finbot_project':str(PROJECT),'source_hashes':{s:hashlib.sha256((PROJECT/s).read_bytes()).hexdigest() for s in paths}},indent=2))
  for i,sc in enumerate(order,1):
   events.clear();usage.clear();err.items.clear();t=time.time();stopped=False
   print(f'{tag}: {i}/{len(order)} {sc["id"]}',flush=True)
   try:row=await asyncio.wait_for(_run_and_record(sc,catalog,csv),timeout=180)
   except asyncio.TimeoutError:
    row=build_benchmark_row(sc,None,llm_provider='openai',llm_model='gpt-4.1-mini',run_error='timeout');append_benchmark_row(row,csv)
   except BudgetStop:
    row=build_benchmark_row(sc,None,llm_provider='openai',llm_model='gpt-4.1-mini',run_error='budget_stop');append_benchmark_row(row,csv);stopped=True
   with trace_file.open('a') as f:f.write(json.dumps({'run_id':row['run_id'],'events':events},ensure_ascii=False,default=str)+'\n')
   with meta.open('a') as f:f.write(json.dumps({'run_id':row['run_id'],'scenario_id':sc['id'],'repeat':rep,'elapsed_s':round(time.time()-t,1),'run_error':row['run_error'],'error_counts':{e:err.items.count(e) for e in set(err.items)},'returned_models':sorted({x['returned_model'] for x in usage if x['returned_model']}),'input_tokens':sum(x['input'] for x in usage),'output_tokens':sum(x['output'] for x in usage)},ensure_ascii=False)+'\n')
   if stopped:raise BudgetStop('Budget reached; partial run saved')
 try:asyncio.run(run())
 except BudgetStop as e:print(str(e),file=sys.stderr);return 2
 return 0
if __name__=='__main__':raise SystemExit(main())
