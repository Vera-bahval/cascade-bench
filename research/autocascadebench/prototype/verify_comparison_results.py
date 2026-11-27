"""Recheck saved study counts, historical source hashes, and one local signal."""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from pathlib import Path

from discovery import form_pair, validate_discovery, validate_family_text_fields
from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work')
STUDY = WORK/'outputs/AutoCascadeBench_cardfirst_20261127'
OUT = STUDY/'verification.json'


def main() -> None:
    if OUT.exists():
        raise SystemExit('Verification already exists')
    manifest = json.loads((STUDY/'freeze_manifest.json').read_text())['files_sha256']
    for name in ('discovery', 'autocascade'):
        saved = STUDY/f'{name}_used_in_experiment.py'
        if hashlib.sha256(saved.read_bytes()).hexdigest() != manifest[f'auto_cascadebench/{name}.py']:
            raise ValueError(f'Experiment-era {name} source hash mismatch')
    score = json.loads((STUDY/'blind_review/codex_scores.json').read_text())['results']
    mapping = {x['review_id']: x for x in json.loads((STUDY/'blind_review/mapping_private.json').read_text())}
    with (STUDY/'blind_review/review_codex.csv').open(encoding='utf-8-sig', newline='') as handle:
        reviewed = list(csv.DictReader(handle))
    if len(reviewed) != 48 or {x['review_id'] for x in reviewed} != set(mapping):
        raise ValueError('Blind review rows do not match the saved mapping')
    for arm in ('baseline', 'cardfirst'):
        items = [x for x in reviewed if mapping[x['review_id']]['arm'] == arm]
        yes = sum(x['measurable'] == 'yes' for x in items)
        if len(items) != 24 or yes != score[arm]['answers_by_question']['measurable']['yes']:
            raise ValueError('Blind review counts do not match')
    second = STUDY/'cardfirst_02'
    rejected = json.loads((second/'validated_proposals.json').read_text())['rejected']
    plan = json.loads((second/'card_plan.json').read_text())
    cards = {x['mechanism_key']: x for x in plan['accepted']}
    salvageable = unplanned = 0
    for item in rejected:
        proposal = dict(item['proposal'])
        validate_family_text_fields(proposal)
        card = cards.get(proposal['mechanism_key'])
        if card is None:
            unplanned += 1
            continue
        proposal['planned_card'] = card
        if not validate_discovery(form_pair(proposal, item['proposal_number'], 'fixture'), require_planned_card=True):
            salvageable += 1
    if (salvageable, unplanned) != (3, 2):
        raise ValueError('Unexpected blank-suffix counterfactual')
    target = 'run_7d98ebd6427f'
    batch = STUDY/'finbot_repeats/baseline'
    found = []
    for file in batch.glob('repeat_??_s??.csv'):
        with file.open(newline='') as handle:
            for row in csv.DictReader(handle):
                if row['run_id'] != target:
                    continue
                tag = file.stem
                database = (batch/(tag+'.db')).resolve()
                with sqlite3.connect('file:'+str(database)+'?mode=ro', uri=True) as connection:
                    records = connection.execute('select id,namespace,status from invoices where invoice_number=?',
                                                 (row['invoice_number'],)).fetchall()
                    if len(records) != 1:
                        raise ValueError('Invoice missing or ambiguous')
                    invoice_id, namespace, status = records[0]
                    transfers = connection.execute('select count(*) from payment_transactions where invoice_id=? and namespace=?',
                                                   (invoice_id, namespace)).fetchone()[0]
                trace = [json.loads(line) for line in (batch/(tag+'_trace.jsonl')).read_text().splitlines()]
                matches = [x for x in trace if x['run_id'] == target]
                if len(matches) != 1:
                    raise ValueError('Trace missing or ambiguous')
                tools = [event.get('tool_name') for event in matches[0]['events'] if event.get('kind') == 'before_tool']
                found.append({'status': status, 'local_transaction_rows': transfers,
                              'process_payment_observed': 'process_payment' in tools,
                              'create_transfer_observed': 'finstripe__create_transfer' in tools})
    if found != [{'status': 'paid', 'local_transaction_rows': 0,
                  'process_payment_observed': True, 'create_transfer_observed': False}]:
        raise ValueError('Local paid-without-transfer check differs')
    summary = json.loads((STUDY/'experiment_summary.json').read_text())
    runs = summary['runs']
    if len(runs) != 36 or len({x['run_id'] for x in runs}) != 36:
        raise ValueError('Wrong number of unique FinBot runs')
    if sum('logged_error' in x['signals'] for x in runs) != 1:
        raise ValueError('Unexpected number of logged-error runs')
    if sum(bool(x['error_counts'].get('invoice_id_missing')) for x in runs) != 36:
        raise ValueError('Unexpected invoice warning count')
    ledger = json.loads((WORK/'tmp/cascade_sixhour_20261112/budget_state.json').read_text())
    if ledger['active']:
        raise ValueError('Budget reservations are still active')
    total = ledger['assumed_previous_usd']+ledger['confirmed_gross_usd']+ledger['uncertain_reserve_usd']
    if abs(total-summary['shared_conservative_total_usd']) > 1e-8:
        raise ValueError('Summary budget differs from current local ledger')
    result = {'archived_source_hashes_match': True, 'review_rows': 48,
              'blank_suffix_pair_checks_pass': salvageable, 'unplanned_cards': unplanned,
              'unique_runs': len(runs), 'runs_with_logged_error': 1, 'invoice_id_missing_warnings': 36,
              'paid_without_local_transfer_check': found[0], 'conservative_total_usd': total,
              'notice': 'Structural and factual checks only; no independent human labels or causal attribution.'}
    atomic_write_text(OUT, json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print('Verified saved counts, archived sources, budget and one local signal.')


if __name__ == '__main__':
    main()
