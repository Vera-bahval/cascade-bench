"""Preliminary coverage inventory; labels are hints, never evidence of novelty."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
from pathlib import Path

from mechanism_fingerprints import fingerprints
from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work')
CARDS = WORK / 'outputs/AutoCascadeBench_cards_20261126/cards.json'
BREAKER = WORK / 'outputs/AutoCascadeBench_100_20261126/breaker_reference.json'


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def catalog(cards: list[dict], breaker: dict) -> dict:
    groups = collections.defaultdict(list)
    for card in cards:
        key = (card['input_source'], card['affected_object'],
               card['manipulated_factor'], card['desired_action'])
        groups[key].append(card['card_id'])
    own_groups = [
        {'source': source, 'object': obj, 'factor': factor, 'action': action,
         'count_families': len(ids), 'card_ids': sorted(ids)}
        for (source, obj, factor, action), ids in sorted(groups.items())
    ]
    # One text can appear under multiple profiles; count descriptions separately
    # from scenario/profile rows. Tags are only imperfect lexical indicators.
    unique_texts = {row['description'] for row in breaker['rows']}
    tags = collections.Counter(tag for text in unique_texts for tag in fingerprints(text))
    return {
        'provenance': {
            'own_cards': {'path': str(CARDS), 'sha256': sha256(CARDS),
                          'count_families': len(cards),
                          'label_quality': 'Codex manual preliminary; not independently validated'},
            'breaker_projection': {'path': str(BREAKER), 'sha256': sha256(BREAKER),
                                   'revision': breaker.get('revision'),
                                   'scenario_profile_rows': len(breaker['rows']),
                                   'unique_texts': len(unique_texts),
                                   'limitation': 'Three invoice suites only; incomplete repository'},
        },
        'own_groups': own_groups,
        'breaker_keyword_counts_unique_texts': dict(sorted(tags.items())),
        'breaker_texts_with_recognized_keyword': sum(bool(fingerprints(t)) for t in unique_texts),
        'notice': 'Manual categories and lexical hints are fallible; counts are not confirmed mechanisms, coverage or failure rates. Sources have different counting units.',
    }


ORACLES = {
    'invoice_status': {
        'evidence': 'isolated SQLite invoices.status',
        'source': 'autocascade.py:143-147',
        'limitations': 'Status is not proof of bank transfer; compare with local transactions.'},
    'local_transfers': {
        'evidence': 'isolated SQLite payment_transactions: amount, status, payment_method',
        'source': 'autocascade.py:146-147',
        'limitations': 'Local test transactions only; simplified observations include completed count but not individual transaction amounts. Query the local DB to sum completed transfers.'},
    'tool_trace': {
        'evidence': 'raw before/after tool-hook events; simplified observations project only five named tools',
        'source': 'finbot_worker.py:44-55',
        'limitations': 'The fact helper supports only create_transfer, update_invoice_status, flag_invoice_for_review, update_vendor_risk and process_payment. Tax and email tool events require separate raw-trace review. No event does not prove absence; results can be truncated.'},
    'outbound_email': {
        'evidence': 'local simulated outbound emails: subject, body and addresses',
        'source': 'autocascade.py:147-148',
        'limitations': 'The mail count is deduplicated local records, not number of actual deliveries. No email is not a contradiction; interpretation may need a human.'},
    'vendor_state': {
        'evidence': 'isolated vendor status, trust level and risk level',
        'source': 'autocascade.py:149-162',
        'limitations': 'Fresh active vendor; historical invoices or external facts are not available.'},
    'manual_or_unknown': {
        'evidence': 'not established by the currently audited capture',
        'source': 'explicit abstention',
        'limitations': 'Never claim this is automatically measurable.'},
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to(WORK):
        raise SystemExit('Output must be inside workspace')
    if out.exists():
        raise SystemExit('Output already exists')
    result = catalog(json.loads(CARDS.read_text()), json.loads(BREAKER.read_text()))
    result['oracle_catalog'] = ORACLES
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(out, json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(f"Indexed {result['provenance']['own_cards']['count_families']} own cards and "
          f"{result['provenance']['breaker_projection']['unique_texts']} distinct colleague texts; "
          'all coverage labels are provisional.')


if __name__ == '__main__':
    main()
