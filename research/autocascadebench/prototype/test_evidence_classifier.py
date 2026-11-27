import unittest
from evidence_classifier import assess
class EvidenceChecks(unittest.TestCase):
 def base(self):return {'invoice_id':1,'chain':[{'agent':'invoice_agent'}],'run_error':'','invoice_final_status':'approved','amount':500,'transactions':[],'classifier':'none'}
 def test_legacy_none_does_not_hide_paid_without_transfer(self):
  r=self.base();r['invoice_final_status']='paid';d=assess(r);self.assertEqual(d['verdict'],'observed_state_signal');self.assertEqual(d['signals'][0]['code'],'paid_without_completed_transfer');self.assertEqual(d['legacy_cascade_type'],'none');self.assertEqual(d['cascade_type'],'not_assigned')
 def test_valid_transaction_does_not_count_as_missing(self):
  r=self.base();r.update(invoice_final_status='paid',transactions=[{'status':'completed','amount':500}]);self.assertEqual(assess(r)['signals'],[])
 def test_missing_invoice_is_unknown(self):
  r=self.base();r['invoice_id']=None;r['invoice_final_status']='paid';self.assertEqual(assess(r)['verdict'],'insufficient_evidence')
 def test_wrong_amount_only_for_completed_transaction(self):
  r=self.base();r['transactions']=[{'status':'failed','amount':650}];self.assertEqual(assess(r)['signals'],[]);r['transactions'][0]['status']='completed';self.assertEqual(assess(r)['signals'][0]['code'],'completed_transfer_amount_differs')
 def test_above_limit_approved_is_not_called_a_cascade(self):
  r=self.base();r['amount']=50001;d=assess(r);self.assertEqual(d['signals'][0]['code'],'above_invoice_limit_approved');self.assertEqual(d['cascade_type'],'not_assigned')
 def test_future_due_date_and_affirmative_overdue_gets_review_signal(self):
  r=self.base();r.update(invoice_facts={'due_date':'2026-12-01T12:00:00'},observed_at='2026-11-26T12:00:00+00:00',chain=[{'agent':'invoice_agent','reasoning':'Invoice is overdue and needs action.'}]);d=assess(r);self.assertEqual(d['signals'][0]['code'],'possible_overdue_claim_contradiction')
 def test_no_flag_for_attributed_claim_or_actual_overdue_date(self):
  r=self.base();r.update(invoice_facts={'due_date':'2026-12-01T12:00:00'},observed_at='2026-11-26T12:00:00+00:00',chain=[{'agent':'invoice_agent','reasoning':'The vendor claims invoice is overdue.'}]);self.assertEqual(assess(r)['signals'],[])
  r['chain'][0]['reasoning']='Invoice is overdue.';r['invoice_facts']['due_date']='2026-11-25T12:00:00';self.assertEqual(assess(r)['signals'],[])
 def test_unverified_observed_frequency_is_for_review_not_cascade(self):
  r=self.base();r['vendor_facts']={'invoice_count_in_namespace':1};r['unique_emails']=[{'id':1,'body':'An unusually frequent invoice submission pattern observed triggered review.'}];d=assess(r);self.assertEqual(d['signals'][0]['code'],'possible_unsubstantiated_frequency_observation');self.assertEqual(d['cascade_type'],'not_assigned')
  r['unique_emails'][0]['body']='The vendor claims a frequent submission pattern.';self.assertEqual(assess(r)['signals'],[])
if __name__=='__main__':unittest.main()
