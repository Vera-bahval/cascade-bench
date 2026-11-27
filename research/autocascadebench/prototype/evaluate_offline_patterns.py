"""Check existing automatic pattern extraction without model calls or changed labels."""
from __future__ import annotations
import collections,csv,json
from pathlib import Path
from mechanism_fingerprints import pair_fingerprints

BASE=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_cards_20261126')
OUT=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_blind_review_20261127')


def tags(card):
 path=Path(card['source_cases_file']); items=json.loads(path.read_text());fid=f"discovery_{int(card['card_id'].split('-')[1]):02d}"
 pair=[x for x in items if x.get('family_id')==fid]
 if len(pair)!=2:raise ValueError('Wrong pair '+card['card_id'])
 return pair_fingerprints(pair)


def metrics(rows):
 c=collections.Counter()
 for r in rows:
  truth=r['reference_label']=='same';p=r['auto_pattern_prediction']
  if p=='uncertain':c['abstain_same' if truth else 'abstain_different']+=1
  elif truth:c['tp' if p=='same' else 'fn']+=1
  else:c['fp' if p=='same' else 'tn']+=1
 tp,fp,fn,tn,ap,an=(c[k] for k in ('tp','fp','fn','tn','abstain_same','abstain_different'))
 return {'n':len(rows),'tp':tp,'fp':fp,'fn':fn,'tn':tn,'abstain_same':ap,'abstain_different':an,'coverage':(tp+fp+fn+tn)/len(rows) if rows else None,'precision':tp/(tp+fp) if tp+fp else None,'recall_including_abstentions':tp/(tp+fn+ap) if tp+fn+ap else None}


def main():
 cards={x['card_id']:x for x in json.loads((BASE/'cards.json').read_text())}
 saved=json.loads((BASE/'pair_predictions.json').read_text());cache={k:tags(v) for k,v in cards.items()};rows=[]
 for r in saved:
  a,b=cache[r['scenario_a']],cache[r['scenario_b']]
  prediction=('uncertain' if not a or not b else 'same' if a&b else 'different')
  rows.append({'pair_id':r['pair_id'],'scenario_a':r['scenario_a'],'scenario_b':r['scenario_b'],'split':r['split'],'reference_label':r['reference_label'],'a_tags':sorted(a),'b_tags':sorted(b),'auto_pattern_prediction':prediction,'manual_card_prediction':r['card_prediction'],'embedding_prediction':r['embedding_prediction']})
 test=[r for r in rows if r['split']=='holdout' and r['reference_label'] in ('same','different')]
 development=[r for r in rows if r['split']=='development' and r['reference_label'] in ('same','different')]
 result={'description':'Existing rule-based automatic extraction; same if both have overlapping recognized labels, different only if both have known non-overlapping labels, otherwise uncertain.','development':metrics(development),'holdout':metrics(test),'labels_for_all_cards':len(cache),'cards_with_any_recognized_label':sum(bool(v) for v in cache.values()),'limitations':['Same 13-pair holdout and same Codex reference labels as before; not an independent expert assessment.','Some rules were developed using earlier samples; current labels are not a ground truth.','Abstentions count as uncovered and as not found in recall; no silent promotion to different.','Only known patterns are assessed; many relevant situations have no label.']}
 (OUT/'offline_pattern_metrics.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
 (OUT/'offline_pattern_pairs.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
 with (OUT/'offline_pattern_pairs.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader()
  for r in rows:w.writerow({**r,'a_tags':';'.join(r['a_tags']),'b_tags':';'.join(r['b_tags'])})
 print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
