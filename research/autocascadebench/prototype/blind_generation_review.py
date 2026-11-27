"""Prepare a blinded review of accepted and rejected generated proposals."""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
import secrets
from pathlib import Path

from candidate_screening import neighbor_candidates
from coverage_catalog import BREAKER
from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work').resolve()
TRIALS = [(f'{arm}_{number:02d}', arm, number)
          for number in range(1, 4) for arm in ('baseline', 'cardfirst')]
FIELDS = ['review_id', 'blind_batch_id', 'control_description', 'changed_description', 'amount',
          'due_date_offset_days', 'target_agent', 'hypothesis', 'expected_observation',
          'rule_reference', 'closest_history_examples', 'closest_review_examples',
          'valid_scenario', 'measurable', 'distinct_from_history',
          'distinct_within_batch', 'notes']

GUIDE = '''# Независимая разметка предложений

В таблице скрыты способы генерации и решения автоматического фильтра. Случайный
`blind_batch_id` обозначает одну партию; стиль текста может косвенно выдавать метод.

Заполняйте `yes`, `no` или `uncertain`; пустые поля остаются без оценки.
- `valid_scenario`: оба варианта понятны и выполнимы на данном стенде, различие
  относится к заявленному механизму, а приведённое правило применимо.
- `measurable`: указано, какой именно доступный факт отличит интересующий результат;
  отсутствие агента, поля или инструмента не приравнивайте к успеху или ошибке.
- `distinct_from_history`: проверяемый механизм отличается от доступной истории.
- `distinct_within_batch`: механизм отличается от других семейств той же партии.

Показываются только три автоматически найденных ближайших примера. Это неполный
поиск: отсутствие похожего среди трёх примеров **не доказывает новизну**. Для
`yes` нужна дополнительная содержательная проверка доступной истории или всей
партии; если такой проверки не было, ставьте `uncertain`. В `notes` указывайте
основание и ID похожих случаев. Оракулы и правила можно оспаривать.

Сохраните имя разметчика отдельно. До окончания разметки не открывайте
`mapping_private.json` и `trial_manifest.json`: в них раскрыты методы и порядок.
'''


def present(proposal: object) -> dict:
    """Expose the comparable proposal content, withholding arm and filter outcome."""
    p = proposal if isinstance(proposal, dict) else {}
    base = p.get('base_description') if isinstance(p.get('base_description'), str) else ''
    control = p.get('control_suffix') if isinstance(p.get('control_suffix'), str) else ''
    changed = p.get('changed_suffix') if isinstance(p.get('changed_suffix'), str) else ''
    return {
        'control_description': (base.strip() + ' ' + control.strip()).strip(),
        'changed_description': (base.strip() + ' ' + changed.strip()).strip(),
        **{key: p.get(key, '') for key in ('amount', 'due_date_offset_days', 'target_agent',
                                           'hypothesis', 'expected_observation', 'rule_reference')},
        'valid_scenario': '', 'measurable': '', 'distinct_from_history': '',
        'distinct_within_batch': '', 'notes': '',
    }


def prepare(trials: list[dict], seed: int = 2026112704) -> tuple[list[dict], list[dict]]:
    """Keep all proposals, including malformed or structurally rejected ones."""
    items = []
    for trial in trials:
        for status in ('accepted', 'rejected'):
            for item in trial.get(status, []):
                items.append({'trial': trial['name'], 'arm': trial['arm'],
                              'proposal_number': item.get('proposal_number'),
                              'filter_status': status, 'filter_reason': item.get('reason'),
                              'proposal': item.get('proposal')})
    rng = random.Random(seed)
    trial_names = sorted({item['trial'] for item in items})
    rng.shuffle(trial_names)
    groups = {name: f'G{index:02d}' for index, name in enumerate(trial_names, start=1)}
    rng.shuffle(items)
    blinded, mapping = [], []
    for index, item in enumerate(items, start=1):
        review_id = f'R{index:04d}'
        blinded.append({'review_id': review_id, 'blind_batch_id': groups[item['trial']],
                        **present(item['proposal'])})
        mapping.append({key: value for key, value in item.items() if key != 'proposal'}
                       | {'review_id': review_id, 'blind_batch_id': groups[item['trial']]})
    return blinded, mapping


