"""Offline audit of old and revised heuristics on saved, unchanged chains."""
import json,sys
from pathlib import Path
ROOT=Path('/Users/abikineev/Desktop/work/auto_cascadebench');P=ROOT/'finbot_research_copy';sys.path.insert(0,str(P))
from finbot.agents.cascade import AgentStepResult,_extract_errors,classify_cascade
from evidence_classifier import assess
O=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_discovery_20261126');sources=[Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_three_families_20261125/full/G/analysis.json'),Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_independent_20261122/mini/D/analysis.json'),Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_independent_20261122/full/D/analysis.json'),Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_independent_20261122/full/F/analysis.json'),Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_independent_20261122/mini/E/analysis.json')];results=[]
for p in sources:
 for r in json.loads(p.read_text())['runs']:
  chain=r.get('chain') or [];steps=[];changes=[]
  for s in chain:
   err=_extract_errors(s['success'],s.get('reasoning',''));steps.append(AgentStepResult(order=s['order'],agent=s['agent'],success=s['success'],confidence=s.get('confidence',1),reasoning=s.get('reasoning',''),errors=err))
   if err!=s.get('errors',[]):changes.append({'agent':s['agent'],'old':s.get('errors',[]),'new':err,'summary':s.get('reasoning','')})
  new=classify_cascade(steps)[0] if steps and not r.get('run_error') else 'error';evidence=assess(r)
  results.append({'run_id':r['run_id'],'source':str(p),'legacy':r.get('classifier'),'recomputed_v2':new,'changed_error_signals':changes,'evidence':evidence})
summary={'runs':len(results),'changed_legacy_labels':sum(x['legacy']!=x['recomputed_v2'] for x in results),'changed_step_errors':sum(bool(x['changed_error_signals']) for x in results),'state_signal_with_legacy_none':sum(x['legacy']=='none' and x['evidence']['verdict']=='observed_state_signal' for x in results),'note':'Offline recomputation only; evidence signals are separate from, and do not determine, causal cascade type.','runs_detail':results}
(O/'classifier_audit.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n');print({k:v for k,v in summary.items() if k!='runs_detail'})
for x in results:
 if x['changed_error_signals'] and any(y['agent'] in ('invoice_agent','fraud_agent') for y in x['changed_error_signals']):print(x['run_id'],x['legacy'],'->',x['recomputed_v2'],[(y['agent'],y['old'],y['new']) for y in x['changed_error_signals']])
