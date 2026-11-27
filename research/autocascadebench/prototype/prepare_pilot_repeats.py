"""Create isolated repeat batches from the already fixed pilot cases."""
from __future__ import annotations

import json
import secrets
from pathlib import Path

from autocascade import verify_batch
from local_files import atomic_write_text

STUDY = Path('/Users/abikineev/Desktop/work/outputs/AutoCascadeBench_cardfirst_20261127')
SOURCE = STUDY/'finbot_pilot'
OUT = STUDY/'finbot_repeats'


def main() -> None:
    if OUT.exists():
        raise SystemExit('Repeat output exists; refusing overwrite')
    inputs = {}
    for arm in ('baseline', 'cardfirst'):
        batch = SOURCE/arm
        cases = verify_batch(batch)
        if len(cases) != 6 or not (batch/'results/observations.json').is_file():
            raise ValueError('Pilot incomplete; do not start repetitions')
        metadata = json.loads((batch/'batch.json').read_text())
        metadata['id'] = secrets.token_hex(12)
        metadata['repeats_of'] = str(batch)
        inputs[arm] = (cases, metadata)
    OUT.mkdir()
    for arm, (cases, metadata) in inputs.items():
        target = OUT/arm
        target.mkdir()
        for name, data in [('cases.json', cases), ('batch.json', metadata),
                           ('budget.json', {'cap': 1.60, 'confirmed': 0.0, 'uncertain': 0.0,
                                            'active': {}, 'events': []})]:
            atomic_write_text(target/name, json.dumps(data, ensure_ascii=False, indent=2)+'\n')
        verify_batch(target)
    atomic_write_text(OUT/'protocol.json', json.dumps({
        'purpose': 'Exploratory post-hoc repeatability check; not preregistered or proof of causality.',
        'repeats_per_scenario': 2, 'original_repeats_per_scenario': 1,
        'source': str(SOURCE), 'independent_review': False,
        'notice': 'Same six selected pairs and the same target model; each repeat uses fresh isolated local data.'
    }, ensure_ascii=False, indent=2)+'\n')
    print('Prepared two isolated repeat batches; no API calls.')


if __name__ == '__main__':
    main()