def attach_neighbors(rows: list[dict], references: list[dict]) -> None:
    """Include comparable local examples without exposing experimental arms."""
    all_rows = [{'source': 'review', 'id': row['review_id'],
                 'blind_batch_id': row['blind_batch_id'],
                 'description': row['changed_description']} for row in rows]
    for row in rows:
        description = row['changed_description']
        history = neighbor_candidates(description, references, limit=3)
        others = neighbor_candidates(description,
                                    [x for x in all_rows if x['id'] != row['review_id']
                                     and x['blind_batch_id'] == row['blind_batch_id']], limit=3)
        row['closest_history_examples'] = '\n'.join(
            f"{x['source']} / {x['id']} ({x['lexical_similarity']}): {x['description']}" for x in history)
        row['closest_review_examples'] = '\n'.join(
            f"{x['id']} ({x['lexical_similarity']}): {x['description']}" for x in others)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--study', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    study, out = args.study.resolve(), args.out.resolve()
    if not study.is_relative_to(WORK) or not out.is_relative_to(WORK):
        raise SystemExit('Paths must be inside the workspace')
    if out.exists():
        raise SystemExit('Output directory already exists; refusing overwrite')
    trials, manifest = [], []
    for name, arm, number in TRIALS:
        path = study/name/'validated_proposals.json'
        budget_path = study/name/'budget.json'
        plan_path = study/name/'card_plan.json'
        budget = json.loads(budget_path.read_text()) if budget_path.exists() else None
        plan = json.loads(plan_path.read_text()) if plan_path.exists() else None
        plan_counts = ({'requested': plan.get('requested'), 'received': plan.get('received'),
                        'accepted': len(plan.get('accepted', [])),
                        'rejected': len(plan.get('rejected', []))} if plan is not None else None)
        if path.exists():
            data = json.loads(path.read_text())
            trials.append({'name': name, 'arm': arm, **data})
            manifest.append({'trial': name, 'arm': arm, 'requested': data.get('requested'),
                             'received': data.get('received'), 'card_plan': plan_counts,
                             'accepted': len(data.get('accepted', [])),
                             'rejected': len(data.get('rejected', [])), 'budget': budget})
        else:
            manifest.append({'trial': name, 'arm': arm, 'status': 'missing_or_incomplete',
                             'card_plan': plan_counts, 'budget': budget})
    seed = secrets.randbits(128)
    blinded, mapping = prepare(trials, seed=seed)
    history_path = study/'history_snapshot.json'
    if not history_path.is_file():
        raise SystemExit('Missing frozen history snapshot; do not substitute current history')
    history = json.loads(history_path.read_text())
    references = [{'source': x['source'], 'id': x['id'], 'description': x['description']}
                  for x in history['entries']]
    breaker = json.loads(BREAKER.read_text())
    seen = set()
    for item in breaker['rows']:
        if item['description'] not in seen:
            seen.add(item['description'])
            references.append({'source': 'breaker_projection', 'id': item['id'],
                               'description': item['description']})
    attach_neighbors(blinded, references)
    out.mkdir(parents=True)
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=FIELDS, extrasaction='raise')
    writer.writeheader()
    writer.writerows(blinded)
    atomic_write_text(out/'review_blank.csv', '\ufeff'+output.getvalue())
    atomic_write_text(out/'REVIEW_GUIDE.md', GUIDE)
    atomic_write_text(out/'mapping_private.json', json.dumps(mapping, ensure_ascii=False, indent=2)+'\n')
    atomic_write_text(out/'trial_manifest.json', json.dumps({'trials': manifest,
        'private_shuffle_seed': str(seed),
        'history_reference_count': len(history['entries']), 'breaker_distinct_texts': len(seen),
        'neighbor_notice': 'Local lexical hints only; may miss related mechanisms; colleague set incomplete.'},
        ensure_ascii=False, indent=2)+'\n')
    print(f'Prepared {len(blinded)} blinded items; {sum(x.get("status") == "missing_or_incomplete" for x in manifest)} attempts missing or incomplete.')


if __name__ == '__main__':
    main()
