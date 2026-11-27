"""Prepare a review of whether realized pairs follow the planned cards."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work').resolve()


def compare(plan: dict, realization: dict | None) -> dict:
    cards = plan.get('accepted', [])
    keys = [card.get('mechanism_key') for card in cards]
    if not all(isinstance(key, str) and key for key in keys) or len(keys) != len(set(keys)):
        raise ValueError('Accepted card keys must be nonempty and unique')
    if realization is not None and not isinstance(realization.get('families'), list):
        raise ValueError('Realization must contain a family list')
    families = [] if realization is None else realization['families']
    keyed = defaultdict(list)
    for index, family in enumerate(families, 1):
        key = family.get('mechanism_key') if isinstance(family, dict) else None
        keyed[key].append({'number': index, 'proposal': family})
    rows = []
    for card in cards:
        items = keyed.pop(card['mechanism_key'], [])
        if not items:
            rows.append({'planned_card': card, 'realizations': [],
                         'status': 'realization_missing_or_incomplete' if realization is None else 'not_realized',
                         'alignment_review': 'unresolved'})
        else:
            rows.append({'planned_card': card, 'realizations': items,
                         'status': 'one_realization' if len(items) == 1 else 'multiple_realizations',
                         'alignment_review': 'unresolved'})
    return {'planned_accepted': len(cards), 'planned_rejected': len(plan.get('rejected', [])),
            'response_received': realization is not None, 'rows': rows,
            'unplanned_realizations': [item for items in keyed.values() for item in items],
            'notice': 'Matching IDs do not establish semantic alignment, validity, or a supported oracle.'}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--trial', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    trial, out = args.trial.resolve(), args.out.resolve()
    if not trial.is_relative_to(WORK) or not out.is_relative_to(WORK):
        raise SystemExit('Paths must be in the workspace')
    if out.exists():
        raise SystemExit('Output exists; refusing overwrite')
    plan = json.loads((trial/'card_plan.json').read_text())
    raw = trial/'discovery_raw.json'
    metadata_path = trial/'generation_metadata.json'
    metadata = json.loads(metadata_path.read_text()) if metadata_path.is_file() else {}
    # A truncated raw response cannot establish that other cards were not realized.
    realization = json.loads(raw.read_text()) if raw.is_file() and metadata.get('finish_reason') == 'stop' else None
    result = compare(plan, realization)
    atomic_write_text(out, json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print('Alignment review prepared; all semantic decisions remain unresolved.')


if __name__ == '__main__':
    main()
