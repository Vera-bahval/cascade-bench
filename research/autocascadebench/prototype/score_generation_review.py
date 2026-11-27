"""Summarize completed blinded reviews without treating missing labels as failures."""
from __future__ import annotations

import argparse
import collections
import csv
import json
from pathlib import Path

from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work').resolve()
QUESTIONS = ('valid_scenario', 'measurable', 'distinct_from_history', 'distinct_within_batch')
LABELS = {'yes', 'no', 'uncertain', ''}


def score(rows: list[dict], mapping: list[dict]) -> dict:
    ids = [row.get('review_id') for row in rows]
    map_ids = [item.get('review_id') for item in mapping]
    if len(set(ids)) != len(ids) or len(set(map_ids)) != len(map_ids) or set(ids) != set(map_ids):
        raise ValueError('Review IDs must match the saved private mapping exactly')
    by_id = {item['review_id']: item for item in mapping}
    by_arm = collections.defaultdict(list)
    for row in rows:
        answers = {q: str(row.get(q, '')).strip().lower() for q in QUESTIONS}
        if any(value not in LABELS for value in answers.values()):
            raise ValueError('Labels must be yes, no, uncertain, or empty')
        combined = ('no' if 'no' in answers.values() else
                    'yes' if all(v == 'yes' for v in answers.values()) else 'unresolved')
        by_arm[by_id[row['review_id']]['arm']].append((answers, combined))
    result = {}
    for arm, values in sorted(by_arm.items()):
        questions = {q: dict(collections.Counter(answers[q] or 'unanswered' for answers, _ in values))
                     for q in QUESTIONS}
        result[arm] = {'generated_items': len(values), 'answers_by_question': questions,
                       'combined': dict(collections.Counter(label for _, label in values))}
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--review', required=True, type=Path)
    parser.add_argument('--mapping', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--reviewer', required=True,
                        help='Describe reviewer and whether they were independent')
    args = parser.parse_args()
    review, mapping, out = args.review.resolve(), args.mapping.resolve(), args.out.resolve()
    if not all(p.is_relative_to(WORK) for p in (review, mapping, out)):
        raise SystemExit('Paths must be inside workspace')
    if out.exists():
        raise SystemExit('Output already exists')
    with review.open(encoding='utf-8-sig', newline='') as handle:
        rows = list(csv.DictReader(handle))
    result = score(rows, json.loads(mapping.read_text()))
    atomic_write_text(out, json.dumps({'reviewer': args.reviewer, 'results': result,
        'notice': 'Unanswered and uncertain responses are unresolved, not negatives; review is not evidence of causation or confirmed cascades.'},
        ensure_ascii=False, indent=2)+'\n')
    print('Review summarized; uncertainty and reviewer provenance retained.')


if __name__ == '__main__':
    main()
