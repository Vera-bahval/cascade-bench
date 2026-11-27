"""Run the pre-registered generation comparison without implicit retries."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from study_freeze import verify

WORK = Path('/Users/abikineev/Desktop/work').resolve()
CODE = WORK/'auto_cascadebench'
STATE = WORK/'tmp/cascade_sixhour_20261112/budget_state.json'


def commands(study: Path, python: str) -> list[tuple[str, list[str]]]:
    result = []
    for number in range(1, 4):
        for arm in ('baseline', 'cardfirst'):
            name = f'{arm}_{number:02d}'
            cmd = [python, str(CODE/'discovery.py'), '--out', str(study/name),
                   '--count', '1', '--proposal-count', '8', '--seed', str(2026112700+number),
                   '--cap', '0.60', '--model', 'gpt-4.1', '--novelty-policy', 'research',
                   '--abstract-history', '--generation-only', '--history-snapshot', str(study/'history_snapshot.json')]
            if arm == 'cardfirst':
                cmd += ['--card-first', '--coverage-catalog', str(study/'coverage_catalog.json')]
            result.append((name, cmd))
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--study', required=True, type=Path)
    args = parser.parse_args()
    study = args.study.resolve()
    if (not study.is_relative_to(WORK) or not (study/'coverage_catalog.json').is_file()
            or not (study/'history_snapshot.json').is_file()):
        raise SystemExit('Study must be in workspace with the frozen coverage catalog and history snapshot')
    verify(study)
    attempts = commands(study, sys.executable)
    if any((study/name).exists() for name, _ in attempts):
        raise SystemExit('An attempt already exists; do not overwrite or silently rerun')
    event_log = study/'comparison_events.jsonl'
    if event_log.exists():
        raise SystemExit('Comparison event log already exists')
    with event_log.open('x', encoding='utf-8') as events:
        for name, cmd in attempts:
            state = json.loads(STATE.read_text())
            used = (state['assumed_previous_usd'] + state['confirmed_gross_usd'] +
                    state['uncertain_reserve_usd'] + sum(state['active'].values()))
            if used >= state['soft_ceiling_usd'] or state['active']:
                events.write(json.dumps({'trial': name, 'status': 'global_budget_or_active_stop'})+'\n')
                events.flush()
                print('Stopped before the next attempt; inspect the shared ledger.', flush=True)
                return
            events.write(json.dumps({'trial': name, 'status': 'started'})+'\n')
            events.flush()
            try:
                with (study/f'{name}.log').open('x', encoding='utf-8') as log:
                    result = subprocess.run(cmd, cwd=WORK, stdout=log, stderr=subprocess.STDOUT,
                                            check=False, timeout=300)
            except subprocess.TimeoutExpired:
                events.write(json.dumps({'trial': name, 'status': 'timeout_unknown_charge'})+'\n')
                events.flush()
                print('Timed out; preserved the attempt and stopped without retry.', flush=True)
                return
            events.write(json.dumps({'trial': name, 'status': 'finished', 'exit_code': result.returncode})+'\n')
            events.flush()
            print(f'{name}: exit {result.returncode}', flush=True)


if __name__ == '__main__':
    main()
