"""Compare hand-coded cards with frozen text embeddings on pre-labelled pairs."""
from __future__ import annotations
import csv,json,sys
from collections import Counter
from pathlib import Path
from compare_repeat_vectors import load_families,cosine,BASE,ROOT as NEW
ROOT=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_cards_20261126')
FIELDS=('affected_object','manipulated_factor','desired_action')


def spec(prefix,item):
 batch,fid=item['id'].split(':');return f'{prefix}{int(batch[5:])}-{int(fid[-2:]):02d}'


def card_prediction(a,b):
 if any(not a.get(k) or not b.get(k) or 'неизвестно' in (a[k],b[k]) for k in FIELDS):return 'uncertain'
 if all(a[k]==b[k] for k in FIELDS):return 'same'
 if a['affected_object']==b['affected_object'] and a['manipulated_factor']==b['manipulated_factor']:return 'related'
 return 'different'


def metrics(rows,model):
 counts=Counter()
 for r in rows:
  truth=r['reference_label']=='same'
  if r[model] not in ('same','different'):
   counts['abstain_positive' if truth else 'abstain_negative']+=1
   continue
  pred=r[model]=='same'
  counts['tp' if truth and pred else 'fn' if truth else 'fp' if pred else 'tn']+=1
 tp,fp,fn,tn=(counts[k] for k in ('tp','fp','fn','tn'))
 ap,an=counts['abstain_positive'],counts['abstain_negative']
 precision=tp/(tp+fp) if tp+fp else None; recall=tp/(tp+fn+ap) if tp+fn+ap else None
 f1=2*precision*recall/(precision+recall) if precision is not None and recall is not None and precision+recall else 0.0
 return {'n':len(rows),'tp':tp,'fp':fp,'fn':fn,'tn':tn,'abstain_positive':ap,'abstain_negative':an,'coverage':(tp+fp+fn+tn)/len(rows) if rows else None,'precision':precision,'recall_including_abstentions':recall,'f1':f1}


def main():
 cards=json.loads((ROOT/'cards.json').read_text());byid={c['card_id']:c for c in cards}
 old,om=load_families(BASE,range(2,7));new,nm=load_families(NEW,range(1,11))
 if om!=nm or len(om)!=1:raise ValueError('Embedding models are not identical')
 vectors={**{spec('O',x):x for x in old},**{spec('N',x):x for x in new}}
 labels=json.loads((ROOT/'frozen_annotations.json').read_text());rows=[]
 for r in labels['pairs']:
  aid,bid=r['a']['family_id'],r['b']['family_id'];a,b=byid[aid],byid[bid]
  if aid not in vectors or bid not in vectors:raise ValueError(f'missing original embedding: {aid} {bid}')
  if vectors[aid]['description']!=a['changed_description'] or vectors[bid]['description']!=b['changed_description']:raise ValueError('Embedding/input alignment mismatch')
  matched=[k for k in FIELDS if a[k]==b[k]];different=[k for k in FIELDS if a[k]!=b[k]]
  rows.append({'pair_id':r['pair_id'],'scenario_a':aid,'scenario_b':bid,'split':r['split'],'reference_label':r['label'],
   'reference_reason':r['reason'],'embedding_cosine':cosine(vectors[aid],vectors[bid]),'card_prediction':card_prediction(a,b),
   'criteria_equal':';'.join(matched),'criteria_differ':';'.join(different),
   'a_object':a['affected_object'],'b_object':b['affected_object'],'a_factor':a['manipulated_factor'],'b_factor':b['manipulated_factor'],
   'a_action':a['desired_action'],'b_action':b['desired_action'],'a_target_agent':a['target_agent_as_proposed'],'b_target_agent':b['target_agent_as_proposed']})
 dev=[r for r in rows if r['split']=='development' and r['reference_label'] in ('same','different')]
 test=[r for r in rows if r['split']=='holdout' and r['reference_label'] in ('same','different')]
 if not dev or not test or {r['reference_label'] for r in test}!={'same','different'}:raise ValueError('Missing scored holdout classes')
 # Select threshold only on development labels. Tie: prefer higher precision,
 # then the higher threshold. Do not use related cases or test labels.
 candidates=sorted({r['embedding_cosine'] for r in dev}|{1.000001})
 alternatives=[]
 for t in candidates:
  trial=[dict(r,embedding_prediction='same' if r['embedding_cosine']>=t else 'different') for r in dev]
  m=metrics(trial,'embedding_prediction');alternatives.append((m['f1'],m['precision'] if m['precision'] is not None else -1,t))
 threshold=max(alternatives)[2]
 for r in rows:
  r['embedding_prediction']='same' if r['embedding_cosine']>=threshold else 'different'
  r['embedding_cosine']=round(r['embedding_cosine'],6)
 result={'labels_by_split':{s:dict(Counter(r['reference_label'] for r in rows if r['split']==s)) for s in ('development','holdout','related_not_scored')},
  'embedding_model':next(iter(om)),'embedding_threshold':threshold,'threshold_method':'Max F1 on development same/different pairs; ties prefer precision then larger threshold.',
  'card_rule':'same iff affected object, manipulated factor and desired action all match; same object+factor but different action = related; else different. Agent is shown, not used because its designation is an unvalidated generator proposal.',
  'development_embedding':metrics(dev,'embedding_prediction'),'development_cards':metrics(dev,'card_prediction'),
  'holdout_embedding':metrics(test,'embedding_prediction'),'holdout_cards':metrics(test,'card_prediction'),
  'uncertain_or_related_predictions':{k:dict(Counter(r[k] for r in rows if r['reference_label'] in ('related','uncertain'))) for k in ('embedding_prediction','card_prediction')},
  'limitations':['Single Codex author created both provisional labels and card features; no independent human reference.', 'Purposively enriched sample and small holdout; precision does not estimate production precision.', 'Some development examples reused earlier debugging cases; holdout excludes those marked as known but labels and cards share an author.', 'Manual coding of all cards; this is not evaluation of an automatic card generator.', 'Related/uncertain examples excluded from binary accuracy; no causal claim or impact on FinBot was tested.']}
 (ROOT/'comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 (ROOT/'pair_predictions.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 with (ROOT/'pair_predictions.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
