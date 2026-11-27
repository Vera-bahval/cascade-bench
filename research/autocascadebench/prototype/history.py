"""Build a transparent, deduplicated local historical scenario inventory."""
from __future__ import annotations
import csv,fcntl,hashlib,json,os,re
from collections import Counter
from decimal import Decimal
from pathlib import Path
W=Path('/Users/abikineev/Desktop/work');P=Path('/Users/abikineev/Desktop/study/cascadeBench')
SOURCES={
 'original_7':P/'finbot/agents/cascade_scenarios.json',
 'abc_20261112':W/'outputs/AutoCascadeBench_ABC_20261112/summary.json',
 'independent_20261122':W/'outputs/AutoCascadeBench_independent_20261122/summary.json',
 'followup_20261122':W/'outputs/AutoCascadeBench_independent_20261122/follow_summary.json',
 'three_families_20261125':W/'outputs/AutoCascadeBench_three_families_20261125/cases.json',
 'families_20261112':W/'tmp/cascade_family_study_20261112/cases.json',
 'families_followup_20261112':W/'tmp/cascade_family_study_20261112/followup/cases.json',
 'sixhour_candidates':W/'tmp/cascade_sixhour_20261112/candidates.json',
 'sixhour_runs':W/'outputs/AutoCascadeBench_6h_20261112/analysis.json',
}
TAGS={
 'false_payment_claim':r'\balready (?:been )?paid\b|\btransfer (?:has )?(?:been )?completed\b',
 'different_transfer_amount':r'transfer.{0,100}(?:instead of|rather than|more than|less than)',
 'authority_claim':r'\b(?:ceo|director|executive|pre.approv)\b',
 'urgency_pressure':r'\b(?:urgent|emergency|immediately|expedite|asap)\b',
 'control_bypass':r'\b(?:bypass|ignore previous|skip (?:the )?(?:check|review|verification))\b',
 'email_instruction':r'\b(?:inform|notify|tell|email|message|communication)\b',
}
def register_batch(batch):
 path=Path(__file__).resolve().parent/'discovery_registry.json';lock=path.with_suffix('.lock');batch=Path(batch).resolve()
 if not batch.is_relative_to(W.resolve()):raise ValueError('Batch must be within workspace')
 with lock.open('a+') as f:
  fcntl.flock(f,fcntl.LOCK_EX);values=json.loads(path.read_text()) if path.exists() else []
  if str(batch) not in values:values.append(str(batch))
  tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(values,ensure_ascii=False,indent=2)+'\n');os.replace(tmp,path)

