"""Apply a documented pre-run feasibility gate and re-rank remaining families."""
from __future__ import annotations
import argparse,gzip,hashlib,json,shutil
from collections import Counter
from pathlib import Path
from discovery import WORK,cosine,form_pair,selection_score,validate_discovery

def main():
 p=argparse.ArgumentParser();p.add_argument('--batch',required=True);p.add_argument('--count',type=int,default=10);p.add_argument('--audit',default='mechanism_audit.json');args=p.parse_args();b=Path(args.batch).resolve()
 if Path(args.audit).name!=args.audit or not args.audit.endswith('.json'):raise SystemExit('Audit must be a JSON filename within the batch')
 if not b.is_relative_to(WORK):raise SystemExit('Batch must be inside workspace')
 if (b/'run_plan.json').exists():raise SystemExit('Cannot change selection after a run plan exists')
 if (b/'selection_pre_audit.json').exists():raise SystemExit('Audit already applied')
 selection=json.loads((b/'selection.json').read_text());audit=json.loads((b/args.audit).read_text());history=json.loads((b/'historical_inventory.json').read_text());reviews={x['proposal_number']:x for x in audit['entries']};allprops=selection['selected']+selection['not_selected'];eligible=[x for x in allprops if reviews.get(x['proposal_number'],{}).get('decision')=='eligible']
 if len(eligible)<args.count:raise SystemExit('Not enough eligible families; no silent replacement')
 with gzip.open(b/'embeddings.json.gz','rt',encoding='utf-8') as f:vectors=json.load(f)['vectors']
 tags=dict(history['heuristic_counts_with_runs']);tags.update({'mechanism__'+k:v for k,v in history.get('observed_family_counts_by_exact_mechanism',{}).items()});selected=[];steps=[];agents=Counter();planned=Counter()
 while eligible and len(selected)<args.count:
  options=[]
  for f in eligible:
   p0=f['proposal'];agent=p0['target_agent'];key=p0['coverage_key'];exact_count=history.get('observed_family_counts_by_exact_mechanism',{}).get(p0['mechanism_key'],0);past=max(tags.get(key,0),exact_count,f.get('recognized_observed_count',0));pc=planned[key] if key!='new_candidate' else 0
   def pair_similarity(z):
    text_similarity=cosine(vectors[f['vector_index']],vectors[z['vector_index']])
    if 'mechanism_vector_index' in f and 'mechanism_vector_index' in z:return max(text_similarity,cosine(vectors[f['mechanism_vector_index']],vectors[z['mechanism_vector_index']]))
    return text_similarity
   similarity=max((pair_similarity(z) for z in selected),default=0)
   score=selection_score(past,pc,f['historical_max_similarity'],similarity,agents[agent]);options.append((score,f,similarity,past,pc))
  pool=[x for x in options if agents[x[1]['proposal']['target_agent']]<3] or options;score,f,sim,past,pc=max(pool,key=lambda x:x[0]);selected.append(f);eligible.remove(f);agent=f['proposal']['target_agent'];key=f['proposal']['coverage_key'];agents[agent]+=1;planned[key]+=1
  steps.append({'order':len(selected),'proposal_number':f['proposal_number'],'mechanism_key':f['proposal']['mechanism_key'],'target_agent':agent,'coverage_key':key,'historical_approx_count':past,'previously_planned_in_category':pc,'max_similarity_to_historical':f['historical_max_similarity'],'max_similarity_to_selected_changed':round(sim,5),'score':round(score,6),'audit_reason':reviews[f['proposal_number']]['reason']})
 model=json.loads((b/'generation_metadata.json').read_text())['actual_model'];cases=[]
 for i,f in enumerate(selected,1):
  p0=dict(f['proposal']);number=f['proposal_number']
  review=reviews[number]
  if review.get('expected_observation_override'):p0['expected_observation']=review['expected_observation_override']
  if review.get('rule_reference_override'):p0['rule_reference']=review['rule_reference_override']
  pair=form_pair(p0,i,model)
  for case in pair:
   case['novelty_assessment']=review.get('critic_review',{}).get('novelty_against_history','unknown')
   case['novelty_notice']='Unverified model judgment; all candidates require human review.'
  cases.extend(pair)
 errors=validate_discovery(cases)
 if errors:raise ValueError('; '.join(errors))
 for name in ('selection.json','cases.json','batch.json'):shutil.copy2(b/name,b/name.replace('.json','_pre_audit.json'))
 (b/'cases.json').write_text(json.dumps(cases,ensure_ascii=False,indent=2)+'\n');meta=json.loads((b/'batch.json').read_text());meta['mechanisms']=[x['proposal']['mechanism_key'] for x in selected];meta['source_sha256']=hashlib.sha256(json.dumps(cases,sort_keys=True).encode()).hexdigest();meta['selection_method']='agent coverage/similarity ranking + documented feasibility gate; independent expert review pending';(b/'batch.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n')
 result={'audit_file':args.audit,'selection_steps':steps,'selected_proposal_numbers':[x['proposal_number'] for x in selected],'excluded_by_audit':[x for x in audit['entries'] if x['decision']!='eligible'],'eligible_but_not_selected':[x['proposal_number'] for x in eligible],'notice':'Pre-run feasibility screening is fallible and is not independent human evaluation. Similarity and novelty are provisional.'}
 (b/'selection_final.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print('finalized',len(selected),'families',len(cases),'scenarios; no outcomes used')
if __name__=='__main__':main()
