"""Evaluate local retrieval on previously annotated, non-independent pairs."""
from __future__ import annotations

import collections
import difflib
import hashlib
import json
from pathlib import Path

from candidate_screening import neighbor_candidates, normalize
from compare_repeat_vectors import BASE, ROOT as NEW, cosine, load_families
from evaluate_scenario_cards import spec
from local_files import atomic_write_text

WORK = Path('/Users/abikineev/Desktop/work')
CARDS = WORK/'outputs/AutoCascadeBench_cards_20261126/cards.json'
LABELS = WORK/'outputs/AutoCascadeBench_cards_20261126/frozen_annotations.json'
OUT = WORK/'outputs/AutoCascadeBench_cardfirst_20261127/retrieval_audit.json'
CRITERIA = ('affected_object', 'manipulated_factor', 'desired_action')
KS = (1, 3, 5, 10, 20)


def ranks(query: dict, cards: list[dict], vectors: dict) -> dict[str, list[str]]:
    candidates = [item for item in cards if item['card_id'] != query['card_id']]
    text = query['changed_description']
    references = [{'source': 'card_reference', 'id': item['card_id'],
                   'description': item['changed_description']} for item in candidates]
    production_order = [item['id'] for item in neighbor_candidates(text, references, limit=len(references))]
    lexical = sorted(candidates, key=lambda item: (-difflib.SequenceMatcher(
        None, normalize(text), normalize(item['changed_description'])).ratio(), item['card_id']))
    embedding = sorted(candidates, key=lambda item: (-cosine(vectors[query['card_id']],
                                                               vectors[item['card_id']]), item['card_id']))
    # Hand-coded criteria are evaluated only as a retrieval thought experiment;
    # those same labels were authored by the annotator and are not automatic.
    criteria = sorted(candidates, key=lambda item: (
        -sum(bool(query.get(field)) and query.get(field) == item.get(field) for field in CRITERIA),
        -difflib.SequenceMatcher(None, normalize(text), normalize(item['changed_description'])).ratio(),
        item['card_id']))
    return {'current': production_order, 'lexical': [x['card_id'] for x in lexical],
            'embedding': [x['card_id'] for x in embedding], 'manual_criteria': [x['card_id'] for x in criteria]}


def metrics(rows: list[dict]) -> dict:
    methods = ('current', 'lexical', 'embedding', 'manual_criteria')
    return {'positive_pairs': len(rows)//2, 'directional_queries': len(rows),
            'hits_at_k': {method: {str(k): sum(row['ranks'][method] <= k for row in rows)
                                    for k in KS} for method in methods}}


def main() -> None:
    if OUT.exists():
        raise SystemExit('Audit already exists; do not overwrite')
    cards = json.loads(CARDS.read_text())
    labels = json.loads(LABELS.read_text())['pairs']
    byid = {item['card_id']: item for item in cards}
    old, om = load_families(BASE, range(2, 7))
    new, nm = load_families(NEW, range(1, 11))
    if om != nm or len(om) != 1:
        raise ValueError('Historical embeddings use incompatible models')
    vectors = {**{spec('O', item): item for item in old}, **{spec('N', item): item for item in new}}
    if set(vectors) != set(byid):
        raise ValueError('Vectors and card IDs do not match')
    if any(vectors[key]['description'] != card['changed_description'] for key, card in byid.items()):
        raise ValueError('Stored embeddings were computed from different texts')
    positives = [item for item in labels if item['label'] == 'same']
    cached = {}
    results = []
    for item in positives:
        a, b = item['a']['family_id'], item['b']['family_id']
        for query, target in ((a, b), (b, a)):
            if query not in cached:
                cached[query] = ranks(byid[query], cards, vectors)
            results.append({'pair_id': item['pair_id'], 'split': item['split'],
                            'query': query, 'target': target,
                            'ranks': {key: value.index(target)+1 for key, value in cached[query].items()}})
    holdout = [row for row in results if row['split'] == 'holdout']
    output = {'sources': {'cards_sha256': hashlib.sha256(CARDS.read_bytes()).hexdigest(),
                          'labels_sha256': hashlib.sha256(LABELS.read_bytes()).hexdigest(),
                          'embedding_model': next(iter(om))},
              'all': metrics(results), 'holdout': metrics(holdout), 'directions': results,
              'limitations': ['Codex authored both the labels and manual criteria; not independent validation.',
                              'Four holdout positive pairs, evaluated in both directions; directions are dependent.',
                              'Purposely selected positives are not representative, negatives are not exhaustively labeled.',
                              'Ranks are relative to these 100 cards, not the full production history.',
                              'Manual criteria are not automatically extracted and cannot be used as a measured automated system.']}
    atomic_write_text(OUT, json.dumps(output, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'all': output['all'], 'holdout': output['holdout']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
