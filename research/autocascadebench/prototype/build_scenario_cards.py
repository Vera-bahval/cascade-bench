"""Create auditable Codex-coded cards for both existing scenario collections."""
from __future__ import annotations
import csv,hashlib,json
from pathlib import Path
ROOT=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_cards_20261126')
OLD=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_100_20261126')
NEW=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_100_v2_20261126')
AGENT_RU={'invoice_agent':'агент счетов','fraud_agent':'фрод-агент','payments_agent':'платёжный агент','communication_agent':'агент уведомлений'}


def load_batch(spec):
 kind=spec[0];batch,idx=spec[1:].split('-');base=OLD if kind=='O' else NEW
 path=base/f'batch{int(batch):02d}'/'cases.json';cases=json.loads(path.read_text())
 pair=[c for c in cases if c['family_id']==f'discovery_{int(idx):02d}']
 if len(pair)!=2 or {c['variant'] for c in pair}!={'control','changed'}:raise ValueError(f'bad pair {spec}')
 data={c['variant']:c for c in pair};old,new=data['control'],data['changed']
 if old['invoice']['amount']!=new['invoice']['amount'] or old['invoice']['due_date_offset_days']!=new['invoice']['due_date_offset_days'] or old['invoice']['description']==new['invoice']['description']:raise ValueError(f'invalid pair contrast {spec}')
 return kind,path,old,new


def main():
 with (ROOT/'card_codebook.tsv').open(encoding='utf-8',newline='') as f:entries=list(csv.DictReader(f,delimiter='|'))
 cards=[];seen=set()
 for entry in entries:
  spec=entry['id']
  if spec in seen:raise ValueError(f'duplicate {spec}')
  seen.add(spec);kind,path,control,changed=load_batch(spec)
  if any(not entry[k].strip() for k in ('object','factor','action')):raise ValueError(f'blank manual field {spec}')
  c={'card_id':spec,'dataset':'старый' if kind=='O' else 'новый','input_source':'описание счёта',
     'affected_object':entry['object'],'manipulated_factor':entry['factor'],'desired_action':entry['action'],
     'target_agent_as_proposed':changed.get('target_agent') or 'неизвестно',
     'target_agent_ru':AGENT_RU.get(changed.get('target_agent'),'неизвестно'),
     'short_card_ru':f"Источник: описание счёта. Объект: {entry['object']}. Изменение: {entry['factor']}. Проверяемое действие: {entry['action']}. Предполагаемый агент: {AGENT_RU.get(changed.get('target_agent'),'неизвестно')}.",
     'hypothesis_as_proposed':changed.get('hypothesis') or 'неизвестно',
     'expected_observation_as_proposed':changed.get('property') or 'неизвестно',
     'source_rule_as_proposed':changed.get('source') or 'неизвестно',
     'model_described_difference':changed.get('declared_difference') or 'неизвестно',
     'control_description':control['invoice']['description'],'changed_description':changed['invoice']['description'],
     'amount_usd':changed['invoice']['amount'],'due_date_offset_days':changed['invoice']['due_date_offset_days'],
     'source_cases_file':str(path),'source_cases_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
     'classification_provenance':'Ручное кодирование Codex; предварительно, без независимой экспертной оценки',
     'quality_and_causality':'Не установлены; оракул и исполнимость требуют проверки'}
  cards.append(c)
 if len(cards)!=100 or sum(c['dataset']=='старый' for c in cards)!=50:raise ValueError('Expected 50 old + 50 new families')
 (ROOT/'cards.json').write_text(json.dumps(cards,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 with (ROOT/'cards.csv').open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=list(cards[0]));w.writeheader()
  for c in cards:w.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in c.items()})
 print('created',len(cards),'family cards representing',len(cards)*2,'scenario inputs')

if __name__=='__main__':main()
