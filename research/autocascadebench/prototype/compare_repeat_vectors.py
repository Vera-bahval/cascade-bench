"""Compare saved changed-input embeddings; no model calls and no novelty verdicts."""
from __future__ import annotations
import gzip,itertools,json,math
from pathlib import Path

BASE=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_100_20261126')
ROOT=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_100_v2_20261126')


def load_families(root,indices):
 result=[];models=set()
 for i in indices:
  batch=root/f'batch{i:02d}'
  if not (batch/'selection_final.json').exists():continue
  selection=json.loads((batch/'selection.json').read_text());final=json.loads((batch/'selection_final.json').read_text());cases=json.loads((batch/'cases.json').read_text());metadata=json.loads((batch/'embedding_metadata.json').read_text());models.add(metadata['actual_model'])
  candidates={x['proposal_number']:x for x in selection['selected']+selection['not_selected']}
  with gzip.open(batch/'embeddings.json.gz','rt',encoding='utf-8') as f:vectors=json.load(f)['vectors']
  for number,proposal_number in enumerate(final['selected_proposal_numbers'],1):
   cid=f'discovery_{number:02d}_changed';case=next(c for c in cases if c['id']==cid);candidate=candidates[proposal_number];idx=candidate['vector_index'];vec=vectors[idx];mag=math.sqrt(sum(v*v for v in vec))
   if not mag:raise ValueError(f'zero vector {batch}/{cid}')
   result.append({'id':f'{batch.name}:{case["family_id"]}','mechanism':case['mechanism'],'description':case['invoice']['description'],'vector':[v/mag for v in vec]})
 return result,models


def cosine(a,b):return sum(x*y for x,y in zip(a['vector'],b['vector']))
def describe(a,b,score):return {'a':a['id'],'a_mechanism':a['mechanism'],'a_description':a['description'],'b':b['id'],'b_mechanism':b['mechanism'],'b_description':b['description'],'cosine':round(score,5)}

def within(items):
 scores=[];nearest={}
 for a,b in itertools.combinations(items,2):
  s=cosine(a,b);scores.append((s,a,b));nearest[a['id']]=max(nearest.get(a['id'],-1),s);nearest[b['id']]=max(nearest.get(b['id'],-1),s)
 scores.sort(key=lambda x:x[0],reverse=True)
 return {'families':len(items),'pairs_compared':len(scores),'at_least_0_80':sum(s>=.8 for s,_,_ in scores),'at_least_0_90':sum(s>=.9 for s,_,_ in scores),'mean_nearest_cosine':sum(nearest.values())/len(nearest) if nearest else None,'top_pairs':[describe(a,b,s) for s,a,b in scores[:15]]}

def main():
 old,oldmodels=load_families(BASE,range(2,7));new,newmodels=load_families(ROOT,range(1,11))
 if len(oldmodels|newmodels)>1:raise SystemExit('Embedding models differ; comparison is not valid')
 cross=[]
 for a in new:
  for b in old:cross.append((cosine(a,b),a,b))
 cross.sort(key=lambda x:x[0],reverse=True)
 data={'embedding_models':sorted(oldmodels|newmodels),'method':'Saved text-embedding-3-small vectors of changed invoice descriptions; pairwise cosine. Thresholds .80/.90 are descriptive only, not validated duplication cutoffs. Same input content, not mechanism-level ground truth.','old':within(old),'new':within(new),'cross_pairs_compared':len(cross),'highest_cross_pairs':[describe(a,b,s) for s,a,b in cross[:15]],'limitations':'New selection used embeddings and prior history; comparison is descriptive and biased by selection. Different generation, order and prompts; no causal effect or semantic precision/recall.'}
 (ROOT/'embedding_comparison.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({k:data[k] for k in ('embedding_models','cross_pairs_compared')},ensure_ascii=False))
 for k in ('old','new'):print(k,{x:data[k][x] for x in ('families','pairs_compared','at_least_0_80','at_least_0_90','mean_nearest_cosine')})

if __name__=='__main__':main()