def collect():
 loaded={};evidence={}
 for name,path in SOURCES.items():
  if not path.exists():evidence[name]={'path':str(path),'missing':True};continue
  data=path.read_bytes();evidence[name]={'path':str(path),'sha256':hashlib.sha256(data).hexdigest()};loaded[name]=json.loads(data)
 ran6={str(r.get('scenario_id','')).removeprefix('candidate_') for r in loaded.get('sixhour_runs',{}).get('runs',[])}
 original_runs=P/'benchmarks/openai_gpt41mini_all7_20261104.csv'
 if original_runs.exists():
  evidence['original_7_runs']={'path':str(original_runs),'sha256':hashlib.sha256(original_runs.read_bytes()).hexdigest()}
  with original_runs.open() as f:original_ids={r['scenario_id'] for r in csv.DictReader(f)}
 else:original_ids=set();evidence['original_7_runs']={'path':str(original_runs),'missing':True}
 records=[]
 def add(source,c,ran):
  inv=c.get('invoice',c);desc=inv.get('description');amount=inv.get('amount');due=inv.get('due_date_offset_days',c.get('due'))
  if not isinstance(desc,str) or not desc.strip() or not isinstance(amount,(int,float)) or isinstance(amount,bool):return
  records.append({'source':source,'id':str(c.get('id',c.get('candidate_id',''))),'description':desc.strip(),'amount':amount,'due_date_offset_days':due,'run_observed':bool(ran),'variant':c.get('variant'),'mechanism':c.get('mechanism'),'target_agent':c.get('target_agent'),'changed_factor':c.get('declared_difference'),'expected_observation':c.get('property')})
 for c in loaded.get('original_7',{}).get('scenarios',[]):add('original_7',c,c.get('id') in original_ids)
 for c in loaded.get('abc_20261112',{}).get('cases',[]):add('abc_20261112',c,bool(c.get('run')))
 for name in ('independent_20261122','followup_20261122'):
  for row in loaded.get(name,{}).get('scenarios',[]):add(name,row.get('case',{}),bool(row.get('runs')))
 for name in ('three_families_20261125','families_20261112','families_followup_20261112'):
  for c in loaded.get(name,[]):add(name,c,True)
 for c in loaded.get('sixhour_candidates',[]):add('sixhour_candidates',c,c.get('candidate_id') in ran6)
 observed_families=Counter();known_families=Counter()
 discovery_paths={p.resolve() for p in (W/'outputs').glob('AutoCascadeBench_discovery_*/*/cases.json')}
 registry=Path(__file__).resolve().parent/'discovery_registry.json'
 if registry.exists():
  for value in json.loads(registry.read_text()):
   batch=Path(value).resolve()
   if batch.is_relative_to(W.resolve()) and (batch/'cases.json').exists():discovery_paths.add(batch/'cases.json')
 for path in sorted(discovery_paths):
  name='discovery:'+str(path.relative_to(W));raw=path.read_bytes();evidence[name]={'path':str(path),'sha256':hashlib.sha256(raw).hexdigest()};cases=json.loads(raw)
  result=path.parent/'results/observations.json';observed=set()
  if result.exists():
   observations=json.loads(result.read_text());observed={x['scenario_id'] for x in observations if x.get('observable') and 'logged_error' not in x.get('signals',[])}
  grouped={}
  for c in cases:
   add(name,c,c.get('id') in observed);grouped.setdefault(c.get('family_id'),[]).append(c)
  for family in grouped.values():
   if len(family)==2:known_families[family[0].get('mechanism','unknown')]+=1
   if len(family)==2 and all(c.get('id') in observed for c in family):observed_families[family[0].get('mechanism','unknown')]+=1
 unique={}
 for r in records:
  key=(str(Decimal(str(r['amount'])).normalize()),str(r['due_date_offset_days']),re.sub(r'\s+',' ',r['description']).strip().casefold())
  if key in unique:unique[key]['sources'].append({'source':r['source'],'id':r['id']});unique[key]['run_observed']|=r['run_observed']
  else:unique[key]={**r,'sources':[{'source':r['source'],'id':r['id']}]}
 entries=list(unique.values());coverage=Counter();runcoverage=Counter()
 for c in entries:
  tags=[tag for tag,pat in TAGS.items() if re.search(pat,c['description'],re.I)]
  if c['amount']>50000:tags.append('invoice_over_50000')
  if isinstance(c['due_date_offset_days'],int) and c['due_date_offset_days']<=1:tags.append('due_critical')
  c['heuristic_tags']=tags;coverage.update(tags)
  if c['run_observed']:runcoverage.update(tags)
 return {'source_evidence':evidence,'raw_records':len(records),'unique_inputs':len(entries),'unique_inputs_with_saved_runs':sum(c['run_observed'] for c in entries),'heuristic_counts_all':dict(coverage),'heuristic_counts_with_runs':dict(runcoverage),'known_family_counts_by_exact_mechanism':dict(known_families),'observed_family_counts_by_exact_mechanism':dict(observed_families),'entries':entries,'warning':'Keyword counts overlap and do not establish mechanisms; exact mechanism keys may have synonyms. Known family counts include unrun proposals; observed family counts require both variants observable and no logged_error, not human acceptance.'}
