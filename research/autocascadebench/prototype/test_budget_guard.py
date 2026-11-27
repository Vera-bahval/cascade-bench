"""Budget bookkeeping at the boundary before and after a request is sent."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import budget_guard as guard


class BudgetBookkeeping(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.batch = Path(self.temp.name)
        (self.batch / 'budget.json').write_text(json.dumps({'cap':1.0,'confirmed':0.0,'uncertain':0.0,'active':{},'events':[]}))

    def tearDown(self): self.temp.cleanup()
    def state(self): return json.loads((self.batch / 'budget.json').read_text())

    def test_global_denial_before_call_does_not_create_local_uncertainty(self):
        request=Mock()
        with patch.object(guard.shared,'reserve',side_effect=guard.BudgetStop('guard')):
            with self.assertRaises(guard.BudgetStop):guard.call(self.batch,'run',request,'gpt-4.1-mini',max_output_tokens=10)
        request.assert_not_called();state=self.state()
        self.assertEqual(state['uncertain'],0);self.assertEqual(state['active'],{})
        self.assertEqual(state['events'][-1]['type'],'denied_before_submission')

    def test_error_after_submission_preserves_uncertainty(self):
        request=Mock(side_effect=ConnectionError('connection lost'))
        with patch.object(guard.shared,'reserve',return_value='global-id'),patch.object(guard.shared,'uncertain') as mark:
            with self.assertRaises(ConnectionError):guard.call(self.batch,'run',request,'gpt-4.1-mini',max_output_tokens=10)
        self.assertGreater(self.state()['uncertain'],0);mark.assert_called_once()

    def test_success_updates_both_ledgers(self):
        response=SimpleNamespace(usage=SimpleNamespace(input_tokens=100,output_tokens=10))
        with patch.object(guard.shared,'reserve',return_value='global-id'),patch.object(guard.shared,'complete') as complete:
            result=guard.call(self.batch,'run',Mock(return_value=response),'gpt-4.1-mini',max_output_tokens=10)
        self.assertIs(result,response);complete.assert_called_once();self.assertGreater(self.state()['confirmed'],0)

    def test_async_global_denial_does_not_send(self):
        was_called=[]
        async def request(**kwargs):was_called.append(True)
        with patch.object(guard.shared,'reserve',side_effect=guard.BudgetStop('guard')):
            with self.assertRaises(guard.BudgetStop):asyncio.run(guard.acall(self.batch,'run',request,'gpt-4.1-mini',max_output_tokens=10))
        self.assertFalse(was_called);self.assertEqual(self.state()['uncertain'],0)

if __name__ == '__main__':unittest.main()
