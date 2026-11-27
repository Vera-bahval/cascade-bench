"""Translate fallible model critique into a conservative pre-run candidate gate."""
from __future__ import annotations
import argparse,json
from pathlib import Path

def eligible_review(review, novelty_policy):
 checks=('source_grounded','realizable','measurable','mechanism_distinct')
 eligible=review.get('verdict')=='promising' and all(review.get(k) is True for k in checks)
 if novelty_policy=='unseen':return eligible and review.get('novelty_against_history')=='new'
 if novelty_policy=='research':return eligible and review.get('novelty_against_history') in ('new','uncertain')
 return eligible

def main():
 p=argparse.ArgumentParser();p.add_argument('--batch',required=True);p.add_argument('--critic',default='critic_raw.json');p.add_argument('--output',default='mechanism_audit.json');args=p.parse_args();b=Path(args.batch).resolve()
 if any(Path(x).name!=x or not x.endswith('.json') for x in (args.critic,args.output)):raise SystemExit('Use JSON filenames within the batch')
 out=b/args.output
 if out.exists():raise SystemExit('Audit already exists')
 source=json.loads((b/'validated_proposals.json').read_text());critic=json.loads((b/args.critic).read_text());byid={x.get('proposal_number'):x for x in critic.get('reviews',[])};rows=[]
 for item in source['accepted']:
  n=item['proposal_number'];r=byid.get(n,{})
  eligible=eligible_review(r,source.get('novelty_policy'))
  rows.append({'proposal_number':n,'mechanism_key':item['proposal']['mechanism_key'],'decision':'eligible' if eligible else 'reject','reason':'; '.join(str(x) for x in r.get('reasons',[])) or 'Missing or incomplete critic review','critic_review':r})
 data={'reviewer':'automated model screening; NOT human validation','critic_file':args.critic,'criteria':'All four critique booleans and promising verdict; unseen requires new, research allows uncertain but rejects repeated. All outputs require review. Critic can approve unsound proposals or overlook near neighbours.','entries':rows}
 out.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');print('model gate eligible',sum(x['decision']=='eligible' for x in rows),'of',len(rows),'— all remain review_required')
if __name__=='__main__':main()
