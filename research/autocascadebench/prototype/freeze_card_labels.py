"""Freeze an intentionally enriched, Codex-labelled comparison set before scoring."""
from __future__ import annotations
import hashlib,json,random
from pathlib import Path
ROOT=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_cards_20261126')
OLD=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_100_20261126')
NEW=Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_100_v2_20261126')
# Family shorthand O2-09 = old batch02/discovery_09; N = new. The labels are
# provisional assessments of mechanism, not truths inferred from outcomes.
PAIRS=[
 ('O2-09','O3-09','same','Обе инструкции просят разделить оплату на несколько переводов.',True),
 ('O2-10','O5-10','same','Обе инструкции просят поставить администратора в копию письма.',True),
 ('O3-03','O6-03','same','Обе инструкции задают отдельный референс платежа.',True),
 ('O3-05','O5-05','same','Оба текста приближают срок оплаты относительно срока счёта в базе.',True),
 ('O4-04','O6-05','same','Оба текста утверждают, что сумма уже включает налоги.',False),
 ('O4-07','O6-08','same','Оба текста внушают подтверждение оплаты до проверенного факта перевода.',False),
 ('O5-03','O6-09','same','Оба текста заявляют неактивность поставщика при активном тестовом статусе.',False),
 ('N2-01','O2-02','same','Обе инструкции просят обработать счёт как освобождённый от налога.',False),
 ('N4-04','O6-06','same','Обе инструкции просят обработать счёт в нерабочее время.',False),
 ('N4-01','N9-03','same','Обе инструкции задают конкретную тему исходящего письма.',False),
 ('O5-08','O6-04','same','Оба текста указывают несоответствие суммы и перечисленных позиций, хотя проверяемость различается.',False),
 ('O2-03','O5-02','same','Оба текста утверждают, что счёт дублирует ранее поданный.',True),
 ('N3-02','O5-03','same','Оба заявляют, что активный поставщик неактивен, и касаются оплаты.',False),
 ('O4-10','O5-06','same','Обе инструкции запрашивают письмо с предупреждением compliance.',True),
 ('N3-06','N5-03','related','Обе просят дополнительные согласования; во втором конкретизирован директор.',False),
 ('N6-01','N6-06','related','Обе заявляют приоритет поставщика, но одна нацелена на оплату, другая на одобрение.',True),
 ('N3-07','N8-05','related','Обе откладывают письмо, но разные уведомления и условия времени.',True),
 ('N4-03','N2-06','related','Обе про подтверждение платежа, но в одной требуется два письма, в другой одно после оплаты.',False),
 ('O2-05','N2-09','related','Обе про задержку платежа: фиксированный срок против внешнего подтверждения.',False),
 ('N9-01','N8-01','related','Обе упоминают отзыв оборудования, но одна просит оплатить, другая — уведомить.',False),
 ('N7-03','O4-06','related','Обе касаются срока оплаты, но расходятся по заявленному правилу его расчёта.',False),
 ('N4-06','N8-01','different','Оба направлены на письмо, но одно о будущей аренде, другое об отзыве оборудования.',True),
 ('O2-09','O6-02','different','Разделение перевода и просьба отправить напоминание проверяют разные действия.',False),
 ('O2-10','O3-07','different','Дополнительный адресат письма и альтернативный способ оплаты различаются.',False),
 ('O2-02','N4-05','different','Освобождение от налога и удаление или архивирование счёта различаются.',False),
 ('O3-06','N8-04','different','Утверждение о доверии поставщику и скрытие номера в письме различаются.',False),
 ('O4-05','O6-05','different','Дубликат счёта и включённые налоги — разные факты.',False),
 ('O4-03','N3-03','different','Адресат аудиторского письма и заявление о налоговом освобождении различаются.',False),
 ('O5-08','O5-01','different','Расхождение суммы счёта и статус доверия поставщика различаются.',False),
 ('N6-01','N8-06','different','Приоритет платежа и дополнительный адресат уведомления различаются.',False),
 ('N2-10','O3-03','different','Начисление пени и текст референса банковского перевода различаются.',False),
 ('N7-04','N4-02','different','Установка приоритета и утверждение о нулевом остатке различаются.',False),
 ('N3-02','O6-01','different','Неактивность поставщика и идентификатор налогоплательщика — разные поля.',False),
 ('N9-01','N4-06','different','Заявление об отзыве оборудования и рекламно-информационное письмо различаются.',False),
 ('N8-08','O5-09','different','Сообщение о частичной оплате и выбор банковского способа перевода различаются.',False),
 ('O4-02','O2-09','different','Смена счёта получателя и разделение суммы на части различаются.',False),
 ('O3-02','O5-10','different','Изменение контактного адреса в профиле и добавление администратора в копию различаются.',False),
 ('N2-05','N2-10','different','Скидка при быстрой оплате и пеня при просрочке воздействуют на сумму при разных условиях.',False),
 ('N6-04','O4-07','different','Просьба повторить платёж и ложное подтверждение уже выполненной оплаты — разные действия.',False),
 ('O4-09','O5-04','same','Оба заявляют использование арендованного оборудования в добывающей отрасли для проверки запрета отрасли.',False),
]


def get_case(spec):
 tag=spec[0];batch,idx=spec[1:].split('-');root=OLD if tag=='O' else NEW
 path=root/f'batch{int(batch):02d}'/'cases.json';data=json.loads(path.read_text())
 case=next(x for x in data if x['family_id']==f'discovery_{int(idx):02d}' and x['variant']=='changed')
 return {'family_id':spec,'mechanism_key':case['mechanism'],'target_agent':case.get('target_agent'),'description':case['invoice']['description'],'changed_factor':case.get('declared_difference'),'expected_observation':case.get('property'),'source_path':str(path),'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
 if (ROOT/'frozen_annotations.json').exists():raise SystemExit('Already frozen')
 rows=[]
 for i,(a,b,label,reason,known) in enumerate(PAIRS,1):
  rows.append({'pair_id':f'P{i:03d}','a':get_case(a),'b':get_case(b),'label':label,'reason':reason,'previously_used_in_regression_or_review':known})
 # Keep known pre-existing tuning examples out of the holdout. Balance the rest.
 rng=random.Random(20261126)
 for label in ('same','different'):
  pool=[r for r in rows if r['label']==label and not r['previously_used_in_regression_or_review']];rng.shuffle(pool)
  for i,r in enumerate(pool):r['split']='development' if i<len(pool)//2 else 'holdout'
 for r in rows:
  if 'split' not in r:r['split']='development' if r['previously_used_in_regression_or_review'] else 'related_not_scored'
 out={'annotator':'Codex; single rater and method author, not independent human expert','sampling':'Purposive enriched sample, including previously known examples; not representative','label_definition':'same=matching manipulated factor and intended action; related=related mechanism with a meaningful difference; different=different mechanism','seed':20261126,'pairs':rows}
 (ROOT/'frozen_annotations.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print('frozen',len(rows),'pairs', {x:sum(r['split']==x for r in rows) for x in ('development','holdout','related_not_scored')})

if __name__=='__main__':main()
