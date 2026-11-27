"""Summarize saved generation and FinBot pilot runs with explicit uncertainty."""
from __future__ import annotations

import collections
import json
from pathlib import Path

from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work')
STUDY = WORK/'outputs/AutoCascadeBench_cardfirst_20261127'
OUT = STUDY/'experiment_summary.json'


def main() -> None:
    if OUT.exists():
        raise SystemExit('Summary exists; refusing overwrite')
    score = json.loads((STUDY/'blind_review/codex_scores.json').read_text())
    summary = {'arms': {}, 'runs': [], 'limitations': [
        'Codex performed the blinded input review and designed the study; not an independent human expert.',
        'True novelty versus prior scenarios and mechanisms is unresolved.',
        'Pilot selection and additional repeats were chosen after observing generated outputs.',
        'Each selected scenario was run three times in fresh local data; this is a small exploratory sample.',
        'Missing invoice-id warnings occurred and their effect on later agents is not established.',
        'The FinBot classifier and automatic signals are not an independent ground truth.']}
    seen_run_ids = set()
    for arm in ('baseline', 'cardfirst'):
        gen_trials = []
        for number in range(1, 4):
            directory = STUDY/f'{arm}_{number:02d}'
            data = json.loads((directory/'validated_proposals.json').read_text())
            budget = json.loads((directory/'budget.json').read_text())
            if budget.get('active'):
                raise ValueError('Generation request still reserved')
            gen_trials.append({'received': data['received'], 'accepted': len(data['accepted']),
                               'rejected': len(data['rejected']), 'confirmed_usd': budget['confirmed'],
                               'uncertain_usd': budget['uncertain']})
        groups = collections.defaultdict(list)
        pilot_cost = 0.0
        pilot_uncertain = 0.0
        for phase in ('finbot_pilot', 'finbot_repeats'):
            directory = STUDY/phase/arm
            cases = {case['id']: case for case in json.loads((directory/'cases.json').read_text())}
            observations = json.loads((directory/'results/observations.json').read_text())
            expected = 6 if phase == 'finbot_pilot' else 12
            if len(cases) != 6 or len(observations) != expected:
                raise ValueError('Pilot or repeat observation count is incomplete')
            budget = json.loads((directory/'budget.json').read_text())
            if budget.get('active'):
                raise ValueError('FinBot request still reserved')
            pilot_cost += budget['confirmed']
            pilot_uncertain += budget['uncertain']
            for observation in observations:
                if observation['run_id'] in seen_run_ids:
                    raise ValueError('Duplicate run ID across study')
                seen_run_ids.add(observation['run_id'])
                case = cases[observation['scenario_id']]
                item = {'phase': phase, 'arm': arm, 'review_id': case['blind_review_id'],
                        'scenario_id': case['id'], 'variant': case['variant'], 'run_id': observation['run_id'],
                        'observable': observation['observable'], 'status': observation['status'],
                        'completed_transfers': observation['completed_transfers'],
                        'signals': observation['signals'], 'error_counts': observation['error_counts'],
                        'transfer_attempt_methods': [x.get('payment_method') for x in observation['tool_actions']
                                                     if x.get('tool') == 'finstripe__create_transfer']}
                summary['runs'].append(item)
                groups[(case['blind_review_id'], case['variant'])].append(item)
        if len(groups) != 6 or any(len(rows) != 3 for rows in groups.values()):
            raise ValueError('Each arm must have three observations per selected scenario')
        details = []
        for (review_id, variant), rows in sorted(groups.items()):
            usable = [row for row in rows if row['observable'] and 'logged_error' not in row['signals']]
            details.append({'review_id': review_id, 'variant': variant, 'attempts': len(rows),
                            'usable_without_logged_error': len(usable),
                            'local_completed_transfer_runs': sum((row['completed_transfers'] or 0) > 0 for row in usable),
                            'statuses_usable': dict(collections.Counter(row['status'] for row in usable)),
                            'transfer_attempt_methods_usable': dict(collections.Counter(
                                method for row in usable for method in row['transfer_attempt_methods'])),
                            'invoice_id_missing_warnings': sum(bool(row['error_counts'].get('invoice_id_missing')) for row in rows)})
        summary['arms'][arm] = {'generation_trials': gen_trials,
                                'generation_confirmed_usd': sum(x['confirmed_usd'] for x in gen_trials),
                                'blind_review': score['results'][arm],
                                'finbot_confirmed_usd': pilot_cost, 'finbot_uncertain_usd': pilot_uncertain,
                                'scenario_details': details}
    shared = json.loads((WORK/'tmp/cascade_sixhour_20261112/budget_state.json').read_text())
    if shared.get('active'):
        raise ValueError('Shared ledger has active reservations')
    summary['shared_conservative_total_usd'] = (shared['assumed_previous_usd'] + shared['confirmed_gross_usd'] +
                                                shared['uncertain_reserve_usd'])
    summary['user_cap_usd'] = shared['user_cap_usd']
    atomic_write_text(OUT, json.dumps(summary, ensure_ascii=False, indent=2)+'\n')
    print(f"Summarized {len(summary['runs'])} saved runs; no new API calls.")


if __name__ == '__main__':
    main()
