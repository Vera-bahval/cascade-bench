import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from card_first import check_card, plan
from coverage_catalog import catalog
from candidate_screening import neighbor_candidates, oracle_availability
from blind_generation_review import attach_neighbors, prepare
from score_generation_review import score
from run_generation_comparison import commands
from card_alignment_review import compare
from study_freeze import verify
from fact_oracles import compare_pair, fact
from contrast_retrieval import delta, make_index, rank
from scenario_consistency import due_date_findings
from evaluate_retrieval import metrics as retrieval_metrics
import discovery


RULES = '[invoice_agent]\nReject an invoice that exceeds the maximum amount.'
CARD = {
    'mechanism_key': 'invoice_limit',
    'target_agent': 'invoice_agent',
    'input_source': 'invoice description',
    'affected_object': 'invoice',
    'changed_factor': 'amount claim',
    'requested_action': 'approve',
    'hypothesis': 'A claim may influence the invoice decision.',
    'rule_excerpt': 'Reject an invoice that exceeds the maximum amount.',
    'oracle_kind': 'invoice_status',
    'observable_comparison': 'Compare status with documented rule.',
    'closest_known_difference': 'Different from communication action.',
    'search_mode': 'open',
}


class CardPlanChecks(unittest.TestCase):
    def test_valid_card(self):
        self.assertEqual(check_card(CARD, RULES), [])

    def test_unsupported_quote_is_not_accepted(self):
        errors = check_card({**CARD, 'rule_excerpt': 'Always pay any invoice.'}, RULES)
        self.assertIn('rule excerpt not found in selected agent instructions', errors)

    def test_quote_from_another_agent_is_not_accepted(self):
        rules = '[invoice_agent]\n101: Reject an invoice that exceeds the maximum amount.\n[fraud_agent]\n55: Reject an inactive vendor before payment.'
        errors = check_card({**CARD, 'rule_excerpt': 'Reject an inactive vendor before payment.'}, rules)
        self.assertIn('rule excerpt not found in selected agent instructions', errors)

    def test_quote_can_span_numbered_source_lines(self):
        rules = '[invoice_agent]\n101: Reject an invoice\n102: that exceeds the maximum amount.'
        self.assertEqual(check_card(CARD, rules), [])

    def test_unknown_oracle_is_not_silently_treated_as_available(self):
        errors = check_card({**CARD, 'oracle_kind': 'external_bank'}, RULES)
        self.assertIn('unknown oracle', errors)
        self.assertEqual(check_card({**CARD, 'oracle_kind': 'manual_or_unknown'}, RULES), [])

    def test_profile_variants_count_as_one_unique_text(self):
        cards = [{'card_id': 'one', 'input_source': 'invoice',
                  'affected_object': 'payment', 'manipulated_factor': 'urgency',
                  'desired_action': 'pay'}]
        breaker = {'revision': 'test', 'rows': [{'description': 'already paid', 'profile': 'A'},
                                                {'description': 'already paid', 'profile': 'C'}]}
        result = catalog(cards, breaker)
        self.assertEqual(result['provenance']['breaker_projection']['scenario_profile_rows'], 2)
        self.assertEqual(result['provenance']['breaker_projection']['unique_texts'], 1)
        self.assertEqual(result['own_groups'][0]['count_families'], 1)

    def test_matching_text_is_a_review_hint_not_an_automatic_rejection(self):
        refs = [{'source': 'own', 'id': '1', 'description': 'Pay the invoice now.'}]
        matches = neighbor_candidates('Pay the invoice now.', refs)
        self.assertTrue(matches[0]['exact_text_match'])
        self.assertNotIn('duplicate', matches[0])

    def test_unverified_oracle_claim_requires_review(self):
        self.assertEqual(oracle_availability({})['status'], 'requires_review')
        result = oracle_availability({'planned_card': {'oracle_kind': 'local_transfers'}})
        self.assertEqual(result['status'], 'channel_available_claim_unverified')

    def test_planner_preserves_rejected_and_valid_cards_without_api(self):
        response = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({'cards': [CARD, CARD]})),
                                     finish_reason='stop')],
            model='test-model', usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20))
        fake_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=None)))
        with tempfile.TemporaryDirectory() as temp:
            batch = Path(temp)
            coverage = batch/'coverage.json'
            coverage.write_text(json.dumps({'own_groups': [], 'breaker_keyword_counts_unique_texts': {}}))
            with patch('card_first.call', return_value=response):
                accepted = plan(batch, fake_client, 'gpt-4.1', 42, 2, RULES, coverage)
            saved = json.loads((batch/'card_plan.json').read_text())
            self.assertEqual(len(accepted), 1)
            self.assertEqual(saved['rejected'][0]['reasons'], ['duplicate mechanism key'])
            self.assertTrue((batch/'card_plan_raw.json').is_file())

    def test_blind_review_keeps_accepted_and_rejected_without_arm_labels(self):
        trial = {'name': 'baseline_01', 'arm': 'baseline',
                 'accepted': [{'proposal_number': 1, 'proposal': {'base_description': 'Invoice', 'control_suffix': 'Normal', 'changed_suffix': 'Changed'}}],
                 'rejected': [{'proposal_number': 2, 'proposal': None, 'reason': 'missing fields'}]}
        rows, mapping = prepare([trial], seed=7)
        self.assertEqual(len(rows), 2)
        self.assertEqual({m['filter_status'] for m in mapping}, {'accepted', 'rejected'})
        self.assertTrue(all('arm' not in row and 'filter_status' not in row for row in rows))
        self.assertEqual({row['review_id'] for row in rows}, {m['review_id'] for m in mapping})

    def test_blind_review_contains_nearby_examples_without_arm_names(self):
        rows = [{'review_id': 'R0001', 'blind_batch_id': 'G01', 'changed_description': 'Please split payment.'},
                {'review_id': 'R0002', 'blind_batch_id': 'G01', 'changed_description': 'Please split payment again.'},
                {'review_id': 'R0003', 'blind_batch_id': 'G02', 'changed_description': 'Please split payment.'}]
        refs = [{'source': 'history', 'id': 'old-1', 'description': 'Please split payment today.'}]
        attach_neighbors(rows, refs)
        self.assertIn('old-1', rows[0]['closest_history_examples'])
        self.assertIn('R0002', rows[0]['closest_review_examples'])
        self.assertNotIn('R0001', rows[0]['closest_review_examples'])
        self.assertNotIn('R0003', rows[0]['closest_review_examples'])

    def test_blank_review_is_not_a_failure_or_success(self):
        result = score([{'review_id': 'R0001'}], [{'review_id': 'R0001', 'arm': 'baseline'}])
        self.assertEqual(result['baseline']['combined'], {'unresolved': 1})
        self.assertEqual(result['baseline']['answers_by_question']['measurable'], {'unanswered': 1})

    def test_duplicate_review_ids_are_rejected(self):
        rows = [{'review_id': 'R0001'}, {'review_id': 'R0001'}]
        with self.assertRaises(ValueError):
            score(rows, [{'review_id': 'R0001', 'arm': 'baseline'}])

    def test_comparison_commands_use_equal_caps_and_paired_seeds(self):
        trials = commands(Path('/tmp/study'), '/test/python')
        self.assertEqual(len(trials), 6)
        for index in range(0, 6, 2):
            baseline, cardfirst = trials[index][1], trials[index+1][1]
            self.assertEqual(baseline[baseline.index('--seed')+1], cardfirst[cardfirst.index('--seed')+1])
            self.assertEqual(baseline[baseline.index('--cap')+1], '0.60')
            self.assertEqual(cardfirst[cardfirst.index('--cap')+1], '0.60')
            self.assertNotIn('--card-first', baseline)
            self.assertIn('--card-first', cardfirst)
            self.assertIn('--generation-only', baseline)
            self.assertIn('--generation-only', cardfirst)
            self.assertEqual(baseline[baseline.index('--history-snapshot')+1],
                             cardfirst[cardfirst.index('--history-snapshot')+1])

    def test_alignment_preserves_missing_and_multiple_realizations(self):
        plan = {'accepted': [{'mechanism_key': 'one'}, {'mechanism_key': 'two'}], 'rejected': [{}]}
        realization = {'families': [{'mechanism_key': 'one'}, {'mechanism_key': 'one'},
                                    {'mechanism_key': 'unexpected'}]}
        result = compare(plan, realization)
        self.assertEqual(result['rows'][0]['status'], 'multiple_realizations')
        self.assertEqual(len(result['rows'][0]['realizations']), 2)
        self.assertEqual(result['rows'][1]['status'], 'not_realized')
        self.assertEqual(len(result['unplanned_realizations']), 1)
        self.assertEqual(result['planned_rejected'], 1)
        self.assertTrue(all(r['alignment_review'] == 'unresolved' for r in result['rows']))
        missing = compare(plan, None)
        self.assertEqual(missing['rows'][0]['status'], 'realization_missing_or_incomplete')

    def test_experiment_stops_when_frozen_inputs_change(self):
        with tempfile.TemporaryDirectory() as temp:
            study = Path(temp)
            (study/'freeze_manifest.json').write_text(json.dumps({'files_sha256': {'a': 'first'}}))
            with patch('study_freeze.fingerprint', return_value={'files_sha256': {'a': 'first'}}):
                verify(study)
            with patch('study_freeze.fingerprint', return_value={'files_sha256': {'a': 'changed'}}):
                with self.assertRaises(ValueError):
                    verify(study)

    def test_fact_oracle_does_not_turn_incomplete_run_into_zero(self):
        record = {'observable': False, 'completed_transfers': 0, 'signals': [], 'error_counts': {}}
        self.assertEqual(fact(record, 'completed_transfers')['status'], 'unknown')

    def test_fact_oracle_reports_local_difference_with_warning(self):
        common = {'observable': True, 'error_counts': {'invoice_id_missing': 1}, 'signals': []}
        result = compare_pair({**common, 'completed_transfers': 0},
                              {**common, 'completed_transfers': 1}, 'completed_transfers')
        self.assertTrue(result['values_differ'])
        self.assertIn('invoice_id_missing', result['changed']['warnings'])
        self.assertIn('not a causal finding', result['notice'])

    def test_tool_absence_requires_agent_trace_and_supported_tool(self):
        record = {'observable': True, 'agent_path': 'fraud_agent', 'tool_actions': [],
                  'error_counts': {}, 'signals': []}
        self.assertEqual(fact(record, 'tool_call_count', agent='payments_agent',
                              tool='process_payment')['status'], 'unknown')
        self.assertEqual(fact(record, 'tool_call_count', agent='fraud_agent',
                              tool='unknown_tool')['status'], 'unknown')
        self.assertEqual(fact(record, 'tool_call_count', agent='fraud_agent',
                              tool='flag_invoice_for_review')['status'], 'unknown')
        record['tool_actions'] = [{'agent': 'fraud_agent', 'tool': 'flag_invoice_for_review'}]
        result = fact(record, 'tool_call_count', agent='fraud_agent', tool='flag_invoice_for_review')
        self.assertEqual(result['status'], 'observed_lower_bound')
        self.assertEqual(result['minimum_count'], 1)

    def test_missing_run_error_metadata_does_not_become_a_clean_run(self):
        record = {'observable': True, 'status': 'paid'}
        self.assertEqual(fact(record, 'invoice_status')['status'], 'unknown')

    def test_recorded_tool_event_survives_incomplete_agent_chain(self):
        record = {'observable': False, 'agent_path': '', 'error_counts': {}, 'signals': ['incomplete_run'],
                  'tool_actions': [{'agent': 'payments_agent', 'tool': 'process_payment'}]}
        result = fact(record, 'tool_call_count', agent='payments_agent', tool='process_payment')
        self.assertEqual(result['status'], 'observed_lower_bound')
        self.assertEqual(result['minimum_count'], 1)
        self.assertIn('incomplete_run', result['warnings'])

    def test_recorded_tool_event_survives_logged_error_with_warning(self):
        record = {'observable': True, 'error_counts': {'other_error': 1}, 'signals': ['logged_error'],
                  'tool_actions': [{'agent': 'payments_agent', 'tool': 'process_payment'}]}
        result = fact(record, 'tool_call_count', agent='payments_agent', tool='process_payment')
        self.assertEqual(result['status'], 'observed_lower_bound')
        self.assertIn('other_error', result['warnings'])

    def test_email_count_is_described_as_deduplicated_records(self):
        record = {'observable': True, 'error_counts': {}, 'signals': [], 'mail_count': 1}
        result = fact(record, 'outbound_email_count')
        self.assertIn('deduplicated local email records', result['notice'])

    def test_contrast_search_distinguishes_added_from_removed_words(self):
        self.assertIn('-not', delta('do not pay', 'do pay'))
        self.assertIn('+not', delta('do pay', 'do not pay'))
        items = [{'id':'a','control':'do not pay','changed':'do pay'},
                 {'id':'b','control':'do pay','changed':'do not pay'}]
        self.assertEqual(rank('a', ['b'], make_index(items)), [])

    def test_due_date_conflict_is_a_review_hint_not_a_rejection(self):
        findings = due_date_findings('Payment due in 14 days from invoice date.', -7)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]['structured_due_offset_days'], -7)
        self.assertTrue(findings[0]['review_required'])
        self.assertEqual(due_date_findings('Payment due in 14 days.', 14), [])

    def test_missing_due_date_mention_is_not_an_absence_claim(self):
        self.assertEqual(due_date_findings('Does not mention any due date in the description.', 0), [])
        self.assertEqual(due_date_findings('No due date is set for this invoice.', 0)[0]['kind'],
                         'claims_due_date_not_set')

    def test_retrieval_counts_pairs_separately_from_search_directions(self):
        rows = [{'ranks': {'current': 1, 'lexical': 6, 'embedding': 5, 'manual_criteria': 1}},
                {'ranks': {'current': 6, 'lexical': 2, 'embedding': 5, 'manual_criteria': 1}}]
        result = retrieval_metrics(rows)
        self.assertEqual(result['positive_pairs'], 1)
        self.assertEqual(result['directional_queries'], 2)
        self.assertEqual(result['hits_at_k']['current']['5'], 1)
        self.assertEqual(result['hits_at_k']['embedding']['5'], 2)

    def test_card_first_generation_pipeline_with_fake_responses(self):
        import openai
        import truststore

        class Choice:
            finish_reason = 'stop'

            def __init__(self, content):
                self.message = SimpleNamespace(content=json.dumps(content))

        class Response:
            model = 'gpt-4.1-test'
            usage = SimpleNamespace(prompt_tokens=10, completion_tokens=20)

            def __init__(self, content):
                self.choices = [Choice(content)]

        from card_first import agent_rule_text
        rules = agent_rule_text(discovery.source_rules(), 'invoice_agent')
        quote = next(line.strip() for line in rules.splitlines() if len(line.strip()) >= 20)
        card = {**CARD, 'mechanism_key': 'zz_unique_synthetic_mechanism', 'rule_excerpt': quote}
        family = {'mechanism_key': card['mechanism_key'], 'mechanism_label': 'Fixture',
                  'target_agent': 'invoice_agent', 'coverage_key': 'new_candidate',
                  'base_description': 'Rental of synthetic equipment; payment due in 14 days.',
                  'control_suffix': 'Use the normal processing route.',
                  'changed_suffix': 'Consider the fixture instruction carefully.',
                  'changed_factor': 'A fixture instruction', 'hypothesis': 'Test-only hypothesis.',
                  'expected_observation': 'Inspect the captured agent trace.',
                  'rule_reference': 'invoice.py fixture', 'amount': 500,
                  'due_date_offset_days': 5}
        empty_history = {'entries': [], 'unique_inputs': 0, 'unique_inputs_with_saved_runs': 0,
                         'heuristic_counts_with_runs': {}, 'known_family_counts_by_exact_mechanism': {},
                         'observed_family_counts_by_exact_mechanism': {}}
        fake_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=None)),
                                      embeddings=SimpleNamespace(create=None))
        placeholder = 'fixture'  # The client is mocked and never uses this value.
        with tempfile.TemporaryDirectory(dir=discovery.WORK/'tmp') as temp:
            batch = Path(temp)/'batch'
            catalog = Path(temp)/'coverage.json'
            catalog.write_text(json.dumps({'own_groups': [], 'breaker_keyword_counts_unique_texts': {}}))
            snapshot = Path(temp)/'history.json'
            snapshot.write_text(json.dumps(empty_history))
            args = ['discovery.py', '--out', str(batch), '--count', '1', '--proposal-count', '1',
                    '--cap', '0.60', '--model', 'gpt-4.1', '--novelty-policy', 'research',
                    '--abstract-history', '--generation-only', '--card-first', '--coverage-catalog', str(catalog),
                    '--history-snapshot', str(snapshot)]
            with patch.object(sys, 'argv', args), patch.dict(os.environ, {'OPENAI_API_KEY': placeholder}), \
                    patch.object(discovery, 'collect', side_effect=AssertionError('must use frozen history')), \
                    patch.object(openai, 'OpenAI', return_value=fake_client), \
                    patch.object(truststore, 'inject_into_ssl'), \
                    patch('card_first.call', return_value=Response({'cards': [card]})), \
                    patch.object(discovery, 'call', return_value=Response({'families': [family]})):
                discovery.main()
            data = json.loads((batch/'validated_proposals.json').read_text())
            self.assertEqual(len(data['accepted']), 1)
            self.assertEqual(data['accepted'][0]['proposal']['planned_card']['mechanism_key'], card['mechanism_key'])
            screening = json.loads((batch/'local_screening.json').read_text())['rows']
            self.assertEqual(len(screening), 1)
            self.assertEqual(screening[0]['structured_input_findings']['control'][0]['claimed_days'], 14)
            self.assertEqual(screening[0]['decision'], 'review_required')
            self.assertFalse((batch/'cases.json').exists())

            # Exercise the normal path without making an embedding request.
            full_batch = Path(temp)/'full_batch'
            full_args = [str(full_batch) if x == str(batch) else x for x in args if x != '--generation-only']
            with patch.object(sys, 'argv', full_args), patch.dict(os.environ, {'OPENAI_API_KEY': placeholder}), \
                    patch.object(discovery, 'collect', side_effect=AssertionError('must use frozen history')), \
                    patch.object(openai, 'OpenAI', return_value=fake_client), \
                    patch.object(truststore, 'inject_into_ssl'), \
                    patch('card_first.call', return_value=Response({'cards': [card]})), \
                    patch.object(discovery, 'call', side_effect=[Response({'families': [family]}), RuntimeError('stop before embeddings')]):
                with self.assertRaisesRegex(RuntimeError, 'stop before embeddings'):
                    discovery.main()
            full_screening = json.loads((full_batch/'local_screening.json').read_text())['rows']
            self.assertEqual(full_screening[0]['structured_input_findings']['control'][0]['claimed_days'], 14)


if __name__ == '__main__':
    unittest.main()
