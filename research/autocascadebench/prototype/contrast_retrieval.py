"""Exploratory retrieval using added/deleted words between scenario variants."""
from __future__ import annotations

import collections
import csv
import difflib
import json
import math
import re
from pathlib import Path

from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work')
STUDY = WORK/'outputs/AutoCascadeBench_cardfirst_20261127'
OLD = WORK/'outputs/AutoCascadeBench_cards_20261126'
OUT = STUDY/'contrast_retrieval.json'


def tokens(text: str) -> list[str]:
    return re.findall(r'[a-z0-9]+', text.casefold())


def delta(control: str, changed: str) -> collections.Counter:
    """Keep additions and deletions distinct; this does not establish meaning."""
    left, right = tokens(control), tokens(changed)
    counter = collections.Counter()
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if op in ('delete', 'replace'):
            counter.update('-'+word for word in left[a1:a2])
        if op in ('insert', 'replace'):
            counter.update('+'+word for word in right[b1:b2])
    return counter


def make_index(items: list[dict]) -> dict[str, dict[str, float]]:
    counts = {item['id']: delta(item['control'], item['changed']) for item in items}
    documents = collections.Counter(token for count in counts.values() for token in count)
    total = len(items)
    result = {}
    for item_id, terms in counts.items():
        weighted = {term: count*(1+math.log((1+total)/(1+documents[term]))) for term, count in terms.items()}
        magnitude = math.sqrt(sum(value*value for value in weighted.values()))
        result[item_id] = {term: value/magnitude for term, value in weighted.items()} if magnitude else {}
    return result


def rank(query_id: str, candidate_ids: list[str], vectors: dict[str, dict]) -> list[dict]:
    query = vectors[query_id]
    scores = []
    for item_id in candidate_ids:
        if item_id == query_id:
            continue
        vector = vectors[item_id]
        score = sum(value*vector.get(term, 0) for term, value in query.items())
        if score > 0:
            scores.append({'id': item_id, 'score': round(score, 6),
                           'shared_terms': sorted(set(query)&set(vector))})
    return sorted(scores, key=lambda item: (-item['score'], item['id']))


def main() -> None:
    if OUT.exists():
        raise SystemExit('Output exists; refusing overwrite')
    cards = json.loads((OLD/'cards.json').read_text())
    history = [{'id': card['card_id'], 'control': card['control_description'],
                'changed': card['changed_description']} for card in cards]
    labels = json.loads((OLD/'frozen_annotations.json').read_text())['pairs']
    with (STUDY/'blind_review/review_blank.csv').open(encoding='utf-8-sig', newline='') as handle:
        candidates = [{'id': row['review_id'], 'control': row['control_description'],
                       'changed': row['changed_description']} for row in csv.DictReader(handle)]
    old_vectors = make_index(history)
    ids = [item['id'] for item in history]
    rows = []
    for label in (x for x in labels if x['label'] == 'same'):
        a, b = label['a']['family_id'], label['b']['family_id']
        for query, target in ((a, b), (b, a)):
            ranked = rank(query, ids, old_vectors)
            position = next((i for i, item in enumerate(ranked, 1) if item['id'] == target), None)
            rows.append({'pair_id': label['pair_id'], 'split': label['split'],
                         'query': query, 'target': target, 'rank': position})
    all_items = history+candidates
    vectors = make_index(all_items)
    new_ids = [item['id'] for item in candidates]
    nearest = {item['id']: {'history': rank(item['id'], ids, vectors)[:5],
                            'new_scenarios': rank(item['id'], new_ids, vectors)[:5]}
               for item in candidates}
    result = {'method': 'TF-IDF cosine of signed added and deleted tokens; no semantic verdict.',
              'prior_positive_pairs': len(rows)//2, 'prior_directions': len(rows),
              'prior_top5_hits': sum(x['rank'] is not None and x['rank'] <= 5 for x in rows),
              'prior_holdout_top5_hits': sum(x['rank'] is not None and x['rank'] <= 5 for x in rows if x['split']=='holdout'),
              'prior_holdout_directions': sum(x['split']=='holdout' for x in rows),
              'prior_ranks': rows, 'new_nearest': nearest,
              'limitations': ['Exploratory after seeing outputs, not a preregistered primary metric.',
                              'Historical labels are subjective and non-independent; some are disputed.',
                              'Common words do not prove the same mechanism, and synonyms can be missed.',
                              'Uses 100 prior families, not all historical inputs or colleague datasets.']}
    atomic_write_text(OUT, json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({key: result[key] for key in ('prior_directions', 'prior_top5_hits',
          'prior_holdout_directions', 'prior_holdout_top5_hits')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
