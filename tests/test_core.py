import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import run, demo_rows

class DemoRunTest(unittest.TestCase):
    def test_demo_report_is_internally_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            report, history = run(demo_rows(), Path(tmp))
        self.assertEqual(report['test'], len(history))
        self.assertEqual(report['flat']['races'], len(history))
        self.assertEqual(report['flat']['spent'], 100 * len(history))
        self.assertEqual(report['flat']['paid'], sum(r['flat_payback'] for r in history))
        self.assertEqual(report['bets_placed'], sum(1 for r in history if r['bet']))
        self.assertEqual(report['spent'], sum(r['bet'] for r in history))
        for r in history:
            self.assertIn(r['bet_reason'], ('placed', 'daily_limit', 'insufficient_balance'))
            self.assertTrue(0 <= r['pick_probability'] <= 1)

if __name__ == '__main__':
    unittest.main()
