"""Replay a saved model response against the updated validation, offline."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import openai
import truststore

import discovery

STUDY = Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_cardfirst_20261127')


def saved_response(text: str, metadata: dict) -> SimpleNamespace:
    choice = SimpleNamespace(message=SimpleNamespace(content=text), finish_reason=metadata['finish_reason'])
    usage = SimpleNamespace(prompt_tokens=metadata['input_tokens'], completion_tokens=metadata['output_tokens'])
    return SimpleNamespace(choices=[choice], model=metadata['actual_model'], usage=usage)


def main() -> None:
    source = STUDY/'cardfirst_02'
    out = STUDY/'replay_cardfirst02_fixed'
    if out.exists():
        raise SystemExit('Replay output exists; refusing overwrite')
    plan_meta = json.loads((source/'card_plan_metadata.json').read_text())
    # The planner metadata uses the returned model name directly.
    plan_meta['actual_model'] = plan_meta['model']
    plan = saved_response((source/'card_plan_raw.json').read_text(), plan_meta)
    generation = saved_response((source/'discovery_raw.json').read_text(),
                                json.loads((source/'generation_metadata.json').read_text()))
    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=None)))
    args = ['discovery.py', '--out', str(out), '--count', '1', '--proposal-count', '8',
            '--seed', '2026112702', '--cap', '0.60', '--model', 'gpt-4.1',
            '--novelty-policy', 'research', '--abstract-history', '--generation-only',
            '--history-snapshot', str(STUDY/'history_snapshot.json'), '--card-first',
            '--coverage-catalog', str(STUDY/'coverage_catalog.json')]
    placeholder = 'fixture'  # Patched clients and model calls never use this value.
    with patch.object(sys, 'argv', args), patch.dict(os.environ, {'OPENAI_API_KEY': placeholder}), \
            patch.object(openai, 'OpenAI', return_value=fake_client), \
            patch.object(truststore, 'inject_into_ssl'), \
            patch('card_first.call', return_value=plan), patch.object(discovery, 'call', return_value=generation):
        discovery.main()
    data = json.loads((out/'validated_proposals.json').read_text())
    budget = json.loads((out/'budget.json').read_text())
    if budget['confirmed'] or budget['uncertain'] or budget['active']:
        raise ValueError('Offline replay unexpectedly used a budget reservation')
    print(f"Offline replay: {len(data['accepted'])} accepted and {len(data['rejected'])} rejected; no API call.")


if __name__ == '__main__':
    main()
