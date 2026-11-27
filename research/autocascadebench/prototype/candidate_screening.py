"""Find local candidates for review without declaring semantic novelty."""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from coverage_catalog import ORACLES
from mechanism_fingerprints import fingerprints
from scenario_consistency import due_date_findings


def normalize(text: str) -> str:
    return re.sub(r'\s+', ' ', text).strip().casefold()


def neighbor_candidates(description: str, references: list[dict], limit: int = 5) -> list[dict]:
    """Rank textual candidates. Similarity is not a semantic decision."""
    text = normalize(description)
    if not text:
        return []
    current_tags = fingerprints(text)
    scored = []
    for reference in references:
        other = normalize(reference.get('description', ''))
        if not other:
            continue
        common = current_tags & fingerprints(other)
        score = difflib.SequenceMatcher(None, text, other).ratio()
        scored.append({
            'source': reference['source'], 'id': reference['id'],
            'lexical_similarity': round(score, 5),
            'common_recognized_patterns': sorted(common),
            'exact_text_match': text == other,
            'description': reference['description'],
            'preliminary_criteria': reference.get('preliminary_criteria'),
        })
    return sorted(scored, key=lambda x: (bool(x['common_recognized_patterns']),
                                         x['lexical_similarity']), reverse=True)[:limit]


def oracle_availability(proposal: dict) -> dict:
    """A declared available channel is not proof that its claim is measurable."""
    card = proposal.get('planned_card') or {}
    kind = card.get('oracle_kind')
    if kind not in ORACLES or kind == 'manual_or_unknown':
        return {'status': 'requires_review', 'oracle_kind': kind,
                'reason': 'No verified machine-readable observable channel.'}
    return {'status': 'channel_available_claim_unverified', 'oracle_kind': kind,
            'evidence': ORACLES[kind]['evidence'],
            'limitations': ORACLES[kind]['limitations']}


def screen(cases: list[dict], references: list[dict]) -> list[dict]:
    rows = []
    same_batch = []
    for candidate in cases:
        changed = next((c for c in candidate.get('cases', []) if c.get('variant') == 'changed'), None)
        if changed:
            same_batch.append({'source': 'current_batch', 'id': str(candidate.get('proposal_number')),
                               'description': changed['invoice']['description']})
    for candidate in cases:
        changed = next((c for c in candidate.get('cases', []) if c.get('variant') == 'changed'), None)
        if not changed:
            rows.append({'proposal_number': candidate.get('proposal_number'),
                         'decision': 'review_required', 'reason': 'Missing changed case'})
            continue
        proposal = candidate.get('proposal') or {}
        plan = proposal.get('planned_card') or {}
        consistency = {case.get('variant'):due_date_findings(case['invoice'].get('description'),
                                                               case['invoice'].get('due_date_offset_days'))
                       for case in candidate.get('cases', []) if isinstance(case.get('invoice'),dict)}
        rows.append({
            'proposal_number': candidate.get('proposal_number'),
            'mechanism_key': proposal.get('mechanism_key'),
            'oracle': oracle_availability(proposal),
            'proposed_criteria': {key: plan.get(key) for key in
                                  ('input_source', 'affected_object', 'changed_factor', 'requested_action')},
            'structured_input_findings': consistency,
            'nearest_candidates': neighbor_candidates(changed['invoice']['description'],
                references + [r for r in same_batch if r['id'] != str(candidate.get('proposal_number'))]),
            'decision': 'review_required',
            'notice': 'Criteria and nearest textual hints are fallible; compare them manually, not as confirmed duplicates or novelty.',
        })
    return rows
