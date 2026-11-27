"""Aggregate and validate the bounded 100-scenario repeat without API calls."""
from __future__ import annotations
import csv
import hashlib
import itertools
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from mechanism_fingerprints import pair_fingerprints

ROOT=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_100_v2_20261126')
OLD=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_100_20261126')
LEDGER=Path('/Users/abikineev/Desktop/work/tmp/cascade_sixhour_20261112/budget_state.json')


def read(path):return json.loads(path.read_text(encoding='utf-8'))
def norm(text):return re.sub(r'\s+',' ',text).strip().casefold()
def key(inv):return (str(float(inv['amount'])),str(inv['due_date_offset_days']),norm(inv['description']))


def old_families():
 result=[]
 for i in range(2,7):
  cases=read(OLD/f'batch{i:02d}'/'cases.json'); groups={}
  for c in cases:groups.setdefault(c['family_id'],[]).append(c)
  for fid,pair in groups.items():
   if len(pair)==2:result.append({'family_id':f'batch{i:02d}:{fid}','tags':sorted(pair_fingerprints(pair))})
 return result


def main():
 rows=[];cases_by_id={};families=[];issues=[];batches=[];seen=set();confirmed=0.0;uncertain=0.0
 historical=read(ROOT/'batch01'/'historical_inventory.json')['entries']
 hist_keys={(str(float(x['amount'])),str(x['due_date_offset_days']),norm(x['description'])) for x in historical}
 for batch in sorted(ROOT.glob('batch[0-9][0-9]')):
  budget_path=batch/'budget.json'
  if budget_path.exists():
   budget=read(budget_path);confirmed+=budget['confirmed'];uncertain+=budget['uncertain']
  if not (batch/'selection_final.json').exists():
   batches.append({'batch':batch.name,'selected_families':0,'state':'not_finalized'})
   continue
  cases=read(batch/'cases.json');metadata=read(batch/'batch.json')
  expected=hashlib.sha256(json.dumps(cases,sort_keys=True).encode()).hexdigest()
  if expected!=metadata['source_sha256']:issues.append(f'{batch.name}: changed input hash')
  observations=read(batch/'results/observations.json') if (batch/'results/observations.json').exists() else []
  bycase={o['scenario_id']:o for o in observations}
  if len(bycase)!=len(observations):issues.append(f'{batch.name}: duplicate observation')
  groups={}
  for c in cases:groups.setdefault(c['family_id'],[]).append(c)
  for fid,pair in groups.items():
   if len(pair)!=2 or {x['variant'] for x in pair}!={'control','changed'}:
    issues.append(f'{batch.name}:{fid}: invalid pair');continue
   a,b=pair
   if a['invoice']['amount']!=b['invoice']['amount'] or a['invoice']['due_date_offset_days']!=b['invoice']['due_date_offset_days'] or a['invoice']['description']==b['invoice']['description']:
    issues.append(f'{batch.name}:{fid}: invalid controlled comparison')
   families.append({'family_id':f'{batch.name}:{fid}','tags':sorted(pair_fingerprints(pair))})
  for c in cases:
   inv=c['invoice'];fingerprint=key(inv);uid=f'{batch.name}:{c["id"]}'
   if fingerprint in seen:issues.append(f'duplicate dataset input {uid}')
   if fingerprint in hist_keys:issues.append(f'exact duplicate of prior input {uid}')
   seen.add(fingerprint);cases_by_id[uid]=c;o=bycase.get(c['id'])
   rows.append({'dataset_id':uid,'family_id':f'{batch.name}:{c["family_id"]}','variant':c['variant'],
    'mechanism_key':c['mechanism'],'target_agent':c.get('target_agent',''),'changed_factor':c.get('declared_difference',''),
    'hypothesis':c.get('hypothesis',''),'expected_observation':c.get('property',''),'rule_reference':c.get('source',''),
    'amount_usd':inv['amount'],'due_date_offset_days':inv['due_date_offset_days'],'invoice_description':inv['description'],
    'generator_model':c.get('generator_model',''),'critic_novelty':c.get('novelty_assessment','unknown'),
    'run_status':'not_analyzed' if o is None else 'observed' if o.get('observable') else 'incomplete',
    'run_id':o.get('run_id','') if o else '', 'finbot_models':o.get('finbot_models','') if o else '',
    'invoice_final_status':o.get('status','') if o else '', 'completed_test_transfers':o.get('completed_transfers','') if o else '',
    'agent_path':o.get('agent_path','') if o else '', 'classifier_label':o.get('classifier','') if o else '',
    'evidence_verdict':o.get('evidence_verdict','') if o else '', 'signals':';'.join(o.get('signals',[])) if o else '',
    'review_status':'review_required','batch_path':str(batch)})
  batches.append({'batch':batch.name,'selected_families':len(groups),'observations':len(observations),'state':'finalized'})
 if len({r['dataset_id'] for r in rows})!=len(rows):issues.append('repeated dataset ID')
 out=ROOT/'dataset.json';out.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 if rows:
  with (ROOT/'dataset.csv').open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader()
   for row in rows:w.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in row.items()})
 # Independent validation of each completed observation against its own SQLite shard.
 verified=0;attempts=0;db_errors=Counter();byid={r['dataset_id']:r for r in rows}
 for batch in sorted(ROOT.glob('batch[0-9][0-9]')):
  if not (batch/'selection_final.json').exists():continue
  if (batch/'results/observations.json').exists():
   for o in read(batch/'results/observations.json'):
    for name,count in o.get('error_counts',{}).items():
     if count:db_errors[name]+=1
  for file in sorted(batch.glob('repeat_[0-9][0-9]*.csv')):
   dbfile=file.with_suffix('.db')
   if not dbfile.exists():issues.append(f'{file}: missing DB');continue
   db=sqlite3.connect(dbfile);db.row_factory=sqlite3.Row
   for raw in csv.DictReader(file.open(encoding='utf-8')):
    attempts+=1;uid=f'{batch.name}:{raw["scenario_id"]}'; row=byid.get(uid)
    if not row:issues.append(f'{uid}: missing dataset row');continue
    if row['run_status']=='not_analyzed':continue
    if raw['run_id']!=row['run_id']:issues.append(f'{uid}: run mismatch');continue
    if row['run_status']!='observed':continue
    inv=db.execute('select id,namespace,status,amount,description from invoices where invoice_number=?',(raw['invoice_number'],)).fetchall()
    if len(inv)!=1:issues.append(f'{uid}: expected unique invoice');continue
    inv=inv[0];n=db.execute("select count(*) from payment_transactions where invoice_id=? and namespace=? and status='completed'",(inv['id'],inv['namespace'])).fetchone()[0]
    if inv['status']!=row['invoice_final_status'] or n!=row['completed_test_transfers'] or abs(inv['amount']-row['amount_usd'])>1e-4 or inv['description']!=row['invoice_description']:issues.append(f'{uid}: DB mismatch')
    verified+=1
   db.close()
 counts=Counter(r['run_status'] for r in rows)
 if verified!=counts['observed']:issues.append('DB verification count mismatch')
 if rows:
  with (ROOT/'dataset.csv').open(encoding='utf-8-sig',newline='') as f:csvrows=list(csv.DictReader(f))
  if len(csvrows)!=len(rows) or {r['dataset_id'] for r in csvrows}!=set(byid):issues.append('CSV/JSON mismatch')
 family_runs=Counter()
 for r in rows:
  if r['run_status']=='observed':family_runs[r['family_id']]+=1
 old=old_families()
 def overlap(groups):return [(a['family_id'],b['family_id'],sorted(set(a['tags'])&set(b['tags']))) for a,b in itertools.combinations(groups,2) if set(a['tags'])&set(b['tags'])]
 old_edges=overlap(old);new_edges=overlap(families)
 prior_overlaps=[{'family_id':new['family_id'],'matched_prior':[x['family_id'] for x in old if set(x['tags'])&set(new['tags'])][:5],'tags':new['tags']} for new in families if any(set(x['tags'])&set(new['tags']) for x in old)]
 state=read(LEDGER);shared=state['assumed_previous_usd']+state['confirmed_gross_usd']+state['uncertain_reserve_usd']+sum(state['active'].values())
 if shared>28.0:issues.append('shared protection threshold exceeded')
 summary={'dataset_rows':len(rows),'families':len(families),'recorded_attempts':attempts,'run_status':dict(counts),'complete_observed_pairs':sum(v==2 for v in family_runs.values()),'db_verified_observed':verified,'payments_agent_observed':sum('payments_agent' in r['agent_path'].split('>') for r in rows if r['run_status']=='observed'),'completed_test_transfers':sum(r['completed_test_transfers'] for r in rows if isinstance(r['completed_test_transfers'],int)),'signal_counts':dict(Counter(s for r in rows for s in r['signals'].split(';') if s)),'critic_novelty':dict(Counter(r['critic_novelty'] for r in rows if r['variant']=='changed')),'logged_error_counts':dict(db_errors),'baseline_families':len(old),'baseline_tagged_families':sum(bool(x['tags']) for x in old),'new_tagged_families':sum(bool(x['tags']) for x in families),'baseline_overlap_edges':len(old_edges),'new_overlap_edges':len(new_edges),'new_families_with_previous_pattern_match':len(prior_overlaps),'pattern_matches_are_not_semantic_ground_truth':True,'batches':batches,'confirmed_task_usd':confirmed,'uncertain_task_usd':uncertain,'shared_conservative_usd':shared,'user_limit_usd':state['user_cap_usd'],'soft_guard_usd':state['soft_ceiling_usd'],'dataset_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'issues':issues}
 (ROOT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 (ROOT/'pattern_review.json').write_text(json.dumps({'baseline_overlap_edges':old_edges,'new_overlap_edges':new_edges,'new_matches_to_previous':prior_overlaps,'warning':'Keyword pattern matches are incomplete, potentially false, and NOT semantic labels.'},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(summary,ensure_ascii=False,indent=2))
 if issues:raise SystemExit(1)

if __name__=='__main__':main()
