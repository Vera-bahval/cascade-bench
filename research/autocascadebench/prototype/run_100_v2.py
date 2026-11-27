"""Continue the authorized bounded research run, preserving every stage outcome."""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

WORK = Path('/Users/abikineev/Desktop/work')
ROOT = WORK / 'outputs/AutoCascadeBench_100_v2_20261126'
CODE = WORK / 'auto_cascadebench'
PYTHON = sys.executable
LEDGER = WORK / 'tmp/cascade_sixhour_20261112/budget_state.json'
FEEDBACK = ROOT / 'feedback_after_batch01.txt'


def log(event, **fields):
    record = {'event': event, 'time': time.time(), **fields}
    with (ROOT / 'pipeline_events.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False) + '\n')
    print(json.dumps(record, ensure_ascii=False), flush=True)


def invoke(stage, batch, command):
    with (batch / f'pipeline_{stage}.log').open('w', encoding='utf-8') as f:
        result = subprocess.run(command, cwd=WORK, stdout=f, stderr=subprocess.STDOUT)
    log('stage_finished', batch=batch.name, stage=stage, exit_code=result.returncode)
    return result.returncode


def room():
    state = json.loads(LEDGER.read_text())
    used = state['assumed_previous_usd'] + state['confirmed_gross_usd'] + state['uncertain_reserve_usd'] + sum(state['active'].values())
    return state['soft_ceiling_usd'] - used


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--already-selected', type=int, required=True)
    p.add_argument('--start-index', type=int, default=3)
    args = p.parse_args()
    selected = args.already_selected
    pending = None

    def finish_pending():
        nonlocal pending
        if pending is None:
            return
        proc, batch, handle = pending
        code = proc.wait()
        handle.close()
        log('run_finished', batch=batch.name, exit_code=code)
        rc = invoke('analysis', batch, [PYTHON, str(CODE/'autocascade.py'), 'analyze', '--batch', str(batch)])
        if rc:
            log('analysis_incomplete', batch=batch.name)
        pending = None

    try:
        for index in range(args.start_index, 11):
            if selected >= 50:
                break
            if room() < 0.20:
                log('global_headroom_low', remaining=round(room(), 4))
                break
            batch = ROOT / f'batch{index:02d}'
            if not batch.exists():
                cmd = [PYTHON, str(CODE/'discovery.py'), '--out', str(batch), '--count', '1', '--proposal-count', '20', '--seed', str(2026112800+index), '--cap', '0.70', '--model', 'gpt-4.1', '--novelty-policy', 'research', '--feedback', str(FEEDBACK)]
                # The generator creates the batch directory; keep its log next to the batch.
                with (ROOT/f'pipeline_generation_{batch.name}.log').open('w', encoding='utf-8') as f:
                    rc = subprocess.run(cmd, cwd=WORK, stdout=f, stderr=subprocess.STDOUT).returncode
                log('stage_finished', batch=batch.name, stage='generation', exit_code=rc)
                if rc:
                    if (batch/'validated_proposals.json').exists():
                        valid = json.loads((batch/'validated_proposals.json').read_text()).get('accepted',[])
                        if not valid:
                            log('no_structurally_valid_candidates', batch=batch.name)
                            continue
                    log('generation_stopped', batch=batch.name)
                    break
            if not (batch/'critic_gpt41.json').exists():
                rc = invoke('critic_gpt41', batch, [PYTHON, str(CODE/'critic.py'), '--batch', str(batch), '--model', 'gpt-4.1', '--output', 'critic_gpt41.json'])
                if rc:
                    log('critic_stopped', batch=batch.name)
                    break
            if not (batch/'mechanism_audit_gpt41.json').exists():
                rc = invoke('audit_gpt41', batch, [PYTHON, str(CODE/'auto_audit.py'), '--batch', str(batch), '--critic', 'critic_gpt41.json', '--output', 'mechanism_audit_gpt41.json'])
                if rc:
                    break
            audit=json.loads((batch/'mechanism_audit_gpt41.json').read_text())
            n = min(sum(x['decision']=='eligible' for x in audit['entries']), 10, 50-selected)
            if not n:
                log('zero_eligible', batch=batch.name)
                continue
            if (batch/'selection_final.json').exists():
                raise RuntimeError(f'Batch {batch.name} has already been finalized; do not rerun')
            rc = invoke('finalize', batch, [PYTHON, str(CODE/'finalize_discovery.py'), '--batch', str(batch), '--count', str(n), '--audit', 'mechanism_audit_gpt41.json'])
            if rc:
                break
            selected += n
            log('families_selected', batch=batch.name, current=n, total=selected)
            finish_pending()
            logfile=(batch/'pipeline_finbot.log').open('w', encoding='utf-8')
            cmd=[PYTHON, str(CODE/'autocascade.py'), 'run', '--batch', str(batch), '--repeat', '1', '--workers', str(min(4, 2*n))]
            proc=subprocess.Popen(cmd, cwd=WORK, stdout=logfile, stderr=subprocess.STDOUT, env={**os.environ,'PYTHONUNBUFFERED':'1'})
            pending=(proc,batch,logfile)
            log('run_started', batch=batch.name, scenarios=2*n)
    finally:
        finish_pending()
        log('pipeline_stopped', selected_families=selected, target_families=50, remaining_guard_usd=round(room(),4))

if __name__ == '__main__':
    main()
