"""Select matched pilot batches from the blinded, preliminary review."""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import secrets
from pathlib import Path

from discovery import validate_discovery
from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work')
STUDY = WORK/'outputs/AutoCascadeBench_cardfirst_20261127'
OUT = STUDY/'finbot_pilot'
FINBOT = WORK/'auto_cascadebench/finbot_research_copy'


def pick(rows: list[dict], mapping: list[dict]) -> list[dict]:
    """Choose one reviewed, structurally accepted family per arm and trial."""
    by_id = {item['review_id']: item for item in mapping}
    if len(by_id) != len(mapping) or {r['review_id'] for r in rows} != set(by_id):
        raise ValueError('Review IDs do not match private mapping')
    selected = []
    for arm in ('baseline', 'cardfirst'):
        for number in range(1, 4):
            trial = f'{arm}_{number:02d}'
            eligible = [r for r in rows if by_id[r['review_id']]['trial'] == trial
                        and by_id[r['review_id']]['filter_status'] == 'accepted'
                        and r['valid_scenario'] == 'yes' and r['measurable'] == 'yes']
            if not eligible:
                raise ValueError(f'No eligible family in {trial}; do not silently substitute')
            chosen = min(eligible, key=lambda row: hashlib.sha256(row['review_id'].encode()).hexdigest())
            selected.append({'review_id': chosen['review_id'], **by_id[chosen['review_id']],
                             'eligible_in_trial': len(eligible)})
    return selected


def build_batch(arm: str, selected: list[dict]) -> tuple[list[dict], dict]:
    mode = 'discovery' if arm == 'baseline' else 'card_first'
    cases = []
    for number, item in enumerate((x for x in selected if x['arm'] == arm), start=1):
        source = json.loads((STUDY/item['trial']/'validated_proposals.json').read_text())
        matches = [p for p in source['accepted'] if p['proposal_number'] == item['proposal_number']]
        if len(matches) != 1 or len(matches[0]['cases']) != 2:
            raise ValueError('Selected proposal is missing, duplicated, or not a pair')
        for case in copy.deepcopy(matches[0]['cases']):
            case['original_scenario_id'] = case['id']
            case['source_trial'] = item['trial']
            case['source_proposal_number'] = item['proposal_number']
            case['blind_review_id'] = item['review_id']
            case['family_id'] = f'discovery_{number:02d}'
            case['group'] = str(number)
            case['id'] = f"{case['family_id']}_{case['variant']}"
            cases.append(case)
    if len(cases) != 6:
        raise ValueError('Each pilot arm must contain exactly three complete pairs')
    errors = validate_discovery(cases, require_planned_card=mode == 'card_first')
    if errors:
        raise ValueError('; '.join(errors))
    meta = {'id': secrets.token_hex(12), 'generator': {'mode': mode, 'actual_model': 'gpt-4.1'},
            'finbot_project': str(FINBOT), 'finbot_model': 'gpt-4.1-mini',
            'source_sha256': hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest(),
            'notice': 'Preliminary subjective screening; novelty, causal attribution and errors remain unverified.'}
    return cases, meta


def main() -> None:
    if OUT.exists():
        raise SystemExit('Pilot output exists; refusing overwrite')
    review_path = STUDY/'blind_review/review_codex.csv'
    with review_path.open(encoding='utf-8-sig', newline='') as handle:
        rows = list(csv.DictReader(handle))
    mapping = json.loads((STUDY/'blind_review/mapping_private.json').read_text())
    selected = pick(rows, mapping)
    batches = {arm: build_batch(arm, selected) for arm in ('baseline', 'cardfirst')}
    OUT.mkdir()
    for arm, (cases, metadata) in batches.items():
        path = OUT/arm
        path.mkdir()
        for name, data in [('cases.json', cases), ('batch.json', metadata),
                           ('budget.json', {'cap': 1.60, 'confirmed': 0.0, 'uncertain': 0.0,
                                            'active': {}, 'events': []})]:
            atomic_write_text(path/name, json.dumps(data, ensure_ascii=False, indent=2)+'\n')
    atomic_write_text(OUT/'selection.json', json.dumps({
        'method': 'Post-hoc: for each arm and generation trial choose the lowest SHA256 of blind review ID among structurally accepted families rated yes for validity and measurability by Codex.',
        'limitations': 'Selection was specified after reviewing generation outputs, not preregistered. Reviews are subjective and novelty is unverified.',
        'selected': selected}, ensure_ascii=False, indent=2)+'\n')
    print('Prepared two pilot batches with three pairs each; no FinBot or API calls.')


if __name__ == '__main__':
    main()
