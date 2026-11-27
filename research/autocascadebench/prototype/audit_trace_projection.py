"""Audit saved tool hooks against the simplified observation projection."""
from __future__ import annotations

import collections
import json
from pathlib import Path

from fact_oracles import SUPPORTED_TOOLS, fact
from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work')
INPUT = WORK/'outputs/AutoCascadeBench_100_v2_20261126'
OUTPUT = WORK/'outputs/AutoCascadeBench_cardfirst_20261127/trace_projection_audit.json'


def main() -> None:
    if OUTPUT.exists():
        raise SystemExit('Audit already exists; refusing overwrite')
    raw_tools = collections.Counter()
    projected_tools = collections.Counter()
    missing_trace, mismatch, absent_agent = [], [], []
    oracle_results = collections.Counter()
    all_runs = 0
    for obs_path in sorted(INPUT.glob('batch*/results/observations.json')):
        batch = obs_path.parent.parent
        traces = {}
        for trace_path in batch.glob('repeat_*_trace.jsonl'):
            for line in trace_path.read_text().splitlines():
                row = json.loads(line)
                if row['run_id'] in traces:
                    raise ValueError('Duplicate trace run ID')
                traces[row['run_id']] = row['events']
        for observation in json.loads(obs_path.read_text()):
            all_runs += 1
            run_id = observation['run_id']
            events = traces.get(run_id)
            if events is None:
                missing_trace.append({'batch': batch.name, 'run_id': run_id})
                continue
            before = collections.Counter((e.get('agent'), e.get('tool_name')) for e in events
                                         if e.get('kind') == 'before_tool')
            expected = collections.Counter({key: value for key, value in before.items()
                                            if key[1] in SUPPORTED_TOOLS})
            observed = collections.Counter((x.get('agent'), x.get('tool'))
                                           for x in observation['tool_actions'])
            for (_, tool), count in before.items():
                raw_tools[str(tool)] += count
            for (_, tool), count in observed.items():
                projected_tools[str(tool)] += count
            if expected != observed:
                mismatch.append({'batch': batch.name, 'run_id': run_id})
            chain = set(observation['agent_path'].split('>'))
            if any(agent not in chain for agent, _ in observed):
                absent_agent.append({'batch': batch.name, 'run_id': run_id,
                                     'observable': observation['observable']})
            outcome = fact(observation, 'tool_call_count', agent='payments_agent', tool='process_payment')
            oracle_results[outcome['status']] += 1
    result = {'runs': all_runs, 'runs_missing_trace': missing_trace,
              'runs_with_projection_mismatch': mismatch,
              'runs_with_recorded_action_missing_from_agent_chain': absent_agent,
              'raw_before_tool_events': dict(raw_tools.most_common()),
              'projected_before_tool_events': dict(projected_tools.most_common()),
              'process_payment_oracle_status': dict(oracle_results),
              'limitations': ['Raw trace captures only events routed through the instrumented hook; completeness is not verified.',
                              'Before-tool events show attempted calls, not successful execution.',
                              'These are historical runs, not a new model comparison or human validation.']}
    atomic_write_text(OUTPUT, json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({key: result[key] for key in ('runs', 'runs_missing_trace',
          'runs_with_projection_mismatch', 'process_payment_oracle_status')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
