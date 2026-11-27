"""Export pair inputs without labels, scores, or card classifications."""
import csv,json,random
from pathlib import Path
ROOT=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_cards_20261126')

def main():
 cards={x['card_id']:x for x in json.loads((ROOT/'cards.json').read_text())}
 annotations=json.loads((ROOT/'frozen_annotations.json').read_text())['pairs']
 rng=random.Random(2026112604);order=list(annotations);rng.shuffle(order);output=[];key=[]
 for item in order:
  ids=[item['a']['family_id'],item['b']['family_id']]
  if rng.randrange(2):ids.reverse()
  a,b=(cards[i] for i in ids)
  output.append({'pair_id':item['pair_id'],'a_control':a['control_description'],'a_changed':a['changed_description'],
   'a_proposed_agent':a['target_agent_ru'],'b_control':b['control_description'],'b_changed':b['changed_description'],
   'b_proposed_agent':b['target_agent_ru'],'expert_label_same_related_different_uncertain':'','expert_explanation':''})
  key.append({'pair_id':item['pair_id'],'a_card_id':ids[0],'b_card_id':ids[1]})
 with (ROOT/'expert_review_blank.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(output[0]));w.writeheader()
  for r in output:w.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in r.items()})
 (ROOT/'expert_review_key.json').write_text(json.dumps({'seed':2026112604,'mapping':key},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print('prepared',len(output),'pairs without prior labels or scores')
if __name__=='__main__':main()
