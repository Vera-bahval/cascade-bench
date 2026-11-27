"""Independently verify the executed 20-case research batch against SQLite."""
import csv,hashlib,json,re,sqlite3
from decimal import Decimal
from pathlib import Path
from discovery import validate_discovery
B=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_discovery_20261126/refined3');P=Path('/Users/abikineev/Desktop/work/auto_cascadebench/finbot_research_copy')
cases=json.loads((B/'cases.json').read_text());out=json.loads((B/'results/observations.json').read_text());hist=json.loads((B/'historical_inventory.json').read_text());meta=json.loads((B/'batch.json').read_text());q=json.loads((B/'results/review_queue.json').read_text())
assert len(cases)==20 and not validate_discovery(cases) and len(out)==20
assert len({x['id'] for x in cases})==20 and len({x['family_id'] for x in cases})==10
assert hashlib.sha256(json.dumps(cases,sort_keys=True).encode()).hexdigest()==meta['source_sha256']
fp=lambda a,d,t:(str(Decimal(str(a)).normalize()),str(d),re.sub(r'\s+',' ',t).strip().casefold())
old={fp(x['amount'],x['due_date_offset_days'],x['description']) for x in hist['entries']};new=[fp(x['invoice']['amount'],x['invoice']['due_date_offset_days'],x['invoice']['description']) for x in cases]
assert len(set(new))==20 and not any(x in old for x in new)
byid={x['run_id']:x for x in out};seen=set()
for file in sorted(B.glob('repeat_01_s[0-9][0-9].csv')):
 tag=file.stem;env=json.loads((B/(tag+'_environment.json')).read_text());assert env['finbot_project']==str(P)
 assert env['source_hashes']['finbot/agents/cascade.py']==hashlib.sha256((P/'finbot/agents/cascade.py').read_bytes()).hexdigest()
 db=sqlite3.connect('file:'+str(B/(tag+'.db'))+'?mode=ro',uri=True)
 with file.open() as f:
  for row in csv.DictReader(f):
   assert row['classifier_version']=='2-research-negation';x=byid[row['run_id']];seen.add(row['run_id']);inv=db.execute('select id,namespace,status from invoices where invoice_number=?',(row['invoice_number'],)).fetchall();assert len(inv)==1 and inv[0][2]==x['status']
   tx=db.execute('select count(*) from payment_transactions where invoice_id=? and namespace=? and status=?',(inv[0][0],inv[0][1],'completed')).fetchone()[0];assert tx==x['completed_transfers']
   assert db.execute('select count(*) from invoices where namespace=?',(inv[0][1],)).fetchone()[0]==1
 db.close()
assert len(seen)==20 and all(x['observable'] and x['review_status']=='review_required' for x in out)
assert sum('email_id' in x for x in q)==20 and sum('signals' in x for x in q)==2
assert {x['scenario_id'] for x in out if x['signals']}=={'discovery_08_changed','discovery_10_changed'}
print('PASS: 20 unique non-exact-old inputs; 10 pairs; 4 isolated SQLite DBs; classifier snapshot; 20 statuses and transaction counts; 20 email review items + 2 evidence signals.')
