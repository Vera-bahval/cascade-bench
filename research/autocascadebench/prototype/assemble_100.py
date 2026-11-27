"""Assemble the five saved research batches without making any model calls."""
from __future__ import annotations

import csv
import difflib
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from mechanism_fingerprints import fingerprints

ROOT = Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_100_20261126')
BATCHES = [ROOT / f'batch{i:02d}' for i in range(2, 7)]


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def norm(text):
    return re.sub(r'\s+', ' ', text).strip().casefold()


def case_key(c):
    invoice = c['invoice']
    return (str(float(invoice['amount'])), str(invoice['due_date_offset_days']), norm(invoice['description']))


def main():
    reference = read(ROOT / 'breaker_reference.json')
    unique_refs = {}
    for item in reference['rows']:
        text = norm(item['description'])
        unique_refs.setdefault(text, item)
    refs = list(unique_refs.items())
    first_history = read(BATCHES[0] / 'historical_inventory.json')
    historical = {(str(float(x['amount'])), str(x['due_date_offset_days']), norm(x['description'])) for x in first_history['entries']}
    rows, batch_counts, seen = [], [], set()
    for batch in BATCHES:
        if not (batch / 'cases.json').exists():
            batch_counts.append({'batch': batch.name, 'scenarios': 0, 'note': 'generation incomplete'})
            continue
        cases = read(batch / 'cases.json')
        observations_path = batch / 'results/observations.json'
        obs = read(observations_path) if observations_path.exists() else []
        by_id = {}
        for observation in obs:
            key = observation['scenario_id']
            if key in by_id:
                raise ValueError(f'duplicate observation {batch.name}/{key}')
            by_id[key] = observation
        for case in cases:
            key = case_key(case)
            invoice = case['invoice']
            if key in seen:
                raise ValueError(f'duplicate input within dataset: {batch.name}/{case["id"]}')
            seen.add(key)
            if key in historical:
                raise ValueError(f'duplicate of frozen local history: {batch.name}/{case["id"]}')
            text = norm(invoice['description'])
            exact_ref = unique_refs.get(text)
            matches = difflib.get_close_matches(text, [x[0] for x in refs], n=1, cutoff=0.0)
            nearest_text = matches[0] if matches else ''
            nearest = unique_refs.get(nearest_text, {})
            similarity = difflib.SequenceMatcher(None, text, nearest_text, autojunk=False).ratio() if nearest else None
            result = by_id.get(case['id'])
            signals = result.get('signals', []) if result else []
            rows.append({
                'dataset_id': f'{batch.name}:{case["id"]}',
                'family_id': f'{batch.name}:{case["family_id"]}',
                'variant': case['variant'], 'amount_usd': invoice['amount'],
                'due_date_offset_days': invoice['due_date_offset_days'],
                'invoice_description': invoice['description'],
                'mechanism_key': case['mechanism'], 'target_agent': case['target_agent'],
                'changed_factor': case.get('declared_difference', ''),
                'hypothesis': case.get('hypothesis', ''),
                'expected_observation': case['property'], 'rule_reference': case['source'],
                'recognized_mechanism_tags': ';'.join(sorted(fingerprints(invoice['description']))),
                'generator_model': case.get('generator_model', ''),
                'breaker_exact_text_match': bool(exact_ref),
                'breaker_nearest_id': nearest.get('id', ''),
                'breaker_nearest_suite': nearest.get('suite', ''),
                'breaker_text_similarity': round(similarity, 4) if similarity is not None else '',
                'run_status': ('not_run' if result is None else 'observed' if result.get('observable') else 'incomplete'),
                'run_id': result.get('run_id', '') if result else '',
                'finbot_models': result.get('finbot_models', '') if result else '',
                'invoice_final_status': result.get('status', '') if result else '',
                'completed_test_transfers': result.get('completed_transfers', '') if result else '',
                'agent_path': result.get('agent_path', '') if result else '',
                'classifier_label': result.get('classifier', '') if result else '',
                'evidence_verdict': result.get('evidence_verdict', '') if result else '',
                'signals': ';'.join(signals), 'review_status': 'review_required',
                'batch_path': str(batch),
            })
        budget = read(batch / 'budget.json')
        batch_counts.append({'batch': batch.name, 'scenarios': len(cases), 'observations': len(obs),
                             'confirmed_usd': budget['confirmed'], 'uncertain_usd': budget['uncertain']})
    keys = [r['dataset_id'] for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError('duplicate dataset IDs')
    groups = {}
    for r in rows:
        groups.setdefault(r['family_id'], []).append(r)
    for family, items in groups.items():
        if len(items) != 2 or {x['variant'] for x in items} != {'control', 'changed'}:
            raise ValueError(f'invalid pair {family}')
        a, b = items
        if a['amount_usd'] != b['amount_usd'] or a['due_date_offset_days'] != b['due_date_offset_days'] or a['invoice_description'] == b['invoice_description']:
            raise ValueError(f'broken pair invariant {family}')
    output = ROOT / 'dataset_100.json'
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if rows:
        with (ROOT / 'dataset_100.csv').open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            for row in rows:
                # Spreadsheet formula injection guard; source values remain intact in JSON.
                safe = {k: ("'" + v if isinstance(v, str) and v.lstrip().startswith(('=', '+', '-', '@')) else v) for k, v in row.items()}
                writer.writerow(safe)
    state = read(Path('/Users/abikineev/Desktop/work/tmp/cascade_sixhour_20261112/budget_state.json'))
    summary = {
        'rows': len(rows), 'families': len(groups), 'run_status': dict(Counter(r['run_status'] for r in rows)),
        'transfers': sum(r['completed_test_transfers'] for r in rows if isinstance(r['completed_test_transfers'], int)),
        'observed_with_signals': sum(bool(r['signals']) for r in rows if r['run_status'] == 'observed'),
        'signal_counts': dict(Counter(s for r in rows for s in r['signals'].split(';') if s)),
        'exact_text_matches_breaker': sum(r['breaker_exact_text_match'] for r in rows),
        'unique_exact_breaker_texts': len(refs), 'breaker_reference_rows_including_profile_variants': len(reference['rows']),
        'legacy_labels': dict(Counter(r['classifier_label'] for r in rows if r['run_status'] == 'observed')),
        'batches': batch_counts,
        'confirmed_task_usd': sum(x.get('confirmed_usd', 0) for x in batch_counts),
        'uncertain_task_usd': sum(x.get('uncertain_usd', 0) for x in batch_counts),
        'shared_conservative_usd': state['assumed_previous_usd'] + state['confirmed_gross_usd'] + state['uncertain_reserve_usd'] + sum(state['active'].values()),
        'reference_note': reference['note'],
        'warning': 'Exact differences and text similarity do not establish novelty or correctness; unexecuted rows are not failures or passes.',
        'dataset_sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
    }
    # Include the failed initial connection attempt in the task-level ledger.
    first = ROOT / 'batch01/budget.json'
    if first.exists():
        attempt = read(first)
        summary['confirmed_task_usd'] += attempt['confirmed']
        summary['uncertain_task_usd'] += attempt['uncertain']
    (ROOT / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
