"""Freeze locally reviewed comparison inputs and detect later drift."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from discovery import source_rules
from card_first import build_prompt

WORK = Path('/Users/abikineev/Desktop/work').resolve()
CODE = WORK/'auto_cascadebench'
CODE_FILES = ('discovery.py', 'card_first.py', 'coverage_catalog.py', 'history.py',
              'mechanism_fingerprints.py', 'budget_guard.py', 'local_files.py',
              'candidate_screening.py', 'run_generation_comparison.py', 'study_freeze.py',
              'blind_generation_review.py', 'score_generation_review.py', 'card_alignment_review.py',
              'fact_oracles.py', 'autocascade.py', 'finalize_discovery.py')


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tracked_paths(study: Path) -> list[Path]:
    catalog = json.loads((study/'coverage_catalog.json').read_text())
    refs = [Path(catalog['provenance'][name]['path']).resolve()
            for name in ('own_cards', 'breaker_projection')]
    return ([study/'history_snapshot.json', study/'coverage_catalog.json',
             study/'PREPARED_REQUESTS.md', study/'PROTOCOL.md',
             study/'prepared_request/discovery_prompt.json', study/'prepared_request/card_plan_prompt.json',
             study/'prepared_request/agent_rules.txt'] + refs + [CODE/name for name in CODE_FILES])


def fingerprint(study: Path) -> dict:
    paths = tracked_paths(study)
    if not all(path.is_relative_to(WORK) and path.is_file() for path in paths):
        raise ValueError('Every frozen input must be a local workspace file')
    rules = source_rules()
    if rules != (study/'prepared_request/agent_rules.txt').read_text():
        raise ValueError('FinBot agent instructions changed since request preview')
    catalog = json.loads((study/'coverage_catalog.json').read_text())
    for name in ('own_cards', 'breaker_projection'):
        ref = catalog['provenance'][name]
        if sha256(Path(ref['path'])) != ref['sha256']:
            raise ValueError(f'Coverage source changed: {name}')
    if sha256(study/'history_snapshot.json') != sha256(study/'prepared_request/historical_inventory.json'):
        raise ValueError('History snapshot differs from reviewed request preparation')
    expected_prompt = build_prompt(8, rules, study/'coverage_catalog.json')
    saved_prompt = json.loads((study/'prepared_request/card_plan_prompt.json').read_text())
    if expected_prompt != saved_prompt:
        raise ValueError('Card planner request changed since review preview')
    return {'files_sha256': {str(path.relative_to(WORK)): sha256(path) for path in paths},
            'agent_rules_sha256': hashlib.sha256(rules.encode()).hexdigest()}


def verify(study: Path) -> None:
    saved = json.loads((study/'freeze_manifest.json').read_text())
    if fingerprint(study) != saved:
        raise ValueError('Frozen experiment inputs changed; review and freeze again')
